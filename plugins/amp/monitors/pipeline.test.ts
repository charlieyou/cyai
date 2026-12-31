import { expect, test } from 'bun:test'
import { heldLines } from './pipeline'

const accepted = {
	'finite input ends, so grep prints then': "cargo test 2>&1 | grep -E 'PASS|FAIL' | sort | tail -5",
	'journalctl without -f ends': 'while ! journalctl -u x | grep -q DONE; do sleep 5; done; echo ok',
	'a new command after ; is not in the followed pipeline': "tail -n +1 -F chk.log | grep -m1 --line-buffered DONE; grep FAIL chk.log | sort | tail -20",
	'a newline ends the pipeline too': "tail -F a.log | grep --line-buffered X\ngrep Y b.log | head -5",
	'grep -m exits at its match': "tail -n +1 -F a.log | grep -m1 'rc='",
	'clustered -q and -m': "timeout \"$left\" tail --pid=13 -F a.log | grep -qm1 '^DONE' && tail -F b.log | grep -Em1 'a|b'",
	'what follows a stage that quits gets finite input': "tail -F a.log | grep -m1 'rc=' | cut -c1-80",
	'head -n 1 prints its line at once': "tail -n0 -F gate.log | grep --line-buffered -E '^gate exit' | head -n 1",
	'sed -n that quits': "tail -F a.log | sed -n '/DONE/{p;q}'",
	'flushing sed, awk, jq and stdbuf': "tail -F a.log | sed -u 's/a/b/' | awk '/x/{print; fflush()}' | jq --unbuffered .x | stdbuf -oL cut -c1-80 | stdbuf -o0 head -n 4",
	'tail --pid on /dev/null only waits': "tail --pid=11164 -f /dev/null | cat | grep x; readelf -S a.cubin | grep -E '(shared|text) '",
	'a pipeline inside a loop body does not read the stream': 'tail -F a.log | while read -r l; do echo "$l" | grep X; done',
	'a loop that exits ends the stream': 'tail -F a.log | while read -r l; do case "$l" in *DONE*) echo "$l"; exit 0;; esac; done | cut -c1-80',
	'a group whose last stage quits': "(cd logs && tail -F a.log | grep -m1 'rc=') | cut -c1-80",
	'a group that reads something else': 'tail -F a.log | { tail -9 b.log | cut -c1-80; exit 1; }',
	'timeout ends the stream, so sort prints then': 'timeout 60 tail -F a.log | sort | uniq -c',
	'tail --pid ends the stream': 'tail --pid=11164 -n +1 -F a.log | tail -n 5',
	'an unknown tool may flush': 'tail -F a.log | python3 -u filter.py',
	'output that goes to a file': 'tail -F a.log | grep X > x.log & sleep 5; echo started',
	'a heredoc body is not a command': "python3 - <<'PY'\ntail -F a.log | grep X\nPY\necho done",
	'a quoted program is not a command': `python3 -c 'print("tail -F a.log | grep X")'; awk '{print "tail -F a | sort"}' b.log`,
	'a substitution cannot wake the thread by itself': 'out=$(ps aux; timeout 5 tail -F a.log | grep X); echo "$out" | grep -q foo',
	'an apostrophe in a comment opens no quote': "tail -F a.log | grep --line-buffered X # don't stop\necho a | grep b",
	'an unclosed quote cannot be judged': "tail -F a.log | grep 'X",
}

const refused = {
	'grep without a flag': ['tail -F /tmp/app.log | grep ERROR', '`grep` after a pipe needs --line-buffered'],
	'a pattern that looks like a flag': ["journalctl -fu web | grep -e quiet -A1 'a-q'", '`grep` after a pipe needs --line-buffered'],
	'2>&1 does not end the pipeline': ['docker compose -f a.yml logs -f web 2>&1 | rg error', '`rg` after a pipe needs --line-buffered'],
	'grep -m N holds matches until the Nth': ['tail -F a.log | grep -m 3 ERROR', '`grep` after a pipe needs --line-buffered'],
	'a redirect to /dev/null is not the followed file': ['tail -F a.log 2> /dev/null | grep X', '`grep` after a pipe needs --line-buffered'],
	'an assignment before the tool': ['tail -F a.log | LC_ALL=C grep X', '`grep` after a pipe needs --line-buffered'],
	'awk with exit in its pattern': ["tail -F gate.log | awk '/exit code/{print}'", '`awk` after a pipe needs fflush()'],
	'cut after a flushing grep': ["tail --pid=39 -n +1 -F a.log | grep --line-buffered -E 'x|y' | cut -c1-80", '`cut` after a pipe needs `stdbuf -oL`'],
	'grep -m N holds what comes after it until N': ["tail -F a.log | grep --line-buffered -m 3 X | tr -d '\\r'", '`tr`'],
	'sed that quits but passes earlier lines': ["tail -F a.log | grep --line-buffered -E 'FAIL|DONE' | sed '/DONE/q'", '`sed` after a pipe needs -u'],
	'sed -n that never quits': ["inotifywait -mq /tmp | sed -n 's/a/b/p'", '`sed` after a pipe needs -u'],
	'awk without fflush': ["kubectl -n x logs deploy/y --follow | awk '{print $1}'", '`awk` after a pipe needs fflush()'],
	'jq without --unbuffered': ['podman logs --tail 0 -f x | jq -c .msg', '`jq` after a pipe needs --unbuffered'],
	'head -n N': ["sleep 2; tail -n +1 -F gate.log |\n  grep --line-buffered -E 'EXIT|FAILED' | head -n 20", '`head`'],
	'stdbuf cannot make sort print early': ['journalctl -fu web | stdbuf -oL sort', '`sort` holds its output until its input ends'],
	'parentheses and a background job': ["(tail -F *.out 2>/dev/null | grep --line-buffered 'X' | head -n 5 &) ; echo ok", '`head`'],
	'a loop fed by a process substitution': ['while read -r l; do echo "$l"; done < <(tail -F a.log | grep X)', '`grep`'],
	'bash -c': ["timeout 60 bash -c 'touch a.log; tail -F a.log | grep X'", '`grep`'],
	'ssh runs the pipeline': ['ssh -p 22 -o BatchMode=yes host "tail -F x | grep --line-buffered \\"Y Z\\" | head -n 4"', '`head`'],
	'ssh passes the stream on': ["ssh host 'cd /runs && tail -F x' 2>&1 | grep --line-buffered -v Welcome | cut -c1-400", '`cut`'],
}

for (const [why, command] of Object.entries(accepted))
	test(`accepts: ${why}`, () => expect(heldLines(command)).toBeUndefined())

for (const [why, [command, reason]] of Object.entries(refused))
	test(`refuses: ${why}`, () => expect(heldLines(command)).toContain(reason))
