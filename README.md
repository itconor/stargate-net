# Stargate Gate Network

Dial another family's house like a Stargate. You pick their gate's 7-glyph
address on a dialing computer, the ring spins and the chevrons lock with the
real sound effects — and at the **far end**, their TV takes over with an
**incoming wormhole**, their lights flash **red → blue**, the dialing address
appears, and your short message is delivered after the gate engages.

```
   Your house                    VPS relay                    Their house
 ┌───────────────┐            ┌─────────────┐            ┌──────────────────┐
 │ HA add-on     │  dial ───▶ │  routes by  │ ─ incoming ▶ HA add-on        │
 │  · web DHD    │            │  gate addr  │            │  · TV takeover    │
 │  · relay conn │ ◀─ ack ─── │  (WebSocket)│            │  · lights red→blue│
 └───────────────┘            └─────────────┘            │  · message        │
                                                         └──────────────────┘
```

Three pieces:

| Piece | Where it runs | What it is |
|-------|---------------|------------|
| **`relay/`** | a small **VPS** (public) | WebSocket hub that routes dial events between gates. Never touches HA. |
| **`stargate_gate/`** | **Home Assistant** (each house) | Add-on: serves the dialing computer, connects to the relay, drives the TV + lights on incoming. |
| **web UI** | inside the add-on | The animated gate + DHD + chevron-lock choreography + sounds. Also the takeover screen cast to the TV. |

---

## Status (this is a phased build)

- ✅ **Dialing computer web UI** — animated 39-glyph gate, 9 chevrons, dial
  choreography, kawoosh/wormhole, incoming-takeover sequence, sounds. **Verified
  working in a browser.** (`stargate_gate/rootfs/app/web/`)
- ✅ **Relay server** — register / dial / route / shutdown, keepalive, optional
  shared secret. (`relay/`)
- ✅ **Relay auto-assigns addresses + persistent registry** — each gate gets a
  unique 6-glyph address on first connect (keyed to a persistent `client_id`);
  it's shown in the UI to read out. Registry survives restarts.
- ✅ **Add-on** — `media_player` + `light_group` options, relay client,
  **light flash red→blue implemented**, takeover branching.
- ✅ **Dynamic pre-render** — for Apple TV / Samsung, a *fresh* MP4 is rendered
  per incoming call with that dialer's name, address glyphs and message burned
  in (Pillow→ffmpeg, 48 kHz, +faststart), written to `/config/www/stargate/` and
  cast via `/local/…`. **Verified rendering.**
- ✅ **Dial by address** — type the 6-glyph address a friend read you and dial.
- ✅ **Real SG-1 glyphs** — genuine gate symbols (webfont) on the ring, the
  address readouts, and the rendered video, with constellation names.
- ✅ **SGC-style takeover video** — black/steel wireframe gate, red chevrons,
  circuit traces, "CHEVRON N LOCKED" boxes, event horizon — with the full
  klaxon/chevron/kawoosh/wormhole soundtrack (48 kHz).
- 🔜 **Next:** harden live-cast device targeting, phonebook sync, message
  history, old-video cleanup.

---

## The TV takeover — what works on which TV

The add-on option `takeover_mode: auto` decides per media player:

| TV | Mode | How |
|----|------|-----|
| **Google TV / Android TV / Chromecast** | **live** | casts the live dialing page (DashCast via `catt`, or an ADB browser intent). Fully animated. |
| **Apple TV** | **prerender** | tvOS has no browser → a generated screen (address + message) is cast as media. |
| **Samsung (Tizen)** | **prerender** | DLNA plays media only → same generated-screen fallback. |

Force it with `takeover_mode: live` or `prerender` if auto-detect guesses wrong.

---

## Deploy the relay (VPS)

Two interchangeable implementations (same protocol):

```bash
# Docker/Node box:
git clone <this repo> && cd stargate-net/relay
# set a shared secret in docker-compose.yml, then:
docker compose up -d --build

# Or any Python box (no Docker/Node needed):
python3 -m venv venv && ./venv/bin/pip install aiohttp
RELAY_SECRET=... PORT=8090 ./venv/bin/python server_py.py   # + systemd unit
```

Put TLS in front so gates connect over `wss://` — either a Caddy/nginx reverse
proxy (`wss://gate.yourdomain.com` → `:8080`) or a Cloudflare Tunnel. The relay
itself only speaks plain WS on `:8080`.

Health check: `curl https://gate.yourdomain.com/health` → `ok`.

## Install the add-on (each house)

1. In HA → **Settings → Add-ons → Add-on Store → ⋮ → Repositories**, add
   `https://github.com/itconor/stargate-net` — then install **Stargate Gate**.
2. **Configuration** tab — set:
   - `relay_url`: `wss://gate.yourdomain.com`
   - `relay_secret`: the shared secret from the relay
   - `gate_name`: e.g. `Ewings Home`
   - `media_player`: the TV to take over (e.g. `media_player.living_room_google_tv`)
   - `light_group`: the light(s) to flash (e.g. `light.living_room`)
   - `takeover_mode`: `auto`
   - `media_base_url`: your HA LAN URL so the TV can fetch the rendered video
     (e.g. `http://192.168.0.176:8123`)
   > You do **not** set an address — the relay assigns one and it appears in the
   > web UI under **YOUR GATE ADDRESS**. Read those 6 numbers/glyphs out to a
   > friend so they can dial you.
3. Start the add-on and open the **Stargate** panel (sounds and fonts are
   bundled/fetched automatically at build). Your address shows top-right. To dial
   someone, type the 6-glyph address they gave you into **DIAL AN ADDRESS** (or
   save it), add a message, hit **DIAL**.

---

## Repo layout

```
stargate-net/
├── repository.yaml                # makes this repo an HA add-on repository
├── stargate_gate/                 # the Home Assistant add-on
│   ├── config.yaml                # manifest + options schema
│   ├── build.yaml  Dockerfile
│   └── rootfs/
│       ├── run.sh
│       └── app/
│           ├── server.py          # relay client + HA effects + UI bridge
│           ├── render_incoming.py # dynamic SGC-style takeover video
│           └── web/               # the dialing computer UI
│               ├── index.html  style.css  gate.js  glyphs.js
│               ├── glyphs/        # SG-1 glyph font (MIT, from sg-dial-sim)
│               └── sounds/        # fetched at build time (not committed)
└── relay/                         # the public relay hub
    ├── server_py.py               # aiohttp version (runs on any Python box)
    └── server.js  package.json  Dockerfile  docker-compose.yml
```

## Credits & licences

- **SG-1 glyph font** — from [kc7zax/sg-dial-sim](https://github.com/kc7zax/sg-dial-sim) (MIT).
- **Sound effects** — fan-use assets from
  [RafaelDeJongh/cap_resources](https://github.com/RafaelDeJongh/cap_resources) and
  [adcox/stargate-dialing-computer](https://github.com/adcox/stargate-dialing-computer);
  they are **not redistributed here** — the add-on's Docker build downloads them
  from those repos.
- Stargate is a trademark of MGM. This is a non-commercial fan project.
