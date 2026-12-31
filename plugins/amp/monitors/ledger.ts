import { execFileSync } from 'node:child_process'
import { mkdirSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

export type Entry = { id: string; threadID: string; description: string; command: string; startedAt: number; ended?: string }

// When a process started, in a form that never changes while it lives; undefined if unknown.
function startOf(pid: number): string | undefined {
	try {
		if (process.platform === 'linux') {
			// Ticks since boot: an orb pause moves the wall clock but not these.
			// The command name before the last ')' may itself contain spaces and ')'.
			const stat = readFileSync(`/proc/${pid}/stat`, 'utf8')
			const fields = stat.slice(stat.lastIndexOf(')') + 2).split(' ')
			// A killed process that its parent has not reaped keeps its PID and start time.
			return fields[0] === 'Z' ? 'exited' : fields[19]
		}
		// ps prints local time, so a time zone or DST change would make a live owner look dead.
		const started = execFileSync('ps', ['-o', 'lstart=', '-p', String(pid)], {
			encoding: 'utf8', env: { ...process.env, LC_ALL: 'C', TZ: 'UTC' }, stdio: ['ignore', 'pipe', 'ignore'],
		})
		return started.trim().replace(/\W+/g, '-') || undefined
	} catch {
		return undefined
	}
}

function isGone(pid: number, start: string): boolean {
	try {
		process.kill(pid, 0)
	} catch (error) {
		if ((error as NodeJS.ErrnoException).code === 'ESRCH') return true
	}
	const current = startOf(pid)
	return current !== undefined && start !== '' && current !== start
}

// One file per running monitor, `<id>@<pid>-<start>.json`. The name holds the owner, so a
// rename changes the owner atomically and only one of several claimers can succeed.
export function openLedger(dir: string, log?: (message: string, error: unknown) => void) {
	const owner = `${process.pid}-${startOf(process.pid) ?? ''}`
	const pathOf = (id: string) => join(dir, `${id}@${owner}.json`)
	return {
		add(entry: Entry): void {
			const path = pathOf(entry.id)
			try {
				mkdirSync(dir, { recursive: true, mode: 0o700 })
				writeFileSync(`${path}.tmp`, JSON.stringify(entry), { mode: 0o600 })
				renameSync(`${path}.tmp`, path)
			} catch (error) {
				log?.('Monitor ledger: add failed', error)
				try { rmSync(`${path}.tmp`, { force: true }) } catch {}
			}
		},
		remove(id: string): void {
			try {
				rmSync(pathOf(id), { force: true })
			} catch (error) {
				log?.('Monitor ledger: remove failed', error)
			}
		},
		claimOrphans(): Entry[] {
			const claimed: Entry[] = []
			// ENOENT is normal: no monitor ran here yet, or another process won the claim.
			const failed = (message: string, error: unknown) => {
				if ((error as NodeJS.ErrnoException).code !== 'ENOENT') log?.(`Monitor ledger: ${message}`, error)
			}
			// One check per owner, not per entry: on macOS each check runs ps.
			const gone = new Map<string, boolean>()
			let names: string[] = []
			try { names = readdirSync(dir) } catch (error) { failed('list failed', error) }
			for (const name of names) {
				const [, id, other, pid, started] = /^(.+)@((\d+)-(.*))\.json$/.exec(name) ?? []
				if (!id) continue
				if (!gone.has(other)) gone.set(other, isGone(Number(pid), started))
				if (!gone.get(other)) continue
				try {
					// Read before the rename, so that a bad file is never claimed.
					const entry = JSON.parse(readFileSync(join(dir, name), 'utf8'))
					if (entry?.id !== id) throw new Error('Not a ledger entry')
					renameSync(join(dir, name), pathOf(id))
					claimed.push(entry)
				} catch (error) {
					failed(`skipped ${name}`, error)
				}
			}
			return claimed
		},
	}
}
