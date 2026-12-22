# Whiteboard (draft spec)

A scrollable card the hub composes and the touch board (FNK, Core2) draws: the visual half of an answer.
Raoul says one or two sentences; the whiteboard carries the detail (a table of times, a recipe, a list).
The hub decides *what* matters and *how* to lay it out; the board only draws. No maps, no GIFs in v1.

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
| 8 | `image` | slot, w, h, caption? | w ≤ 300, h ≤ 160, RGB565 |
| 9 | `chips` | labels ×≤4 | display only in v1 (see Later) |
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
chips    : n:u8 label:str*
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
- Image blocks from the model are dropped: images come only from the hub itself.
- Card ids: 1..32767 kept as given; a text id becomes a stable number in that range; no id gets 0x8000..0xFFFF, so it
  never replaces a card by chance.
- Tone byte: 0..5 = normal dim accent ok warn bad; 0x10+n = session colour n (1..6, the swarm's hues).
- The card's own title is `card.header`; `card.title()` adds a title block.
- Wrap rule for the firmware: 296 / 270 / 256 px for text / list items / steps, measured with the 14 px font,
  18 px line pitch. A table whose widths are all zero has equal columns; a zero among others shares the remaining percent.
- Board must skip unknown blocks by their length and ignore extra bytes at the end of a known block.
- Preview: `hubctl.py board preview recipe|transit|notes [out.png]` works offline.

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

## The `board` tool (what the brain sees)

```
board(title, blocks[], id?)                                  hub/mcp_server.py, BOARD_DESCRIPTION
  title   the card's name (header bar, history list)
  id      integer or word; the same id as an earlier card replaces it (refreshed bus times)
  blocks  at most 40, each {type, ...}, the fields of Card.from_json:
          title {text, icon?}   text {text, tone?}   heading {text}   kv {rows: [[key, value]]}
          list {items, numbered?}   steps {items}   table {head, rows, hi?, widths?}   chips {labels}
          divider {}   space {px}          tone: normal dim accent ok warn bad      (no image block)
```

The description tells the model: a 320 px wide small touch screen, the visual half of an answer; say the short answer
aloud (with `say`, or the brain's spoken reply) and never read the card out; use it for what is read or compared
(most answers: facts, figures, timetables, lists, steps, recipes, weather, news), skipped only for greetings, yes/no, one-fact answers and confirmations; begin with a title block; `hi`
highlights a table row (the next departure); the limits (40 blocks, tables 2..4 columns and 12 rows, lists 20 items,
steps 12, kv 8 rows, chips 4, short strings, plain ASCII / Latin-1 text, no emoji). Its worked example, also a test
(it must make a card with no notes):

```json
{"title":"Next buses","id":"bus12","blocks":[{"type":"title","text":"Line 12 to Harbour"},
 {"type":"text","text":"From Maple Street, stop B","tone":"dim"},
 {"type":"table","head":["Leaves","In","To"],"rows":[["14:32","4 min","Harbour"],["14:47","19 min","Harbour"],
  ["15:02","34 min","Old Mill"]],"hi":0}]}
```

The call is `POST /board {"card": {...}}` with the hub's token, like `/say` and `/show`. The hub validates against the
same limits (clamps strings, drops unknown block types, trims rows) and the tool answers `shown`, or
`shown (trimmed: ...)` with the hub's notes, so the model learns the limits from its own mistakes. A hub whose board has
no touch screen answers 400 and the tool says "this Raoul has no whiteboard screen; say the answer instead". The hub
answers once the `W` frame is sent; pictures follow from a thread, and stop if a card with the same id replaces it.
A card interrupts nothing in the hub: a conversation, the face and the mic go on.

Only the touch board's brain (`RAOUL_BOARD=core2`) is allowed `mcp__raoul__board` and told when to use it; the other
one has it denied. The tool gives the model nothing to run, fetch or open: no URL and no file path in the schema, image
blocks from the model are dropped, an `icon` that is not a plain symbol name is left out, and every string is clamped.
Images arrive as hub-side files or generated charts only; never a URL the model supplies (no fetching on its say-so).

## Toolbox API (`hub/whiteboard.py`)

```python
card = Card("Bus 42 to Gare", id=7)
card.text("From Rue Victor Hugo, stop A", tone="dim")
card.table(["Leaves", "In", "To"], rows, hi=0)
card.chips(["Remind me"])
frame = card.encode()          # bytes for the 'W' frame (raises or trims on limit breach, reports both)
card.preview("card.png")       # PIL render of the same blocks: used for tests and for judging layouts without a board
Card.from_json(tool_args)      # what the MCP endpoint calls
Card.decode(frame)             # tests: encode -> decode round trip
```

## Build order

1. `whiteboard.py`: model, limits, encoder/decoder, preview, tests (no board needed).
2. Firmware `board.h`: decoder + renderer + scroll + history, `hubctl.py board demo` pushes sample cards.
3. `board` MCP tool, endpoint, brain prompt/allow-list, spoken summary flow.
4. Launcher "Board" icon, unseen dot, French/English strings.
5. Real-board screenshots of recipe, transit, directions-without-map cards; memory/heap check with 5 cards in history.

## Later (not v1)

Tappable chips that send a command back (`E "board act <card> <n>"`: start timer, snooze, open in Home), maps and
GIF frames, per-block live refresh, card text-to-speech on demand ("read it to me").
