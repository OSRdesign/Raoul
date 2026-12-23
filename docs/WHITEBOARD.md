# Whiteboard (draft spec)

Captures from the board: [docs/FNK0104B.md](FNK0104B.md).

A scrollable card the hub composes and the touch board (FNK, Core2) draws: the visual half of an answer.
Raoul says one or two sentences; the whiteboard carries the detail (a table of times, a recipe, a list).
The hub decides *what* matters and *how* to lay it out; the board only draws. No maps, no animation in v1 (a GIF
shows its first frame).

## Pieces

```
brain (LLM) --MCP tool "board"--> hub/mcp_server.py --HTTP /board--> hub/whiteboard.py --frames--> board
                                                                      (validate, clamp, encode)   (render, scroll, history)
```

| Piece | Where | Job |
|---|---|---|
| `board` tool | `hub/mcp_server.py` (+ allowed in `brain.py`) | JSON blocks in, the brain never sees bytes. Description carries the hardware limits. |
| Toolbox | `hub/whiteboard.py` | `Card` builder, validation and clamping, binary encoder, PIL preview renderer. |
| Frames | `hub.py` ↔ `main.cpp` | `W` card, `w` image chunk (hub→board); `E` "board ..." commands (board→hub). |
| Renderer | `firmware_core2/src/board.h` | LVGL flow layout, lazy blocks, scrolling, history ring, launcher "Board" app. |
| Reference check | `hub/test_logic.py` | Encode → decode round trip, limits, golden PIL renders (`hubctl.py board demo`). |

## Blocks

Order on screen = order in the card. All are full width (the board owns margins), 320 px wide screen.

| id | Block | Fields | Notes |
|---|---|---|---|
| 1 | `title` | text, icon? | 24 px, one line, ellipsis |
| 2 | `text` | text, tone? (`normal` `dim` `accent` `ok` `warn` `bad`) | wraps, 14 px |
| 3 | `heading` | text | 16 px accent, section label |
| 4 | `kv` | rows: [key, value] ×≤8 | card with right-aligned values |
| 5 | `list` | items ×≤20, numbered? | bullets or 1. 2. 3. |
| 6 | `steps` | items ×≤12 | each step in its own card, numbered disc |
| 7 | `table` | head[2..4], rows ×≤12, hi? (row index), widths? | first column may be highlighted row (next departure) |
| 8 | `image` | slot, w, h, caption? | w ≤ 300, h ≤ 160, RGB565; always pixels the hub made or fetched and decoded |
| 9 | `chips` | labels ×≤4 (≤24 characters), each with an act? | a chip with an act is tappable ("Tappable chips" below) |
| 10 | `divider` | - | 1 px line |
| 11 | `space` | px (4..48) | |

Semantic colours, never RGB: `normal dim accent ok warn bad` plus session colours 1..6 (same palette as the swarm). The
board maps them, so a theme change touches one table. Fonts are roles (title / body / heading), not pixel sizes.

Icons: `icon` is a name from the board's built-in symbols or `/raoul/icons` on the SD card (same as the Weather scene);
unknown = omitted, never an error.

## Wire format (RWB1, binary, little endian)

A card is one frame `W` (type byte `W`, then the usual `A5 5A type len` header). Text is UTF-8. Strings are `u8 len` + bytes
(`u16` for `text` bodies). The whole card must fit **16 KB**; the hub refuses or trims beyond that.

```
card   := 'R' 'B' ver:u8(=1) flags:u8 id:u16 nblocks:u8 title:str  block*
block  := type:u8  len:u16  payload                 (len lets an old board skip a block type it does not know)
title  : u8 len + bytes   (shown in the header bar and the history list)

title    : text:str16 icon:str
text     : tone:u8 text:str16
heading  : text:str
kv       : n:u8 (key:str value:str)*
list     : flags:u8(bit0 numbered) n:u8 item:str16*
steps    : n:u8 item:str16*
table    : ncols:u8 nrows:u8 hi:u8(255 none) widths:u8*ncols(percent, 0 = equal) head:str*ncols cell:str*(ncols*nrows)
image    : slot:u8 w:u16 h:u16 caption:str
chips    : n:u8 label:str*n [act:u8*n]   (the acts only when a chip has one: an older board reads the labels only)
divider  : (empty)
space    : px:u8
```

Images travel separately so text appears at once: `w` frame = `id:u16 slot:u8 total:u32 offset:u32 bytes...` (≤ 4 KB per
chunk, hub paces them). Pixels are RGB565, optionally deflate-compressed (flag in the block, ESP32 ROM `tinfl`; to be
confirmed in the first spike, else raw). The board keeps the image in PSRAM and shows a placeholder until it is whole.

Why not JSON: parse cost and a copy of the whole tree in RAM. The binary stream is walked once, block by block, and a
block's widget is only built when it scrolls near the screen. Why not a generic layout language: the LLM must choose, not
position; fewer degrees of freedom means every card looks like it belongs.

## Settled while building the toolbox (hub/whiteboard.py)

- Pixels are RGB565 **big endian** (the board's LVGL is built with `LV_COLOR_16_SWAP 1`, same as the `G` frame).
  Image slots are numbered 0..2; `total` in a `w` chunk is the image's full byte count; a `w` payload with its 11-byte
  header is at most 4096 bytes. Deflate is reserved as bit 0 of the card `flags` byte, always 0 for now.
- The model never supplies pixels, a size or a slot. Its `image {url}` and `photo` blocks are *pending* in the card
  (`Card.pending`), with no pixels, until `/board` resolves them (`Card.resolve`): fetched and decoded by
  `hub/webimage.py`, or the camera's latest photo. `encode()` drops any still pending, with a note, so nothing
  reaches the board that the hub has not fetched and decoded itself. A `chart` is drawn at once (`hub/charts.py`).
- Card ids: 1..32767 kept as given; a text id becomes a stable number in that range; no id gets 0x8000..0xFFFF, so it
  never replaces a card by chance.
- Tone byte: 0..5 = normal dim accent ok warn bad; 0x10+n = session colour n (1..6, the swarm's hues).
- The card's own title is `card.header`; `card.title()` adds a title block.
- Wrap rule for the firmware: 296 / 270 / 256 px for text / list items / steps, measured with the 14 px font,
  18 px line pitch. A table whose widths are all zero has equal columns; a zero among others shares the remaining percent.
- Board must skip unknown blocks by their length and ignore extra bytes at the end of a known block.
- Preview: `hubctl.py board preview recipe|transit|notes|chips [out.png]` works offline.

## Board behaviour

- **Open:** a new card slides up over the current page (not over the ring or an alarm). Swipe down from the top, Back
  (right swipe from the left edge) or the close chevron closes it. The face and the mic keep running underneath.
- **Scroll:** vertical drag with the same gliding feel as the wheels; scrollbar on the right; header shows `n / total`
  or the card kind.
- **History:** last 5 cards in a PSRAM ring (docs and images, RAM only, lost on reboot, never depends on the SD card).
  A `Board` icon on the launcher opens the list; a dot on the icon says an unseen card is waiting.
- **Memory budget:** one card doc ≤ 16 KB; ≤ 3 images, each ≤ 300×160×2 = 96 KB (PSRAM); widgets for roughly one
  screen above and below the viewport; the ring is capped at about 1 MB of PSRAM in total (oldest evicted first).
- **Replace vs add:** a card with the same `id` as the live one replaces it in place (live data such as bus times), any
  other id is a new card.
- **Language:** all text comes from the hub; the board adds only "Board" and the empty-history line (bilingual like the rest).

## Tappable chips

A chip is a label, or `{label, act}` from the brain. The act is one of a closed list, checked by the hub
(`whiteboard.chip_act`); anything else makes a chip that only shows, with a note naming the acts:

| Act | Done by | What a tap does |
|---|---|---|
| `timer:MINUTES` (1..120) | hub, then board | a timer on the Clock app, named after the card's title |
| `alarm:HH:MM` | hub, then board | a one-off alarm on the Clock app (one already set once at that time is switched on) |
| `pomodoro` | hub, then board | the pomodoro's focus starts (from idle, or after a break) |
| `ask:WORDS` (≤80 characters) | hub | the words go to his own brain (`home`) as if the user said them; it answers, maybe with a card |
| `open:home\|notes\|weather\|clock\|settings` | board | the card closes and that app opens (weather: the hub's forecast, as the launcher's icon) |
| `close` | board | the card closes |

On the wire each chip's act is one byte after the labels: 0 none, 1 the hub's, 2 close, 3..7 open home, notes,
weather, clock, settings. A byte the board does not know only shows. The board never gets the words of the hub's acts:
on a tap it sends `E "chip <card id> <n>"` (n counts the card's chips from 0, across its chips blocks) and the hub looks
the act up among the last 5 cards it sent (by id, in memory; the same id: the newer card's acts). An unknown card or
chip, a chip the board does itself, or anything else is ignored, with one line in the hub's log.

For a timer, an alarm or a pomodoro the hub answers with a `k` frame, text, tab separated:
`what \t arg \t name \t card \t chip` (`timer \t 10 \t Pasta \t 31 \t 0`, `alarm \t 07:30 ...`, `pomodoro \t \t ...`).
The board does it as the Clock app's own buttons would (`clockCommand` in `clock.h`), within the same limits (3 timers,
8 alarms), so it rings, snoozes and shows like any other; the name is the card's title cut to 11 bytes on a word. The
chip then shows a tick for 1.5 s, or a cross if the Clock could not. Board timers live in RAM: a reboot loses them, as
it does those set by hand. Nothing is said, except the brain's answer to an `ask`. With no brain session, or one not
listening, an `ask` says so, as a spoken question would.

On the board a chip with an act is lit (`tap` fill, a little brighter than a plain chip's) and pressed for 200 ms under
a tap. A tap counts on the chip or within 4 px of it (half the gap between two chips), only while the card stands
still: one that stops it gliding does only that; none while it slides or is pulled, none in its first half second up
(a tap meant for the page underneath), and none within 400 ms of the last chip tapped (the hub keeps the same gap).
A finger that moves past 10 px drags the card and taps nothing.

## The `board` tool (what the brain sees)

```
board(title, blocks[], id?)                                  hub/mcp_server.py, BOARD_DESCRIPTION
  title   the card's name (header bar, history list)
  id      integer or word; the same id as an earlier card replaces it (refreshed bus times)
  blocks  at most 40, each {type, ...}, the fields of Card.from_json:
          title {text, icon?}   text {text, tone?}   heading {text}   kv {rows: [[key, value]]}
          list {items, numbered?}   steps {items}   table {head, rows, hi?, widths?}
          chips {labels: [label or {label, act}]}       act: timer:MINUTES alarm:HH:MM pomodoro ask:WORDS
                                                             open:home|notes|weather|clock|settings close
          divider {}   space {px}          tone: normal dim accent ok warn bad
          image {url, caption?}   chart {kind bar|line, labels, values, title?, unit?}   photo {caption?}
          chart {quote: {kind crypto|stock, symbol, range 1w|1m|3m|6m|1y, currency usd|eur}, kind?, title?}
```

Pictures, at most 3 per card, counted as asked (one that then fails to load still counts; each one is an ordinary
`image` block on the wire):

- `image`: a direct https link to a JPEG, PNG, WebP or GIF file. The hub fetches it (below), decodes it, turns it
  upright (EXIF), lays transparency on the card background, fits it in 300x160 (enlarged at most 2x).
- `chart`: a bar or line chart of up to 12 numbers drawn by the hub with Pillow, 300x120, in the board's colours
  (card panel, lavender marks, dim axis text, Montserrat Medium), nice axis steps, the values on the marks when there
  are at most 6, large numbers as 12k / 2.1M. Labels go through `board_text()`; a value that is not a number becomes
  0, one not finite or beyond ±1e12 is clamped; each is noted. Its title is the caption.
- `chart` with a `quote` (instead of labels and values): a price history the hub fetches itself (`hub/market.py`,
  "Market charts" below) and draws, a line unless `kind` is `bar`: up to 40 points, no dots, the axis on the prices'
  own range (not from zero), four dates under it, the low, high and last values on it, the symbol, range and
  currency at the top left and the change in percent at the top right (ok up, bad down). As bars: 12 points from
  zero. The tool's answer carries the figures to speak: `shown; chart BTC 3m: 61,200 -> 67,900 (+11.0%), low
  58,400, high 70,100, currency USD`; on failure `chart not shown: <why>`.
- `photo`: the latest photo `see` saved (`hub/shots`, shared by both hubs of a checkout), else the note "no photo yet".

A picture that cannot be had is left out and the rest of the card goes on; the tool's answer names the reason in
plain words ("image not shown: not a public https address", "too big", "not an image", "timed out", ...), first
among the notes, so the model can try another link or go on without it.

The description tells the model: a 320 px wide small touch screen, the visual half of an answer; say the short answer
aloud (with `say`, or the brain's spoken reply) and never read the card out; use it for what is read or compared
(most answers: facts, figures, timetables, lists, steps, recipes, weather, news), skipped only for greetings, yes/no, one-fact answers and confirmations; begin with a title block; `hi`
highlights a table row (the next departure); the limits (40 blocks, tables 2..4 columns and 12 rows, lists 20 items,
steps 12, kv 8 rows, chips 4 with labels of 24 characters, short strings, plain ASCII / Latin-1 text, no emoji); what
a chip's act can be, with `{"type":"chips","labels":[{"label":"Timer 10 min","act":"timer:10"}]}` as its example
(a test makes a card of it: one act, no notes). Its worked example, also a test
(it must make a card with no notes):

```json
{"title":"Next buses","id":"bus12","blocks":[{"type":"title","text":"Line 12 to Harbour"},
 {"type":"text","text":"From Maple Street, stop B","tone":"dim"},
 {"type":"table","head":["Leaves","In","To"],"rows":[["14:32","4 min","Harbour"],["14:47","19 min","Harbour"],
  ["15:02","34 min","Old Mill"]],"hi":0}]}
```

The call is `POST /board {"card": {...}}` with the hub's token, like `/say` and `/show`. The hub first fetches the
card's web pictures, all at once, within one deadline of about 8 s (the card needs their sizes), so this answer may
take that long; the tool waits 30 s. The hub validates against the
same limits (clamps strings, drops unknown block types, trims rows) and the tool answers `shown`, or
`shown (trimmed: ...)` with the hub's notes, so the model learns the limits from its own mistakes. A hub whose board has
no touch screen answers 400 and the tool says "this Raoul has no whiteboard screen; say the answer instead". The hub
answers once the `W` frame is sent; pictures follow from a thread, and stop if a card with the same id replaces it.
A card interrupts nothing in the hub: a conversation, the face and the mic go on.

Only the touch board's brain (`RAOUL_BOARD=core2`) is allowed `mcp__raoul__board` and told when to use it; the other
one has it denied. The tool gives the model nothing to run or open: no file path in the schema, no pixels, sizes or
slots, an `icon` that is not a plain symbol name is left out, and every string is clamped. The one thing it can make
the hub fetch is a picture link, under the guards below.

## Image fetching: threat model and guards

Anyone within earshot can talk to the brain, and the brain reads the web, so a picture link is attacker-controlled
input. What it could be used for: make the hub reach something on the local network or the machine itself (router
pages, Home Assistant, cloud metadata at 169.254.169.254, the hub's own port) and show or probe it (SSRF); exhaust
memory or CPU with a huge or crafted file; leak something about the household in the request; reach a different host
than the one checked (DNS rebinding, redirects). The guards, all in `hub/webimage.py` and each one tested in
`hub/test_webimage.py` with a fake network (no test touches the internet):

- **The link:** `https` only (http, file, data, ftp, anything else refused), port 443 only, no `user:pass@`, no
  whitespace, control characters or backslashes, at most 2048 characters. The host must be a plain DNS name: an IP
  literal and number forms such as `0x7f.1` or `2130706433` are refused, so are `localhost` and local suffixes
  (`.local`, `.lan`, `.internal`, `.home.arpa`...).
- **Every address public:** the hub resolves the name itself; if ANY address is not globally routable the link is
  refused (no picking the good one). Not routable: `ipaddress` `is_global` false, or loopback, private, link-local
  (169.254/16 with the metadata address, fe80::/10), CGNAT 100.64/10, multicast, reserved, unspecified, site-local,
  unique-local fc00::/7, `::/8` (IPv4-mapped and -compatible, `::1`), NAT64, 6to4, Teredo, the documentation and
  benchmark ranges. The explicit list matters: Python 3.12 still calls `::7f00:1`, `64:ff9b::7f00:1` and `fec0::1`
  global.
- **Pinned connection:** the TCP connection goes to the vetted address itself, never through a second lookup (no DNS
  rebinding), and no proxy. TLS uses the original name for SNI and for the certificate check (`ssl.create_default_context`:
  CERT_REQUIRED, check_hostname, system CAs, TLS 1.2 at least; never turned off); the Host header is the name.
- **Redirects** by hand, at most 3, each new link checked from scratch with all the rules above; a loop is refused.
- **The request:** a fixed `User-Agent: RaoulWhiteboard/1.0`, `Accept` for the four image types,
  `Accept-Encoding: identity`; no cookies, no credentials, nothing about the machine or the user.
- **Time and size:** one deadline for all the pictures of a card (about 8 s), each fetched in its own thread; a
  watchdog shuts the socket at the deadline whatever the server does (a trickle of bytes, a stalled handshake), and
  each read waits at most until then. The body is streamed and refused past 3 MB (also when Content-Length says so).
- **Really an image:** Content-Type must be image/jpeg, png, webp or gif, AND the bytes must decode with Pillow,
  restricted to those four formats. The size is read from the header and refused above 20 megapixels before anything
  is decoded (Pillow's own `MAX_IMAGE_PIXELS` is lowered to the same figure as a second line); a JPEG is decoded
  reduced (`draft`); only the first frame of an animation is decoded.
- **Nothing kept:** the download never touches the disk; the log names only the host, never the path or query.

What it does not defend: a public site the model picks can still show any picture (the board shows what was asked
for, from the open web); the fetch reveals the household's public IP address to that site, as any browser would.

## Market charts (`hub/market.py`)

The model gives no link: only `{kind, symbol, range, currency}`. Guards, each tested in `hub/test_market.py` with a
fake network:

- **Fixed hosts:** `api.coingecko.com` (crypto: `/api/v3/search?query=` maps a ticker or name to a coin id, cached in
  memory, the best-known coins in a table; then `/api/v3/coins/{id}/market_chart?vs_currency=&days=`) and
  `stooq.com` (stocks and indices: `/q/d/l/?s=&d1=&d2=&i=d`, a daily CSV). Nothing else is ever asked.
- **The symbol:** ASCII letters, digits, `.` `-` and a leading `^`, at most 12, no `..`; it only ever goes
  %-encoded into the query string. The one path part that varies, the coin id, comes from CoinGecko's own answer
  and must be `[a-z0-9-]`. Stooq symbols: no dot means US (`AAPL` -> `aapl.us`), `.PA` -> `.fr`, `.L` -> `.uk`,
  `.DE`/`.F` -> `.de`, `.T` -> `.jp`, `.HK` -> `.hk`, a one-letter class `BRK.B` -> `brk-b.us`, `^GSPC` -> `^spx`.
- **Transport:** webimage's (every address public, pinned connection, TLS verified, fixed User-Agent, no cookies, no
  proxy); a redirect only to the same host; the card's one 8 s deadline, fetched side by side with its pictures;
  at most 1 MB. The same quote within 5 minutes is not asked again.
- **Ranges:** 1w 1m 3m 6m 1y = 7, 30, 90, 180, 365 days (CoinGecko `days`; Stooq: the last N calendar days).
- **Failures in plain words:** "no price data for that symbol", "the price service did not answer (in time)",
  "the price service is busy (rate limited)" (HTTP 429, or Stooq's daily hits limit), "the price service refused
  the request" (a web page instead of data: in December 2026 Stooq answers scripts with a JavaScript browser check,
  so stock charts fail until another source is chosen; crypto works).

## Board trigger counter (`hub/boardstats.py`)

How often the touch board's brain puts an answer on the board. A turn begins when the hub routes something said to
his own brain (`home`), counts the words of its spoken reply (`/say`) and whether it called `board` (and how many
pictures it asked for), and ends when the brain posts `/answered`, at the next turn, or after 5 minutes of quiet.
Kept: the last 200 turns in memory and in `hub/board-stats.json` (gitignored), plus totals. A record is only
`{t, len: 0-8 | 9-20 | 21+ words, board, pics}`: never what was said or shown. `GET /stats/board` (token) gives
totals, the rate over the last 50 turns and by length; `hubctl.py board stats [--core2]` prints it as a table.

## Toolbox API (`hub/whiteboard.py`)

```python
card = Card("Bus 42 to Gare", id=7)
card.text("From Rue Victor Hugo, stop A", tone="dim")
card.table(["Leaves", "In", "To"], rows, hi=0)
card.chips(["Later", {"label": "Timer 10 min", "act": "timer:10"}])   # chip_act() checks each act
card.chip_acts()               # every chip's act in order, None for one that only shows (the hub keeps them)
frame = card.encode()          # bytes for the 'W' frame (raises or trims on limit breach, reports both)
card.preview("card.png")       # PIL render of the same blocks: used for tests and for judging layouts without a board
card.chart("bar", labels, values, "Rain per month", "mm")   # drawn by charts.py into an image block
Card.from_json(tool_args)      # what the MCP endpoint calls; image/photo blocks come out pending
card.waiting(), card.resolve(block, pil_image_or_None, reason)   # /board fills them (webimage.fetch_all)
Card.decode(frame)             # tests: encode -> decode round trip
```

## Build order

1. `whiteboard.py`: model, limits, encoder/decoder, preview, tests (no board needed).
2. Firmware `board.h`: decoder + renderer + scroll + history, `hubctl.py board demo` pushes sample cards.
3. `board` MCP tool, endpoint, brain prompt/allow-list, spoken summary flow.
4. Launcher "Board" icon, unseen dot, French/English strings.
5. Real-board screenshots of recipe, transit, directions-without-map cards; memory/heap check with 5 cards in history.

## Later (not v1)

Maps and GIF frames, per-block live refresh, card text-to-speech on demand ("read it to me").
