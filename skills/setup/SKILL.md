---
name: setup
description: Install and configure Raoul, the desk companion (flash the board, install the hub, Wi-Fi, server, Home Assistant). Run again to change one thing.
disable-model-invocation: true
---

Set Raoul up with the user, from start to finish, inside this conversation. Extra words after the command
(`wifi`, `flash`, `server`, `ha`, `approve`, `character`, `uninstall`...) mean: do only that part. Words: $ARGUMENTS

The helper is `python "${CLAUDE_PLUGIN_ROOT}/scripts/raoul.py"` (called RAOUL below). Read
`${CLAUDE_PLUGIN_ROOT}/docs/manual.html` when something fails or the user asks for detail.

## Rules
- Ask with AskUserQuestion, one topic at a time, before acting; give a recommended choice. Skip what is already done.
- Say what a step will change before running it. Flashing replaces the board's firmware: get a clear yes.
- **Never ask for, read, or repeat a Wi-Fi password or a Home Assistant token in this chat.** They are typed into a
  separate console window that you open for the user.
- Report each result as it is. If a step fails, show the error and fix it before going on.

## Steps
1. `RAOUL check`. Windows only for the PC. If Python 3.12 is missing, offer `winget install Python.Python.3.12`.
   If `old_manual_install` is true, say that hooks added by hand would run twice, and offer to remove them
   (`install_hooks.py --remove` in that older folder, and `claude mcp remove --scope user raoul`).
2. Ask: which board(s) (M5Stack Core2, recommended for its touch screen; LAFVIN ESP32-S3 1.69", which has a camera;
   Freenove FNK0104B 2.8" touch, which the hub treats as a Core2;
   several); this PC only or an always-on server; French or English to start with.
3. `RAOUL install --lang fr|en` (several minutes: run it in the background and wait). Add `--board core2` when the Core2
   is the only board.
   For a Freenove FNK0104B use `--board fnk0104` here; wherever a later step says Core2, it applies to it too.
4. Flash, per board, unless it already runs Raoul. Ask the user to plug it in by USB, run `check` again for the port.
   Ask whether to save the factory firmware first (recommended, several minutes).
   `RAOUL flash lafvin|core2|fnk0104 COMx [--backup]`. The LAFVIN and the FNK0104 look alike on USB: ask which it is. If it cannot connect: hold BOOT while plugging in, then retry.
   A board that already has Raoul loses its Wi-Fi pairing when flashed this way: redo step 6.
   With other ESP32-S3 boards plugged in, write the start of Raoul's MAC address to `~/.raoul/hub/mac.txt`.
5. Server, if wanted: ask for its ssh name; test `ssh -o BatchMode=yes NAME true`; check `claude` is installed and
   signed in there. Ask about `--parakeet` (better recognition, 3 GB of memory). `--board core2` if the Core2 is the only
   board, `--core2` if there are both (the LAFVIN is then the first).
   `RAOUL server NAME [--board core2 | --core2] [--parakeet] --lang fr|en`, then `python ~/.raoul/hub/hubctl.py start`.
6. Wi-Fi, if wanted (required with a server). The board must be on USB. Open a console window for the user:
   `/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe` with `Start-Process cmd -ArgumentList '/c', "$HOME\\.raoul\\hub\\wifi-setup.cmd"`
   (`wifi-setup-core2.cmd` for the Core2, `wifi-setup.cmd` for the LAFVIN). Wait for them to say it is done, then read `~/.raoul/hub/wifi_setup.log`.
7. Home Assistant (server only), if wanted. Explain: add the "Model Context Protocol Server" integration, expose only
   what Raoul may control (no locks or alarms: anyone in earshot can talk to him), create a long-lived token.
   Then open a window where they type it:
   `Start-Process cmd -ArgumentList '/k', 'ssh -t NAME "cd raoul-hub && .venv/bin/python ha_setup.py"'`.
   Afterwards `ssh NAME "systemctl --user restart raoul-brain"` (and `raoul2-brain`). Offer alerts: list sensors with
   `ssh NAME "cd raoul-hub && .venv/bin/python ha_list.py WORDS"` and write `~/raoul-hub/alerts.json` with them,
   following `alerts.example.json`.
8. Ask whether say, show, listen and ask may run without a prompt: `RAOUL allow`.
9. Ask whether the board may approve requests (anyone who can touch it can approve; only what is fully visible):
   `python ~/.raoul/hub/hubctl.py approve on`, with the hub running.
10. Ask who should be on the screen, with one line each: Raoul (cheerful), Bip (precise and dry), Hulotte (calm and
    wise), Grognon (sarcastic cat), Sergent Pik (drill coach), Fantine (drama queen). In English they are Bob, Bip, Owly, Grumpy, Sergeant
    Pik and Hoola. With the hub running:
    `python ~/.raoul/hub/hubctl.py character NAME` (`raoul bip hulotte grognon pik fantine`; add `--core2` only for a Core2
    that is the second of two boards). The board takes 30 to 45 s to change. By voice, any time: "become Bip", "deviens Hulotte".
11. Test together: `python ~/.raoul/hub/hubctl.py start` (tell them the microphone is now on), then `say` a greeting
    with the Raoul tools. If there are no Raoul tools, ask them to run `/reload-plugins` or restart the session.
    End by telling them: `/raoul:talk` to talk, `/raoul:off` to switch him off.

## Uninstall
`RAOUL remove` (add `--files` to delete `~/.raoul`, after asking), then `/plugin uninstall raoul@raoul`. On a server:
`systemctl --user disable --now raoul-hub raoul-brain raoul2-hub raoul2-brain`, then offer to delete `~/raoul-hub`.
