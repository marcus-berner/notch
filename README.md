# Notch

A Dynamic Island style notch for Windows that sits at the top of the screen and doubles as a quick-capture bar for a plain-text second brain.

It shows what's playing, the weather, live status for my Claude Code terminals, how many tokens I've burned and how my week is going. Press **Alt+Space** and the notch opens a card where you can file a task, set a reminder, search your notes or clear your inbox, all without leaving the app you're in.

![Song card](docs/song.png)

## Quick start

Windows 10 or 11 and Python 3.12 or newer. Open PowerShell and run

```
git clone https://github.com/marcus-berner/notch
cd notch
powershell -ExecutionPolicy Bypass -File install.ps1
```

The installer makes a Python environment, installs the packages, then runs a short setup that asks a few plain questions.

1. **Your notes folder.** Point it at a folder of Markdown notes, or let it make a starter one with `Tasks.md`, `Reminders.md` and a `Daily` folder.
2. **Your areas.** The few parts of your life the notch sorts things into (more on this below).
3. **Claude Code hooks.** Only if you say yes. It adds them to your Claude Code settings next to whatever is already there, after saving a backup copy.
4. **Weather cities and start with Windows.**

Change any of it later with `.venv\Scripts\python scripts\setup.py`. Restart the notch from its tray icon to pick up the changes.

## The token counter

Every Claude Code token you've ever used, counting up live while a chat works. Hover the terminal bubble and swipe to flip it over. You get an odometer of the all time total, a GitHub style heatmap of every day since your first chat, and tiles for today, this week (with the change on last week), this month and what it would have cost at API prices.

![Token stats](docs/tokens.png)

Claude Code deletes old chat logs after a while, so the notch keeps its own running total in a small local file and never loses a day. It counts input, output and cache tokens once per reply, the same way ccusage does. At every new billion, starting at 3 billion, confetti comes out of the notch.

## Works with

The notch runs fine whether or not you use Claude Code. Anything Claude Code related simply stays hidden until there is data for it.

| Where you use Claude | Terminal status | Allow or deny from the notch | Token counter | Session limit % |
| --- | --- | --- | --- | --- |
| Claude Code in a terminal | Yes, with the hooks | Yes | Yes | Yes |
| Claude Code in VS Code, Cursor or Windsurf | Yes, with the hooks | Yes | Yes | Yes |
| Claude desktop app, Code tab | Yes, with the hooks | Yes | Yes | Yes |
| Claude desktop app or claude.ai, chat only | Hidden | Not needed | Hidden | Hidden |

- All three Claude Code setups write the same chat logs and read the same hooks, so one setup covers them all.
- If you moved Claude Code's folder with `CLAUDE_CONFIG_DIR`, the notch reads it from there (and from `~/.claude` too).
- The Start chat circles, jump to chat and the compact button open the chat in VS Code.
- Everything else (music, weather, capture, reminders, the week card, dictation) works the same for everyone.

## Your areas

Areas are the handful of buckets your life runs on, like Work, School, Side project, Health and Life. Tasks get filed under an area heading in `Tasks.md`, the capture card guesses the area from keywords, the Handoffs card groups notes by area, and the week card shows your time per area.

Setup gives you two ways to make them.

- **Ask your Claude (recommended).** Setup prints a ready to paste prompt. Give it to Claude wherever you already use it (claude.ai, the desktop app or Claude Code). It suggests 3 to 8 areas from what it knows about you, each with a short key and 5 to 10 keywords, as a JSON block. Paste the answer back into setup. Code fences and extra text around it are fine. You can rename, drop or add areas before saving.
- **Type them in.** One area at a time, with a few keywords each.

Setup writes them to `capture_config.json` and adds a `## <Area>` heading to `Tasks.md` for any area that doesn't have one. Each area can also carry a colour and a one or two letter badge. Leave them out and the notch picks them for you.

```json
"areas": {
  "work":   {"name": "Work",   "color": "#0A84FF", "words": ["client", "deck", "report"]},
  "health": {"name": "Health", "words": ["gym", "run", "doctor"]}
}
```

## What's new

- **Mic mute key.** Ctrl+Alt+M mutes your mic everywhere (Teams, Zoom, Discord). A red mic sits on the notch while you're muted, and dictation warns instead of recording. Change the key with `mic_mute_hotkey` in your config, or set it to `"off"`.
- **Shelf.** Drag files from Explorer onto the notch to keep them handy, then drag them out into a folder, an email or a chat. The shelf only holds links, it never moves or deletes your files.
- **Next event.** Point `calendar_file` in your config at a markdown calendar and the Today card shows your next event with a countdown. In the last 30 minutes it shows on the small notch too.
- **Areas are yours.** Nothing about anyone's areas lives in the code anymore. They come from your config, and the setup step builds it with you (with help from your Claude if you like).
- **One line install.** `install.ps1` plus a plain question setup. If the config is missing the notch still starts and the tray tells you to run setup.
- **Works wherever you use Claude.** Terminal, VS Code, the desktop app's Code tab, or no Claude Code at all.
- **Send later.** Type `later` and what Claude should do in the capture card, pick a time (in an hour, tomorrow morning, after the limit resets, or type one), and pick a new chat or an open one. At that time a background Claude Code run does it and the notch lights up when it's done. A Later card lists what's waiting and what's done.
- **Chat size on every terminal row.** Each chat shows how big it is, grey under 120K, yellow from 120K, red from 150K. Red rows get a **compact** button that brings the chat up with `/compact` ready to send.
- **Settings card and light mode.** A gear on the song card flips to a Control Center style card. Dark, Light or Auto (follows Windows). The small pill can stay black in light mode so it still reads as a notch, and the token heatmap switches to GitHub's light greens.
- **Handoffs card.** Notes for your next chat wait on their own card, grouped by area. One click copies a note, with Undo. Tap an area circle to start a new chat on that area.
- **Crash guard.** Every Python error, even inside a thread or a paint, now lands in the log instead of vanishing. A watchdog fixes a hidden, off screen or faded window every few seconds and says what it fixed.
- **Freeze guard and restart.** The notch writes a heartbeat every 2 seconds. If it stops for 20 seconds every thread's stack is saved to `crash.log`, and after 30 seconds the launcher restarts the notch on its own.
- **3 billion token celebration.** Confetti and a banner the first time the all time total passes each new billion.

## What it does

**Music and weather.** Shows the current song from any app that uses Windows media controls (Spotify, browsers), with play, skip, shuffle, repeat and a volume slider. Below that is the weather for two cities from Open-Meteo, which needs no key.

**Claude Code terminals.** A bubble next to the notch lists every open Claude Code chat with its live status (working, done, needs you) and its size. Permission requests can be allowed or denied from the notch with a click or a hotkey.

![Terminals](docs/terminals.png)

**Quick capture (Alt+Space).** Type one line and the notch works out what it is. You can put a prefix in front, like `task`, `remind`, `log`, `idea` or `search`, or just type a sentence and it gets filed as a task.

- Due dates and times are read from plain words, like "fri", "dec 9", "tomorrow", "in 3 days" or "10am".
- The area is guessed from your area keywords, and Tab cycles through the others.
- A preview shows the exact line it will write and which file it goes into.
- It warns you if a similar task is already open.
- Anything that isn't a capture becomes a search of your notes, and Enter opens the result at the right line.
- Type `undo` and press Enter to take back the last line you filed.

![Capture](docs/capture.png)
![Filed](docs/capture_done.png)

**Inbox swipe.** Type `inbox` in the capture bar and your Gmail inbox opens as a stack of cards, one email at a time. Left archives, Right keeps for later, T turns the email into a reply task and archives it, Enter opens it in the browser, and Z undoes. It uses IMAP with an app password, so there's no OAuth app to set up.

![Inbox](docs/inbox.png)

**Reminders.** A card lists today's reminders, anything past due, tasks due today and the next seven days, read from the same Markdown files the capture card writes to. Click one to see the whole line and its notes, then mark it done or push it to tomorrow. Each change edits that one line only and can be undone, since other tools edit the same files.

**Today.** Countdowns to the dates you set, morning and evening journal shortcuts, and your three newest work files.

**Sound picker.** One tap switches the output between the laptop and paired Bluetooth devices, with no Windows settings window.

**Where did my week go.** The notch checks which app and window are in front every 5 seconds and sorts the time into your areas using the same keywords as capture (plus optional `title_rules` in the config for window titles). Idle time is skipped. The week card shows hours per day as stacked bars, your top areas, and the change from last week. Everything stays in a local JSON file. `scripts/week_report.py` turns a week into a plain-text summary that my Sunday review reads.

![Week](docs/week.png)

**Dictation.** Hold Ctrl+Win to talk. Live captions show in the notch, and when you let go the final text is pasted at the cursor. Live captions run locally with faster-whisper. With a free Groq key (GROQ_API_KEY in a .env file) the final text comes from Groq's whisper-large-v3, faster and more accurate. Without one it stays fully local. Your area names help it spell your words right.

## How it's built

- **Python and PySide6.** Every pixel is painted by hand in a single QWidget, with spring animations, squircle shapes and cross-fades between faces. There are no widgets or stylesheets.
- **The notch never takes focus**, so it can't steal your cursor. Typing goes through a tiny helper window that takes the keyboard only while a card is open, then gives focus back.
- **A global hotkey** uses Win32 `RegisterHotKey` on its own thread and sends a Qt signal.
- **Media** comes from the WinRT `GlobalSystemMediaTransportControls` API, and volume from pycaw.
- **Claude Code status** comes from Claude Code hooks (`hooks/notch_hook.py`) that write small JSON files the notch watches.
- **Areas** are read once at start by `notch/areas.py`, which fills in any missing name, colour, letter or heading. The hooks read the same config with the standard library only.
- **Capture** is a parser plus a writer. The parser turns a line into a plan (kind, text, area, due date), with no Qt involved, so it can be tested on its own. The writer inserts one line under the right heading and saves the file in one step so it can't be left half-written.
- **The week tracker** uses `GetForegroundWindow`, `QueryFullProcessImageNameW` and `GetLastInputInfo`.
- **Privacy.** The window is hidden from screen sharing and screenshots (`SetWindowDisplayAffinity`) and hides itself while the screen is mirrored.

```
install.ps1      venv, packages, then setup
notch/
  ui.py          drawing, animation, layout of every card
  app.py         start up, tray menu, wiring
  areas.py       your areas from capture_config.json
  state.py       the data the notch shows
  media.py       now playing and controls
  weather.py     Open-Meteo
  claude.py      Claude Code terminals and session usage
  tokens.py      token totals for the stats card
  handoffs.py    notes waiting on the Handoffs card
  reminders.py   the Reminders card, one-line edits with undo
  later.py       Send later queue and times
  today.py       the Today card, countdowns and newest files
  mail.py        reply alerts from Gmail
  inbox.py       Gmail over IMAP for the swipe card
  sound.py       one-tap Bluetooth and output switching
  dictation.py   hold to talk, faster-whisper live, Groq final
  week.py        time tracker
  capture/
    parse.py       typed line to a plan
    brain.py       find files, write lines, search
    controller.py  what the capture card shows
    keys.py        keyboard while a card is open
    hotkey.py      global Alt+Space
hooks/
  notch_hook.py  Claude Code hook
  handoff.py     send a note to the Handoffs card
scripts/
  setup.py       notes folder, areas, hooks, weather, startup
  week_report.py plain-text week summary
  later_run.py   runs one Send later job
tests/           pytest, no Qt window needed for most
```

## Set it up by hand

If you'd rather skip the installer, from the notch folder run

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy capture_config.example.json capture_config.json
.venv\Scripts\pythonw.exe run.pyw
```

1. Edit `capture_config.json`. Set `brain_dir` to your notes folder and change the areas.
2. For the Inbox card, copy `.env.example` to `.env` and add a Gmail app password.
3. Right-click the tray icon to pick a screen, turn on Start with Windows, or preview states.

For Claude Code status, add `hooks/notch_hook.py` to your Claude Code `settings.json` for the events `start`, `prompt`, `needs`, `tool`, `stop`, `end` and `ask` (setup does this for you and shows the exact lines in `scripts/setup.py`).

## Tests

```
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest tests
```

The tests cover the capture parser (dates, times, areas, kinds), filing into the right section of a temporary notes folder, duplicate checks, search, area loading and defaults, the setup step (reading Claude's pasted answer, merging hooks without touching yours), the token counter, the week tracker's sorting rules, and the weekly report.

## Built with Claude Code

I designed this and built it with Claude Code as my pair programmer, over about a week, one card at a time. I made the product calls (what each card does, how it looks, what goes in the notch and what doesn't), and Claude wrote most of the code to my specs. `docs/BUILD_LOG.md` is the running log of what was built when.

## Privacy

Nothing leaves your machine except the weather request, the session limit check against your own Claude login, and, if you turn them on, your own Gmail over IMAP and dictation audio sent to Groq for the final text. The week log, token totals, captures and settings are local files.
