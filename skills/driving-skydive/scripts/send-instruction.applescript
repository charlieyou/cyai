-- usage: osascript send-instruction.applescript "<instruction>"
-- Types the instruction into Skydive's Instructions field and submits it with Return.
-- Prints one line starting with OK: or ERR:. ERR always means nothing was submitted.

on findField()
	tell application "System Events"
		tell process "Skydive"
			-- Store the list first: iterating `entire contents` directly inside a handler never matches.
			set els to entire contents of window "Skydive Launcher"
			repeat with e in els
				try
					if role of e is "AXTextArea" and description of e is "Instructions" then return contents of e
				end try
			end repeat
		end tell
	end tell
	return missing value
end findField

on fieldText(ta)
	tell application "System Events" to set v to value of ta
	if v is missing value then return ""
	return v
end fieldText

on frontApp()
	tell application "System Events" to set fp to name of first application process whose frontmost is true
	return fp
end frontApp

on run argv
	if (count of argv) is not 1 or (item 1 of argv) is "" then return "ERR: usage: send-instruction.applescript \"<instruction>\""
	set msg to item 1 of argv
	tell application "System Events"
		if not (exists process "Skydive") then return "ERR: Skydive is not running"
		if not (exists window "Skydive Launcher" of process "Skydive") then return "ERR: no Skydive Launcher window; ask the user to open the Control computer pill"
	end tell
	set ta to findField()
	if ta is missing value then return "ERR: Instructions field not found; Skydive must be in text mode with the Control computer pill open (voice mode and a collapsed pill have no field)"
	set existing to fieldText(ta)
	if existing is not "" then return "ERR: Instructions field already holds " & (length of existing) & " characters, possibly the user's draft; ask before clearing it"

	set prevApp to frontApp()
	set result_ to submit(ta, msg)
	if result_ does not start with "OK:" then clearOwnText(ta)
	-- Give focus back only while Skydive itself is still in front. Once Skydive has switched to
	-- another app to do its task, taking focus back could send its keystrokes to the wrong app.
	if prevApp is not "Skydive" then
		try
			if frontApp() is "Skydive" then tell application "System Events" to tell process prevApp to set frontmost to true
		end try
	end if
	return result_
end run

-- The field was empty just before this script typed into it, so text there after a failure is ours.
-- Clear it the way a user would, so Skydive's own input state is cleared too.
on clearOwnText(ta)
	try
		if fieldText(ta) is "" then return
		if frontApp() is "Skydive" then
			tell application "System Events"
				keystroke "a" using command down
				key code 51
			end tell
		end if
		if fieldText(ta) is not "" then tell application "System Events" to set value of ta to ""
	end try
end clearOwnText

-- Skydive does not pick up text set through Accessibility (the pill keeps showing its placeholder and
-- Return submits nothing), so the instruction is typed with keystrokes into the focused field.
on submit(ta, msg)
	try
		tell application "System Events"
			tell process "Skydive"
				set frontmost to true
				perform action "AXRaise" of window "Skydive Launcher"
			end tell
			delay 0.5
			set focused of ta to true
			delay 0.3
		end tell
		-- Keystrokes go to the frontmost app, so check where they will land right before typing.
		if frontApp() is not "Skydive" then return "ERR: could not bring Skydive to the front; nothing was submitted"
		tell application "System Events" to set isFocused to focused of ta
		if not isFocused then return "ERR: could not focus the Instructions field; nothing was submitted"
		tell application "System Events" to keystroke msg
		-- Long instructions can take a moment to arrive in the field.
		set landed to false
		repeat 8 times
			delay 0.25
			if fieldText(ta) is msg then
				set landed to true
				exit repeat
			end if
		end repeat
		if not landed then return "ERR: the typed text did not land intact in the Instructions field (" & (length of fieldText(ta)) & " of " & (length of msg) & " characters); nothing was submitted"
		if frontApp() is not "Skydive" then return "ERR: another app came to the front while typing; nothing was submitted"
	on error e
		return "ERR: " & e & "; nothing was submitted"
	end try
	try
		tell application "System Events" to key code 36
	on error e
		return "ERR: could not press Return (" & e & "); nothing was submitted"
	end try
	-- After Return, never report a failure that could make the caller submit the task twice.
	repeat 4 times
		delay 0.5
		try
			if fieldText(ta) is not msg then return "OK: submitted"
		on error
			return "OK: submitted (the field closed)"
		end try
	end repeat
	return "ERR: Return did not submit; nothing was submitted"
end submit
