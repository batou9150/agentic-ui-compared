# MCP Apps vs A2UI: a measured comparison

*Snapshot of 2026-10-04, dependencies refreshed on 2026-11-06, A2UI side
moved to the released A2UI 1.0 spec on 2026-11-14, with Scripted and Live
measurements, the S5 recording and the GIFs redone that day. A2UI inside MCP
Apps built and tried on 2026-11-29. MCP Apps spec
`2026-01-26` (stable) with `@modelcontextprotocol/ext-apps` 2.0.3 and `mcp`
2.3.0 (Python). A2UI spec 1.0 with `a2ui-agent-sdk` 0.10.0, `@a2ui/lit` 0.15.0 and `google-adk` 2.13.0.
Exact pins in [docs/VERSIONS.md](docs/VERSIONS.md).*

The same weather app was built twice on a shared domain package (`core/`), then
both versions were run side by side with identical inputs in a test harness.
This page reports what was measured and what was observed. It does not pick a
winner: the two approaches answer different questions.

## In one minute

- **MCP Apps ships code, A2UI ships a description.** An MCP App view is a
  full HTML application sent by the server and run in a sandboxed iframe; an
  A2UI surface is a few KB of JSON rendered by components the client already
  has.
- **The network cost follows.** Per scenario, MCP Apps moved 237 to 421 KB
  (the self-contained views, about 61 KB each once gzipped) against 3 to
  10 KB for A2UI. The A2UI rendering code (952 KB raw, 281 KB gzip) is part
  of the client app instead, loaded once.
- **Layout ownership differs.** In MCP Apps the developer owns every pixel of
  the view and the host owns the frame around it; in A2UI the client owns
  the look and either the developer (designed surfaces) or the LLM (composed
  surfaces) owns the layout, within the client's catalog.
- **Off-script requests (S5) are where they split.** The MCP App can only
  repeat the single-city chart it was built with (a host may fill the gap
  with its own UI: Claude Desktop drew the two-city chart natively, see
  Findings); the A2UI agent can compose
  a new two-city chart, at the price of a large schema in every prompt
  (about 9 K input tokens per LLM call in Live mode, against under 1 K on
  the MCP side), a slow composition (30 to 50 s for the S5 chart with
  Gemini) and output that has to be validated (it failed validation once in
  2 of 3 runs on 2026-10-05, in none of 6 on 2026-11-06 nor of 6 on
  2026-11-14), and checked for correctness.
- **Interactivity costs about the same.** A click in either UI is one round
  trip to the backend with no LLM call; MCP Apps adds a few local
  host-to-view messages, A2UI can update data without touching the layout.
- **AG-UI is a transport, measured as one.** The same A2UI agent run over
  AG-UI, with its conventions and middleware, renders the same pixels but
  moves 2 to 4 times the bytes, adds a Node hop and, because a click becomes
  a model turn, costs two LLM calls and about 22 to 25 K input tokens per
  click.
  Until `@ag-ui/a2ui-middleware` 0.0.16, clicks also needed a shim to reach
  an ADK model at all.
- **A2UI 1.0 shaves a little, not a lot.** A new surface is now one
  `createSurface` carrying its layout and data instead of three messages:
  0.1 to 0.3 KB less per scenario (2 to 7%), no measurable render-time
  difference. The upgrade cost more elsewhere: no heading variants on `Text`
  any more, a larger renderer (+21% raw) and prompt (+10% characters, +5%
  input tokens per scenario in Live mode), and a stale peer
  range in `@a2ui/markdown-it` that silently broke rendering.
- **They also stack, at a price.** An MCP App whose view is the A2UI
  renderer was built and tried here: the host's model composed the S5 chart
  inside the MCP App (3 runs of 3), but the view weighs 1.1 MB and the
  catalog schema in `compose_ui` costs about 15 K input tokens on every LLM
  call. See
  [A2UI inside MCP Apps](#a2ui-inside-mcp-apps-stacking-instead-of-choosing).

## Side by side

All recordings come from the comparison UI in Scripted mode (no LLM, recorded
Open-Meteo data), MCP Apps on the left, A2UI on the right, protocol inspector
open. Reproduce with `make gifs`.

**S1: current weather card.** One tool call, one designed card on each side.
Left: the host reads the `ui://` view and passes it the result. Right: the
agent sends one A2UI 1.0 `createSurface` carrying the layout and the data.

![S1 side by side](docs/media/S1.gif)

**S2: ambiguous city, the click flows back.** Left: the view calls
`tools/call` through the host, then `ui/update-model-context`. Right: an A2UI
`action` goes to the agent, which replaces the picker in place.

![S2 side by side](docs/media/S2.gif)

**S3: forecast chart with in-UI controls.** Both re-query on "16 days" and
"°F" without a chat message. Right: the reply is a single `updateDataModel`.

![S3 side by side](docs/media/S3.gif)

**S4: world clock.** Clocks tick in the browser on both sides; the round-trip
counters do not move.

![S4 side by side](docs/media/S4.gif)

**S5: off-script ("Compare Paris and Tokyo over the next 7 days on one
chart").** Left: two separate single-city charts, the only view available.
Right: one composed chart. In Scripted mode the right side replays the
layout Gemini composed in a Live run (`scenarios/recorded/S5-a2ui-compose.json`,
validated against the catalog on replay; see the Live results below). Its
layout is Gemini's, unchanged; its numbers were swapped for the fixture data
the left side uses (`scripts/record_s5.py --rebind`), so both sides show the
same forecasts. Look at the Tokyo lines: Tokyo's days start one day later
than Paris's, so under the shared day labels they are shifted by a day
compared with the Tokyo chart on the left. That is the pitfall described in
the S5 finding below, kept on purpose.

![S5 side by side](docs/media/S5.gif)

## Comparison matrix

| | MCP Apps | A2UI |
|---|---|---|
| What the server sends | A `ui://` HTML resource (view code) + tool results (data) | Declarative JSON messages: components + data |
| Who renders | The view itself, in a sandboxed iframe of the host | The client, with its own component catalog |
| Rendering code lives | On the server, shipped per view, per session | In the client app, shipped once |
| Security boundary | Iframe sandbox on a separate origin + CSP from `_meta.ui.csp` | No code crosses: only catalog components can appear |
| Look and feel | View's CSS, adapted with host CSS variables | Client's CSS variables only (1.0 removed the agent's theme hints) |
| Layout owner | View developer | Surface developer, or the LLM for composed surfaces |
| Off-script request | Text, the closest designed view, or the host's own UI if it has one | The LLM composes a new surface from the catalog |
| Custom widgets (chart, clock) | Any library inside the view | Add them to a custom catalog, on agent and client |
| User action path | View -> host -> `tools/call` -> server | Client -> A2A message (`action`) -> agent |
| Client-side state (ticking clock) | Plain JS in the view | A custom component in the catalog |
| Telling the model what happened | `ui/update-model-context` | Up to the agent (here: a note for the next turn) |
| Graceful degradation | Text `content` for hosts without MCP Apps | Text parts when the client does not activate the extension |
| Who brings the LLM | The host (Claude, ChatGPT, VS Code, ...) | The agent (here: ADK + Gemini) |

## Measurements

Method: Scripted mode, local machine, both backends on localhost, 10 runs per
scenario after one warm-up, medians reported. *Network* counts JSON bodies
between the UI and its backend (not HTTP headers or SSE framing, same rule on
both sides). *UI payload* is the part of it that describes UI: `ui://` HTML
plus `structuredContent` for MCP Apps, A2UI messages for A2UI. *Round trips*
are HTTP requests after connection setup. *First render* runs from sending the
prompt to the requested information being painted, measured the same way on
both sides (data applied, then two animation frames). Lines of code exclude
blank and comment-only lines, generated files and the shared `core/`.

<!-- measurements:start -->
Measured on 2026-11-14 (scripted mode, median of 10 runs after one warm-up; Darwin arm64, Node v25.4.0, Python 3.14.8). Reproduce with `make measure`.

**UI code size** (lines of code, blank and comment-only lines excluded; core/ is shared and not counted)

| Side | Role | LOC |
|---|---|---|
| MCP Apps | UI (ui:// views, TS + CSS + HTML) | 679 |
| MCP Apps | Server (tools, resources, transport) | 215 |
| **MCP Apps** | **total** | **894** |
| A2UI | UI (surface builders, catalog: Python + TS custom components) | 591 |
| A2UI | Agent (tools, prompt, executor, A2A server) | 641 |
| A2UI | Client app (A2A connection, chat shell, Markdown for Text) | 333 |
| **A2UI** | **total** | **1565** |
| A2UI over AG-UI (added to the A2UI side, same agent and renderer) | Agent (AG-UI endpoint, tool envelopes, run tracking, replay model) | 259 |
| A2UI over AG-UI (added to the A2UI side, same agent and renderer) | Client (AG-UI connection) | 137 |
| A2UI over AG-UI (added to the A2UI side, same agent and renderer) | Relay (Node hop running @ag-ui/a2ui-middleware) | 73 |
| **A2UI over AG-UI (added to the A2UI side, same agent and renderer)** | **total** | **469** |
| Harness only (not product code) | Minimal MCP Apps host (what a real host provides) | 411 |
| **Harness only (not product code)** | **total** | **411** |

**Artifacts**

| Artifact | Raw | Gzip |
|---|---|---|
| MCP Apps view `current.html` (self-contained, sent per session) | 234.5 KB | 60.9 KB |
| MCP Apps view `forecast.html` (self-contained, sent per session) | 402.4 KB | 118.2 KB |
| MCP Apps view `world-clock.html` (self-contained, sent per session) | 234.1 KB | 60.8 KB |
| A2UI client bundle (renderer + catalog + A2A client, loaded once) | 952.0 KB | 281.0 KB |
| AG-UI client add-on (AG-UI connection + @ag-ui/client, on top of the A2UI client) | 384.6 KB | 86.1 KB |
| A2UI system prompt with the catalog schema (Live mode, every LLM call) | 31,363 chars | |
| Same, AG-UI variant (compose_ui and UI action rules, no reply-format rules) | 31,106 chars | |

**Per scenario** (network = bytes on the wire between UI and backend, JSON bodies; UI payload = ui:// HTML + view data for MCP Apps, A2UI messages for A2UI; first render = from the prompt to the requested information painted)

| Scenario | Side | Network | UI payload | Round trips | Host-view messages | First render (p10-p90) |
|---|---|---|---|---|---|---|
| S1 | MCP Apps | 237.0 KB | 235.4 KB | 2 | 7 | 58 ms (57-59) |
| S1 | A2UI over A2A | 3.1 KB | 1.8 KB | 1 | 0 | 4 ms (3-4) |
| S1 | A2UI over AG-UI | 6.1 KB | 1.8 KB | 1 | 0 | 19 ms (18-20) |
| S1 | A2UI over A2A, split createSurface | 3.4 KB | 1.9 KB | 1 | 0 | 3 ms (3-4) |
| S2 | MCP Apps | 239.0 KB | 236.8 KB | 3 | 12 | 57 ms (56-64) |
| S2 | A2UI over A2A | 7.3 KB | 4.1 KB | 2 | 0 | 3 ms (3-5) |
| S2 | A2UI over AG-UI | 17.8 KB | 4.1 KB | 2 | 0 | 19 ms (18-23) |
| S2 | A2UI over A2A, split createSurface | 7.4 KB | 4.2 KB | 2 | 0 | 3 ms (3-3) |
| S3 | MCP Apps | 421.3 KB | 416.1 KB | 4 | 15 | 87 ms (86-93) |
| S3 | A2UI over A2A | 9.4 KB | 4.5 KB | 3 | 0 | 4 ms (3-5) |
| S3 | A2UI over AG-UI | 33.6 KB | 4.5 KB | 3 | 0 | 22 ms (21-23) |
| S3 | A2UI over A2A, split createSurface | 9.7 KB | 4.6 KB | 3 | 0 | 4 ms (3-4) |
| S4 | MCP Apps | 238.4 KB | 236.6 KB | 2 | 6 | 71 ms (57-87) |
| S4 | A2UI over A2A | 4.4 KB | 2.8 KB | 1 | 0 | 4 ms (3-12) |
| S4 | A2UI over AG-UI | 8.9 KB | 2.8 KB | 1 | 0 | 20 ms (19-21) |
| S4 | A2UI over A2A, split createSurface | 4.7 KB | 2.9 KB | 1 | 0 | 4 ms (3-4) |
| S5 | MCP Apps | 410.8 KB | 407.8 KB | 3 | 12 | 104 ms (99-110) |
| S5 | A2UI over A2A | 9.0 KB | 1.0 KB | 3 | 0 | 5 ms (4-6) |
| S5 | A2UI over AG-UI | 34.3 KB | 1.0 KB | 3 | 0 | 17 ms (17-17) |
| S5 | A2UI over A2A, split createSurface | 9.0 KB | 1.0 KB | 3 | 0 | 3 ms (2-3) |
<!-- measurements:end -->

How to read them:

- **Bytes.** Most of the MCP Apps payload is the view HTML: about 235 KB
  raw per view, of which the ext-apps App SDK (with zod) is nearly all; the
  app code is a few KB and Chart.js adds about 170 KB to the forecast view.
  Real hosts may serve it compressed (61 KB gzip) and cache or prefetch it
  (the `ui://` URI is known from `tools/list`); this harness caches per
  session only. The A2UI renderer is not free either, it simply lives in the
  client bundle, like a host's own code.
- **First render.** Locally, MCP Apps spends its 60 to 95 ms on creating the
  iframe, loading the sandbox proxy from a second origin, passing the HTML
  over `postMessage` and parsing it. A2UI renders in a few ms because the
  renderer is already loaded. On a real network both add the backend latency;
  MCP Apps also needs `resources/read`, sent in parallel with `tools/call`.
- **Round trips** are equal for clicks: one per action on each side. MCP
  Apps has one more per new view (`resources/read`), not on the critical path.
- **S4 over time** is not equal: the MCP view also refreshes the weather
  through the server every 15 minutes (one more round trip each time), while
  the A2UI side never does (see the spec gaps). The runs measured here are
  shorter than 15 minutes, so the table does not show it.
- **Code size.** A2UI needs more code in this repo because it includes a
  client app (A2A connection, chat), which a real MCP host provides for MCP
  Apps; the 411 lines of the harness's minimal MCP Apps host show what that
  host side costs when you have to build it.

## Findings

### Where it renders (what was actually tested)

- MCP Apps views were tested in the official ext-apps `basic-host` example
  (v2.0.3, built standalone and run with Node instead of Bun) and in this
  repo's minimal host. S1 to S4 worked in both, including the picker click,
  the forecast controls and host dark mode.
- **Claude Desktop (tested on 2026-10-05, through an ngrok tunnel and the
  `mcp-remote` stdio bridge declared in `claude_desktop_config.json`).** S1 to S5 prompts, checked against the server's
  request log:
  - S1, S2, S4: the views rendered inline with the host's fonts and colors
    (host style variables applied). In S2 the picker click reached the server
    as a `tools/call` sent by the view through the host (`place_id`, no LLM
    turn) and the card replaced the picker in place.
  - S3: the forecast view and its chart rendered. The in-view controls (days,
    °C/°F) were not exercised in this session, so they are not claimed.
  - S4: clocks rendered; their per-second ticking and the 15-minute weather
    refresh were not checked over time.
  - S5: see below; Claude drew the two-city chart itself.
  - The host reads each `ui://` resource once per conversation, in parallel
    with the first `tools/call` that needs it, as in this harness.
- Not tested: claude.ai on the web (its connectors reach the server from
  the cloud, not from this machine), ChatGPT, VS Code, Goose and other MCP
  Apps hosts. No compatibility with them is claimed.
- A2UI surfaces were tested with the official Lit renderer (`@a2ui/lit`
  0.15.0) in this repo's client and harness. Not tested: the Angular and
  React renderers, the ADK dev UI (which renders A2UI v0.8, not 1.0).

### Security model

MCP Apps assumes the UI code is untrusted and isolates it: the stable spec
requires a sandbox proxy on a different origin, and the host must enforce a
CSP built from what the resource declares (`connect-src`, `script-src`, ...)
without loosening it. Our views declare nothing, so they get `default-src
'none'` plus inline scripts and styles, no network. The view never touches
the host page, and every tool call it makes goes through the host, which can
refuse it (tool `visibility`). The cost is an extra origin to run, a
postMessage protocol to implement and a 235 KB document per view.

A2UI assumes the UI description is untrusted data and never runs it: the
client only instantiates components from its own catalog, validates messages
against their schemas, and the official renderer sanitizes Markdown with
DOMPurify. There is no iframe and no CSP to manage, but every capability the
agent may use must exist in the client beforehand, and a hostile agent can
still build a convincing fake form out of trusted components.

The harness itself is a local demo, not a hardened host. The `/api/llm`
endpoint that holds the Gemini credentials only answers JSON requests from
the harness origin (capped at 1 MB), so another site open in the browser
cannot spend the quota. The sandbox proxy page is looser than a production
one: it accepts the harness from any localhost port, relays messages to the
view with a `*` target and does not filter what the view sends up.

### Theming and brand consistency

Toggle the theme in the harness: on the left the host pushes its palette
through `ui/notifications/host-context-changed` and standard CSS variables,
and the views (written to use them) take the host's look, including its
purple accent; a view that ignored them would keep its own. On the right the
client's CSS variables restyle every surface, and the agent has no say (v0.9
let it hint a `primaryColor` in `createSurface`; 1.0 removed themes from the
protocol). In short: MCP Apps views look like their author unless
they choose to follow the host; A2UI surfaces always look like the client.

### Who controls layout, and what happens off-script (S5)

With MCP Apps the developer designed three views; when asked for something
else, the host's LLM can only call the closest tool (twice here) or answer in
text. Nothing breaks, nothing new appears from the server either.

In a real host the host may step in. Asked the S5 prompt, Claude Desktop
called `get_forecast` for Tokyo (it already had Paris from an earlier turn),
showed the Tokyo view, then drew a Paris vs Tokyo chart with its own
built-in charting, outside the MCP App. The off-script UI then belongs to the
host: its look, its correctness and its availability depend on the host, not
on the server author. In this harness the minimal host has no such feature,
which is why the left side of S5 shows two single-city charts.

With A2UI the same three layouts are designed surfaces, built by Python code
from tool results, and the LLM is told to compose a surface itself only when
none fits. That works, with caveats measured or observed here: the catalog
schema adds 31 K characters (about 9 K tokens) to every prompt, and
composing the S5 chart took 30 to 50 s with Gemini against about 5 s for
the MCP side's first chart (Live results below); composed JSON must be
validated (the executor validates and retries once, invalid layouts are not
shown; the first attempt was invalid in 2 of 3 runs on 2026-10-05, valid in
all runs on 2026-11-06 and 2026-11-14); and
a valid layout can still be wrong. Open-Meteo returns each city's days from
its own local "today", so a Paris + Tokyo chart sharing one axis can be off
by one day, which schema validation cannot catch.

### Bidirectional events (S3)

Both sides re-query on "16 days" and "°F" without a chat message and without
the LLM. In MCP Apps the view calls `app.callServerTool(...)` and then
`app.updateModelContext(...)`, about 15 lines in the view, and the host
relays both. In A2UI the buttons carry an action whose context is bound to
the data model (`{"@path": "/placeId"}`); the agent answers with a single
`updateDataModel` and the chart, bound to the same paths, redraws: about 10
lines of Python for the action handler, nothing on the client. Two
differences: in the A2UI basic catalog only `Button` emits actions (no
"onChange" for pickers or sliders), and a button cannot show a pressed state
because its variant is static.

### Developer experience

- *MCP Apps*: the Python SDK has the extension built in
  (`mcp.server.apps.Apps`), which made the server side short and validated
  (it refuses a tool linked to a missing resource). The views are ordinary
  web apps with a small SDK. Friction: the Python examples in ext-apps still
  import the renamed `FastMCP` and fail on `mcp` 2.x; `basic-host` needs Bun;
  ext-apps 2.x requires the split TS SDK and zod 4; and building a host is
  real work (sandbox origin, CSP, handshake, resize, theme).
- *A2UI*: the Python SDK is rich (typed builder, validation, prompt
  generator, A2A helpers) and the protocol is easy to read in a log.
  Friction: several spec versions in circulation (the codelab and ADK web
  use v0.8, the samples v0.9, 1.0 is now released), sample code still sending
  v0.8 names, a separate Markdown package needed for `Text` (whose stale peer
  range broke the 1.0 upgrade, see the A2UI 1.0 section), zod 3 under the
  hood, a superset catalog to declare twice for any custom component, and
  shadow DOM vs light DOM differences between custom and basic components.

### Acknowledging the asymmetry

In real deployments the MCP Apps LLM belongs to the host (Claude, ChatGPT),
while the A2UI LLM belongs to the agent author. Comparing an ADK agent with a
third-party host would compare two LLM stacks. The harness removes that:

- **Scripted mode** has no LLM at all: both sides receive the same tool calls
  and the same clicks on the same recorded data, so every number above is
  protocol and UI cost only.
- **Live mode** sends the same prompt to both sides with the same Gemini
  model: the MCP side runs a small agent loop of its own over the MCP tools,
  in place of a host's LLM.

**Live mode results** (`make measure ARGS="--mode live --runs 3"`, live
Open-Meteo data, so the numbers vary more than in Scripted mode). Measured
on 2026-11-14 with A2UI 1.0; next to the v0.9.1 run of 2026-11-06, A2UI input
tokens are about 5% higher (the 1.0 catalog schema in the prompt).

<!-- measurements-live:start -->
Measured on 2026-11-14 (live mode, median of 3 runs after one warm-up; Darwin arm64, Node v25.4.0, Python 3.14.8). Reproduce with `make measure ARGS="--mode live --runs 3"`.

**Per scenario** (network = bytes on the wire between UI and backend, JSON bodies; UI payload = ui:// HTML + view data for MCP Apps, A2UI messages for A2UI; first render = from the prompt to the requested information painted)

| Scenario | Side | Network | UI payload | Round trips | Host-view messages | First render (p10-p90) |
|---|---|---|---|---|---|---|
| S1 | MCP Apps | 237.0 KB | 235.4 KB | 2 | 7 | 2218 ms (2126-2276) |
| S1 | A2UI over A2A | 3.4 KB | 1.8 KB | 1 | 0 | 2583 ms (2563-2892) |
| S1 | A2UI over AG-UI | 6.7 KB | 1.8 KB | 1 | 0 | 2614 ms (2493-3253) |
| S2 | MCP Apps | 239.0 KB | 236.8 KB | 3 | 12 | 2386 ms (2355-2468) |
| S2 | A2UI over A2A | 7.4 KB | 4.1 KB | 2 | 0 | 2388 ms (2359-2718) |
| S2 | A2UI over AG-UI | 20.4 KB | 4.1 KB | 2 | 0 | 2081 ms (2027-2226) |
| S3 | MCP Apps | 421.9 KB | 416.5 KB | 4 | 15 | 1927 ms (1879-2490) |
| S3 | A2UI over A2A | 9.3 KB | 4.6 KB | 3 | 0 | 2919 ms (2281-3010) |
| S3 | A2UI over AG-UI | 37.7 KB | 4.6 KB | 3 | 0 | 1831 ms (1670-2404) |
| S4 | MCP Apps | 238.5 KB | 236.6 KB | 2 | 7 | 2259 ms (1827-2990) |
| S4 | A2UI over A2A | 4.5 KB | 2.8 KB | 1 | 0 | 3261 ms (3164-6933) |
| S4 | A2UI over AG-UI | 10.0 KB | 2.8 KB | 1 | 0 | 3664 ms (3518-3731) |
| S5 | MCP Apps | 410.8 KB | 407.9 KB | 3 | 12 | 4544 ms (4525-4864) |
| S5 | A2UI over A2A | 2.3 KB | 1.0 KB | 1 | 0 | 39705 ms (39293-40149) |
| S5 | A2UI over AG-UI | 33.2 KB | 1.0 KB | 1 | 0 | 28494 ms (26976-37814) |

| Scenario | Side | LLM calls | Input tokens | Output tokens | Compose retries |
|---|---|---|---|---|---|
| S1 | MCP Apps | 2 | 1698 | 27 | n/a |
| S1 | A2UI over A2A | 2 | 17675 | 27 | 0 |
| S1 | A2UI over AG-UI | 2 | 18837 | 27 | 0 |
| S2 | MCP Apps | 2 | 1738 | 32 | n/a |
| S2 | A2UI over A2A | 2 | 17683 | 30 | 0 |
| S2 | A2UI over AG-UI | 4 | 40416 | 81 | 0 |
| S3 | MCP Apps | 2 | 1910 | 28 | n/a |
| S3 | A2UI over A2A | 2 | 17941 | 28 | 0 |
| S3 | A2UI over AG-UI | 6 | 68244 | 137 | 0 |
| S4 | MCP Apps | 2 | 1858 | 45 | n/a |
| S4 | A2UI over A2A | 2 | 17813 | 45 | 0 |
| S4 | A2UI over AG-UI | 2 | 19456 | 45 | 0 |
| S5 | MCP Apps | 2 | 2596 | 54 | n/a |
| S5 | A2UI over A2A | 3 | 35322 | 758 | 0 |
| S5 | A2UI over AG-UI | 4 | 54279 | 718 | 0 |
<!-- measurements-live:end -->

How to read them:

- **Latency is the model's.** For S1 to S4 every side takes two to four
  seconds, nearly all of it two Gemini calls (pick the tool, then answer in
  text); the UI renders as soon as the tool returns, before the second
  call ends. The protocol differences of the Scripted table (tens of ms) are
  lost in that noise.
- **Tokens differ by an order of magnitude.** Each A2UI call carries the
  catalog schema and composition rules (about 9 K input tokens, paid even
  when a designed surface is used, because the model must be able to compose
  at any turn); the MCP side's loop only sends tool definitions. Caveat: a
  real MCP host has its own, much larger system prompt; what is compared here
  is what each approach adds.
- **S5 is the expensive case.** The A2UI agent fetched both forecasts, then
  generated about 0.8 K output tokens of A2UI JSON: 39 to 40 s before
  anything is painted over A2A (median 40 s; 47 s on 2026-11-06, 35 s on
  2026-10-05), against
  about 5 s for the first MCP chart (which then shows only one city per
  chart). Over AG-UI, see the transport section below.
- **Composed layouts can fail validation.** On 2026-10-05, in 2 of the 3
  measured S5 runs the first layout Gemini wrote was rejected by the catalog
  schema and the agent asked once more; every retry was valid. On 2026-11-06
  (v0.9.1) and 2026-11-14 (1.0) all layouts were valid on the first try,
  over both transports. The
  validation errors themselves are not recorded.
- Clicks never involve the LLM on the MCP Apps side or on A2UI over A2A, so
  their cost matches Scripted mode. Over AG-UI each click is a model turn
  (transport section).

### Spec gaps and how they were handled

- *A2UI, no chart or clock component*: custom catalog (basic + `Chart` +
  `Clock`), declared in `a2ui/agent/.../catalog.py` and
  `a2ui/client/src/catalog.ts`.
- *A2UI, only buttons emit actions*: the picker and the controls are
  buttons.
- *A2UI, no timer*: the S4 weather is not refreshed every 15 minutes on the
  A2UI side (the MCP view does it); doing it would need another custom
  component that emits an action.
- *MCP Apps, render timing*: the view's startup `size-changed` can reach the
  host after the tool result, so it cannot be used as a render signal; the
  harness pings the view instead (excluded from the counts).

## A2UI 1.0: what the upgrade changed

*Added on 2026-11-14, when the A2UI side moved from v0.9.1 to the released
1.0 spec. Details and every pin in [docs/VERSIONS.md](docs/VERSIONS.md).*

On the wire, 1.0 renames bindings (`{"@path": ...}`, `{"@call": ...}`),
drops the `v` from the version (`"1.0"`) and the theme from `createSurface`,
and lets `createSurface` carry the components and the data model. The agent
now sends a new surface as that one message; `A2UI_CREATE=split` keeps the
pre-1.0 sequence (createSurface, updateComponents, updateDataModel), and
`make measure` runs both on A2A:

| Scenario | Network, one message | Network, three messages | UI payload, one / three | First render, one / three |
|---|---|---|---|---|
| S1 card | 3.1 KB | 3.4 KB | 1.8 / 1.9 KB | 4 / 3 ms |
| S2 picker + click | 7.3 KB | 7.4 KB | 4.1 / 4.2 KB | 3 / 3 ms |
| S3 chart + 2 clicks | 9.4 KB | 9.7 KB | 4.5 / 4.6 KB | 4 / 4 ms |
| S4 clocks | 4.4 KB | 4.7 KB | 2.8 / 2.9 KB | 4 / 4 ms |
| S5 composed chart | 9.0 KB | 9.0 KB | 1.0 / 1.0 KB | 5 / 3 ms |

- **One message saves the envelopes, not the content**: about 0.1 KB of
  A2UI and 0.3 KB on the wire per new surface (each A2UI message is its own
  A2A DataPart). Clicks that redraw or update data were already partial
  updates and are unchanged. S5 replays a recorded layout, the same in both
  modes (one createSurface, as Gemini wrote it). Render time does not move:
  over A2A the three messages always
  arrived in one batch, rendered together.
- **Headings became Markdown.** The 1.0 basic catalog's `Text` has only
  `body` and `caption`; the `h1`-`h3` variants are gone, so the designed
  surfaces write `## ${/place}` through `formatString`, and the model is
  told to write headings as Markdown. The cards look the same.
- **Bigger client and prompt.** The A2UI client bundle went from 788 to
  952 KB raw (232 to 281 KB gzip) with `@a2ui/web_core` and `@a2ui/lit` 0.15,
  and the system prompt with the 1.0 catalog schema from 28.6 K to 31.4 K
  characters, paid on every Live LLM call: about 5% more input tokens per
  scenario in the Live runs (17.7 K against 16.8 K for S1 over A2A).
- **Upgrade friction.** On the Python side nothing had to be bumped: the
  0.10 SDK already had the 1.0 builders and schemas, and the newer one
  cannot be installed next to `ag_ui_adk`. On the client, `@a2ui/markdown-it`
  (latest) still declares the previous `@a2ui/web_core` as a peer, so npm
  installs two copies of web_core, and with two copies every container
  renders an empty child, with no error in the console. Its ~20 lines are
  inlined in the client until the peer range moves.

## Transport: A2UI over A2A vs over AG-UI

*Added on 2026-11-06 with `ag_ui_adk` 0.12.0, `@ag-ui/client` 1.0.4 and
`@ag-ui/a2ui-middleware` 0.0.14; middleware 0.0.16 and Scripted numbers
since 2026-11-14.*

[AG-UI](https://docs.ag-ui.com/introduction) is often listed next to MCP Apps
and A2UI, but it is a transport, not a UI format: a stream of typed events
between an agent and a frontend, which can carry A2UI (Google and CopilotKit
present it that way in
[their A2UI + AG-UI post](https://developers.googleblog.com/build-generative-ui-apps-with-a2ui-copilotkit-agents/)).
So it is compared here as a second transport for the A2UI side, not as a
third column: the same agent process serves both (`/agui` next to the A2A
endpoint), and the harness switches the A2UI pane with `?a2ui=agui`.

**What stays the same:** the A2UI messages, the catalog, the Lit renderer,
the tools and designed surfaces, the model and most of the prompt. **What
changes**, following the AG-UI conventions rather than mirroring A2A (see
[ARCHITECTURE.md](docs/ARCHITECTURE.md#a2ui-over-ag-ui-same-agent-another-transport)):

- Surfaces travel inside tool results (`a2ui_operations`), and
  `@ag-ui/a2ui-middleware` turns them into `a2ui-surface` activity events. A
  layout the model composes goes through a `compose_ui` tool, because the
  middleware does not read A2UI written in a text reply.
- **A click is a turn of the model.** The middleware adds it to the history
  as a hidden user message (`A2UI user action:` and the action JSON); the
  model answers with the tool call that redraws the surface.
  Over A2A the executor handles clicks without the model.
- The middleware needs Node, so there is one more hop: browser, Node relay
  (the role a CopilotKit runtime plays), agent.
- AG-UI resends the whole conversation (messages, tool results, activities)
  with every run.

**Compatibility finding** (fixed upstream in middleware 0.0.16, which sends
the click as a user message: the shim is gone). With `ag_ui_adk` 0.12.0 and
middleware 0.0.14, clicks sent the AG-UI way
are dropped: the middleware's synthetic `log_a2ui_event` result does not
match a tool call ADK has pending, so the run ends empty ("Skipping tool
result batch ... no matching pending tool calls"). A 25-line shim in front of
the endpoint rewrites the pair as a user message with the same text; without
it, no A2UI button works with an ADK backend. Two smaller gaps: `ag_ui_adk`
reports no token usage in its events (the relay adds it), and its session
manager is process-wide, so thread ids must be unique.

**Scripted results** (no LLM: a replay model makes the scenario's tool calls,
so both transports run the same steps; from the table above):

| Scenario | Network, A2A | Network, AG-UI | First render, A2A | First render, AG-UI |
|---|---|---|---|---|
| S1 card | 3.1 KB | 6.1 KB | 4 ms | 19 ms |
| S2 picker + click | 7.3 KB | 17.8 KB | 3 ms | 19 ms |
| S3 chart + 2 clicks | 9.4 KB | 33.6 KB | 4 ms | 22 ms |
| S4 clocks | 4.4 KB | 8.9 KB | 4 ms | 20 ms |
| S5 composed chart | 9.0 KB | 34.3 KB | 5 ms | 17 ms |

- **UI payload is identical** (same A2UI messages reach the renderer), which
  checks that only the transport differs.
- **Bytes: 2 to 4 times more over AG-UI, growing with the conversation.** In
  S3 the three requests weigh 346 B, 6.4 KB and 9.3 KB (A2A: about 440 B
  each), because every run resends the history, tool results included. Each
  surface also crosses the wire twice in the response: JSON-escaped in the
  `TOOL_CALL_RESULT`, then as the middleware's `ACTIVITY_SNAPSHOT`. The event
  framing itself is small.
- **First render: about 15 ms more locally**, the Node relay, the middleware
  and the ADK agent loop that now runs on every turn. Negligible next to an
  LLM call, visible next to A2A's few ms.
- **Client code:** the AG-UI client add-on (connection plus `@ag-ui/client`)
  is 385 KB raw, 86 KB gzip, on top of the A2UI client. On the agent side
  the AG-UI endpoint (tool envelopes, run tracking, replay model) is about
  260 lines (300 while it needed the click shim), the client connection 137,
  the relay 73.

**Live results** (Gemini, 3 runs after a warm-up, 2026-11-14, A2UI 1.0;
medians from the Live table above, both transports measured the same day):

| Scenario | LLM calls, A2A | LLM calls, AG-UI | Input tokens, A2A | Input tokens, AG-UI | Network, A2A | Network, AG-UI |
|---|---|---|---|---|---|---|
| S1 card | 2 | 2 | 17.7 K | 18.8 K | 3.4 KB | 6.7 KB |
| S2 picker + click | 2 | 4 | 17.7 K | 40.4 K | 7.4 KB | 20.4 KB |
| S3 chart + 2 clicks | 2 | 6 | 17.9 K | 68.2 K | 9.3 KB | 37.7 KB |
| S4 clocks | 2 | 2 | 17.8 K | 19.5 K | 4.5 KB | 10.0 KB |
| S5 composed chart | 3 | 4 | 35.3 K | 54.3 K | 2.3 KB | 33.2 KB |

- **Each click costs two model calls and about 22 to 25 K input tokens**
  (S2, S3), where A2A spends none. Gemini handled every click correctly: it
  passed the surface id, so the picker and the chart were redrawn in place
  (the UI payload is identical to A2A in every run). A click turn took 6.7 s
  in a spot check on 2026-11-06; the harness does not time clicks.
- **Turns without clicks cost about 7 to 9 % more input tokens** (S1, S4):
  the model reads the whole tool result, A2UI envelope included.
- **S5 adds one call** (`compose_ui`, then a closing sentence) and about 19 K
  input tokens; the network grows from 2.3 to 33 KB, because the forecast
  data, the composed layout (as tool arguments and as the tool result) and
  the history all cross the wire. The layout was painted after 28 s (27 to
  38) against 40 s (39 to 40) over A2A: over AG-UI the surface shows as soon
  as `compose_ui` returns, before the closing sentence, while over A2A it
  arrives with the final reply. The same order showed on 2026-11-06 (38 s
  against 47 s); with 3 runs each, read it as "earlier by the closing
  sentence", not as a precise gain.
- **First renders for S1 to S4 are within noise** of each other: the 15 ms
  of the Scripted table disappear behind the model calls.

**What it means.** AG-UI buys a standard event stream that CopilotKit,
assistant-ui and other frontends already speak, and a single place (the
middleware) for A2UI streaming, retries and lifecycle states. In this setup
it costs more bytes per turn, one more hop, and, by its conventions, a model
call per click. Clicks are the real difference: they become conversation
turns the model can reason about, at LLM latency and token cost, where the
A2A path treats them like an MCP App view calling a tool.

## A2UI inside MCP Apps: stacking instead of choosing

*Built and tried on 2026-11-29, following the A2UI guide
([a2ui.org/guides/a2ui-in-mcp-apps](https://a2ui.org/guides/a2ui-in-mcp-apps/))
and the A2UI 1.0 announcement (2026-11-11), which says such views appear in
Claude and Gemini. Tried in this repo's harness only, not in a real host.
The numbers are single runs (Scripted) and 3 runs (Live S5), not
`make measure` medians.*

The two approaches stack: the MCP App view can be an A2UI renderer. The
server variant `MCP_APPS_UI=a2ui` (`make mcp-apps-a2ui`, port 3002;
`?mcp=a2ui` in the harness) keeps the same weather tools and changes what
they return:

- **One `ui://` view for every tool**: the A2UI Lit renderer, the weather
  catalog (Chart, Clock) and the ext-apps `App`, as one self-contained HTML
  file built from `a2ui/client` (`src/mcp-app.ts`).
- **Tools return A2UI.** The text summary for the model, plus the designed
  surfaces of the A2UI side (the same `a2ui_agent.surfaces` code) as an
  embedded `application/a2ui+json` resource the view applies.
- **Clicks call an app-only tool.** `ui_action` (`visibility: ["app"]`)
  handles pick_place and set_forecast like the A2UI agent does, without the
  model, and returns the A2UI messages that redraw the surface; the view
  then sends `ui/update-model-context`.
- **The host's model can compose.** `compose_ui` takes A2UI JSON written by
  the host's model, validates it against the catalog and shows it. Its
  description carries the catalog schema (29.8 K characters), which is the
  only way to teach the schema to a model the server does not run.

**What worked.** S1 to S4 render the same surfaces as the A2UI pane, the
picker and forecast clicks redraw in place through `ui_action`, the clocks
tick in the view, and the host's light or dark theme carries over (its
variables are mapped onto `--a2ui-color-*`). Covered by
`scenarios/e2e/mcp-a2ui.spec.ts` and `mcp-apps/server/tests/test_a2ui_server.py`.
In Live mode, S5 worked 3 times out of 3: Gemini, acting as the host's
model, fetched both forecasts with `show_ui=false`, wrote one createSurface
with a four-series Chart, and `compose_ui` accepted it on the first try.

| | MCP Apps, hand-written views | MCP Apps, A2UI view | A2UI over A2A |
|---|---|---|---|
| View or client, raw / gzip | 234 to 402 KB / 61 to 118 KB per view | 1,113 KB / 325 KB, one view | 952 KB / 281 KB, in the app |
| Network, Scripted S1 / S3 | 237 / 421 KB | 1,094 / 1,101 KB | 3.1 / 9.4 KB |
| First render, Scripted S1 to S4 | 57 to 87 ms | 144 to 372 ms | 3 to 4 ms |
| `tools/list` at connect | a few KB | 36.6 KB | n/a |
| Live input tokens, S1 / S3 (2 LLM calls) | 1.7 K / 1.9 K | 16.7 K / 16.9 K | 17.7 K / 17.9 K (2026-11-14) |
| Live S5 | two single-city charts, 10 s, 2.6 K tokens | one composed chart, 28 to 38 s, 35 to 36 K tokens | one composed chart, 40 s (2026-11-14) |

- **The renderer is paid per session, at a higher price.** The view is
  4.6 times a hand-written one, and larger than the A2UI client: it needs
  ext-apps on top, and two copies of zod (ext-apps wants zod 4,
  `@a2ui/web_core` pins zod 3; npm refuses to install both in one workspace,
  so ext-apps resolves from the root). It is read once per conversation;
  every view then parses 1.1 MB, hence the slower first render.
- **Composition costs every call, not only S5.** `compose_ui`'s description
  is in the tool list, so the host sends the catalog schema with every LLM
  call of the conversation: a plain "weather in Paris" costs 16.7 K input
  tokens against 1.7 K, the same order as the A2UI agent's own prompt. A
  server without `compose_ui` (designed surfaces only) would avoid it, and
  lose S5.
- **Data-only calls still get a view.** The host opens the tool's view for
  every call, so the two `show_ui=false` fetches of S5 leave two empty
  frames above the chart. Moving them to tools without a `ui://` link would
  avoid it, at the cost of more tools in the list.
- **Not measured.** This harness's host gives the model only the text
  content of a tool result; a real host may also pass the embedded A2UI
  JSON (2 to 4 KB per result) to its model. Claude Desktop and Gemini were
  not tried.

**Is it interesting?** For what it adds, yes: it is the only setup tried
here that answers an off-script request (S5) with a new layout inside a
host you do not control, with validation on the server and clicks that stay
cheap (no model turn). It also lets one set of A2UI surfaces serve both your
own A2UI client and MCP hosts. The price is a 1.1 MB view per session and,
if the host's model composes, about 15 K extra input tokens on every call of
the conversation. For designed views alone it is a worse MCP App: bigger and
slower, with the look limited to the catalog, for the same result.

## When to pick which

- **Pick MCP Apps** when the UI is a product in its own right (rich, custom,
  branded, using any web library), when you want it to work in hosts you do
  not control (chat assistants, IDEs), and when the host's LLM should stay in
  charge of the conversation.
- **Pick A2UI** when you own the client and want consistent look and feel,
  small payloads, no third-party code in your page, and an agent that can
  assemble UI for requests nobody designed for, accepting that the agent
  needs validation and its own LLM.
- **Either works** for forms, cards and simple controls, where both cost one
  round trip per interaction and a comparable amount of code.
- **For the A2UI transport**, AG-UI fits when the frontend already speaks it
  (CopilotKit and similar) or when the model should see and reason about
  every click; A2A with clicks handled by the agent's code fits when clicks
  must stay cheap, fast and deterministic.
- **Both, stacked**, when the UI must reach MCP Apps hosts you do not
  control and answer requests no view was designed for, or when one set of
  A2UI surfaces should serve your own client and MCP hosts; budget a 1.1 MB
  view per session and, with `compose_ui`, the catalog schema in every LLM
  call (see
  [A2UI inside MCP Apps](#a2ui-inside-mcp-apps-stacking-instead-of-choosing)).
