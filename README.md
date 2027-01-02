# Raoul: a voice assistant and desk companion for Claude Code

**Ears, a voice and a face for your Claude Code sessions, on a small ESP32 board.** Talk to a session, hear it answer,
watch what it is doing and approve a command from across the desk.

![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin-d97757)
![ESP32-S3 and M5Stack Core2](https://img.shields.io/badge/ESP32--S3%20%7C%20M5Stack%20Core2-supported-2b7489)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-optional-41bdf5)
![Licence: MIT + Commons Clause](https://img.shields.io/badge/licence-MIT%20%2B%20Commons%20Clause-lightgrey)

![Raoul on a LAFVIN ESP32-S3 board and on an M5Stack Core2](docs/img/hero.png)

> **This is the `extra` branch: Raoul as a touch-screen companion.** On top of Raoul basic (`main`), the touch boards get
> screens, apps and a whiteboard, described [below](#raoul-extra-a-touch-screen-companion-freenove-fnk0104b). It is
> experimental: tried on one FNK0104B over Wi-Fi with one Home Assistant. The Core2 image (0.9.2) has the same screens, and was
> tried on one Core2: screens, swipes, the three circles, weather, the SD card, the Clock app and the whiteboard. The web flasher offers both extra images. Requirements, every screen and what has not been tried: [docs/FNK0104B.md](docs/FNK0104B.md).

> **Early release.** The 0.6.0 firmware was tried on a Core2 and a LAFVIN board, each flashed by cable with its saved
> settings kept. The new LAFVIN image was checked over USB; its Wi-Fi has not been tested. A full erase and flash from
> the downloadable images, a first installation on the Core2 and a fresh server installation (with Wi-Fi and Home
> Assistant) have not been tested from scratch. The Freenove FNK0104B is new: tried over USB only, not yet over Wi-Fi.
> Reports are welcome.

## What he does

* **Voice chat with Claude Code**: say "Raoul, ..." and the session answers aloud. French or English.
* **Six characters**: each with its own face, voice, manner and reactions. Say "become Bip".
* **Live status**: the face shows thinking, coding, running a command, or waiting for you.
* **Approvals from the desk**: a double-press or a touch on *Allow*, only when the whole command is on screen.
* **Eyes** (LAFVIN board with camera): "what do you see?" takes a photo, after you agree.
* **Home assistant** (optional, always-on machine): Home Assistant values, timers, alerts, memory, intercom between boards.
* **No toolchain to install**: ready-made firmware, set up from inside Claude Code.

![Raoul's screens](docs/img/gallery.png)

<sub>Device bodies are illustrations. The screens are captures from the boards, with demo text; the Core2 Allow/Deny
screen and some labels are redrawn.</sub>

## Raoul extra: a touch-screen companion (Freenove FNK0104B)

The 2.8" Freenove board becomes a small phone-like device for Claude Code and the house. Captures from the board, with made-up data:

| Home | Apps | Quick settings |
|---|---|---|
| <img src="docs/img/fnk0104/home.png" width="260"> | <img src="docs/img/fnk0104/home-apps.png" width="260"> | <img src="docs/img/fnk0104/quick-settings.png" width="260"> |
| **Alarms** | **Pomodoro** | **Your sessions, as a swarm** |
| <img src="docs/img/fnk0104/clock-alarms.png" width="260"> | <img src="docs/img/fnk0104/clock-pomodoro.png" width="260"> | <img src="docs/img/fnk0104/swarm-many.png" width="260"> |
| **Whiteboard: a recipe** | **Whiteboard: times** | **Whiteboard: a chart** |
| <img src="docs/img/fnk0104/board-recipe.png" width="260"> | <img src="docs/img/fnk0104/board-transit.png" width="260"> | <img src="docs/img/fnk0104/board-chart.png" width="260"> |

* **A launcher, not a menu.** Home is Raoul (tap him to talk), the time, your next alarm or timer, and your apps.
  Swipe from the edges: down from the top for quick settings (Wi-Fi, mic mute, volume, brightness), up from the bottom
  for home, right from the left edge to go back, left to right on home for Raoul big. Muting the mic shows a crossed
  mic and Raoul keeps showing what your sessions are doing. Night mode dims the home screen between 22:00 and 07:00.
* **A Clock app that works alone.** Alarms (gliding wheels, one-minute steps, repeats, snooze), up to three timers
  of 1 to 120 minutes, a stopwatch and a Pomodoro. An alarm rings without Wi-Fi, the hub or the SD card.
* **A swarm of mini Raouls.** Each Claude session is a small coloured mascot with its agents beside it, bouncing while it
  works; when one finishes it posts an envelope to the big Raoul, who opens it and celebrates. The other five characters
  do the same. `hubctl.py demo swarm` plays a made-up scenario.
* **A whiteboard for answers with detail.** Raoul says a sentence or two and a scrollable card slides up: tables, lists,
  steps, key figures, pictures, charts. The hub's brain composes it; the board only draws it. Chips on a card are
  tappable (start a timer, set an alarm, start a Pomodoro, ask Raoul something). The last five cards are kept under
  **Board**. Details and limits: [docs/WHITEBOARD.md](docs/WHITEBOARD.md).
* **A brain that looks things up.** For timetables, prices or news it searches the web by itself, reads several pages,
  looks for a site's data feed when a page is empty, shows what it found on the whiteboard and never invents a figure.
  Pictures come by link, fetched by the hub under strict address and size checks; crypto price history comes from the
  hub itself.
* **Also on the board:** voice notes on the SD card, weather, Home Assistant tiles you add by voice, settings, and
  a list of your sessions and agents.

What you need and what has not been tried: [docs/FNK0104B.md](docs/FNK0104B.md).

## Raspberry Pi Zero 2 W (PiSugar Whisplay HAT)

![Raoul on the Whisplay screen](docs/img/pi.png)

<sub>Drawn by the board's own code with the Pi's font (`python pi/make_renders.py`); not photos.</sub>

A third kind of board, on the `pi` branch: the Pi is only a microphone, speaker, 240x280 screen, LED and button. The hub and the
brain run on a server that dials the Pi over Wi-Fi, so the Pi itself needs about 47 MB. Hold the button for 4 seconds for a menu
(volume, screen brightness, rotation 0/90/180/270, turn off). All six characters work. No camera. Set-up: [pi/README.md](pi/README.md).

## Quick start

| You need | |
|---|---|
| Board | **M5Stack Core2** (recommended: touch screen), LAFVIN ESP32-S3 1.69" (adds a camera), or Freenove FNK0104B 2.8" touch |
| Computer | Windows PC with Claude Code, [Git](https://git-scm.com/download/win) (on PATH) and Python 3 |
| Optional | a Linux machine reachable by ssh, for the always-on features |

In Claude Code:

    /plugin marketplace add OSRdesign/Raoul
    /plugin install raoul@raoul
    /reload-plugins
    /raoul:setup

The setup asks what you want, flashes the board with a ready-made image, installs the hub in `~/.raoul`, and if you
choose, sets up Wi-Fi, the server and Home Assistant. Passwords and tokens are typed in a separate window, never in the
chat. A board can also be flashed from the
[browser](https://osrdesign.github.io/Raoul/web/) (Chrome or Edge). Full manual: `docs/manual.html`.

`/raoul:talk` talks with the current session (**the microphone is on until `/raoul:off`**).

Unofficial hobby project, not made or endorsed by Anthropic.

## Uninstall

In Claude Code:

    /raoul:setup uninstall
    /plugin uninstall raoul@raoul

This removes the permission rules and stops the hub, and deletes `~/.raoul` if you say so. With a server, it disables
the services there and offers to delete `~/raoul-hub`. The board keeps Raoul's firmware: restore your factory copy if
you saved one when flashing. The speech recognition model stays in the Hugging Face cache.

## Characters

![The six characters](docs/img/characters.png)

| Say "become ..." | Who | What is different |
|---|---|---|
| Raoul | cheerful helper | the default |
| Bip | a small robot, precise and dry | quick, snappy, facts first |
| Hulotte (English: Owly) | an owl, calm and wise | slow and unhurried, explains why |
| Grognon (English: Grumpy) | a sarcastic cat | pushes your mug off the desk on success, grumbles if you repeat yourself |
| Sergent Pik (English: Sergeant Pik) | a drill coach | whistle and red flash when he needs you, nags if you keep him waiting |
| Fantine (English: Hoola) | a ghost and drama queen | faints on failure, takes a bow on success |

In English, Raoul is Bob, and the names above apply on screen, aloud and as wake words. Also "become Owly", "deviens Hulotte", or `/raoul:setup character`. Each has a voice of its own in English and French, and ways of speaking: shouting, soft, slow or fast, and mouth sounds (sigh, gasp, hiss, swish, sough, rustle,
susurrus, tongue clicks, hums, a yawn, a throat clear and more). Claude marks them in the text (`[soft]`, `[sigh]`...), the screen never shows the marks, and the sounds are made in
`hub/expression.py`. Each also has a noise of its own: a chirp (Raoul), beeps (Bip), a hoot (Hulotte), a flat meow
(Grognon), a whistle (Sergent Pik) and an "ooooh" (Fantine). Ask with "do your sound" or "fais ton cri".

The board changes in 30 to 45 seconds, keeps the look after a
restart, and needs no flashing. "Raoul" always wakes whoever is there; each also answers to their own name. The permission
screen stays calm for all of them. Drawings: `firmware/assets/characters.py`; voice, manner and lines:
`hub/characters.py`.

## Using him

| You say | What happens |
|---|---|
| "Raoul, ..." | goes to the listening session, which answers aloud |
| (just talk, orange ring) | for 8 seconds after an answer, no name needed |
| "Raoul, switch to <folder>" / "passe sur home" | talk to another session |
| "what do you see?" | a photo, after you agree |
| "louder / quieter / brightness 40 % / stop / mute / repeat that" | handled by Raoul himself |
| "what time is it / dance" | the same |
| "rappelle-moi les pates dans 9 minutes" | timer (server) |
| "souviens-toi que..." / "oublie..." | memory, in `memory.md` on the server |
| "sois plus taquin" / "redeviens normal" | personality, in `persona.md` |
| "dis a la cuisine que c'est pret" / "annonce..." | intercom: the other board says it aloud |

He listens in **French** by default; "speak English" and "parle francais" switch. To start in English, set
`RAOUL_LANG=en` (on a server: in `~/raoul-hub/raoul.env`, and `raoul2.env` for the Core2; updates keep both files).

| Press | Effect |
|---|---|
| one | stop talking |
| two | microphone off / on (while he asks something: pick or approve) |
| three | next session |
| hold | talk without saying "Raoul" (hold also means "no" to a permission request) |

The button is the screen on the Core2, or its side power button for presses (a long hold on that one switches it
off). On the LAFVIN board it is BOOT.

## Screens (touch boards)

On the Core2, swipe sideways between the face, a clock, your sessions and the settings; hold the face or the clock to
talk. On the FNK0104B the launcher described above replaces this navigation, and the same apps sit behind its icons.

* **Clock (Core2):** comes up after a quiet minute (change it in Settings: 1, 5, 15 or never), dim red at night.
* **Sessions:** what each Claude Code session is doing, with its agents underneath. Swipe up or down to scroll; tap one
  to hear its last answer (needs questions about your sessions turned on, see Privacy).
* **Home:** tiles for your Home Assistant lights, switches, scenes and sensors; a tap switches one. **Choose** lists
  everything Home Assistant offers, with a tick on each tile (six at most). By voice: "add the kitchen light to the home
  screen", "remove the fridge from the home screen". The choice is kept in `tiles.json`.
* **Weather** (off by default; `RAOUL_WEATHER=1` in `raoul.env` turns it on): a line on the clock, and a forecast screen
  (next 8 hours, 5 days) for 20 s when you tap that line or ask "what's the weather", "météo à Lyon", "weather in Tokyo".
  "Set my location to Lille" changes the home city; without one, the server's position comes from its internet
  address (ipwho.is). open-meteo.com is told a position rounded to about 10 km, and the names of cities you ask about.
  The pictures live on the board's SD card, which the hub fills.
* **Notes** (a touch board with an SD card): say "take a note: call the plumber", or "take a note" and then the note. The
  hub writes it down, and sends the sound and the words to the card; nothing is kept on the server. The Notes page lists
  them (a dot marks those you have not heard); tap one to hear it again, with Pause, Delete and Back. By voice: "any
  notes?" (reads the new ones), "play the last note", "delete this note", "delete all my notes" (asks first). Forty
  notes at most, a minute of sound each. A note's sound includes the words that asked for it.
* **Settings:** volume, brightness, turn the picture round, screen off, and power off (hold it; a touch or BOOT wakes
  an FNK0104B).

## Approving from the board
Off until you run `/raoul:setup approve`. A session asking permission then shows the command:

* Core2: **Refuser / Autoriser** buttons; Bash, PowerShell, Read and WebFetch only, when every character fits (38 x 6);
* LAFVIN: two short lines at most; double-press = yes, hold = no, one press = use the keyboard.

Nothing is offered unless it can be read in full; edits and writes stay on the keyboard. No answer in 20 s: keyboard.
**Anyone who can reach the board can approve.** "Raoul, desactive les validations" turns it off; only
`/raoul:setup approve` turns it back on.

## Privacy and security
* While the hub runs, the microphone streams to it. Speech is transcribed there; what does not start with "Raoul" is
  dropped without being saved. Muting makes the hub discard the sound; the board still sends it.
* Photos are kept in `hub/shots/`. What you say, and photos you allow, go to Claude like typed input.
* The hooks tell the hub which tool each session is using.
* The Wi-Fi link is paired with a random token and encrypted (AES-128-CTR), with **no integrity check on frames**:
  use it on a network you trust. A paired board accepts new firmware over it. The Wi-Fi password is stored on the board.
* The brain has no shell or file tools. It does search the web and read pages for what you ask (timetables, prices,
  news), so what you ask can end up in a web search.
* The whiteboard (extra): the hub fetches a picture only from a public https address that the brain names, after checks
  (public addresses only, certificate verified, size and time limits, never stored); crypto prices come from CoinGecko,
  told only the coin and the range. The last five cards live in the board's memory and are lost at reboot. The counter
  behind `hubctl.py board stats` keeps only the time, a length class and whether a card was shown, never what was said.

**Questions about your sessions** are off by default. On a server, add `RAOUL_SESSIONS=1` to `raoul.env` (and
`raoul2.env`) to let Raoul answer them: the hub then keeps the last requests and answers of your recent sessions in
memory. Anyone within earshot can ask about them.

## For development
`.claude-plugin/`, `skills/`, `hooks/`, `scripts/raoul.py` are the plugin; `hub/` speech, screen, button, link and tools;
`firmware*/` faces and audio (PlatformIO; `firmware_core2` also builds the FNK0104B, `-e fnk0104`), `common/`
what the boards share; `web/firmware/` the release images;
`probe/` the hardware probe; `tools/` development scripts (bench, board and end-to-end checks, `flash.sh`).
Release images: `pio run` in each firmware folder, then copy `firmware.factory.bin` to `web/firmware/lafvin.bin` or
`core2.bin` or `fnk0104.bin`; raise the version in `.claude-plugin/plugin.json`.
Tests: `hub/test_logic.py` (no board needed; it also runs the whiteboard, web image, market, chips and stats suites),
`hub/test_wifi.py`. Release images are built with the compiler's path rewrite on (`-ffile-prefix-map`) so no build path ends
up in them. For screenshots, a build with `-DRAOUL_SHOTS` and a hub started with `RAOUL_SHOTS=1` let
`hubctl.py shots goto <screen>` jump the board to any screen (never in a shipped image).
Voices are [Piper](https://github.com/rhasspy/piper) voices, downloaded at install; see their model cards for licences.

## Licence

MIT with the Commons Clause (see `LICENSE`): use, change and share it freely, but do not sell it. The libraries the firmware and hub are built on keep their own licences.

Raoul is an independent project, not made or endorsed by Anthropic.
