#!/usr/bin/env python3
"""
Stargate relay (Python / aiohttp) — the public gate network hub.

Same protocol as relay/server.js but runs on the SignalScope box (Python, no
Node/Docker). Assigns each gate a unique 6-glyph address keyed to a persistent
client_id, keeps a persistent registry, and routes dial -> incoming between
gates. Sits behind nginx at wss://hub.signalscope.site/stargate/.

Env: PORT (default 8090), RELAY_SECRET (optional), DATA_DIR (registry.json).
"""
import json, os, random, time
from pathlib import Path
from aiohttp import web, WSMsgType

PORT   = int(os.environ.get("PORT", "8090"))
SECRET = os.environ.get("RELAY_SECRET", "")
DATA   = Path(os.environ.get("DATA_DIR", str(Path(__file__).parent / "data")))
REG    = DATA / "registry.json"
GLYPHS = 39

DATA.mkdir(parents=True, exist_ok=True)
try:    registry = json.loads(REG.read_text())      # client_id -> {address,name,created}
except Exception: registry = {}
online = {}                                          # addr_key -> WebSocketResponse

def save():
    try: REG.write_text(json.dumps(registry, indent=2))
    except Exception as e: print("[relay] save failed:", e)

def addr_key(a): return "-".join(str(x) for x in (a or [])[:6])
def used():      return {addr_key(r["address"]) for r in registry.values()}

def new_address():
    u = used()
    for _ in range(10000):
        addr = random.sample(range(1, GLYPHS), 6)     # 6 distinct glyphs 1..38
        if addr_key(addr) not in u:
            return addr
    raise RuntimeError("address space exhausted")

async def send(ws, obj):
    try: await ws.send_json(obj)
    except Exception: pass

async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=25)
    await ws.prepare(request)
    ws.gate_key = None; ws.client_id = None; ws.name = None

    async for msg in ws:
        if msg.type != WSMsgType.TEXT:
            continue
        try: m = json.loads(msg.data)
        except Exception: continue
        t = m.get("type")

        if t == "register":
            if SECRET and m.get("secret") != SECRET:
                await send(ws, {"type": "register_fail", "reason": "bad secret"}); continue
            cid = (m.get("client_id") or "").strip()
            if not cid:
                await send(ws, {"type": "register_fail", "reason": "no client_id"}); continue
            rec = registry.get(cid)
            if not rec:
                rec = {"address": new_address(), "name": m.get("name") or "Unknown Gate", "created": time.time()}
                registry[cid] = rec; save()
                print(f"[relay] assigned {addr_key(rec['address'])} -> {rec['name']}")
            elif m.get("name") and m["name"] != rec["name"]:
                rec["name"] = m["name"]; save()
            ws.gate_key = addr_key(rec["address"]); ws.client_id = cid; ws.name = rec["name"]
            online[ws.gate_key] = ws
            await send(ws, {"type": "registered", "address": rec["address"], "name": rec["name"]})
            continue

        if not ws.gate_key:
            await send(ws, {"type": "error", "reason": "register first"}); continue

        if t == "lookup":
            key = addr_key(m.get("address"))
            rec = next((r for r in registry.values() if addr_key(r["address"]) == key), None)
            await send(ws, {"type": "lookup_result", "address": m.get("address"),
                            "name": rec["name"] if rec else None, "online": key in online})

        elif t == "dial":
            key = addr_key(m.get("to"))
            target = online.get(key)
            if target is None or target.closed:
                await send(ws, {"type": "dial_fail", "reason": "gate offline or unknown", "to": key}); continue
            self_addr = [int(x) for x in ws.gate_key.split("-")] + [0]
            await send(target, {"type": "incoming", "from": ws.gate_key, "fromName": ws.name,
                                "addr": self_addr, "message": (m.get("message") or "")[:140]})
            await send(ws, {"type": "dial_ack", "to": key, "toName": getattr(target, "name", None)})

        elif t in ("shutdown", "abort"):
            if m.get("to"):
                tgt = online.get(addr_key(m["to"]))
                if tgt is not None and not tgt.closed:
                    await send(tgt, {"type": "shutdown", "from": ws.gate_key})

    if ws.gate_key and online.get(ws.gate_key) is ws:
        del online[ws.gate_key]
    return ws

async def health(request):
    return web.Response(text=f"ok — {len(online)} online, {len(registry)} registered\n")

def make_app():
    app = web.Application()
    app.add_routes([web.get("/health", health), web.get("/", ws_handler),
                    web.get("/ws", ws_handler)])
    return app

if __name__ == "__main__":
    print(f"[relay] listening on 127.0.0.1:{PORT}  ({len(registry)} gates registered)")
    web.run_app(make_app(), host="127.0.0.1", port=PORT, print=None)
