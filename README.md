# Buddy

A small desktop pet for Windows that watches your PC's health and reacts to it.
Everything runs locally: no chat and no accounts. The internet is used only for
one optional thing: weather news, if you enter a city.

## Run it

The built app (after a build, see below):

```powershell
C:\Claude\Buddy\dist\Buddy\Buddy.exe
```

From source, using the project environment:

```powershell
C:\Claude\Buddy\.venv\Scripts\pythonw.exe C:\Claude\Buddy\buddy.pyw
```

See every reaction in a few minutes with made-up readings (nothing real is
measured, saved or deleted; a new scene every 12 seconds):

```powershell
C:\Claude\Buddy\.venv\Scripts\pythonw.exe C:\Claude\Buddy\buddy.pyw --demo
```

Print what Buddy can measure on this PC, then exit (source version only):

```powershell
Set-Location C:\Claude\Buddy; .\.venv\Scripts\python.exe -m buddy --check
```

Only one Buddy runs at a time. To close it, right-click Buddy (or the tray
icon) and choose **Quit**.

### Setting up on another PC

Needs Windows 10/11 and Python 3.10 or newer.

```powershell
python -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## Build the .exe

```powershell
Set-Location C:\Claude\Buddy; .\build.ps1
```

The result is `dist\Buddy\Buddy.exe`; keep the whole `dist\Buddy` folder
together. If PowerShell blocks the script, run it with
`powershell -ExecutionPolicy Bypass -File .\build.ps1`.

The same thing by hand (make the icon first, then run PyInstaller):

```powershell
.\.venv\Scripts\python.exe tools\make_icon.py
```

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onedir --name Buddy --icon assets\buddy.ico --hidden-import win32com.client --hidden-import pythoncom --exclude-module tkinter --exclude-module numpy --exclude-module PIL --exclude-module pytest --exclude-module PySide6.QtNetwork buddy.pyw
```

For a single file, replace `--onedir` with `--onefile` (or run
`.\build.ps1 -OneFile`). It starts more slowly because it unpacks itself each
time.

## Using Buddy

| Do this | To get |
| --- | --- |
| Rest the pointer on Buddy, still, for 3 seconds | Mini dashboard: wellness score, CPU, RAM, drives, battery, health, bin, temperature, uptime |
| Click | Buddy tells you what is on their mind |
| Stroke the mouse back and forth over Buddy | Petting (also in the right-click menu) |
| Drag | Move Buddy; they drop back to the bottom of the screen |
| Drop a file or folder on Buddy | A karate move (the file is not touched) |
| Right-click Buddy or click their bubble | Empty Recycle Bin, Storage settings, Task Manager, battery report, snooze, settings |
| Tray icon | Show/Hide, Settings, Quit, plus the actions above |

**Nothing is deleted without a yes.** Emptying the Recycle Bin is the only
destructive action. It always shows a confirmation whose default button is
Cancel, so Enter and Esc are both safe.

## What Buddy watches

| Problem | Warning | Critical | Reaction |
| --- | --- | --- | --- |
| CPU | above 85 % for 60 s | above 95 % for 2 min | sweats and fans themself |
| Memory used by one app | over 5 GB | | dizzy, juggling windows |
| Free space (each drive) | below 15 % | below 5 % | bulging belly, gasping |
| Battery, not charging | below 20 % | below 10 % | yawns, then shivers |
| Battery health | below 70 % | below 50 % | pale, with a bandage |
| Recycle Bin | over 2 GB or 500 items | over 10 GB | holds nose, points at the bin |
| Temperature | above 80 °C | above 90 °C | red and sweating, thermometer |
| Uptime | over 7 days | over 14 days | yawns at an alarm clock |
| Network (off by default) | disconnected | | looks worried |
| Frozen app | not responding for 15-20 s | | shivers beside an iced window |
| Faulty device | Device Manager reports a problem | | worried, with a warning sign |

All limits are editable in **Settings**. CPU, RAM and battery are checked every
5 s (up to 10 s), temperature every 10 s, app memory every 20 s, drives and the
Recycle Bin every 3 minutes (every 30 s while one of them is a problem), battery
health every 6 hours.

### Camera, microphone, drives, frozen apps and devices

Each can be switched off under **Settings > Watch**.

* **Camera and microphone:** Buddy names the app when use starts ("Teams is using
  your microphone") and keeps a red badge on show until it stops. An app is
  mentioned again only after 5 minutes without use. **Ignore app** silences one
  app; **Privacy settings** opens the Windows page. Buddy reads the usage record
  Windows keeps for those settings and never opens the camera or microphone.
  Anything that bypasses Windows' record will not be seen, so treat this as a
  helpful notice, not a security guarantee.
* **Drives:** a drive plugged in after Buddy started is announced with its free
  space. **Open drive** shows it in File Explorer; nothing is opened by itself and
  nothing on it is run. Network drives and discs are not watched.
* **Frozen apps:** reported 15-20 seconds after a window stops responding (change
  the wait in Settings). Buddy offers Task Manager and never closes anything.
* **Devices:** checked every minute; devices you switched off are not counted.
  **Ignore** stops mentioning a device. **Device Manager** opens the details.

Camera, microphone and drive notices are news rather than problems: they do not
affect the wellness score or streak, wait while another bubble's buttons are on
screen, and are silent during Do Not Disturb or while Buddy is hidden.
**Stop ignoring** under **Settings > Watch** forgets everything you ignored.

### Memory alerts

Buddy speaks about memory **only when a single app uses more than 5 GB**
("Chrome is using 5.8 GB of memory!"), however full the PC is overall. All of an
app's processes are added together and measured as in Task Manager's "Memory"
column; shared Windows host processes (`svchost` and the like) count one by one.
If several apps pass the limit, the biggest is named. To also be warned when
total memory passes 80 % / 92 %, tick **...also warn about total memory** under
**Settings > Thresholds**.

CPU alerts name the busiest app when one takes at least 10 % of the CPU. Buddy
never ends a process. An app you were warned about appears by name in that day's
summary and in `buddy.json`; nothing else about running programs is kept.

### A day with Buddy

Buddy is a cheerful, house-proud little caretaker who treats your PC as the home
you share. When nothing is wrong:

* They greet you according to the time of day.
* About every 3 minutes they do a chore using a real reading: sweeping by the
  Recycle Bin, inspecting a drive, listening to the CPU, sorting memory blocks,
  noting the temperature or battery, watering their sprout or polishing the
  screen. Chores only look; they never clean or delete anything.
* After 60 seconds with nothing to do they enjoy a couple of hobbies, then nap
  for a minute or two, and round again. A chore, a click or any problem wakes
  them. If you are away for 5 minutes they sleep until you are back.

**Hobbies:** reading, dancing, juggling, exercise, tea, blowing bubbles, painting
and catching up on the weather. Start any of them from the right-click menu under
**Activities**.

**Painting:** the picture on the easel fills in as Buddy works, and a finished one
is saved to `Pictures\Buddy Paintings`. Pictures are generated on your PC. An
interrupted painting is discarded. Buddy saves at most 3 a day (adjustable), and
never deletes any, so clear the folder whenever you like.

**Weather and news:** enter a **Weather city** under **Settings > Personality**.
Only then does Buddy use the internet for this: it sends that city name to
[Open-Meteo](https://open-meteo.com/) (forecast data, CC BY 4.0, free for
non-commercial use) and to Google News (headlines). Your location is never
detected automatically. The forecast is refreshed every 3 hours and mentioned only
while nothing else is going on, at most once an hour; *quiet* Buddy says nothing
unless asked. **Read more** opens a headline in your browser. Headlines are
picked by keyword, so an unrelated one can slip through, and they are not checked
for accuracy: rely on official warnings for anything serious.

**Settings > Personality** switches chores and naps on or off, sets their timing
and chooses how talkative Buddy is: *quiet* (silent chores, no greetings),
*normal* (remarks on about half of the chores) or *chatty*. Alerts are not
affected by this.

### Picking up and dropping

Drag Buddy and they dangle, kicking. What happens on landing depends on how far
they fall, as a share of the screen height:

| Fall | Reaction |
| --- | --- |
| under 6 % | nothing (a long sideways carry earns "Ooh, new view!") |
| 6 - 22 % | a happy bounce |
| 22 - 48 % | a wobbly landing, "Oof!" |
| over 48 % | flat as a pancake, then seeing stars |
| 3 big drops within 90 s | a cross little stomp |

Hold them for more than a few seconds and they ask to be put down. With "drop
back to the bottom" switched off there is no fall.

### Reminders

These are friendly nudges: they do not affect the wellness score, healthy streak
or daily summary, and they stay quiet during Do Not Disturb, while Buddy is
hidden or while something is critical. Each can be snoozed, tuned or switched off
under **Settings > Care**.

* **Break:** after 60 minutes at the PC, Buddy stretches and suggests resting
  your eyes, repeating every 20 minutes until you take a break. Five minutes
  without keyboard or mouse input counts as one, so watching a video untouched
  does too.
* **Battery care:** if the battery stays plugged in at 95 % or more for 48 hours,
  Buddy suggests a charge limit or some time on battery, at most once a day.
  Dropping below 90 %, 30 minutes unplugged, or a day with Buddy not running
  restarts the count.

### Screenshots

Right-click Buddy (or the tray icon) and choose **Take a screenshot**. Buddy
raises a camera, counts 3, 2, 1, steps out of the picture, captures the screen
they are standing on, then flashes and holds up the print. The bubble offers
**Open**, **Show folder** and **Copy**.

Pictures are saved as PNG files in `Pictures\Buddy Screenshots` and are never
overwritten. Set `screenshot_folder` in `buddy.json` to use another folder (quit
Buddy before editing). Buddy only captures when you ask and uploads nothing, but
if your Pictures folder is synced by OneDrive or similar, that service will copy
them. The demo never captures the screen.

### Skins

Right-click Buddy and choose **Skin** (or **Settings > Behaviour > Buddy's skin**)
for Classic, Ocean, Berry, Sunset, Charcoal or Honey. It's purely cosmetic and
takes effect immediately, including the tray icon. A health warning (overheating,
low battery, and so on) always shows its own colour regardless of skin, so a
problem looks the same no matter which one you've picked.

Tick **Settings > Behaviour > Change skin automatically with the seasons** to
let Buddy pick the skin instead: Ocean in winter, Classic in spring, Sunset in
summer, Honey in autumn. This replaces your manual choice while it's on (the
skin picker greys out), and switches again on its own as the seasons turn.

### Toppers

Right-click Buddy and choose **Topper** (or **Settings > Behaviour > Buddy's
topper**) for Sprout (the default), Cat ears, Flower, Antenna, Bow, Wings, Star
or Top hat. Like skins, this is purely cosmetic, takes effect immediately, and
keeps its own colour regardless of skin - the sprout is always green and the
cat ears always brown, the same way a health tint always overrides a skin.
Toppers still droop and wilt along with Buddy's mood, the way the sprout
always has. A fully different body shape (a cat- or robot-shaped Buddy, say)
would be a much bigger project - every one of Buddy's ~50 animations has
hand/foot positions tuned to the current round body, so a new silhouette means
re-tuning most of them. Toppers and skins are the quick way to personalise
Buddy without that.

### Remind me to...

Right-click Buddy and choose **Remind me to…** to open a small window where
you can type a task and pick a date and time. Buddy keeps the list (saved
with everything else under your `.buddy` folder) and, when the time comes,
pops up with "Reminder: ..." even if you've since closed the window - you
only see it as a tray notification if Buddy is hidden or Do Not Disturb is
on. Remove a reminder any time from the same window before it's due.

### Watching the pointer

When the mouse pointer comes within about 2 cm of Buddy (worked out from your
monitor's reported size), their eyes follow it, waking them from a nap if need be.
A pointer left lying still stops being interesting after 5 seconds. Eyes follow
whenever they are open; they cannot when shut or screwed up. Change the distance or
switch it off under **Settings > Personality**.

### Karate

Drag a file or folder onto Buddy: they take guard while it hovers, then kick or
chop it when you let go, to the left or right as needed.

**Your files are safe.** Buddy never opens, moves, renames or deletes what you
drop. Windows is told the drop was a "link" (or "copy"), never a "move", so the
original stays where it is. Only the name is shown in the bubble, and only
checking whether it is a folder (to pick the picture) looks at the disk. Names
are not logged or saved. Web links and text are ignored.

### Petting

Stroke back and forth over Buddy for hearts; keep going and they get the
giggles. With a warning active they enjoy it but mention the problem. During
anything critical there is no time for cuddles.

### Moods

The worst current problem decides the mood: *uneasy*, *worried* (heat, or three
or more problems), *stressed* (CPU/RAM), *sad* (storage/battery health),
*grossed-out* (bin), *sleepy* (low battery) or *panicked* (anything critical,
except a long uptime). With no problems Buddy is *happy*, *content*, *sleepy*
(napping, or you have been away 5 minutes), *relieved* (you just fixed something) or
*proud* (7 healthy days in a row). The 0-100 wellness score combines active
problems with a small deduction for near-misses.

### Alerts

* One bubble at a time, at least 45 s apart (10 s for a new critical problem).
* An ignored warning repeats after 15 minutes, a critical one after 5. The
  wording gets firmer, and after the third time Buddy starts stomping. After
  four the interval doubles.
* Snooze for 1 hour or the rest of the day. A snoozed warning that turns
  critical still speaks up; "Snooze alerts" from the menu silences everything.
* Do Not Disturb: Buddy hides while a game, film or presentation fills the
  screen. The manual menu switch keeps them visible but silent.
* While you have hidden Buddy, only critical problems appear, as tray notifications.

A day counts toward the healthy streak if Buddy watched for at least 30 minutes
and saw no problems. Days when the PC was off neither add to nor break it.

## Good to know

* **Files** live in `%USERPROFILE%\.buddy`: `buddy.json` (settings and state),
  `buddy.log`, the generated sounds and the battery report.
* **Temperature.** Windows offers no standard CPU temperature without
  administrator rights. Buddy uses, in order: LibreHardwareMonitor or
  OpenHardwareMonitor over WMI; LibreHardwareMonitor's *Remote Web Server* on
  this PC (`127.0.0.1:8085`, change with `lhm_web_port` in `buddy.json`, `0`
  disables); then the Windows thermal zone, shown as "(board)" because it may not
  be the CPU. With none of these, temperature shows "not available".
* **Battery health** comes from `powercfg /batteryreport`, with WMI as fallback.
  Some batteries report no cycle count.
* **Start with Windows** adds a per-user registry entry. It is off by default,
  and unavailable when running from source on Microsoft Store Python (use the
  exe). If you move the exe folder, switch it off and on again.
* **Uptime** with Windows Fast Startup is not reset by "Shut down", only by
  "Restart".
* **Footprint** of the built exe, measured over 60 s on a 12-thread PC. Calm,
  with chores and naps: 0.25 % total CPU, 33 MB private working set (78 MB
  including shared libraries, close to the 80 MB goal). With a memory alert
  active: 0.65 % CPU, 31 MB private (76 MB total).
  Stick to common characters in on-screen text: one rare symbol once cost 60 MB
  of fallback fonts (a test guards this).

## Project layout

```
Buddy/
  buddy.pyw              launcher and PyInstaller entry point
  build.ps1              builds the exe
  buddy/
    app.py               controller: wiring, menus, actions
    config.py            settings and state (one JSON file)
    models.py            snapshot data types
    conditions.py        thresholds -> problems
    mood.py              emotion engine and wellness score
    alerts.py            cooldown, escalation, snooze
    history.py           daily summary and streak
    phrases.py           everything Buddy says
    nudges.py            break and battery-care reminders
    notices.py           camera, microphone and drive news
    screenshots.py       where screenshots and paintings are saved
    weather.py           forecast and headlines for your city
    petting.py           recognises petting
    routine.py           naps and chores
    stunts.py            reactions to drops and karate
    gaze.py              noticing and watching the pointer
    demo.py, demo_data.py  the --demo tour
    check.py             the --check report
    monitors/            CPU, drives, bin, battery, temperature, processes, devices, ...
    winutil/             quick actions, full-screen detection, autostart, sound
    ui/                  character art, pet window, bubble, dashboard, settings, summary
  tools/
    render_gallery.py    every reaction in one PNG
    make_icon.py         assets/buddy.ico
    footprint.py         CPU and memory of a running Buddy
  tests/                 pytest suite (never touches the real bin or registry)
```

## Tests

```powershell
Set-Location C:\Claude\Buddy; .\.venv\Scripts\python.exe -m pytest -q
```

Add `--live` to also freeze a small test window for a few seconds and check that
Buddy's detection sees it.
