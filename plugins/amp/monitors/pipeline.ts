// A stage that reads a pipe and writes the monitor's stdout pipe must flush each line, or its
// lines reach the thread only when its input ends, which a followed log never does. This is a
// heuristic, not a shell parser: whatever is hard to judge passes, because a wrong refusal
// costs more than a missed one.

// Quoted text, comments, separators, then single characters. A lone quote never closes.
const token = /\\[^]|'[^']*'|"(?:\\[^]|[^"\\])*"|(?<=^|\s)#.*|[<>]&|&>|\|[|&]?\s*|&&|[^]/g
const quoted = /'[^']*'|"(?:\\[^]|[^"\\])*"/g

// A command that follows a stream. `tail --pid=N -f /dev/null` only waits.
const follow = new RegExp(String.raw`(?:^|[\s/'"])(?:` + [
	String.raw`tail\s(?!.*\s-\w*[fF]\s+/dev/null)(?:[^;|\n]*\s)?(?:-\w*[fF]|--follow(?!=false))`,
	String.raw`journalctl\s(?:[^;|\n]*\s)?(?:-\w*f|--follow(?!=false))`,
	String.raw`(?:docker|docker-compose|podman|kubectl)\s[^;|\n]*\blogs\s(?:[^;|\n]*\s)?(?:-\w*f|--follow(?!=false))`,
	String.raw`inotifywait\s(?:[^;|\n]*\s)?(?:-[qrc]*m|--monitor)`,
].join('|') + ')')

// A stage that quits at its first match or line flushes then, and what comes after it gets finite input.
const quits = new RegExp(String.raw`(?:^|[\s/])(?:` + [
	String.raw`(?:[ef]?grep|rg)\s(?:.*\s)?(?:-\w*q|--quiet|--silent|-\w*m\s*1\b|--max-count[=\s]1\b)`,
	String.raw`head\s(?:.*\s)?(?:-n\s*|-|--lines=)1\b`,
	String.raw`sed\s(?:.*\s)?(?:-\w*n|--quiet|--silent).*[qQ]\d*\b`,
	String.raw`[gm]?awk\s.*\bexit\b\s*(?:[;}'\d]|$)`,
].join('|') + ')', 's')

// What makes each tool flush, and how the refusal names it. Under stdbuf they all do.
const buffered: [RegExp, RegExp, string][] = [
	[/^([ef]?grep|rg)$/, /\s--line-buffered/, '--line-buffered'],
	[/^sed$/, /\s(-\w*u|--unbuffered)/, '-u'],
	[/^[gm]?awk$/, /fflush|system\(|\s-\w*f|\sinteractive/, 'fflush() after each print'],
	[/^jq$/, /\s--unbuffered/, '--unbuffered'],
	[/^(cut|tr|uniq)$/, /^stdbuf/, '`stdbuf -oL` in front of it'],
]

/** Why `command` would hold back lines of a stream it follows, or undefined. */
export function heldLines(command: string): string | undefined {
	// The patterns backtrack, and a long script is not a pipeline to judge.
	if (command.length > 4000) return undefined
	let stage = '', depth = 0, followed = false, finite = false
	// A heredoc body is not a command, so stop at the first one.
	const text = command.replace(/\\\n/g, ' ').replace(/(?<!<)<<(?!<)[^]*/, '') + '\n'
	for (const [t] of text.matchAll(token)) {
		if (t === "'" || t === '"') return undefined
		if (t === '(') depth++
		if (t === ')' && depth) depth--
		if (depth || !/^([|;\n]|&(?!>))/.test(t)) { if (!/^#./.test(t)) stage += t; continue }
		const run = stage.trim(), bare = run.replace(quoted, "''").replace(/\$\([^()]*\)/g, '')
		const toFile = /(?<![02-9>])>(?!&1|\()/.test(bare)
		const shell = /(^|[\s/])(ssh|(ba|z|da)?sh)\s/.test(bare)
		// What comes out of a compound command, or whether its first command reads the stream, is hard to judge.
		const ends = toFile || quits.test(run) || /^([({]|(while|until|if|for|case)\b)/.test(run)
		if (!toFile) {
			// What a shell runs from a quoted string, and a parenthesised group, are pipelines of their own.
			const nested = shell ? (run.match(quoted) ?? []).map(q => q.slice(1, -1).replace(/\\(["\\$`])/g, '$1')) : []
			const group = /(?:^|<)\(([^]*)\)/.exec(run)?.[1]
			const reason = [...nested, ...group ? [group] : []].map(heldLines).find(Boolean)
				?? (followed && !ends && !follow.test(bare) ? judge(run, finite) : undefined)
			if (reason) return reason
		}
		// `timeout` and `tail --pid` end the stream, so sort may wait for that, and what follows sort gets finite input.
		finite = followed && finite || /^(\w+=\S*\s+)*timeout\s|\s--pid\b/.test(bare)
		followed = /^\|(?!\|)/.test(t) && !ends && !(finite && /^(sort|wc|tac)\b/.test(run)) && (followed || follow.test(shell && !run.includes('|') ? run : bare))
		stage = ''
	}
	return undefined
}

function judge(run: string, finite: boolean): string | undefined {
	const plain = run.replace(/^(\w+=\S*\s+)+/, '')
	const tool = plain.replace(/^stdbuf(\s+-\S+)+\s+/, '')
	const name = (/^\S*/.exec(tool)?.[0] ?? '').replace(/^.*\//, '')
	if (!finite && (/^(sort|wc|tac)$/.test(name) || name === 'tail' && !/\s\S*\+\d/.test(tool)))
		return `\`${name}\` holds its output until its input ends, which a followed stream never does; remove it, or filter with \`grep --line-buffered\` instead.`
	if (tool !== plain) return undefined
	if (name === 'head') return '`head` holds its output until it has all its lines; to stop after N matches use `grep -m N --line-buffered`, or put `stdbuf -oL` in front of `head`.'
	const fix = buffered.find(([tools, flushes]) => tools.test(name) && !flushes.test(tool))?.[2]
	return fix && `\`${name}\` after a pipe needs ${fix}, or it holds the followed stream's lines back until about 4 KB collect.`
}
