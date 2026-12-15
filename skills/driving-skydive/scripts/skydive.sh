#!/bin/bash
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE="$HOME/Library/Caches/driving-skydive"

usage() {
	cat <<'EOF'
usage: skydive.sh <command> [args]

  status                         Check Skydive, its Instructions field, and macOS permissions.
  read                           Print all text Skydive shows on screen, one line per text:
                                 x<TAB>y<TAB>text (screen points, text center), top to bottom.
  send [--timeout SECONDS] [--no-wait] [--] "<instruction>"
                                 Submit an instruction, wait until Skydive marks the task done
                                 in its task database, and print only the new on-screen text
                                 (read format). Default timeout 90s.
  capture DIR                    Save each on-screen Skydive window as DIR/skydive-<id>.png
                                 (Skydive's own windows only) and print the paths, to look at
                                 text that OCR misreads.

Exit codes: 0 ok, 1 Skydive or permission problem, 2 usage error, 3 task not finished before
timeout, 4 Skydive ended the task in a state other than done.
EOF
}

die() { echo "skydive: $*" >&2; exit 1; }
usage_error() { echo "skydive: $*" >&2; usage >&2; exit 2; }

ocr_bin() {
	local src="$HERE/ocr.swift" hash bin
	hash=$(shasum "$src" | cut -c1-12)
	bin="$CACHE/ocr-$hash"
	if [[ ! -x "$bin" ]]; then
		command -v swiftc >/dev/null || die "swiftc not found; ask the user to install the Xcode Command Line Tools (xcode-select --install)"
		mkdir -p "$CACHE"
		# Build under a temporary name so a concurrent run never executes a half-written binary.
		swiftc -O "$src" -o "$bin.$$" 2>"$CACHE/build.log" || die "failed to compile ocr.swift; see $CACHE/build.log"
		mv -f "$bin.$$" "$bin"
	fi
	echo "$bin"
}

# Prints "id x y w h" for each on-screen Skydive window. Window IDs change when Skydive restarts.
skydive_windows() {
	osascript -l JavaScript -e '
		ObjC.import("CoreGraphics");
		ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo($.kCGWindowListOptionOnScreenOnly, $.kCGNullWindowID)))
			.filter(w => w.kCGWindowOwnerName === "Skydive")
			.map(w => [w.kCGWindowNumber, w.kCGWindowBounds.X, w.kCGWindowBounds.Y, w.kCGWindowBounds.Width, w.kCGWindowBounds.Height].join(" "))
			.join("\n")'
}

cmd_read() {
	pgrep -xq Skydive || die "Skydive is not running"
	local bin wins tmp id x y w h n=0
	bin=$(ocr_bin) || exit 1
	wins=$(skydive_windows)
	[[ -n "$wins" ]] || die "Skydive has no on-screen windows"
	tmp=$(mktemp -d)
	while read -r id x y w h; do
		# Capture each Skydive window alone; a screen-region capture would also read the apps behind it.
		screencapture -x -o -l "$id" "$tmp/$id.png" 2>/dev/null || continue
		n=$((n + 1))
		"$bin" "$tmp/$id.png" "$x" "$y" "$w" "$h" >>"$tmp/out" || echo "skydive: OCR failed on window $id; skipped it" >&2
	done <<<"$wins"
	if [[ $n -eq 0 ]]; then
		rm -rf "$tmp"
		die "cannot capture Skydive's windows: the app running this shell needs Screen Recording permission (System Settings > Privacy & Security > Screen & System Audio Recording). Ask the user to grant it; do not change it yourself."
	fi
	[[ -f "$tmp/out" ]] && awk -F'\t' '$3 >= 0.3 { print $1 "\t" $2 "\t" $4 }' "$tmp/out" | sort -t$'\t' -k2,2n -k1,1n
	rm -rf "$tmp"
}

# Prints lines of reading $2 that are not in reading $1, and not the instruction $3 echoed back.
# A line matches an earlier one when the text is equal and the position is within 40pt.
new_lines() {
	SKYDIVE_MSG="$3" awk -F'\t' '
		NR == FNR { if ($0 != "") { n++; bx[n] = $1; by[n] = $2; bt[n] = $3 }; next }
		$0 == "" || $3 == ENVIRON["SKYDIVE_MSG"] { next }
		{
			for (i = 1; i <= n; i++) {
				dx = $1 - bx[i]; dy = $2 - by[i]
				if (bt[i] == $3 && dx * dx <= 1600 && dy * dy <= 1600) next
			}
			print
		}' <(printf '%s\n' "$1") <(printf '%s\n' "$2")
}

# Skydive keeps each instruction as a row in its task database, with state "active" while it works
# and "done" when it finishes. Only the request and state are plain text; replies are encrypted.
tasks_db() {
	ls -t "$HOME/Library/Application Support/com.openai.sky.dive/Tasks/"*/primary.sqlite3 2>/dev/null | head -1
}

task_query() {
	sqlite3 -readonly -cmd ".timeout 2000" "$1" "$2" 2>/dev/null
}

# Waits for the first task newer than $2 to leave the "active" state, then prints the new on-screen
# text. The row for the new task appears about a second after Return; until then the newest row is
# the previous task, which is already done.
wait_for_task() {
	local db="$1" last_id="$2" timeout="$3" base="$4" msg="$5" start=$SECONDS state="" reading cur
	while (( SECONDS - start < timeout )); do
		sleep 1
		pgrep -xq Skydive || die "Skydive quit while working on the instruction, which was already submitted"
		state=$(task_query "$db" "select json_extract(cast(record as text), '\$.state') from tasks where id > $last_id order by id limit 1")
		[[ -z "$state" || "$state" == active ]] && continue
		# Skydive usually draws before it marks the task done; give the last drawing a moment.
		sleep 1
		reading=$(cmd_read 2>/dev/null) || reading=""
		cur=$(new_lines "$base" "$reading" "$msg")
		[[ -n "$cur" ]] && printf '%s\n' "$cur"
		if [[ "$state" != done ]]; then
			echo "skydive: Skydive ended the task with state '$state'" >&2
			exit 4
		fi
		[[ -n "$cur" ]] || echo "skydive: task done, but Skydive drew no new text" >&2
		return 0
	done
	if [[ -z "$state" ]]; then
		echo "skydive: Skydive never recorded the task within ${timeout}s; check the pill with 'skydive.sh read' before sending again" >&2
	else
		echo "skydive: task still '$state' after ${timeout}s. Run 'skydive.sh read' to see its text so far." >&2
	fi
	exit 3
}

cmd_send() {
	local msg="" have_msg=0 timeout=90 wait=1
	while [[ $# -gt 0 ]]; do
		case "$1" in
			--timeout) [[ $# -ge 2 ]] || usage_error "--timeout needs seconds"; timeout="$2"; shift 2 ;;
			--no-wait) wait=0; shift ;;
			--) shift; [[ $# -eq 1 ]] || usage_error "give exactly one instruction"; msg="$1"; have_msg=1; shift ;;
			-*) usage_error "unknown option $1 (put -- before an instruction that starts with -)" ;;
			*) [[ $have_msg -eq 0 ]] || usage_error "give exactly one instruction (quote it)"; msg="$1"; have_msg=1; shift ;;
		esac
	done
	[[ -n "$msg" ]] || usage_error "missing instruction"
	[[ "$timeout" =~ ^[1-9][0-9]*$ ]] || usage_error "--timeout must be a positive whole number of seconds"

	local base res db last_id=""
	base=$(cmd_read) || exit 1
	db=$(tasks_db)
	[[ -n "$db" ]] && last_id=$(task_query "$db" "select coalesce(max(id), 0) from tasks")
	res=$(osascript "$HERE/send-instruction.applescript" "$msg" 2>&1)
	[[ "$res" == OK:* ]] || die "${res#ERR: }"
	echo "skydive: ${res#OK: }" >&2
	[[ $wait -eq 0 ]] && return 0

	if [[ "$last_id" =~ ^[0-9]+$ ]]; then
		wait_for_task "$db" "$last_id" "$timeout" "$base" "$msg"
		return
	fi
	echo "skydive: cannot read Skydive's task database; waiting for the on-screen text to settle instead" >&2

	local start=$SECONDS prev="" cur reading stable=0
	while (( SECONDS - start < timeout )); do
		sleep 2
		pgrep -xq Skydive || die "Skydive quit while working on the instruction, which was already submitted"
		# Skydive may hide its windows while it acts; treat a failed reading as an empty one.
		reading=$(cmd_read 2>/dev/null) || reading=""
		cur=$(new_lines "$base" "$reading" "$msg")
		if [[ -n "$cur" && "$cur" == "$prev" ]]; then
			stable=$((stable + 1))
			# The same new text in three readings in a row counts as settled.
			if [[ $stable -ge 2 ]]; then printf '%s\n' "$cur"; return 0; fi
		else
			stable=0
		fi
		prev="$cur"
	done
	[[ -n "$prev" ]] && printf '%s\n' "$prev"
	echo "skydive: no settled reply within ${timeout}s; output above is the last new text seen, if any. Run 'skydive.sh read' to check again." >&2
	exit 3
}

cmd_capture() {
	local dir="${1:-}" wins id x y w h n=0
	[[ -n "$dir" ]] || usage_error "capture needs a directory"
	pgrep -xq Skydive || die "Skydive is not running"
	mkdir -p "$dir" || die "cannot create $dir"
	wins=$(skydive_windows)
	[[ -n "$wins" ]] || die "Skydive has no on-screen windows"
	while read -r id x y w h; do
		screencapture -x -o -l "$id" "$dir/skydive-$id.png" 2>/dev/null || continue
		n=$((n + 1))
		echo "$dir/skydive-$id.png	${w}x${h} at $x,$y"
	done <<<"$wins"
	[[ $n -gt 0 ]] || die "cannot capture Skydive's windows: the app running this shell needs Screen Recording permission. Ask the user to grant it; do not change it yourself."
}

cmd_status() {
	local ok=1 n
	if pgrep -xq Skydive; then echo "skydive app: running"; else echo "skydive app: NOT running"; exit 1; fi
	if n=$(osascript -e 'tell application "System Events" to count windows of process "Skydive"' 2>&1); then
		echo "accessibility: granted ($n windows)"
	else
		echo "accessibility or automation: NOT granted for the app running this shell ($n)"; ok=0
	fi
	if [[ $ok -eq 1 ]]; then
		n=$(osascript -e 'tell application "System Events" to tell process "Skydive"
			if not (exists window "Skydive Launcher") then return 0
			set els to entire contents of window "Skydive Launcher"
			set k to 0
			repeat with e in els
				try
					if role of e is "AXTextArea" and description of e is "Instructions" then set k to k + 1
				end try
			end repeat
			return k
		end tell' 2>&1)
		if [[ "$n" -ge 1 ]] 2>/dev/null; then echo "instructions field: present (text mode, pill open)"; else echo "instructions field: NOT present (voice mode or pill closed)"; ok=0; fi
	fi
	local wins tmp id x y w h captured=0
	wins=$(skydive_windows)
	if [[ -z "$wins" ]]; then
		echo "screen recording: unknown (Skydive has no on-screen windows)"; ok=0
	else
		tmp=$(mktemp -d)
		while read -r id x y w h; do
			screencapture -x -o -l "$id" "$tmp/p.png" 2>/dev/null && { captured=1; break; }
		done <<<"$wins"
		rm -rf "$tmp"
		if [[ $captured -eq 1 ]]; then echo "screen recording: granted"; else echo "screen recording: NOT granted for the app running this shell"; ok=0; fi
	fi
	[[ $ok -eq 1 ]] || exit 1
}

case "${1:-}" in
	status) cmd_status ;;
	read) cmd_read ;;
	capture) cmd_capture "${2:-}" ;;
	send) shift; cmd_send "$@" ;;
	-h | --help | help) usage ;;
	*) usage >&2; exit 2 ;;
esac
