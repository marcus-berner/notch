# Notch

Dynamic Island style notch for Windows. Design B, Split Activities (final Dec 3, 2026).

## Run it
Double click `run.pyw`, or run `.venv\Scripts\pythonw.exe run.pyw`. Only one copy runs at a time.
Since Dec 6, `run.pyw` is a watcher that runs the notch as `run.pyw --child` and restarts it 2 s after a crash (Windows code in the Spotify reader can crash the app where Python cannot catch it). Quit Notch exits for good. More than 5 crashes in 2 minutes stops it. Each start and restart is a line in `crash.log`. To restart by hand, end every `run.pyw` process (watcher first), then start `run.pyw` again.
Right click the small black pill icon in the tray for Screen, Preview states, Start with Windows and Quit.

## Files
- `notch/ui.py` the window, clicks, animation and the CLICKS table (button name to what it does). Split Dec 18, was 4,000 lines
- `notch/look.py` colours, sizes, fonts and drawing helpers every card shares
- `notch/cards/` one file per card (hand, reminders, later, claude, song, talk, today, shelf, settings, capture, inbox, week, frost, party). Each is a mixin the window inherits, with its own `click_` handlers
- `notch/cards/kit.py` shared round buttons, text links and wrapped text
- `notch/state.py` the data the notch shows, every source writes here
- `notch/app.py` start up, tray menu, screen pick, start with Windows
- `config.json` saved settings (which screen)
- `notch.log` errors and button clicks

## Code history and the public copy (Dec 18)
- This folder has its own private git, never pushed. Undo is `git log` then `git checkout <id> -- <file>`, so `backups/` retired (moved to Projects/notch-archive). Commit after each change.
- Public copy, `python build_public.py notch` in Projects/portfolio copies, scans, runs the tests, keeps the public repo's history. Then commit with the no-reply email and push from portfolio/public/notch.
- Terminal files untouched for 7 days move to `%LOCALAPPDATA%/notch/terminals/old`, at start and once a day (sweep_old in claude.py).
- Fixed Dec 20, test_actions_on_copies was flaky because Windows blocks os.replace while the background refresh has the file open. swap_line now retries the replace for up to 1 second.

## Build steps
1. Notch shell with sample data. Done Dec 4.
2. Spotify through Windows media controls.
3. Weather, Toronto and Vancouver, Open-Meteo.
4. Claude Code hooks, terminal status, plus the session limit % in the bubble.

## Status (Dec 4)
- Steps 1 to 4 built. Spotify and weather live. Claude hooks added to ~/.claude/settings.json (hooks/notch_hook.py writes to %LOCALAPPDATA%\notch).

## Added Dec 4 (second chat)
- Song card: shuffle and repeat (green with a dot when on, tap repeat for all, one, off), Spotify volume slider.
- Nothing playing shows the Spotify logo and a short card with only weather.
- Vancouver now has its icon and description too.
- Dictation captions (`notch/dictation.py`): hold Ctrl+Win to talk, Ctrl+Win then Space locks, Ctrl+Win again ends a locked take. Same keys Granola had, Marcus removes them from Granola. VS Code only unless the tray switch "Dictate in any app" is on. Live captions use base.en, the final text uses medium.en and goes to the clipboard. Models live in `models/`.
- Hook task label now skips the Chrome and IDE blocks injected at the top of a prompt.
- Session %: VS Code never runs the statusLine, so `notch/claude.py` reads the 5 hour % every 3 minutes from the /usage endpoint with the local Claude login (Marcus OK'd Dec 4).

- Allow and Deny from the notch: a PermissionRequest hook (`notch_hook.py ask`) waits for a click on the notch card, or Ctrl+Alt+Y / Ctrl+Alt+N. "VS Code" sends it back to the normal prompt. If the notch is not running (no fresh notch.alive) the normal prompt shows right away. Questions (AskUserQuestion) always stay in VS Code. Settings backup at ~/.claude/settings.json.bak-dec4.
- Chats that opened but never got a message are hidden from the list.

- Share button removed (Marcus Dec 4).
- Auto hide is for the song pill only. The Claude bubble stays while VS Code or Claude is open, and slides to the middle when the pill hides.
- Hidden from screen share, recordings and screenshots (SetWindowDisplayAffinity). Hides fully while the screen is mirrored to a TV or projector.
- Dictation pastes at the cursor when done (tray switch "Paste when done"). The accurate model reads pieces at pauses while he talks. Medium.en costs about 5 s per use on this CPU whatever the length (Whisper always works on a 30 s block), small.en about 2 s.

- Dictation final text goes to Groq (whisper-large-v3, about 1 s), key in `.env` as GROQ_API_KEY. Falls back to local medium.en if Groq fails or there is no key.
- Terminal rows use the chat title VS Code shows (ai-title or custom-title lines in the chat history), not the folder name.
- Nothing playing at rest is just the Spotify logo in a small circle.
- Start with Windows turned on Dec 4 (Startup\Notch.lnk runs .venv pythonw run.pyw). Turn it off from the tray menu.

## Look (Dec 4)
- Inter, bold and bright, for song, weather, % and area names.
- Geist Mono for the terminal list header, tasks and status.
- Blue dot for a just finished terminal (colorblind friendly), clears on hover.
- Hides 10 seconds after the mouse leaves the top of the screen. Touch the top edge to bring it back. Always shows when a terminal needs you or while dictating.
5. Dictation captions, local faster-whisper.
6. Dictation typing, behind an on/off switch.
7. TV panel, DROPPED Dec 4 (Marcus).

## Added Dec 4 (third chat)
- Dictation shows a padlock icon, open while holding, closed once locked (was the word LOCK).
- Clicking the cover art or Spotify logo in the open card opens the Spotify app (spotify: link).
- Caption fade only when words scroll, so Listening and Finishing show in full. Narrower padlock base.
- Spotify faster, play and pause icon flips at once, reads every 0.4 s (was 1 s) and right after each press.
- Meeting tile not wanted (Marcus Dec 4).
- Holding Ctrl+Win no longer shows the taskbar numbers. While a take runs, the Win key is hidden from Windows (swallowed, or a fake Win up when Win was pressed first). Any other key during the hold gives Windows its Win key back, so most shortcuts still work. Ctrl+Win+Right does not switch desktops, Marcus does not use it, leave it (Dec 4).
- Session % text is coloured, green under 80, yellow 80 to 89, red 90 and up (Marcus Dec 4).
- Padlock size and play icon timing approved by Marcus Dec 4.
- Weather icons in colour (Marcus Dec 4, were all gray). Sun yellow to orange, moon pale gold, cloudy soft blue white, rain and storm clouds slate with blue drops or a yellow bolt, snow ice blue, fog blue gray. Colours sit at the top of `weather_icon` in ui.py.
- Song card tightened Dec 4 (Marcus, too much open black). Then squeezed once more the same day, now 252 wide (was 300), 226 tall (was 248), 164 with nothing playing (was 178), controls, volume and weather pulled closer. Sizes in OPEN_W and OPEN_H_* at the top of ui.py.
- Shuffle fixed Dec 4. Windows media controls are unreliable for Spotify shuffle (says OK and does nothing, reports plain shuffle as off). Now `Shuffle` in media.py reads and clicks Spotify's own shuffle button through UI Automation, in the background with no window flash (Marcus said no flashing). Spotify cycles off, shuffle, Smart Shuffle, and the notch now follows that cycle, one press one step (Marcus Dec 4). Green with a dot for shuffle, plus a small sparkle for Smart Shuffle. Spotify ignores clicks under about 1 s apart. Needs the Spotify window open or minimized, not closed to the tray.

## Added Dec 4 (fourth chat), Handoffs card and sound picker
Designs picked from `design/handoffs-sound-options-dec4.html` (Handoffs A, folded list. Sound A button plus B row, Marcus's mix).
- Handoffs card replaces the Sticky Notes app. Flip the open card with the two dots at the bottom, a sideways trackpad swipe or the mouse wheel (one flip per gesture). The card always opens on the song side.
- Areas show in /start order, only those with a blurb waiting. One area opens at a time (opens by itself when only one is waiting). Click a blurb to copy it whole, /start line included. It leaves the card at once and Undo shows for 4 s.
- Blurbs are files in `%LOCALAPPDATA%\notch\handoffs`. Used ones move to `handoffs\used` with a line in `used.log`, never deleted. Code in `notch/handoffs.py`, drawing in `draw_hand` in ui.py.
- Open and Start (Dec 18, Marcus asked, same as a reminder's Start). Click a blurb row to open it, title, the text without its /start line (10 lines at most), Start and Copy. Start copies the whole blurb and opens a new Claude chat in VS Code with it typed in (the open?prompt= link), Copy copies it. Both take it off the card, the foot says Started or Copied with Undo for 4 s. The small copy word on a closed row still copies in one click. While a blurb is open, the up and down wheel scrolls its text (thin bar at the right), a sideways swipe still flips the card (Marcus Dec 18). Code in draw_hand and hand_layout in ui.py, on_handoff in app.py, tests in tests/test_hand_open.py.
- Paste back (Dec 14), a button next to the Handoffs title. Copy a blurb, read it, decide not to start it, copy the text again and click Paste back. A used blurb with the same text goes back on the card. Other text starting with `/start <area>` is saved as a new blurb. `hooks/handoff.py --restore <id>` does the same from a chat.
- `hooks/handoff.py <area> "<title>"` with the blurb on stdin is what /wrap and /checkpoint call. Standard library only. If the notch is off (no fresh notch.alive) it still saves the blurb, then puts it on the clipboard and opens Sticky Notes, and prints "notch off".
- Many areas at once, rows shrink so the card fits. Window is now 320 tall (was 280), the clear part passes clicks through.
- Sound output picker. The screen and triangle icon at the end of the volume row opens a row of 4 devices, Laptop, AirPods, Sony and Living room (living room speaker, Windows calls it JBL Speaker). Beats left out (Marcus no longer uses them). Weather row unchanged. Row closes when the card closes.
- One tap connects a paired Bluetooth device that is off, then sets it as the Windows default for all three roles. The connect uses the Bluetooth driver's one shot reconnect (IKsControl, KSPROPERTY_ONESHOT_RECONNECT), so no window or settings page opens. Waits up to 10 s, else the icon shows "Could not connect" for 4 s. Green is the output playing now, a pulsing ring is connecting. Code in `notch/sound.py`, device names in DEVICES there.
- Any other default output (for example the USB headset) leaves all four icons unlit.
- Fixes after Marcus's first test (Dec 4). The sound button shows on every song card, also with nothing playing (top right, row under the header), so it works for YouTube and any app. The open card keeps its tallest size as hover area until the mouse leaves, so it no longer closes when it shrinks on a flip, fold or Undo. Spotify reads time out after 3 s and retry, a read stuck while Spotify was starting left the card blank.
- Tap the lit device again to untoggle it. Sound goes back to the output that played before (the USB wired USB headphones today), or any other output that is on. Wired headphones are never one of the four (Marcus Dec 4). Combi renamed Living room, the living room speaker.

## Added Dec 6, Reminders card
- New card page right after Handoffs (song, Handoffs, Reminders, Today, Week). 320 wide so the lines fit.
- Top list, reminders dated today and open past due ones from `01 Brain/Reminders.md`. The 8:01 recap ticks each reminder after it emails it, so today's show even when ticked, dimmed (Marcus picked this Dec 6).
- Tasks, open lines in `01 Brain/Tasks.md` with a due date of today or earlier (read from "due Sun Dec 6" in the bracket at the end).
- Coming up, open reminders in the next 7 days with the day name.
- Red dot and date for past due, yellow for today, area colour for tasks, grey for coming up. All Inter, like every left side card (Marcus Dec 6, Geist Mono stays only on the right side Claude bubble). Each list shows a few rows, the caption has the full count.
- Click a row to open it (whole line, context, Done and Tomorrow), or hover for quick "done" and "tmrw". Every row has Tomorrow (Marcus Dec 6). Done writes [x] on that one line. Tomorrow re-opens a reminder dated tomorrow, or changes a task's "due" date to tomorrow. A reminder the recap already ticked is only hidden for today (`%LOCALAPPDATA%\notch\reminders_hidden.json`), the file is not touched. Undo shows for 5 s.
- Start on an opened row (Marcus Dec 8) copies a starter prompt and opens a new Claude chat with it. The area is guessed from the area words in capture_config.json (a task keeps its own area). The prompt holds the line, its context and the file it lives in. The reminder stays open. The chat closes it only after proof, with `python -I hooks/reminder_done.py "<reminder words>"`, which ticks the one matching line and hides today's from the card.
- Every write reads the file fresh, needs the full line to match, and swaps that one line only, keeping every other byte. If another terminal changed the line, nothing is written and the card says so.
- Count badge on the closed pill, red when anything is past due, yellow when it is only today's. No auto open. Files are read every 2 minutes and right after each tap.
- Code in `notch/reminders.py`, drawing in `draw_rem` in ui.py, tests in `tests/test_reminders.py` (run `.venv\Scripts\python -m pytest tests`).

## Added Dec 6, Settings card, light mode and a Spotify fix
- Gear top right of the song card flips to Settings (Marcus picked design B, Control Center tiles, page https://claude.ai/artifact/TbFwUPZq6mRtJyuSH58puZ). Done or a swipe goes back to the song.
- Dark, Light or Auto (Auto follows Windows apps light or dark, checked every 30 s). Light uses Apple light greys and GitHub's light heatmap greens, busy days dark. Dark heatmap now uses GitHub's dark greens.
- How it works. The colours at the top of ui.py are shared objects and `use_theme()` repaints them in place, per piece, in `draw_piece`. Small pill shapes (rest, cover, talk, dots, alert, mail) stay black in light mode while the "Pill black" tile is on (Marcus picked a switch). The background fades from black to light as the pill grows into a card.
- Tiles, Pill black, Auto hide, Any app (dictate anywhere), Paste, Startup (Start with Windows), Night jobs. Rows, Screen (tap steps through screens), Hide after (5, 10, 20, 30, 60 s), Weather, Countdowns, Cards (turn card pages off, the dots follow).
- Weather and Countdowns change through the Alt+Space card. "Change" or "+ Add countdown" opens it with "city " or "countdown " typed in. "countdown Flight home dec 16" adds one, "city Vancouver" swaps that city (Open-Meteo place search, no key). Minus button removes a countdown.
- Everything saves in config.json (theme, pill_black, auto_hide, hide_after, faces, countdowns, cities). The tray menu still works and stays in step.
- Spotify fix (Dec 6). The notch said Nothing playing while Spotify played. The shuffle check (UI Automation) froze on the media thread after Spotify was reopened, which froze the whole song reader. It now runs on its own helper thread, a frozen helper is dropped after 5 s. Spotify also renamed its button to "Disable Shuffle for <playlist>", which now reads as shuffle on.
- Tests in tests/test_settings.py.

## Added Dec 6 (confetti)
- Confetti out of the notch plus a "3 billion tokens" banner for 5 s the first time the all time total passes 3B, then again at 4B, 5B and so on. The last one played is kept in %LOCALAPPDATA%/notch/confetti.json, so it never repeats. Tray, Preview states, Confetti plays it any time.

## Added Dec 6, Send later
Design B (Marcus picked it, page https://claude.ai/artifact/8C7wUwmxvrgBvLkQatZkcT).
- Alt+Space, type `later` plus what Claude should do. Six time tiles show, In 1 hour, Tmrw morning (8 am), Tmrw after reset (9:05 am), Tmrw evening (7 pm), Next weekday (9 am), Type a time. Left Right picks, or click a tile. A typed time like `fri 3pm`, `dec 9 10:30 am` or `in 2 hours` lights Type a time and wins.
- Send to row under the tiles. New chat first, then every open terminal from the notch list (yellow dot when busy). Up Down or Tab picks, or click.
- Enter schedules it. The card flashes "Sends Mon 9:05 am, New chat".
- Later card page, after Reminders. Waiting (soonest first) and Done. Hover a waiting row for edit, cancel or now. A Done row opens that chat in VS Code.
- At the time the notch starts `scripts/later_run.py <id>` as its own process, so a notch restart never cuts a run. Anything missed while the laptop was off runs when the notch starts. A busy chat (working or waiting on a permission) is checked every minute and shows "waits for chat".
- The run is `claude.exe -p` in the Marcus folder, like the morning recap, acceptEdits plus an allowed tools list (files, web, Gmail read and drafts, Granola read, Drive and Docs read). New chats on Opus, an existing chat uses `--resume <id>` and keeps its model. The block_deletes hook still applies.
- When done, a blue "Later done" bubble, tap opens the chat. An email from his Gmail to himself, subject `Later, <title> [L-<id>]`.
- Sending rule. The first run has no send tools (they are also on --disallowedTools). His own reply to that email, from his own Gmail address, is picked up by mail.py (IMAP IDLE) and runs the same chat again with his words. Only that reply run gets the Gmail send tools, for what his reply asks (how-i-work.md). Replies from anyone else, and the runner's own mails (@notch.local ids), are ignored.
- Files. `notch/later.py` (times, queue, the Later QObject), `scripts/later_run.py` (the runner), the later line in `capture/controller.py` and `keys.py`, `draw_later_cap` and `draw_later` in ui.py, reply pickup in `mail.py`. Jobs are one json each in `%LOCALAPPDATA%\notch\later`, never deleted (cancel keeps the file), run logs in `later\logs`. Tests in `tests/test_later.py`.
- Test runs can use the env `NOTCH_LATER_MODEL=claude-haiku-5-5`. Tested Dec 6 end to end, new chat run, email, and a reply run that resumed the same chat. Marcus tried it live Dec 6 11:44 pm (real Gmail reply, picked up in about 90 s), all worked.
- A VS Code tab that is already open does not reload when a run adds to its chat. Close the tab, then open the chat again (Done row or bubble) to see the new turns.
- Dec 7, the result email is now simple HTML. `md_to_html` in later_run.py turns headings, `-` and `1.` lists, bold, code, links and ``` blocks into HTML, `md_to_plain` cleans the plain text part. Test `test_result_email_markdown`.
- Dec 7, the notch once went invisible right after a reply run (still running, nothing in the log, fixed by a restart). Cause not found. Ruled out, threads (all signal handlers run on the main thread, tested), drawing errors (every Later state drawn offscreen with no error), mirroring and permission asks. Two safety nets added in app.py. Every uncaught Python error, in Qt or a thread, now goes to notch.log (pythonw used to drop them). `check_alive` runs every 3 s and fixes a hidden, minimized, off screen, not topmost, faded or frozen window, logging "watchdog fixed ..." with what was wrong. If it happens again, that line names the cause.
- Dec 8, freeze guard. The notch froze at 12:45 am right after a 392 word dictation (log stopped, no crash, watchdog silent, so the main thread hung). The main thread now writes `.notch.beat` every 2 s. No beat for 20 s, faulthandler dumps every thread's stack into crash.log. No beat for 30 s, run.pyw kills the frozen notch and starts it again ("watcher ... froze (no heartbeat 30 s)" in crash.log). A wake from sleep gets a fresh 30 s. Next freeze, read the stack dump above that line for the cause.

## Added Dec 7, reply bubble opens Outlook
- Tap the blue "X replied" bubble and it opens the new Outlook app (`open_outlook` in app.py, launched by its Start menu id, classic outlook.exe as the fallback), not Gmail. It does not jump to the exact email. Send later bubbles still open their VS Code chat.
- A small x on the right of the bubble, or a right click anywhere on it, dismisses it without opening anything (act "maildismiss").

## Added Dec 7, chat size on terminal rows
- Each row in the hover terminal list shows the chat size at the right of its second line, like "82K". Not on the pill (Marcus Dec 7).
- Size is the same sum as the statusLine and `04 AI Stack/Scripts/chat_size_warn.py`, the last main reply's input plus cache read plus cache write tokens.
- `hooks/notch_hook.py` reads it from the chat history on each prompt and stop and saves it as `tokens` in the terminal file. `notch/claude.py` passes it on as `Terminal.size`, `draw_bubble` list mode draws it.
- Grey under 120K, yellow from 120K, red from 150K, the same marks as the chat size warning. Rows with no reply yet show nothing.
- Tests in `tests/test_chat_size_row.py`.

## Added Dec 7, compact button on red rows
- A red "compact" chip shows left of the size on rows at 150K and up. Tap it, the chat comes to the front and /compact is pasted into its box. Marcus presses Enter (he picked jump and paste over auto send or copy only).
- Why not send it straight in. The Claude link `open?session=..&prompt=..` drops the prompt when the chat is already open ("Session is already open. Your prompt was not applied"). A background `claude -p /compact --resume` is out too, the open tab would not see the compacted chat.
- `compact_chat` in app.py. Puts /compact on the clipboard, jumps to the chat, waits 0.9 s, pastes only if code.exe is in front (else /compact stays on the clipboard), then puts his old clipboard back after 1.5 s. Log lines "compact <id> pasted" or "left on clipboard".
- Test in `tests/test_chat_size_row.py`.


## Added Dec 8, mic mute key, Shelf card, next event
- Mic mute key (`notch/micmute.py`). Ctrl+Alt+M mutes the default mic for the whole PC (Windows Core Audio through pycaw, both the apps and the calls default mic), so Teams, Zoom and Discord go quiet too. A red mic with a slash sits at the right end of the closed pill while muted, and the notch stays on screen like a recording light. A short "Mic muted" or "Mic on" line shows on each press. Checks every 3 s, so a mute from Windows or a keyboard mic key shows too.
- Change the key with `"mic_mute_hotkey"` in capture_config.json ("" or "off" turns it off). It is refused when it clashes with the capture key or Ctrl+Alt+Y / Ctrl+Alt+N.
- Dictation while muted. Ctrl+Win does not start a take, the pill says "Mic muted, Ctrl+Alt+M turns it on". It never unmutes by itself, that could put his voice into a call he muted on purpose.
- Shelf card (`notch/shelf.py`), the last card page. Drag files or folders from Explorer onto the notch (top middle of the screen), the card opens and holds them, 12 at most. Drag a row out to drop the file anywhere (Explorer, mail, Teams), click a row to open it, the x takes it off the shelf. The shelf only keeps the paths in `%LOCALAPPDATA%\notch\shelf.json`, it never moves, copies or deletes a file. Drops are taken as link or copy, never move, so Explorer never takes the file away. A file that is gone shows grey with "missing". On or off under Settings, Cards.
- Next event (`notch/agenda.py`). Top row of the Today card, like "Club midpoint" and "10 am, in 2h 10m". In the last 30 minutes the countdown also shows on the closed pill in yellow. Click the row to open the calendar file. Reads the markdown file in `"calendar_file"` (capture_config.json) every 30 s. Lines with a date, an optional time and a title, anything else is skipped. Unset means no row.
- Tests in `tests/test_agenda.py`, `tests/test_shelf.py`, `tests/test_micmute.py`.
## Added Dec 8, frosted glass look
- Every piece (pill, cards, bubble) now paints a blurred, colour boosted copy of the desktop wallpaper behind it, then a dark tint (light tint in light mode), a white shine across the top and a white hairline edge. The small pill gets a darker tint so it still reads as a pill. Raised rows, lines and the edge (`FILL`, `LINE`, `EDGE`) turn see-through while glass is on.
- It frosts the wallpaper, not the live windows behind it, the same idea as Windows Mica. Live window blur would need the notch hidden from screen capture, so it would vanish from screenshots and screen shares.
- `notch/glass.py` finds the wallpaper (SystemParametersInfo, then TranscodedWallpaper, then the plain desktop colour), scales it the way Windows shows it, shrinks it to 1/22 width and grows it back as a wide blur, kept at 1/4 screen size. Built once (about 0.16 s) and rebuilt when the wallpaper file, its fit mode or the screen size changes, checked with the 30 s theme timer.
- Tune the look with `GLASS_TINT` and `GLASS_OVER` at the top of ui.py. Off and on with "Frosted glass look" in the tray menu, saved as `"glass"` in config.json (default on).
- Tests in `tests/test_glass.py`.

## Added Dec 8, usage line and editing on the Alt+Space line
- The Claude Code card (the terminal list) shows a line under its title. Session % (same colours as the pill), when the session resets, and the week % on the right. All three come from the same /usage call the pill already used (or the statusLine `rate_limits`), saved in `session.json` as `pct`, `reset` and `week`. `read_usage` in claude.py drops a reset time that has passed. Tests in `tests/test_usage_line.py`.
- The Alt+Space line edits like a text box. Click puts the caret, drag or Shift with the arrows selects, double click selects a word, Ctrl+A selects all, Ctrl+C and Ctrl+X copy and cut, Ctrl with the arrows jumps a word, Ctrl+Delete deletes the next word, typing replaces the selection. On a `later` line plain Left and Right still pick the time tiles. Code in `capture/controller.py` (anchor, place, select_word), `capture/keys.py` and `draw_cap_text` in ui.py. Tests in `tests/test_capture_select.py`.

## Added Dec 20, Alt+Space is a dump, Short term and When free tabs
- Alt+Space no longer searches. Type anything with no kind word and press Enter. The card says "Got it, sorting", and Claude Haiku (`claude.exe -p --model claude-haiku-5-5` on his own plan, about 2 s, off the UI thread) sorts the line into one of these:
  - Short term (`01 Brain/Short term.md`, "- [ ] date added | what | area")
  - Tasks (under its area in Tasks.md)
  - Reminders (dated)
  - When free (`01 Brain/When free.md`)
  - Idea or Log (today's note)
- The Reminders card foot then says where it went. Word rules in `capture/sort.py` give the live guess while typing (the chip shows "Short term?"), and they file the line if Haiku is slow, off (`NOTCH_SORTER=off`) or answers badly.
- Your own area words in capture_config.json beat Haiku's area. Haiku picks the area only when no word matches. Tab still sets the area by hand.
- Kind words still work, and there are two new ones. `now` goes to Short term, and `free` or `bored` go to When free. `undo`, `later`, `inbox`, `city`, `countdown` and `word` are unchanged.
- The Reminders card has three tabs, Short term, Reminders and When free. It opens on Short term.
  - Short term lines you don't tick roll over, shown "from yesterday" or "from Dec 18" in red, oldest on top. The morning recap lists them under "From yesterday".
  - When free stays out of the recap.
  - Rows in both new tabs have Start and Done but no Tomorrow, since they roll over on their own.
- The pill badge count is unchanged (Reminders only).
- Code is in `capture/sort.py`, `capture/brain.py` (render and file for now and free), `reminders.py` (parse_short, parse_free) and `cards/reminders.py` (rem_tabs, rem_list_layout, rem_mark, click_rtab, click table row `rtab:`). Tests are in `tests/test_dump_sort.py`.

- Changed later Dec 20 (Marcus). The card is now one Tasks card with no tabs. Short term is on top and "Reminders" sits under it, holding reminders and Tasks.md lines due today or past due, then Coming up.
  - When free is off the notch. Long term stays in Tasks.md and When free.md, and he asks Claude for them when bored.
  - The pill badge now counts Short term too.
  - The recap lists the full Short term list under "Tasks", plus only Tasks.md lines due within 7 days.

## Removed Dec 20, Later card (Marcus)
- The Later page is out of the card pages and Settings (`FACES` in look.py).
- Typing "later" in Alt+Space no longer schedules anything (`later_cb` is left unset in app.py, so `is_later` is False). The line is sorted like any dump.
- The engine code (`later.py`, `cards/later.py`, `scripts/later_run.py`) stays in place but unused. There were no pending jobs.
