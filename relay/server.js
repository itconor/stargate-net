/* Stargate relay — the public "gate network".
 *
 * A WebSocket hub that ASSIGNS each connecting gate a unique 6-glyph address
 * and remembers it (persistent registry). Users read their address out to a
 * friend, who dials it. The relay routes an {incoming} to the target gate.
 * It never touches Home Assistant.
 *
 * A gate identifies itself with a persistent `client_id` (the add-on generates
 * and stores one). Same client_id -> same address forever.
 *
 * Env:
 *   PORT           listen port (default 8080; put TLS in front for wss://)
 *   RELAY_SECRET   optional shared secret every gate must present
 *   DATA_DIR       where registry.json is persisted (default /data)
 */
const http = require("http");
const fs = require("fs");
const path = require("path");
const { WebSocketServer } = require("ws");

const PORT = process.env.PORT || 8080;
const RELAY_SECRET = process.env.RELAY_SECRET || "";
const DATA_DIR = process.env.DATA_DIR || "/data";
const REG_FILE = path.join(DATA_DIR, "registry.json");
const GLYPHS = 39;                 // 0 = point of origin, 1..38 usable in addresses

// ---- persistent registry: client_id -> { address:[6], name, created } ----
let registry = {};
try { registry = JSON.parse(fs.readFileSync(REG_FILE, "utf8")); } catch { registry = {}; }
function saveRegistry() {
  try { fs.mkdirSync(DATA_DIR, { recursive: true }); fs.writeFileSync(REG_FILE, JSON.stringify(registry, null, 2)); }
  catch (e) { console.error("[relay] save failed:", e.message); }
}

const addrKey = (addr) => (addr || []).slice(0, 6).join("-");
const usedKeys = () => new Set(Object.values(registry).map(r => addrKey(r.address)));

function newAddress() {
  const used = usedKeys();
  for (let tries = 0; tries < 10000; tries++) {
    const pool = Array.from({ length: GLYPHS - 1 }, (_, i) => i + 1);   // 1..38
    // Fisher–Yates, take 6 distinct glyphs
    for (let i = pool.length - 1; i > 0; i--) { const j = (i + 1) * Math.random() | 0; [pool[i], pool[j]] = [pool[j], pool[i]]; }
    const addr = pool.slice(0, 6);
    if (!used.has(addrKey(addr))) return addr;
  }
  throw new Error("address space exhausted");
}

// live connections: addressKey -> { ws, clientId, name }
const online = new Map();

const server = http.createServer((req, res) => {
  if (req.url === "/health") { res.writeHead(200); return res.end("ok"); }
  res.writeHead(200, { "content-type": "text/plain" });
  res.end(`Stargate relay online. ${online.size} gate(s) connected, ${Object.keys(registry).length} registered.`);
});
const wss = new WebSocketServer({ server });
const send = (ws, obj) => { try { ws.send(JSON.stringify(obj)); } catch (e) {} };

wss.on("connection", (ws) => {
  ws.gateKey = null; ws.isAlive = true;
  ws.on("pong", () => { ws.isAlive = true; });

  ws.on("message", (buf) => {
    let m; try { m = JSON.parse(buf.toString()); } catch { return; }

    if (m.type === "register") {
      if (RELAY_SECRET && m.secret !== RELAY_SECRET)
        return send(ws, { type: "register_fail", reason: "bad secret" });
      const cid = (m.client_id || "").trim();
      if (!cid) return send(ws, { type: "register_fail", reason: "no client_id" });

      // assign or recall this client's address
      let rec = registry[cid];
      if (!rec) {
        rec = { address: newAddress(), name: m.name || "Unknown Gate", created: Date.now() };
        registry[cid] = rec; saveRegistry();
        console.log(`[relay] assigned ${addrKey(rec.address)} to new gate "${rec.name}"`);
      } else if (m.name && m.name !== rec.name) {
        rec.name = m.name; saveRegistry();
      }
      ws.gateKey = addrKey(rec.address);
      ws.clientId = cid;
      online.set(ws.gateKey, { ws, clientId: cid, name: rec.name });
      return send(ws, { type: "registered", address: rec.address, name: rec.name });
    }

    if (!ws.gateKey) return send(ws, { type: "error", reason: "register first" });

    // resolve a name for a given address (so a UI can show who it's dialing)
    if (m.type === "lookup") {
      const key = addrKey(m.address);
      const rec = Object.values(registry).find(r => addrKey(r.address) === key);
      return send(ws, { type: "lookup_result", address: m.address,
        name: rec ? rec.name : null, online: online.has(key) });
    }

    if (m.type === "dial") {
      const targetKey = addrKey(m.to);
      const target = online.get(targetKey);
      if (!target || target.ws.readyState !== 1)
        return send(ws, { type: "dial_fail", reason: "gate offline or unknown", to: targetKey });
      const self = online.get(ws.gateKey);
      // dialer's full 7-glyph address = its 6 + point of origin (0)
      const selfAddr = ws.gateKey.split("-").map(Number).concat([0]);
      send(target.ws, { type: "incoming", from: ws.gateKey,
        fromName: self ? self.name : "Unknown Gate", addr: selfAddr,
        message: (m.message || "").slice(0, 140) });
      return send(ws, { type: "dial_ack", to: targetKey, toName: target.name });
    }

    if (m.type === "shutdown" || m.type === "abort") {
      if (m.to) { const t = online.get(addrKey(m.to)); if (t && t.ws.readyState === 1) send(t.ws, { type: "shutdown", from: ws.gateKey }); }
    }
  });

  ws.on("close", () => { if (ws.gateKey && online.get(ws.gateKey)?.ws === ws) online.delete(ws.gateKey); });
});

setInterval(() => {
  wss.clients.forEach((ws) => { if (!ws.isAlive) return ws.terminate(); ws.isAlive = false; ws.ping(); });
}, 30000);

server.listen(PORT, () => console.log(`Stargate relay on :${PORT} (${Object.keys(registry).length} gates registered)`));
