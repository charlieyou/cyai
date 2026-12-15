---
name: driving-skydive
description: "Sends instructions to the Skydive macOS computer-use app (com.openai.sky.dive, its Control computer pill) and reads the text it shows on screen. Use when asked to give Skydive a task, test Skydive, or read Skydive's reply or on-screen output. Not for controlling other apps directly."
compatibility: macOS only. Needs Skydive running, swiftc (Xcode Command Line Tools), and Accessibility, Automation (System Events), and Screen Recording permission for the app that runs the shell.
---

# Driving Skydive

Skydive is a computer-use agent on the user's Mac. You give it an instruction by typing into its Control computer pill, and it answers by drawing text on a transparent full-screen overlay. Use `scripts/skydive.sh` for both directions instead of rebuilding the steps by hand. It lives in this skill's `scripts/` directory, next to this SKILL.md; run it with `bash` and its full path, written as `<skill-dir>/scripts/skydive.sh` below.

Mistakes to avoid:

- Capturing a screen region to read Skydive. The overlay is transparent, so a region capture also reads the user's other apps. The script captures Skydive's own windows only.
- Clearing the Instructions field when it already holds text. That text may be the user's draft; ask first.
- Trusting a `send` result that looks wrong. Skydive often draws new text on top of old text, and OCR then returns nonsense (for example "FEHR" for INDIA drawn over ECHO). When a result is garbled, unexpected, or looks like progress text, run `capture` and look at the image, or run `read` again after a few seconds.

## Commands

```bash
bash <skill-dir>/scripts/skydive.sh status                                  # Skydive, field, and permission check
bash <skill-dir>/scripts/skydive.sh send "<instruction>"                    # submit, wait for done, print only the new on-screen text
bash <skill-dir>/scripts/skydive.sh send --timeout 180 -- "<instruction>"   # longer wait; -- allows text starting with -
bash <skill-dir>/scripts/skydive.sh send --no-wait "<instruction>"          # submit only
bash <skill-dir>/scripts/skydive.sh read                                    # print everything Skydive shows now
bash <skill-dir>/scripts/skydive.sh capture <dir>                           # save Skydive's windows as PNGs to look at
```

`send` and `read` print one line per piece of text: `x<TAB>y<TAB>text`, where x and y are the text's center in screen points from the top-left, sorted top to bottom. Points are the display's scaled size (the size of Skydive's full-screen overlay window, 2056 × 1329 on a 3456 × 2234 Retina display at a scaled setting), not its pixel resolution. Exit codes: 0 Skydive finished the task (stderr says so when it drew no new text); 1 Skydive or permission problem, with a message that says what to do; 2 usage error, before anything is submitted; 3 the task did not finish before `--timeout` (default 90 seconds); 4 Skydive ended the task in a state other than done. After exit 3 or 4, run `read` to see what is on screen.

`send` can run longer than its timeout, and the first run also compiles the OCR helper (about 30 seconds), so give the shell command a long enough timeout or run it in the background.

## Before you send

- Skydive carries out the instruction on the user's real Mac. Get the user's approval for any instruction that does more than display text, such as clicking, typing, sending, or deleting, the same as if you were doing it yourself.
- Run `status` first. When it reports the Instructions field missing, Skydive is in voice mode or the pill is closed; ask the user to open the pill in text mode. When it reports a permission missing, ask the user to grant it in System Settings > Privacy & Security; never change permissions yourself.

## How it works

- Writing: the script brings Skydive to the front, focuses the field through Accessibility, types the instruction with keystrokes, presses Return, and gives focus back to the previous app if Skydive is still in front. Return is the only way to submit; the pill has no send button. Setting the field's value through Accessibility does not work: the value reads back correctly, but Skydive keeps showing its placeholder and Return submits nothing. If submitting fails, the script clears its own text and the error says nothing was submitted. Any error after the `skydive: submitted` line on stderr means Skydive already has the instruction; do not send it again.
- Reading: Skydive's reply text is not in the Accessibility tree and not in a readable file (its task history under `~/Library/Application Support/com.openai.sky.dive/Tasks/` is encrypted). The script captures each on-screen Skydive window with `screencapture -l` and runs Vision OCR on it, against both a white and a black background because the text color varies.
- Old text stays on the overlay after a new reply, so `send` takes a reading before submitting and prints only text that is new or has moved more than 40 points. A reply identical to older text at the same place is not reported; use `read` and judge from the full screen.
- Completion: Skydive records each instruction in `~/Library/Application Support/com.openai.sky.dive/Tasks/<id>/primary.sqlite3`. Only the request and its state are plain text; the state is `active` while Skydive works and `done` when it finishes, usually 3 to 30 seconds later. `send` reads this database (read-only) to know when to read the screen. If the database cannot be read, `send` falls back to waiting until three readings 2 seconds apart show the same new text.
- Skydive has no API, scripting dictionary, URL scheme, or Shortcuts actions, and turning on `AXEnhancedUserInterface` does not expose the reply text, so OCR is the only way to read replies.
