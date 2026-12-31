import { afterEach, beforeEach, expect, test } from 'bun:test'
import { spawn, type ChildProcess } from 'node:child_process'
import { once } from 'node:events'
import { mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, statSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { openLedger, type Entry } from './ledger'

// A plugin process: calls the ledger method named on each stdin line and prints the result.
const script = `
import { openLedger } from ${JSON.stringify(join(import.meta.dir, 'ledger.ts'))}
const ledger = openLedger(process.env.LEDGER_DIR)
for await (const line of console) {
	const [method, args] = JSON.parse(line)
	console.log(JSON.stringify(args.map(arg => ledger[method](arg))))
}`
const linux = process.platform === 'linux'
const children: ChildProcess[] = []
let root = '', dir = ''

beforeEach(() => {
	root = mkdtempSync(join(tmpdir(), 'ledger-test-'))
	dir = join(root, 'state', 'monitors')
})
afterEach(async () => {
	for (const child of children.splice(0)) await kill(child)
	rmSync(root, { recursive: true, force: true })
})

function start(command = process.execPath, args = ['-e', script]) {
	const child = spawn(command, args, { env: { ...process.env, LEDGER_DIR: dir }, stdio: ['pipe', 'pipe', 'inherit'] })
	children.push(child)
	const lines = createInterface({ input: child.stdout })
	async function call(method: string, args: unknown[]) {
		const reply = once(lines, 'line')
		child.stdin.write(`${JSON.stringify([method, args])}\n`)
		return JSON.parse((await reply)[0])
	}
	return {
		child,
		add: (...entries: Entry[]) => call('add', entries),
		claim: async (): Promise<Entry[]> => (await call('claimOrphans', [null]))[0],
	}
}
async function kill(child: ChildProcess) {
	if (child.exitCode !== null || child.signalCode !== null) return
	const exited = once(child, 'exit')
	child.kill('SIGKILL')
	await exited
}
const entry = (id: string): Entry => ({ id, threadID: `T-${id}`, description: 'watch "it"', command: 'tail -F a\n', startedAt: 1 })
const ids = (entries: Entry[]) => entries.map(e => e.id).sort()

test('entries are claimed only after their owner is gone, complete and once', async () => {
	const owner = start()
	await owner.add(entry('a'), entry('b'))
	const ledger = openLedger(dir)
	ledger.add(entry('mine'))
	expect(ledger.claimOrphans()).toEqual([])
	await kill(owner.child)
	expect(ledger.claimOrphans().sort((x, y) => x.id.localeCompare(y.id))).toEqual([entry('a'), entry('b')])
	expect(ledger.claimOrphans()).toEqual([])
	for (const id of ['a', 'b', 'mine']) ledger.remove(id)
	expect(readdirSync(dir)).toEqual([])
})

test('racing processes share the orphans without loss or duplicates', async () => {
	const owner = start()
	const all = Array.from({ length: 500 }, (_, i) => entry(`m${i}`))
	await owner.add(...all)
	const racers = Array.from({ length: 6 }, () => start())
	// A first reply shows that a racer is up, so that the claims below start together.
	for (const claimed of await Promise.all(racers.map(r => r.claim()))) expect(claimed).toEqual([])
	await kill(owner.child)
	const claims = await Promise.all(racers.map(r => r.claim()))
	expect(ids(claims.flat())).toEqual(ids(all))
}, 20000)

test('a claimer that dies before remove() hands the entry on', async () => {
	const owner = start(), claimer = start()
	await owner.add(entry('a'))
	await kill(owner.child)
	expect(await claimer.claim()).toEqual([entry('a')])
	const ledger = openLedger(dir)
	expect(ledger.claimOrphans()).toEqual([])
	await kill(claimer.child)
	expect(ledger.claimOrphans()).toEqual([entry('a')])
})

test('a live PID with another start time is a reused PID', async () => {
	const owner = start()
	await owner.add(entry('a'))
	const [name] = readdirSync(dir)
	renameSync(join(dir, name), join(dir, name.replace(/\d(?=\.json$)/, digit => String((Number(digit) + 1) % 10))))
	expect(openLedger(dir).claimOrphans()).toEqual([entry('a')])
})

test.if(linux)('the start time is read correctly when the command name contains spaces and parentheses', async () => {
	const comm = 'a) S 1 (b'
	symlinkSync(process.execPath, join(root, comm))
	const owner = start(join(root, comm))
	await owner.add(entry('a'))
	const stat = readFileSync(`/proc/${owner.child.pid}/stat`, 'utf8')
	const prefix = `${owner.child.pid} (${comm}) `
	expect(stat).toStartWith(prefix)
	const ticks = stat.slice(prefix.length).split(' ')[22 - 3]
	expect(readdirSync(dir)).toEqual([`a@${owner.child.pid}-${ticks}.json`])
	expect(openLedger(dir).claimOrphans()).toEqual([])
})

test.if(linux)('a killed owner that its parent never reaps is gone', async () => {
	const owner = start('bash', ['-c', 'exec 3<&0; "$0" -e "$1" <&3 & exec sleep 60', process.execPath, script])
	await owner.add(entry('a'))
	const pid = Number(/@(\d+)-/.exec(readdirSync(dir)[0])![1])
	process.kill(pid, 'SIGKILL')
	const ledger = openLedger(dir)
	let claimed: Entry[] = []
	for (let i = 0; i < 100 && !claimed.length; i++) { await Bun.sleep(20); claimed = ledger.claimOrphans() }
	expect(claimed).toEqual([entry('a')])
	expect(readFileSync(`/proc/${pid}/stat`, 'utf8')).toContain(') Z ')
})

test('corrupt and foreign files are skipped and do not hide good entries', async () => {
	const owner = start()
	await owner.add(entry('good'), entry('truncated'), entry('empty'), entry('null'))
	await kill(owner.child)
	const file = (id: string) => join(dir, readdirSync(dir).find(name => name.startsWith(`${id}@`))!)
	writeFileSync(file('truncated'), '{"id":"trunc')
	writeFileSync(file('empty'), '')
	writeFileSync(file('null'), 'null')
	writeFileSync(join(dir, 'notes.txt'), 'x')
	const logged: string[] = []
	expect(openLedger(dir, message => logged.push(message)).claimOrphans()).toEqual([entry('good')])
	expect(logged).toHaveLength(3)
})

test('an unusable directory is reported and never throws', () => {
	writeFileSync(join(root, 'file'), '')
	const logged: string[] = []
	const ledger = openLedger(join(root, 'file', 'monitors'), message => logged.push(message))
	ledger.add(entry('a'))
	expect(logged).toHaveLength(1)
	expect(ledger.claimOrphans()).toEqual([])
	ledger.remove('a')
	expect(() => openLedger(join(root, 'file', 'monitors')).add(entry('a'))).not.toThrow()
})

test('a missing directory is normal, and is created private', () => {
	const logged: string[] = []
	const ledger = openLedger(dir, message => logged.push(message))
	expect(ledger.claimOrphans()).toEqual([])
	ledger.remove('a')
	expect(logged).toEqual([])
	ledger.add(entry('a'))
	expect(statSync(dir).mode & 0o777).toBe(0o700)
	expect(statSync(join(dir, readdirSync(dir)[0])).mode & 0o777).toBe(0o600)
})
