/* Stargate dialling computer — gate rendering + dial choreography.
 *
 * Talks to the add-on backend over a WebSocket at /ws (relayed to the public
 * server). For standalone testing (opened as a file / static server) it runs
 * in demo mode: the phonebook dials locally and "Simulate incoming" fires the
 * far-end sequence.
 */
(() => {
  const SVGNS = "http://www.w3.org/2000/svg";
  const CX = 500, CY = 500;
  const N = GLYPHS.count;                 // 39
  const RING_R = 400;                     // glyph ring radius
  const CH_R = 458;                       // chevron radius
  const CHEVRONS = 9;                     // 0 = top (primary lock)
  const STEP = 360 / N;

  const el = (id) => document.getElementById(id);
  const gate = el("gate");
  const puddle = el("puddle");
  const banner = el("banner");
  const addrOut = el("address");
  const msgOut = el("message");

  // ---------- sound ----------
  const SND = {};
  ["chevron", "gate_open", "gate_travel", "gate_close", "dial_fail",
   "unscheduled", "chevron_in"].forEach(n => {
    const a = new Audio(`sounds/${n}.mp3`);
    a.preload = "auto";
    SND[n] = a;
  });
  function play(name, { loop = false, vol = 1 } = {}) {
    const a = SND[name];
    if (!a) return;
    try { a.loop = loop; a.volume = vol; a.currentTime = 0; a.play().catch(() => {}); } catch (e) {}
  }
  function stop(name) { const a = SND[name]; if (a) { a.pause(); a.currentTime = 0; } }

  // ---------- build the gate ----------
  let innerRing;              // rotating <g> holding the glyphs
  const glyphEls = [];        // index -> <text>
  const chevronEls = [];      // 0..8

  function pt(r, deg) {
    const a = (deg - 90) * Math.PI / 180;
    return [CX + r * Math.cos(a), CY + r * Math.sin(a)];
  }
  function mk(tag, attrs, parent) {
    const n = document.createElementNS(SVGNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }

  function buildGate() {
    mk("circle", { cx: CX, cy: CY, r: 470, class: "ring-outer" }, gate);
    mk("circle", { cx: CX, cy: CY, r: RING_R, class: "ring-track" }, gate);

    innerRing = mk("g", { id: "innerRing" }, gate);
    for (let i = 0; i < N; i++) {
      const [x, y] = pt(RING_R, i * STEP);
      const t = mk("text", {
        x, y, class: "glyph" + (i === 0 ? " origin" : ""),
        transform: `rotate(${i * STEP} ${x} ${y})`
      }, innerRing);
      t.textContent = GLYPHS.symbols[i] || "?";
      glyphEls[i] = t;
    }

    mk("circle", { cx: CX, cy: CY, r: RING_R - 44, class: "ring-inner" }, gate);

    // chevrons around the outer ring (evenly spaced, 0 at top)
    for (let c = 0; c < CHEVRONS; c++) {
      const deg = (c === 0) ? 0 : (c <= 4 ? c * 40 : (c - 4) * -40);
      const [x, y] = pt(CH_R, deg);
      const g = mk("g", {
        class: "chevron" + (c === 0 ? " chevron-top" : ""),
        transform: `rotate(${deg} ${x} ${y})`
      }, gate);
      // arrow-head pointing inward
      mk("path", {
        d: `M ${x - 30} ${y - 26} L ${x} ${y + 20} L ${x + 30} ${y - 26} ` +
           `L ${x + 18} ${y - 30} L ${x} ${y + 2} L ${x - 18} ${y - 30} Z`
      }, g);
      chevronEls[c] = g;
    }
  }

  // ---------- helpers ----------
  const wait = (ms) => new Promise(r => setTimeout(r, ms));
  let ringOffset = 0;        // current rotation of the inner ring, degrees
  let aborted = false;

  function rotateTo(glyphIndex, dir) {
    // rotate the inner ring so glyphIndex sits under the top chevron
    const target = -(glyphIndex * STEP);
    // add whole turns in the requested direction for drama
    let delta = target - (ringOffset % 360);
    if (dir > 0 && delta < 0) delta += 360;
    if (dir < 0 && delta > 0) delta -= 360;
    delta += dir * 360;                       // one full extra spin
    ringOffset += delta;
    innerRing.style.transition = "transform 1.6s cubic-bezier(.45,.05,.3,1)";
    innerRing.style.transform = `rotate(${ringOffset}deg)`;
    innerRing.style.transformOrigin = "500px 500px";
    return 1650;
  }

  function litGlyph(i, on) { glyphEls[i]?.classList.toggle("lit", on); }
  function litChevron(c, on) { chevronEls[c]?.classList.toggle("lit", on); }

  function resetGate() {
    aborted = false;
    stop("gate_travel");
    puddle.classList.remove("open", "kawoosh");
    banner.classList.add("hidden"); addrOut.classList.add("hidden"); msgOut.classList.add("hidden");
    chevronEls.forEach((_, c) => litChevron(c, false));
    glyphEls.forEach((_, i) => litGlyph(i, false));
  }

  // canonical-ish chevron light order (top locks last)
  const LOCK_ORDER = [3, 4, 5, 6, 2, 1, 0];

  function showBanner(text, cls) {
    banner.textContent = text;
    banner.className = cls || "";
  }

  // ---------- OUTGOING dial ----------
  async function dial(address, message) {
    resetGate();
    const glyphs = address.slice(0, 6).concat([0]);   // + point of origin
    showBanner("DIALLING", "");
    for (let i = 0; i < glyphs.length; i++) {
      if (aborted) return;
      const g = glyphs[i];
      const dur = rotateTo(g, i % 2 === 0 ? 1 : -1);
      await wait(dur);
      if (aborted) return;
      litGlyph(g, true);
      litChevron(LOCK_ORDER[i], true);
      play("chevron");
      await wait(650);
    }
    if (aborted) return;
    // engage
    showBanner("WORMHOLE ESTABLISHED", "locked");
    establish();
    if (message) { msgOut.textContent = message; msgOut.classList.remove("hidden"); }
  }

  function establish() {
    puddle.classList.add("kawoosh");
    play("gate_open");
    setTimeout(() => { puddle.classList.add("open"); play("gate_travel", { loop: true, vol: .5 }); }, 850);
  }

  function shutdown() {
    play("gate_close");
    resetGate();
    showBanner("", "");
  }

  // ---------- INCOMING wormhole (far-end takeover) ----------
  async function incoming(fromName, fromAddress, message) {
    resetGate();
    showBanner("● INCOMING WORMHOLE", "incoming");
    play("unscheduled");                       // "unscheduled off-world activation"
    // show the dialing address glyphs
    addrOut.innerHTML = "";
    (fromAddress || []).slice(0, 7).forEach(gi => {
      const s = document.createElement("span");
      s.textContent = GLYPHS.symbols[gi] || "?";
      addrOut.appendChild(s);
    });
    addrOut.classList.remove("hidden");
    await wait(1800);                          // let the klaxon line land
    // chevrons lock one by one (incoming — no ring spin, dramatic lock)
    for (let i = 0; i < 7; i++) {
      if (aborted) return;
      litChevron(LOCK_ORDER[i], true);
      play("chevron_in");
      await wait(500);
    }
    if (aborted) return;
    showBanner("● WORMHOLE ESTABLISHED", "locked");
    establish();
    if (message) {
      await wait(1200);
      msgOut.textContent = `“${message}”`;
      msgOut.classList.remove("hidden");
    }
    // notify backend to flash lights blue etc. (handled server-side too)
  }

  // ---------- control panel wiring ----------
  let selected = null;
  function buildPhonebook() {
    const box = el("phonebook");
    box.innerHTML = "";
    GLYPHS.registry.forEach((gate, idx) => {
      const row = document.createElement("div");
      row.className = "gate-row";
      row.innerHTML = `<span>${gate.name}</span>` +
        `<span class="g">${gate.addr.slice(0, 6).map(i => GLYPHS.symbols[i]).join(" ")}</span>`;
      row.onclick = () => {
        document.querySelectorAll(".gate-row").forEach(r => r.classList.remove("sel"));
        row.classList.add("sel");
        selected = gate;
        el("dialBtn").disabled = false;
      };
      box.appendChild(row);
    });
  }

  // dial a target address: animate locally AND send to the relay
  function dialTarget(addr, message) {
    el("abortBtn").disabled = false;
    dial(addr, message);
    net.send({ type: "dial", addr: addr.slice(0, 6), message: message });
  }

  el("dialBtn").onclick = () => {
    if (!selected) return;
    dialTarget(selected.addr, el("msg").value.trim());
  };
  el("dialAddrBtn").onclick = () => {
    const nums = (el("addrInput").value.match(/\d+/g) || []).map(Number).filter(n => n >= 0 && n < GLYPHS.count);
    if (nums.length < 6) { play("dial_fail"); el("addrInput").focus(); return; }
    dialTarget(nums.slice(0, 6), el("msg").value.trim());
  };
  el("abortBtn").onclick = () => { aborted = true; el("abortBtn").disabled = true; shutdown(); net.send({ type: "abort" }); };

  // render THIS gate's assigned address (from the relay)
  function renderSelf(name, address) {
    el("selfName").textContent = name || "—";
    if (address && address.length) {
      el("selfGlyphs").innerHTML = address.slice(0, 6)
        .map(i => `<span class="sg">${GLYPHS.symbols[i] || "?"}</span>`).join("");
      el("selfCode").textContent = address.slice(0, 6).join("  ");
    }
  }
  el("simIncoming").onclick = () =>
    incoming("EARTH", GLYPHS.registry[0].addr.concat([0]), el("msg").value.trim() || "Unscheduled off-world activation.");
  el("soundTest").onclick = () => play("chevron");

  // ---------- backend link (add-on WebSocket) ----------
  const net = {
    ws: null,
    send(obj) { try { this.ws && this.ws.readyState === 1 && this.ws.send(JSON.stringify(obj)); } catch (e) {} },
    connect() {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      let url;
      try {
        // build relative to the page's directory — under HA ingress the app
        // lives at /api/hassio_ingress/<token>/, so a bare "/ws" misses it
        let base = location.pathname;
        if (!base.endsWith("/")) base = base.replace(/[^/]*$/, "");
        url = `${proto}://${location.host}${base}ws`;
      } catch (e) { return; }
      try { this.ws = new WebSocket(url); } catch (e) { setLink(false); return; }
      this.ws.onopen = () => setLink(true);
      this.ws.onclose = () => { setLink(false); setTimeout(() => this.connect(), 3000); };
      this.ws.onerror = () => setLink(false);
      this.ws.onmessage = (ev) => {
        let m; try { m = JSON.parse(ev.data); } catch { return; }
        if (m.type === "incoming") incoming(m.fromName, m.addr, m.message);
        else if (m.type === "shutdown") shutdown();
        else if (m.type === "self") renderSelf(m.name, m.address);
        else if (m.type === "dial_ack") showBanner("DIALLING " + (m.toName || "").toUpperCase(), "");
        else if (m.type === "dial_fail") { showBanner("NO SUCH GATE", "incoming"); play("dial_fail"); setTimeout(() => shutdown(), 2500); }
      };
    }
  };
  function setLink(ok) {
    const s = el("linkState");
    s.textContent = ok ? "ONLINE" : "OFFLINE (demo)";
    s.className = ok ? "ok" : "bad";
  }

  // ---------- boot ----------
  buildGate();
  buildPhonebook();
  setLink(false);
  net.connect();          // harmless in demo mode; retries quietly
})();
