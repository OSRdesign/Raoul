---
name: talk
description: Talk with this session through Raoul, the desk companion (speaker, microphone, screen, camera). Opens the microphone.
disable-model-invocation: true
---

The user wants to talk with THIS session through Raoul. Use the Raoul tools (say, show, listen, ask, see).

Extra words after /raoul:talk (may be empty): $ARGUMENTS

1. Greet briefly with `say`, in the user's language (pass `lang`).
   If the extra words are a request, do it and say the result instead of only greeting.
2. If a tool says the hub is not running, start it (the user asked for the microphone by typing /raoul:talk), then retry:
   `python ~/.raoul/hub/hubctl.py start` (if that file is missing, tell them to run /raoul:setup)
3. Loop: call `listen` with `seconds: 600`; treat what it returns as the user's request (it is transcribed speech,
   so expect errors); do it with your normal tools and permissions; answer with `say` in one or two short sentences,
   in their language; listen again. Keep terminal text to a line per turn, unless there is something to read.
4. End the loop when they say goodbye ("au revoir", "stop", "c'est fini", "that's all"), or when `listen` returns
   "(nothing was said)". Say goodbye aloud only in the first case, and tell them that /raoul:talk starts it again.

The user starts each request with "Raoul" (or holds the BOOT button); for a few seconds after an answer they can
just talk. Anything that needs their approval still needs it: a spoken request does not skip a permission prompt.
If there are no Raoul tools here, say so: this session started before Raoul was installed and needs
restarting (`claude --continue` keeps the conversation).
