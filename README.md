# Notch

A Dynamic Island style notch for Windows that sits at the top of the screen and doubles as a quick-capture bar for a plain-text second brain.

It shows what's playing, the weather, live status for my Claude Code terminals and how my week is going. Press **Alt+Space** and the notch opens a card where you can file a task, set a reminder, search your notes or clear your inbox, all without leaving the app you're in.

![Song card](docs/song.png)

## What it does

**Music and weather.** Shows the current song from any app that uses Windows media controls (Spotify, browsers), with play, skip, shuffle, repeat and a volume slider. Below that is the weather for two cities from Open-Meteo, which needs no key.

**Claude Code terminals.** A bubble next to the notch lists every open Claude Code chat with its live status (working, done, needs you). Permission requests can be allowed or denied from the notch with a click or a hotkey.

![Terminals](docs/terminals.png)

**Quick capture (Alt+Space).** Type one line and the notch works out what it is. You can put a prefix in front, like `task`, `remind`, `log`, `idea` or `search`, or just type a sentence and it gets filed as a task.

- Due dates and times are read from plain words: "fri", "dec 9", "tomorrow", "in 3 days", "10am".
- The area is guessed from keywords you set, and Tab cycles through the others.
- A preview shows the exact line it will write and which file it goes into.
- It warns you if a similar task is already open.
- Anything that isn't a capture becomes a search of your notes, and Enter opens the result at the right line.
- Type `undo` and press Enter to take back the last line you filed.

![Capture](docs/capture.png)
![Filed](docs/capture_done.png)

**Inbox swipe.** Type `inbox` in the capture bar and your Gmail inbox opens as a stack of cards, one email at a time. Left archives, Right keeps for later, T turns the email into a reply task and archives it, Enter opens it in the browser, and Z undoes. It uses IMAP with an app password, so there's no OAuth app to set up.

![Inbox](docs/inbox.png)

**Reminders.** A card lists today's reminders, anything past due, tasks due today and the next seven days, read from the same Markdown files the capture card writes to. Click one to see the whole line and its notes, then mark it done or push it to tomorrow. Each change edits that one line only and can be undone, since other tools edit the same files.

**Handoffs.** Notes for the next chat wait on their own card, grouped by area. Claude Code sends them with `hooks/handoff.py`, and a click copies one, with Undo. Tap an area circle to open a new VS Code chat with that area already loaded.

**Today.** Countdowns to the dates you set, morning and evening journal shortcuts, and your three newest work files.

**Token stats.** Swipe the terminal list to see a live counter of every Claude Code token used, a GitHub style heatmap of daily use, and tiles for today, this week and this month. Totals are kept in a local file, because Claude Code deletes old chat logs.

**Sound picker.** One tap switches the output between the laptop and paired Bluetooth devices, with no Windows settings window.

**Settings and light mode.** A gear on the song card flips it to a Control Center style settings card. Pick Dark, Light or Auto (follows Windows). The small pill can stay black in light mode so it still reads as a notch. Light mode also switches the token heatmap to GitHub's light greens. Tiles and rows cover auto hide, dictation, start with Windows, which screen, weather cities, countdowns and which cards show. Countdowns and cities are typed in the capture bar, like `countdown Flight home dec 16` or `city Vancouver`.

**Where did my week go.** The notch checks which app and window are in front every 5 seconds and sorts the time into your areas using the same keywords as capture. Idle time is skipped. The week card shows hours per day as stacked bars, your top areas, and the change from last week. Everything stays in a local JSON file. `scripts/week_report.py` turns a week into a plain-text summary (hours per area, busiest day, top apps, what moved against the same days last week) that my Sunday review reads.

![Week](docs/week.png)

**Dictation.** Hold Ctrl+Win to talk. Live captions show in the notch, and when you let go the final text is pasted at the cursor. It runs locally with faster-whisper.

## How it's built

- **Python and PySide6.** Every pixel is painted by hand in a single QWidget, with spring animations, squircle shapes and cross-fades between faces. There are no widgets or stylesheets.
- **The notch never takes focus**, so it can't steal your cursor. Typing goes through a tiny helper window that takes the keyboard only while a card is open, then gives focus back.
- **A global hotkey** uses Win32 `RegisterHotKey` on its own thread and sends a Qt signal.
- **Media** comes from the WinRT `GlobalSystemMediaTransportControls` API, and volume from pycaw.
- **Claude Code status** comes from Claude Code hooks (`hooks/notch_hook.py`) that write small JSON files the notch watches.
- **Capture** is a parser plus a writer. The parser turns a line into a plan (kind, text, area, due date), with no Qt involved, so it can be tested on its own. The writer inserts one line under the right heading and saves the file in one step so it can't be left half-written.
- **The week tracker** uses `GetForegroundWindow`, `QueryFullProcessImageNameW` and `GetLastInputInfo`.
- **Privacy.** The window is hidden from screen sharing and screenshots (`SetWindowDisplayAffinity`) and hides itself while the screen is mirrored.

```
notch/
  ui.py          drawing, animation, layout of every card
  app.py         start up, tray menu, wiring
  state.py       the data the notch shows
  media.py       now playing and controls
  weather.py     Open-Meteo
  claude.py      Claude Code terminals and session usage
  tokens.py      token totals for the stats card
  handoffs.py    notes waiting on the Handoffs card
  reminders.py   the Reminders card, one-line edits with undo
  today.py       the Today card, countdowns and newest files
  mail.py        reply alerts from Gmail
  inbox.py       Gmail over IMAP for the swipe card
  sound.py       one-tap Bluetooth and output switching
  dictation.py   hold to talk, faster-whisper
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
  week_report.py plain-text week summary
tests/           pytest, no Qt window needed
```

## Run it

Windows 10 or 11, Python 3.12+.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy capture_config.example.json capture_config.json
.venv\Scripts\pythonw.exe run.pyw
```

1. Edit `capture_config.json`. Set `brain_dir` to a folder of Markdown notes with a `Tasks.md` (one `## Heading` per area), a `Reminders.md` and a `Daily` folder.
2. For the Inbox card, copy `.env.example` to `.env` and add a Gmail app password.
3. Right-click the tray icon to pick a screen, turn on Start with Windows, or preview states.

The Claude Code status needs the hook added to `~/.claude/settings.json`. See `hooks/notch_hook.py` for the events it listens to.

## Tests

```
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest tests
```

The tests cover the capture parser (dates, times, areas, kinds), filing into the right section of a temporary notes folder, duplicate checks, search, the week tracker's sorting rules, and the weekly report.

## Built with Claude Code

I designed this and built it with Claude Code as my pair programmer, over about a week, one card at a time. I made the product calls (what each card does, how it looks, what goes in the notch and what doesn't), and Claude wrote most of the code to my specs. `docs/BUILD_LOG.md` is the running log of what was built when.

## Privacy

Nothing leaves your machine except the weather request and, if you turn it on, your own Gmail over IMAP. The week log, captures and settings are local files.
