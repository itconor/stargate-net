#!/usr/bin/env python3
"""
Stargate Gate — Home Assistant add-on backend.

  * serves the dialling-computer web UI (ingress)
  * generates a persistent client_id; the RELAY assigns this gate its address
  * relay <-> browser bridge: outgoing dials, incoming wormholes
  * on an INCOMING wormhole:
       - flash light_group RED (incoming) -> BLUE (established)
       - take over media_player: LIVE cast (Cast/Google TV) or a freshly
         RENDERED video (Apple TV / Samsung) with the address + message burned in
       - push the event to open browser UIs

HA is reached via the Supervisor proxy (http://supervisor/core/api, bearer
$SUPERVISOR_TOKEN).
"""
import asyncio, json, os, subprocess, contextlib, uuid, time
from pathlib import Path
from aiohttp import web, ClientSession, WSMsgType, ClientTimeout

import render_incoming

WEB_DIR = Path(__file__).parent / "web"
DATA = Path("/data"); DATA.mkdir(exist_ok=True)
OPT_FILE = Path("/data/options.json")
OPTIONS = json.loads(OPT_FILE.read_text()) if OPT_FILE.exists() else {}
SUPERVISOR = "http://supervisor"
SUP_TOKEN = os.environ.get("SUPERVISOR_TOKEN", "")

RELAY_URL    = OPTIONS.get("relay_url", "")
RELAY_SECRET = OPTIONS.get("relay_secret", "")
GATE_NAME    = OPTIONS.get("gate_name", "My Gate")
MEDIA_PLAYER = OPTIONS.get("media_player", "")             # CAST target (e.g. DLNA entity)
MEDIA_POWER  = OPTIONS.get("media_player_power", "")       # WoL/power entity to turn on first (optional)
ANNOUNCE_TARGET = OPTIONS.get("announce_target", "")       # speaker/Nabu that speaks the message
TTS_ENTITY   = OPTIONS.get("tts_entity", "tts.home_assistant_cloud")
LIGHT_GROUP  = OPTIONS.get("light_group", "")
TAKEOVER     = OPTIONS.get("takeover_mode", "auto")
WORMHOLE_SECS = float(OPTIONS.get("wormhole_seconds", 45))  # hold the wormhole, then restore lights
# HA LAN base URL so the TV can fetch the rendered video (e.g. http://192.168.0.176:8123)
MEDIA_BASE   = OPTIONS.get("media_base_url", "").rstrip("/")

INCOMING_RGB    = [255, 40, 40]
ESTABLISHED_RGB = [40, 120, 255]

# 39 glyph symbols (placeholders until a real glyph font is dropped in — mirrors web/glyphs.js)
SYMBOLS = ["★","♁","☌","♆","☊","♄","☋","♃","♅","☉","♇","☿","♀","♂","⛢","☾","✶","✷","✸","✹",
           "✺","❂","⬟","⬢","⬠","◈","◇","◆","⟡","⧫","⯃","⯄","⯅","⯆","⯇","⯈","⌘","⍟","⎈"]

# persistent identity — the relay maps this to a fixed gate address
ID_FILE = DATA / "client_id"
CLIENT_ID = ID_FILE.read_text().strip() if ID_FILE.exists() else uuid.uuid4().hex
if not ID_FILE.exists():
    ID_FILE.write_text(CLIENT_ID)

# where the rendered takeover video lives (served by HA at /local/…)
WWW_DIR = Path("/homeassistant/www/stargate")

self_address = []          # assigned by the relay
browser_clients = set()
relay_ws = None


# ---------------- HA ----------------
async def ha_call(session, domain, service, data, timeout=10):
    if not SUP_TOKEN:
        print(f"[stargate] (no token) {domain}.{service} {data}"); return
    try:
        async with session.post(f"{SUPERVISOR}/core/api/services/{domain}/{service}",
                json=data, headers={"Authorization": f"Bearer {SUP_TOKEN}"},
                timeout=ClientTimeout(total=timeout)) as r:
            if r.status >= 400:
                print(f"[stargate] {domain}.{service} -> {r.status}: {await r.text()}")
    except Exception as e:
        print(f"[stargate] HA call {domain}.{service} error: {e!r}")

async def media_is_cast(session):
    """True if the media_player looks like a Cast/Google TV (can show a live page)."""
    if not (SUP_TOKEN and MEDIA_PLAYER):
        return False
    try:
        async with session.get(f"{SUPERVISOR}/core/api/states/{MEDIA_PLAYER}",
                headers={"Authorization": f"Bearer {SUP_TOKEN}"}, timeout=ClientTimeout(total=8)) as r:
            if r.status == 200:
                a = (await r.json()).get("attributes", {})
                blob = json.dumps(a).lower()
                return any(k in blob for k in ("cast", "androidtv", "chromecast", "google"))
    except Exception:
        pass
    return False


# ---------------- effects ----------------
async def flash_lights(session, rgb, transition=0.3):
    if LIGHT_GROUP:
        await ha_call(session, "light", "turn_on",
            {"entity_id": LIGHT_GROUP, "rgb_color": rgb, "brightness": 255, "transition": transition})

async def snapshot_lights(session):
    """Save the current light state so we can put it back after the wormhole."""
    if LIGHT_GROUP:
        await ha_call(session, "scene", "create",
            {"scene_id": "stargate_restore", "snapshot_entities": [LIGHT_GROUP]})

async def restore_lights(session):
    if LIGHT_GROUP:
        await ha_call(session, "scene", "turn_on",
            {"entity_id": "scene.stargate_restore", "transition": 1})

async def announce(session, from_name, message):
    """Speak the incoming message on the configured speaker/Nabu (while the TV wakes)."""
    if not ANNOUNCE_TARGET:
        return
    text = f"Incoming wormhole from {from_name}." + (f" {message}" if message else "")
    if ANNOUNCE_TARGET.startswith("assist_satellite."):
        # announce blocks until the speech finishes — give it room
        await ha_call(session, "assist_satellite", "announce",
            {"entity_id": ANNOUNCE_TARGET, "message": text}, timeout=30)
    elif ANNOUNCE_TARGET.startswith("notify."):
        await ha_call(session, "notify", ANNOUNCE_TARGET.split(".", 1)[1],  # e.g. notify.alexa_media
            {"message": text, "data": {"type": "announce"}})
    else:   # a media_player -> TTS
        await ha_call(session, "tts", "speak",
            {"entity_id": TTS_ENTITY, "media_player_entity_id": ANNOUNCE_TARGET, "message": text})

async def takeover_live(incoming_url):
    name = MEDIA_PLAYER.split(".")[-1].replace("_", " ")
    subprocess.Popen(["catt", "-d", name, "cast_site", incoming_url])
    print(f"[stargate] live-cast {incoming_url} -> {name}")

async def takeover_prerender(session, ev):
    """Render THIS call's video, wake the TV (WoL), then cast to the DLNA entity."""
    if not MEDIA_BASE:
        print("[stargate] media_base_url not set — cannot build a LAN URL for the TV"); return
    # wake the TV first so its DLNA renderer comes up while we render
    if MEDIA_POWER:
        await ha_call(session, "media_player", "turn_on", {"entity_id": MEDIA_POWER})
    WWW_DIR.mkdir(parents=True, exist_ok=True)
    fn = f"incoming_{int(time.time())}.mp4"
    out = WWW_DIR / fn
    await asyncio.get_event_loop().run_in_executor(None, render_incoming.render,
        str(out), ev.get("fromName", "Unknown Gate"), ev.get("addr", []),
        ev.get("message", ""), SYMBOLS)
    print(f"[stargate] rendered {out} ({out.stat().st_size if out.exists() else 0} bytes)")
    # give the TV + its DLNA renderer time to be ready (matches the red-alert 7s)
    await asyncio.sleep(7)
    url = f"{MEDIA_BASE}/local/stargate/{fn}"
    await ha_call(session, "media_player", "play_media",
        {"entity_id": MEDIA_PLAYER, "media_content_id": url, "media_content_type": "video/mp4"})
    print(f"[stargate] cast {url} -> {MEDIA_PLAYER}")

async def run_incoming_show(app, ev):
    session = app["session"]
    from_name = ev.get("fromName", "Unknown Gate")
    mode = TAKEOVER
    if mode == "auto":
        mode = "live" if await media_is_cast(session) else "prerender"
    print(f"[stargate] INCOMING from {from_name} addr={ev.get('addr')} mode={mode}")

    await snapshot_lights(session)                     # remember lights first
    asyncio.create_task(announce(session, from_name, ev.get("message", "")))  # Nabu speaks in parallel
    await flash_lights(session, INCOMING_RGB)          # red: incoming
    await broadcast({"type": "incoming", **ev})
    try:
        if mode == "live" and MEDIA_PLAYER:
            await takeover_live(f"{os.environ.get('INGRESS_URL','')}/?takeover=1")
        elif MEDIA_PLAYER:
            await takeover_prerender(session, ev)
    except Exception as e:
        print(f"[stargate] takeover error: {e}")
    await flash_lights(session, ESTABLISHED_RGB)       # blue: established
    # hold the wormhole, then disengage and put the lights back
    await asyncio.sleep(WORMHOLE_SECS)
    await restore_lights(session)
    await broadcast({"type": "shutdown"})
    print("[stargate] wormhole closed, lights restored")


# ---------------- relay ----------------
async def relay_loop(app):
    global relay_ws, self_address
    if not RELAY_URL:
        print("[stargate] no relay_url — local demo only"); return
    while True:
        try:
            async with app["session"].ws_connect(RELAY_URL, heartbeat=25) as ws:
                relay_ws = ws
                await ws.send_json({"type": "register", "client_id": CLIENT_ID,
                                    "name": GATE_NAME, "secret": RELAY_SECRET})
                async for msg in ws:
                    if msg.type != WSMsgType.TEXT: continue
                    m = json.loads(msg.data)
                    t = m.get("type")
                    if t == "registered":
                        self_address = m.get("address", [])
                        print(f"[stargate] registered — address {self_address}")
                        await broadcast({"type": "self", "name": GATE_NAME, "address": self_address})
                    elif t == "incoming":
                        await run_incoming_show(app, m)
                    elif t in ("shutdown", "dial_fail", "dial_ack", "lookup_result"):
                        await broadcast(m)
        except Exception as e:
            print(f"[stargate] relay error: {e}")
        relay_ws = None
        await asyncio.sleep(3)


# ---------------- browser bridge ----------------
async def broadcast(obj):
    for ws in list(browser_clients):
        try: await ws.send_json(obj)
        except Exception: browser_clients.discard(ws)

async def ws_handler(request):
    ws = web.WebSocketResponse(); await ws.prepare(request)
    browser_clients.add(ws)
    await ws.send_json({"type": "self", "name": GATE_NAME, "address": self_address})
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT: continue
            m = json.loads(msg.data)
            if relay_ws is None: continue
            if m.get("type") == "dial":
                await relay_ws.send_json({"type": "dial", "to": m.get("addr"), "message": m.get("message", "")})
            elif m.get("type") == "lookup":
                await relay_ws.send_json({"type": "lookup", "address": m.get("addr")})
            elif m.get("type") == "abort":
                await relay_ws.send_json({"type": "abort", "to": m.get("to")})
    finally:
        browser_clients.discard(ws)
    return ws


# ---------------- app ----------------
async def on_start(app):
    app["session"] = ClientSession()
    app["relay_task"] = asyncio.create_task(relay_loop(app))

async def on_stop(app):
    app["relay_task"].cancel()
    with contextlib.suppress(Exception):
        await app["relay_task"]
    await app["session"].close()

async def index(request):
    return web.FileResponse(WEB_DIR / "index.html")

@web.middleware
async def no_cache_mw(request, handler):
    """Stale cached CSS/fonts made the UI show fallback letters instead of
    gate glyphs — force revalidation on the small UI assets. Keyed off the
    path: FileResponse hasn't resolved content_type when middleware runs."""
    resp = await handler(request)
    p = request.path
    if p == "/" or p.endswith((".html", ".css", ".js")):
        resp.headers["Cache-Control"] = "no-store"
    return resp

def make_app():
    app = web.Application(middlewares=[no_cache_mw])
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/", index)                 # serve the dialling computer at /
    app.router.add_static("/", WEB_DIR)            # assets (style.css, gate.js, sounds/…)
    app.on_startup.append(on_start)
    app.on_cleanup.append(on_stop)
    return app

if __name__ == "__main__":
    print(f"[stargate] gate '{GATE_NAME}' client_id={CLIENT_ID[:8]}… relay={RELAY_URL or 'none'}")
    web.run_app(make_app(), host="0.0.0.0", port=8099)
