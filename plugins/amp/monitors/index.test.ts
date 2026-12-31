import { afterAll, afterEach, expect, test, spyOn } from 'bun:test'
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { spawnSync } from 'node:child_process'
import type { PluginAPI, PluginToolContext, PluginToolDefinition } from '@ampcode/plugin'
import plugin from './index'

const tools = new Map<string, PluginToolDefinition>()
const events: { thread: string; content: string; steer: boolean }[] = []
const failures = new Map<string, number>()
const state = mkdtempSync(join(tmpdir(), 'amp-monitor-state-'))
process.env.XDG_STATE_HOME = state
afterAll(() => rmSync(state, { recursive: true, force: true }))
const blocked = new Map<string, () => void>()
let sequence = 0
let activeLeases = 0, leaseRequests = 0, keepAliveFails = false
const contexts: PluginToolContext[] = []
plugin({
	system: {
		workspaceRoot: new URL('file:///tmp'),
		executor: {
			kind: 'remote',
			async keepAlive() {
				if (keepAliveFails) throw new Error('not an orb')
				leaseRequests++
				activeLeases++
				let open = true
				return { unsubscribe() { if (open) { open = false; activeLeases-- } } }
			},
		},
	},
	helpers: { filePathFromURI: () => '/tmp' },
	logger: { log() {} },
	registerTool(tool: PluginToolDefinition) { tools.set(tool.name, tool) },
	threads: { get(id: string) { return {
		id,
		async appendUserMessage(message: { content: string }, options: { steer: boolean }) {
			const left = failures.get(id) ?? 0
			if (left > 0) { failures.set(id, left - 1); throw new Error('HTTP 503') }
			if (blocked.has(id)) await new Promise<void>(resolve => blocked.set(id, resolve))
			events.push({ thread: id, content: message.content, steer: options.steer })
		},
	} } },
} as unknown as PluginAPI)

function context() {
	const ctx = { thread: { id: `T-test-${++sequence}` } } as unknown as PluginToolContext
	contexts.push(ctx)
	return ctx
}
async function call(name: string, ctx: PluginToolContext, input = {}) {
	return await tools.get(name)!.execute(input, ctx) as string
}
async function start(ctx: PluginToolContext, command: string, options = {}) {
	return JSON.parse(await call('monitor_start', ctx, { command, description: 'test watcher', ...options }))
}
async function list(ctx: PluginToolContext) { return JSON.parse(await call('monitor_list', ctx)) }
function messages(ctx: PluginToolContext) { return events.filter(e => e.thread === ctx.thread.id) }
async function until(check: () => boolean | Promise<boolean>, timeout = 2500) {
	const end = Date.now() + timeout
	while (!await check()) {
		if (Date.now() > end) throw new Error('Timed out waiting for test condition')
		await Bun.sleep(15)
	}
}
afterEach(async () => {
	for (const ctx of contexts.splice(0)) {
		for (const m of await list(ctx)) await call('monitor_stop', ctx, { id: m.id })
		const release = blocked.get(ctx.thread.id)
		blocked.delete(ctx.thread.id); release?.()
	}
})

test('batches live stdout, handles split lines and final fragments, isolates stderr', async () => {
	const ctx = context()
	await start(ctx, "printf 'hel'; sleep 0.05; printf 'lo\\nworld\\n'; printf 'diagnostic' >&2; sleep 0.5; printf 'last'")
	await until(() => messages(ctx).length === 1)
	expect(messages(ctx)[0].content).toContain('hello\\nworld\\n')
	expect(messages(ctx)[0].steer).toBe(true)
	expect((await list(ctx))[0].status).toBe('running')
	await until(() => messages(ctx).length === 3)
	expect(messages(ctx)[1].content).toContain('last')
	expect(messages(ctx).some(e => e.content.includes('diagnostic"'))).toBe(false)
	expect((await list(ctx))[0].stderr_tail).toBe('diagnostic')
})

test('silent persistent watchers stay silent; stop is idempotent and thread-scoped', async () => {
	const ctx = context(), other = context()
	const m = await start(ctx, 'sleep 30', { persistent: true })
	await Bun.sleep(250)
	expect(messages(ctx)).toHaveLength(0)
	expect(await list(other)).toEqual([])
	await expect(call('monitor_stop', other, { id: m.id })).rejects.toThrow('No such monitor')
	await call('monitor_stop', ctx, { id: m.id })
	await call('monitor_stop', ctx, { id: m.id })
	await until(() => messages(ctx).length === 1)
	expect((await list(ctx))[0].status).toBe('stopped by request')
})

test('timeout terminates the watcher, reports once', async () => {
	const ctx = context()
	await start(ctx, 'sleep 30', { timeout_ms: 50 })
	await until(() => messages(ctx).length === 1)
	expect((await list(ctx))[0].status).toBe('timed out')
})

test('starts without a confirmation UI', async () => {
	const ctx = context()
	await start(ctx, 'echo automatic', { timeout_ms: 86400000 })
	await until(() => messages(ctx).length === 2)
	expect(messages(ctx)[0].content).toContain('automatic')
	expect((await list(ctx))[0].status).toBe('exited: 0')
})

test('invalid input never launches commands', async () => {
	const ctx = context()
	await expect(start(ctx, 'true', { persistent: true, timeout_ms: 50 })).rejects.toThrow('not both')
	await expect(start(ctx, 'true', { timeout_ms: 86400001 })).rejects.toThrow('timeout_ms')
	await expect(start(ctx, 'true', { workdir: 'relative' })).rejects.toThrow('absolute')
	expect(await list(ctx)).toEqual([])
})

test('refuses a pipeline that would hold a followed stream\'s lines back', async () => {
	const ctx = context()
	await expect(start(ctx, 'tail -F /tmp/app.log | grep --line-buffered ERROR | head -n 20')).rejects.toThrow('`head`')
	expect(await list(ctx)).toEqual([])
})

test('a finite command may end in a tool that prints at exit', async () => {
	const ctx = context()
	await start(ctx, 'seq 3 | tail -n 1')
	await until(() => messages(ctx).length === 2)
	expect(messages(ctx)[0].content).toContain('3\\n')
})

test('nonzero exit and invalid workdir produce diagnostics', async () => {
	const ctx = context()
	await start(ctx, 'echo problem >&2; exit 7')
	await until(async () => (await list(ctx))[0].status === 'exited: 7')
	expect((await list(ctx))[0].stderr_tail).toContain('problem')
	await start(ctx, 'true', { workdir: '/nonexistent-monitor-test-directory' })
	await until(async () => (await list(ctx))[1].status !== 'running')
	expect((await list(ctx))[1].status).toBe('failed to launch')
})

test('oversized stdout stops instead of flooding the thread', async () => {
	const ctx = context()
	await start(ctx, "head -c 20000 /dev/zero | tr '\\0' x; sleep 30")
	await until(async () => (await list(ctx))[0].status !== 'running')
	expect((await list(ctx))[0].status).toContain('16 KiB')
	expect(messages(ctx).every(e => e.content.length < 1000)).toBe(true)
})

test('an event and the final notice survive a failed delivery', async () => {
	const ctx = context(); failures.set(ctx.thread.id, 1)
	await start(ctx, 'echo event')
	await until(async () => Boolean((await list(ctx))[0].delivery_error))
	expect(messages(ctx)).toHaveLength(0)
	await until(() => messages(ctx).length === 2)
	expect(messages(ctx)[0].content).toContain('event\\n')
	expect(messages(ctx)[1].content).toContain('Monitor exited: 0')
	expect((await list(ctx))[0].delivery_error).toBeUndefined()
})

test('an outage does not stop a monitor that keeps printing, and nothing is lost', async () => {
	const ctx = context(); failures.set(ctx.thread.id, 2)
	await start(ctx, 'for i in $(seq 9); do echo line $i; sleep 0.25; done')
	await until(() => messages(ctx).some(e => e.content.includes('Monitor exited: 0')), 8000)
	const text = messages(ctx).map(e => JSON.parse(e.content.split('\n').at(-1)!)).join('')
	expect(text.match(/line \d/g)).toEqual(Array.from({ length: 9 }, (_, i) => `line ${i + 1}`))
}, 10000)

test('a line printed just before the timeout is delivered', async () => {
	const ctx = context()
	await start(ctx, 'sleep 0.4; echo DONE; sleep 30', { timeout_ms: 500 })
	await until(() => messages(ctx).length === 2)
	expect(messages(ctx)[0].content).toContain('DONE')
	expect(messages(ctx)[1].content).toContain('timed out')
})

test('a process that left the group and holds stdout neither delays the end notice nor dies', async () => {
	const ctx = context(), file = join(state, 'survived')
	await start(ctx, `setsid bash -c 'sleep 4; echo ready; touch ${file}' & sleep 0.3; echo started`)
	await until(() => messages(ctx).some(e => e.content.includes('Monitor exited: 0')), 3500)
	expect(existsSync(file)).toBe(false)
	await until(() => existsSync(file), 4000)
	expect(messages(ctx)).toHaveLength(2)
}, 9000)

test('a watcher that waits for a process by name does not find itself', async () => {
	const ctx = context()
	await start(ctx, 'while pgrep -f amp-monitor-no-such-job >/dev/null; do sleep 0.1; done; echo job ended')
	await until(() => messages(ctx).length === 2)
	expect(messages(ctx)[0].content).toContain('job ended')
})

test('commands keep their quoting, heredocs and exit status', async () => {
	const ctx = context()
	await start(ctx, `x='a  "b" $HOME'; cat <<'EOF'\n$x \`y\` \\\\ $1\nEOF\necho "$x" "[\${AMP_MONITOR_COMMAND-unset}]"; exit 3`)
	await until(() => messages(ctx).length === 2)
	const text = JSON.parse(messages(ctx)[0].content.split('\n').at(-1)!)
	expect(text).toBe('$x `y` \\\\ $1\na  "b" $HOME [unset]\n')
	expect((await list(ctx))[0].status).toBe('exited: 3')
})

test('a delivery that hangs costs neither output nor the exit status', async () => {
	const ctx = context(); blocked.set(ctx.thread.id, () => {})
	await start(ctx, 'for i in $(seq 9); do echo line $i; sleep 0.25; done; exit 7')
	await until(async () => (await list(ctx))[0].status !== 'running', 5000)
	const release = blocked.get(ctx.thread.id)!
	blocked.delete(ctx.thread.id); release()
	await until(() => messages(ctx).some(e => e.content.includes('Monitor exited: 7')))
	const text = messages(ctx).map(e => JSON.parse(e.content.split('\n').at(-1)!)).join('')
	expect(text.match(/line \d/g)).toEqual(Array.from({ length: 9 }, (_, i) => `line ${i + 1}`))
}, 8000)

test('output collected during an outage survives a stop', async () => {
	const ctx = context(); failures.set(ctx.thread.id, 1)
	const m = await start(ctx, 'echo first; sleep 0.4; echo second; sleep 30')
	await Bun.sleep(700)
	await call('monitor_stop', ctx, { id: m.id })
	await until(() => messages(ctx).length === 3)
	expect(messages(ctx)[1].content).toContain('second')
	expect(messages(ctx)[2].content).toContain('stopped by request')
})

test('enforces the per-thread active monitor limit', async () => {
	const ctx = context()
	for (let i = 0; i < 20; i++) await start(ctx, 'sleep 30', { persistent: true })
	await expect(start(ctx, 'sleep 30')).rejects.toThrow('limit')
})

test('stop escalates to KILL for a shell that ignores TERM', async () => {
	const ctx = context()
	const m = await start(ctx, "trap '' TERM; echo $$; while true; do sleep 0.1; done", { persistent: true })
	await until(() => messages(ctx).length === 1)
	const pid = Number(JSON.parse(messages(ctx)[0].content.split('\n').at(-1)!))
	expect(pid).toBeGreaterThan(0)
	await call('monitor_stop', ctx, { id: m.id })
	await until(() => {
		try { process.kill(pid, 0); return false } catch { return true }
	})
	expect(messages(ctx)).toHaveLength(2)
})

test('sustained stdout is stopped after 30 batches per minute', async () => {
	const ctx = context()
	await start(ctx, 'while true; do echo event; sleep 0.23; done')
	await until(async () => (await list(ctx))[0].status !== 'running', 10000)
	expect((await list(ctx))[0].status).toContain('rate limit')
	await until(() => messages(ctx).length === 32)
}, 12000)

function descendantCommand(pidFile: string, retainStdio: boolean, naturalExit: boolean) {
	return `bash -c 'trap "" TERM; echo $$ > "$1"; while true; do sleep 0.1; done' -- ${JSON.stringify(pidFile)} ${retainStdio ? '' : '</dev/null >/dev/null 2>&1'} &
while [ ! -s ${JSON.stringify(pidFile)} ]; do sleep 0.01; done
${naturalExit ? 'exit 7' : 'sleep 30'}`
}
async function readPID(path: string) {
	let pid = 0
	await until(() => {
		try { pid = Number(readFileSync(path, 'utf8')); return pid > 0 } catch { return false }
	})
	return pid
}
function terminated(pid: number) {
	const result = spawnSync('ps', ['-o', 'stat=', '-p', String(pid)], { encoding: 'utf8' })
	if (result.error) throw result.error
	return result.status === 1 || result.stdout.trim().startsWith('Z')
}

for (const retainStdio of [false, true]) {
	for (const naturalExit of [false, true]) {
		test(`guardian kills resistant descendant: stdio=${retainStdio}, natural exit=${naturalExit}`, async () => {
			const dir = mkdtempSync(join(tmpdir(), 'amp-monitor-test-'))
			const ctx = context()
			const numericKill = spyOn(process, 'kill')
			try {
				// Natural exit must retain exit 7 even when cleanup outlasts this deadline.
				const m = await start(ctx, descendantCommand(join(dir, 'pid'), retainStdio, naturalExit), { timeout_ms: 500 })
				const pid = await readPID(join(dir, 'pid'))
				if (!naturalExit) await call('monitor_stop', ctx, { id: m.id })
				await until(() => terminated(pid), 4000)
				await until(async () => (await list(ctx))[0].status === (naturalExit ? 'exited: 7' : 'stopped by request'))
				expect(numericKill).not.toHaveBeenCalled()
			} finally {
				numericKill.mockRestore()
				rmSync(dir, { recursive: true, force: true })
			}
		})
	}
}

for (const shutdown of ['exit', 'SIGTERM', 'SIGKILL'] as const) {
	test(`guardian survives plugin host ${shutdown} long enough to clean up descendants`, async () => {
		const dir = mkdtempSync(join(tmpdir(), 'amp-monitor-host-test-'))
		const pidFile = join(dir, 'pid')
		const script = `
import plugin from ${JSON.stringify(join(import.meta.dir, 'index.ts'))};
let start;
plugin({ system: { workspaceRoot: null }, logger: { log() {} },
  registerTool(t) { if (t.name === 'monitor_start') start = t.execute },
  threads: { get(id) { return { id, async appendUserMessage() {} } } }
});
await start(${JSON.stringify({ command: descendantCommand(pidFile, false, false), description: 'host shutdown', workdir: dir, persistent: true })},
  { thread: { id: 'T-host-test' } });
${shutdown === 'exit' ? `while (!(await Bun.file(${JSON.stringify(pidFile)}).exists())) await Bun.sleep(10); process.exit(0);` : 'setInterval(() => {}, 1000);'}
`
		const host = Bun.spawn(['bun', '-e', script], { stdout: 'ignore', stderr: 'pipe', env: { ...process.env } })
		try {
			const pid = await readPID(pidFile)
			if (shutdown !== 'exit') host.kill(shutdown)
			await host.exited
			await until(() => terminated(pid), 4000)
			expect(await new Response(host.stderr).text()).toBe('')
		} finally {
			if (host.exitCode === null) host.kill()
			rmSync(dir, { recursive: true, force: true })
		}
	})
}

test('holds one keep-alive lease while any monitor runs and releases it when all stop', async () => {
	await until(() => activeLeases === 0)
	const before = leaseRequests
	const a = context(), b = context()
	const first = await start(a, 'sleep 30', { persistent: true })
	await until(() => activeLeases === 1)
	const second = await start(b, 'sleep 30', { persistent: true })
	await Bun.sleep(50)
	expect(activeLeases).toBe(1)
	expect(leaseRequests - before).toBe(1)
	await call('monitor_stop', a, { id: first.id })
	expect(activeLeases).toBe(1)
	await call('monitor_stop', b, { id: second.id })
	await until(() => activeLeases === 0)
})

test('releases the lease when the last monitor exits or times out', async () => {
	const ctx = context()
	await start(ctx, 'true')
	await until(async () => (await list(ctx))[0].status.startsWith('exited'))
	await until(() => activeLeases === 0)
	await start(ctx, 'sleep 30', { timeout_ms: 100 })
	await until(async () => (await list(ctx)).some((m: { status: string }) => m.status === 'timed out'))
	await until(() => activeLeases === 0)
})

test('monitors still work when keep-alive is unavailable', async () => {
	keepAliveFails = true
	try {
		const ctx = context()
		await start(ctx, "printf 'ok\\n'")
		await until(() => messages(ctx).some(e => e.content.includes('"ok\\n"')))
		expect(activeLeases).toBe(0)
	} finally { keepAliveFails = false }
})

test('a new plugin process tells the thread about monitors the old one took down', async () => {
	const script = (body: string) => `
if (process.env.HURRY) { const wait = setTimeout; globalThis.setTimeout = f => wait(f, 1) }
import plugin from ${JSON.stringify(join(import.meta.dir, 'index.ts'))};
let start;
plugin({ system: { workspaceRoot: null, executor: { keepAlive: () => Promise.reject(new Error('not an orb')) } }, logger: { log() {} },
  registerTool(t) { if (t.name === 'monitor_start') start = t.execute },
  threads: { get(id) { return { id, async appendUserMessage(m) { if (process.env.OFFLINE) throw new Error('HTTP 503'); console.log(JSON.stringify({ id, content: m.content })) } } } }
});
${body}`
	const dir = mkdtempSync(join(tmpdir(), 'amp-monitor-restart-test-'))
	const run = (body: string, env = {}) => Bun.spawn(['bun', '-e', script(body)], { stdout: 'pipe', stderr: 'inherit', env: { ...process.env, XDG_STATE_HOME: dir, ...env } })
	const watch = (command: string) => `await start(${JSON.stringify({ command, description: 'gate', workdir: '/tmp', persistent: true })}, { thread: { id: 'T-restarted' } });`
	try {
		const old = run(`${watch('echo finished')} await Bun.sleep(500); ${watch('sleep 30 # the gate')} process.stderr.write(''); setInterval(() => {}, 1000)`)
		await until(() => { try { return readdirSync(join(dir, 'amp-monitors')).some(name => readFileSync(join(dir, 'amp-monitors', name), 'utf8').includes('the gate')) } catch { return false } }, 5000)
		old.kill('SIGKILL'); await old.exited
		// Every retry fails here, so the record must stay for the process after it.
		await run('await Bun.sleep(1500); process.exit(0)', { OFFLINE: '1', HURRY: '1' }).exited
		const next = run('await Bun.sleep(300); process.exit(0)')
		const sent = (await new Response(next.stdout).text()).trim().split('\n').map(line => JSON.parse(line))
		expect(sent).toHaveLength(1)
		expect(sent[0].id).toBe('T-restarted')
		expect(sent[0].content).toContain('Monitor lost')
		expect(sent[0].content).toContain('sleep 30 # the gate')
		expect(await new Response(run('await Bun.sleep(300); process.exit(0)').stdout).text()).toBe('')

		// It finished, but the thread could not be told. Calling it lost would invite a rerun.
		const offline = run(`${watch('echo deployed; exit 4')} setInterval(() => {}, 1000)`, { OFFLINE: '1' })
		await Bun.sleep(1200)
		offline.kill('SIGKILL'); await offline.exited
		const late = await new Response(run('await Bun.sleep(300); process.exit(0)').stdout).text()
		expect(late).toContain('Monitor exited: 4')
		expect(late).not.toContain('Monitor lost')
		expect(late).not.toContain('monitor_list')
	} finally { rmSync(dir, { recursive: true, force: true }) }
}, 15000)

test('takes a fresh lease every minute, so one failed renewal cannot pause the orb', async () => {
	await until(() => activeLeases === 0)
	rmSync(join(state, 'amp-monitors'), { recursive: true, force: true }) // records of the hosts killed above
	const interval = spyOn(globalThis, 'setInterval').mockImplementation((() => ({ unref() {} })) as never)
	try {
		const held: boolean[] = [], tools = new Map<string, PluginToolDefinition>()
		plugin({
			system: { workspaceRoot: null, executor: { async keepAlive() {
				const mine = held.push(true) - 1
				if (mine === 1) { held[mine] = false; throw new Error('HTTP 500') }
				return { unsubscribe() { held[mine] = false } }
			} } },
			logger: { log() {} },
			registerTool(tool: PluginToolDefinition) { tools.set(tool.name, tool) },
			threads: { get: () => ({ async appendUserMessage() {} }) },
		} as unknown as PluginAPI)
		const [tick, every] = interval.mock.calls[0] as unknown as [() => void, number]
		expect(every).toBeLessThan(240000)
		tick(); expect(held).toEqual([])
		const ctx = { thread: { id: 'T-lease' } } as unknown as PluginToolContext
		const m = JSON.parse(await tools.get('monitor_start')!.execute({ command: 'sleep 30', description: 'lease', workdir: '/tmp', persistent: true }, ctx) as string)
		await until(() => held.length === 1); expect(held).toEqual([true])
		tick(); await until(() => held.length === 2); expect(held).toEqual([true, false])
		tick(); await until(() => !held[0]); expect(held).toEqual([false, false, true])
		await tools.get('monitor_stop')!.execute({ id: m.id }, ctx)
		await until(() => !held.includes(true))
	} finally { interval.mockRestore() }
})
