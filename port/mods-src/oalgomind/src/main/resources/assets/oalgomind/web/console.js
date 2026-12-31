/* OalgoMind Live AI Control & QA Web Console — 100% offline, zero external deps. */
(function () {
  "use strict";

  const TOKEN_KEY = "oalgomind_token";
  const MAX_CONSOLE_ENTRIES = 1500;
  const BURST_WINDOW_MS = 5000;
  const MAX_AUDIO_BLIPS = 48;
  const AUDIO_BLIP_TTL_MS = 12000;
  const SEV_ORDER = { DEBUG: 0, INFO: 1, WARN: 2, ERROR: 3, FATAL: 4, OK: 1 };
  const OFFLINE_AUTH_PATTERNS = [
    /failed to fetch user properties/i,
    /invalidcredentialsexception:\s*status:\s*401/i,
    /failed to fetch realms feature flags/i,
    /couldn't connect to realms/i,
    /signedjwt:\s*0/i,
    /signaling authentication rejected/i
  ];
  const SUPPRESSED_PREFIX_RE = /^\[x(\d+)\s+suppressed\]\s*/i;

  // SpatialSnapshot.FLAG_* bitmask constants (matches com.oalgocraft.mind.api.SpatialSnapshot)
  const FLAG_SOLID = 1;
  const FLAG_WALKABLE = 1 << 1;
  const FLAG_CLIMBABLE = 1 << 2;
  const FLAG_WATER = 1 << 3;
  const FLAG_LAVA = 1 << 4;
  const FLAG_FIRE = 1 << 5;
  const FLAG_VOID_DROP = 1 << 6;
  const FLAG_FALLING_OVERHEAD = 1 << 7;
  const FLAG_MACHINE = 1 << 8;
  const FLAG_CONTAINER = 1 << 9;
  const FLAG_ORE = 1 << 10;
  const FLAG_CROP = 1 << 11;
  const FLAG_DOOR = 1 << 12;

  const state = {
    token: "",
    connected: false,
    authError: false,
    sse: null,
    sseLastSeq: 0,
    sseConnected: false,
    ssePaused: false,
    autoScroll: true,
    activeStream: "ALL",
    logLevel: "ALL",
    logSearch: "",
    showNoise: false,
    entries: [],
    burstIndex: {},
    lastBurstSig: "",
    counts: { ALL: 0, LOG: 0, CHAT: 0, AUDIO: 0, ERRORS: 0, TASK: 0, NOISE: 0 },
    rpcId: 1,
    rpcMethods: [],
    replHistory: [],
    replHistIdx: -1,
    frameTimer: null,
    frameInFlight: false,
    frameCount: 0,
    lastFrameMs: 0,
    pollTimer: null,
    radarTimer: null,
    radarLayers: { map: true, entities: true, hazards: true, audio: true },
    radarRadius: 16,
    radarData: null, // { originX, originY, originZ, radiusX, radiusZ, cols, rows, cells }
    entities: [],
    hazards: [],
    audioBlips: [],
    radarHitTargets: [],
    player: { x: 0, y: 0, z: 0, yaw: 0, pitch: 0, hasPos: false, dim: "" },
    survivalEnabled: null,
    uiSnapshot: null,
    factories: [],
    factoryDistrict: "ALL",
    factorySearch: "",
    factoryStatus: {}, // name -> { status: "pass"|"fail"|"built"|"running", detail, checks, guiResults }
    factoryExpanded: {},
    floorY: -60,
    timersStarted: false,
    lastUiOpen: false,
    companions: [],
    voiceStatus: { available: false, hearingEnabled: true, muted: false, recentCount: 0 }
  };

  // ===== SAFE HELPERS =====
  function num(v, fallback) {
    if (typeof v === "number") return Number.isFinite(v) ? v : fallback;
    if (typeof v === "string" && v.trim() !== "") {
      const n = Number(v);
      return Number.isFinite(n) ? n : fallback;
    }
    return fallback;
  }

  function isFiniteNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  function clamp(v, lo, hi) {
    const n = num(v, lo);
    return Math.min(hi, Math.max(lo, n));
  }

  function fmt(v, digits) {
    const n = num(v, NaN);
    if (!Number.isFinite(n)) return "—";
    return n.toFixed(digits === undefined ? 1 : digits);
  }

  function pick(obj, keys, fallback) {
    if (!obj || typeof obj !== "object") return fallback;
    for (let i = 0; i < keys.length; i++) {
      const k = keys[i];
      if (obj[k] !== undefined && obj[k] !== null) return obj[k];
    }
    return fallback;
  }

  function safeStr(v, fallback) {
    if (v === undefined || v === null) return fallback === undefined ? "" : fallback;
    return String(v);
  }

  function shortId(id) {
    const s = safeStr(id, "");
    const idx = s.indexOf(":");
    return idx >= 0 ? s.slice(idx + 1) : s;
  }

  function formatTime(tsMs) {
    const d = new Date(num(tsMs, Date.now()));
    const pad = function (n) { return n < 10 ? "0" + n : "" + n; };
    return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
  }

  function formatUptime(ms) {
    const sec = Math.max(0, Math.floor(num(ms, 0) / 1000));
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    if (h > 0) return h + "h " + m + "m";
    if (m > 0) return m + "m " + s + "s";
    return s + "s";
  }

  function $(id) {
    return document.getElementById(id);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function toast(message, kind) {
    const rack = $("toastRack");
    if (!rack) return;
    const t = el("div", "toast " + (kind || ""), message);
    rack.appendChild(t);
    setTimeout(function () {
      if (t.parentNode) t.parentNode.removeChild(t);
    }, kind === "err" ? 5000 : 3200);
  }

  function setConnBadge(mode, label) {
    const badge = $("connBadge");
    const lbl = $("connLabel");
    if (!badge || !lbl) return;
    badge.className = "badge " + (mode === "live" ? "badge-live" : mode === "warn" ? "badge-warn" : "badge-offline");
    lbl.textContent = label;
  }

  // ===== AUTH & API CLIENT =====
  function initToken() {
    let urlToken = "";
    try {
      const sp = new URLSearchParams(window.location.search || "");
      urlToken = (sp.get("token") || "").trim();
    } catch (_e) { /* ignore */ }
    let saved = "";
    try {
      saved = (localStorage.getItem(TOKEN_KEY) || "").trim();
    } catch (_e) { /* ignore */ }

    if (urlToken) {
      state.token = urlToken;
      try { localStorage.setItem(TOKEN_KEY, urlToken); } catch (_e) { /* ignore */ }
    } else {
      state.token = saved;
    }

    const input = $("tokenInput");
    if (input) input.value = state.token;
    updateAuthUi();
  }

  function saveToken(tok) {
    state.token = (tok || "").trim();
    state.authError = false;
    try {
      if (state.token) localStorage.setItem(TOKEN_KEY, state.token);
      else localStorage.removeItem(TOKEN_KEY);
    } catch (_e) { /* ignore */ }
    const input = $("tokenInput");
    if (input) input.value = state.token;
    updateAuthUi();
  }

  function updateAuthUi() {
    const missing = !state.token || state.authError;
    const form = $("authForm");
    const notice = $("authNotice");
    const text = $("authNoticeText");
    if (form) form.classList.toggle("needs-token", missing);
    if (notice) notice.classList.toggle("hidden", !missing);
    if (text) {
      text.textContent = state.authError
        ? "401 Unauthorized: token rejected by HttpApiServer. Enter a valid bearer token above."
        : "Authentication required. Paste your bearer token above or open /console?token=<TOKEN>.";
    }
  }

  function authHeaders(extra) {
    const h = Object.assign({}, extra || {});
    if (state.token) {
      h["Authorization"] = "Bearer " + state.token;
      h["X-OalgoMind-Token"] = state.token;
    }
    return h;
  }

  function withTokenUrl(path) {
    if (!state.token) return path;
    const sep = path.indexOf("?") >= 0 ? "&" : "?";
    return path + sep + "token=" + encodeURIComponent(state.token);
  }

  async function apiFetch(path, options) {
    const opts = Object.assign({}, options || {});
    opts.headers = authHeaders(opts.headers);
    opts.cache = "no-store";
    const resp = await fetch(path, opts);
    if (resp.status === 401) {
      state.authError = true;
      updateAuthUi();
      setConnBadge("warn", "AUTH 401");
      throw new Error("Unauthorized (401)");
    }
    const text = await resp.text();
    let json = null;
    if (text) {
      try { json = JSON.parse(text); } catch (_e) { json = { raw: text }; }
    }
    if (!resp.ok) {
      const msg = (json && (json.error && (json.error.message || json.error) || json.message)) || ("HTTP " + resp.status);
      throw new Error(safeStr(msg, "HTTP " + resp.status));
    }
    if (state.authError) {
      state.authError = false;
      updateAuthUi();
    }
    return json;
  }

  async function callRpc(method, params) {
    const payload = {
      jsonrpc: "2.0",
      id: state.rpcId++,
      method: method,
      params: params && typeof params === "object" ? params : {}
    };
    const resp = await apiFetch("/rpc", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (resp && resp.error) {
      throw new Error(safeStr(resp.error.message || resp.error.code || "RPC error"));
    }
    return resp && resp.result !== undefined ? resp.result : resp;
  }

  // ===== BOOT & CONNECTION =====
  async function checkHealth() {
    try {
      const resp = await fetch("/health", { cache: "no-store" });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const h = await resp.json();
      state.connected = true;
      const meta = $("healthMeta");
      if (meta) {
        meta.textContent = "v" + safeStr(h.version, "?") + " · up " + formatUptime(h.uptimeMs) + " · " + num(h.rpcCount, 0) + " rpcs";
      }
      if (!state.token) {
        setConnBadge("warn", "NO TOKEN");
      } else if (state.authError) {
        setConnBadge("warn", "AUTH 401");
      } else if (state.sseConnected) {
        setConnBadge("live", "LIVE SSE");
      } else {
        setConnBadge("warn", "POLLING");
      }
      return true;
    } catch (_e) {
      state.connected = false;
      setConnBadge("offline", "OFFLINE");
      const meta = $("healthMeta");
      if (meta) meta.textContent = "unreachable";
      return false;
    }
  }

  async function connectAll() {
    await checkHealth();
    if (!state.token) {
      updateAuthUi();
      return;
    }
    try {
      await Promise.allSettled([
        loadRpcMethods(),
        pollState(),
        refreshUi(),
        refreshRadar(),
        refreshSurvivalStatus(),
        loadTasks(),
        refreshCompanions()
      ]);
      connectSse();
      startFrameLoop();
      if (!state.factories.length) {
        loadFactoryManifest(true);
      }
    } catch (e) {
      toast("Connect error: " + e.message, "err");
    }
  }

  async function loadRpcMethods() {
    try {
      const res = await apiFetch("/rpc/methods");
      const methods = Array.isArray(res && res.methods) ? res.methods : [];
      state.rpcMethods = methods.slice().sort();
      const dl = $("rpcMethodsList");
      if (dl) {
        dl.textContent = "";
        for (let i = 0; i < state.rpcMethods.length; i++) {
          const opt = document.createElement("option");
          opt.value = "rpc " + state.rpcMethods[i] + " {}";
          dl.appendChild(opt);
        }
      }
      const cnt = $("rpcMethodsCount");
      if (cnt) cnt.textContent = state.rpcMethods.length + " RPCs";
    } catch (_e) { /* ignored during initial poll */ }
  }

  // ===== 1. HEADER TELEMETRY & VITALS =====
  function applyStateSnapshot(snap) {
    if (!snap || typeof snap !== "object") return;
    const player = pick(snap, ["player", "vitals"], snap);
    const posObj = pick(player, ["pos", "position"], player);
    const world = pick(snap, ["world", "environment"], snap);
    const perf = pick(snap, ["perf", "performance"], snap);

    const hp = num(pick(player, ["health", "hp"], NaN), NaN);
    const maxHp = Math.max(1, num(pick(player, ["maxHealth", "maxHp"], 20), 20));
    const absorption = Math.max(0, num(pick(player, ["absorption", "absorptionAmount"], 0), 0));
    const food = num(pick(player, ["foodLevel", "food", "hunger"], NaN), NaN);
    const air = num(pick(player, ["airSupply", "air"], NaN), NaN);
    const maxAir = Math.max(1, num(pick(player, ["maxAir", "maxAirSupply"], 300), 300));

    if (Number.isFinite(hp)) {
      $("hpBar").style.width = clamp((hp / maxHp) * 100, 0, 100) + "%";
      $("absBar").style.width = clamp((absorption / maxHp) * 100, 0, 100) + "%";
      $("hpVal").textContent = fmt(hp, 1) + "/" + fmt(maxHp, 0) + (absorption > 0 ? "+" + fmt(absorption, 0) : "");
    }
    if (Number.isFinite(food)) {
      $("foodBar").style.width = clamp((food / 20) * 100, 0, 100) + "%";
      $("foodVal").textContent = fmt(food, 0) + "/20";
    }
    if (Number.isFinite(air)) {
      $("airBar").style.width = clamp((air / maxAir) * 100, 0, 100) + "%";
      $("airVal").textContent = Math.round(air) + "/" + Math.round(maxAir);
    }

    const px = num(pick(posObj, ["x"], NaN), NaN);
    const py = num(pick(posObj, ["y"], NaN), NaN);
    const pz = num(pick(posObj, ["z"], NaN), NaN);
    const yaw = num(pick(player, ["yaw", "yRot"], pick(posObj, ["yaw"], NaN)), NaN);
    const pitch = num(pick(player, ["pitch", "xRot"], pick(posObj, ["pitch"], NaN)), NaN);
    if (Number.isFinite(px) && Number.isFinite(py) && Number.isFinite(pz)) {
      state.player.x = px;
      state.player.y = py;
      state.player.z = pz;
      state.player.hasPos = true;
      $("posVal").textContent = fmt(px, 1) + " " + fmt(py, 1) + " " + fmt(pz, 1);
    }
    if (Number.isFinite(yaw)) state.player.yaw = yaw;
    if (Number.isFinite(pitch)) state.player.pitch = pitch;

    const dim = safeStr(pick(world, ["dimension", "dim"], ""), "");
    if (dim) {
      state.player.dim = dim;
      $("dimVal").textContent = shortId(dim);
    }
    const mode = safeStr(pick(player, ["gameMode", "gamemode", "mode"], ""), "");
    if (mode) $("modeVal").textContent = mode;

    const fps = num(pick(perf, ["fps"], pick(snap, ["fps"], NaN)), NaN);
    if (Number.isFinite(fps)) $("fpsVal").textContent = Math.round(fps);

    const tps = num(pick(perf, ["tps", "serverTps"], pick(snap, ["tps"], NaN)), NaN);
    const mspt = num(pick(perf, ["mspt", "serverMspt"], NaN), NaN);
    if (Number.isFinite(tps)) {
      $("tpsVal").textContent = fmt(tps, 1) + (Number.isFinite(mspt) ? " (" + fmt(mspt, 1) + "ms)" : "");
    } else if (Number.isFinite(mspt)) {
      $("tpsVal").textContent = fmt(mspt, 1) + "ms";
    }

    const heapUsed = num(pick(perf, ["heapUsedMb", "heapUsedMB"], NaN), NaN);
    const heapMax = num(pick(perf, ["heapMaxMb", "heapMaxMB"], NaN), NaN);
    if (Number.isFinite(heapUsed) && Number.isFinite(heapMax) && heapMax > 0) {
      $("heapVal").textContent = Math.round(heapUsed) + "/" + Math.round(heapMax) + "MB";
    }

    const worldName = safeStr(pick(world, ["worldName", "levelName", "server", "state"], ""), "");
    if (worldName) $("worldVal").textContent = worldName;

    // Refresh UI automatically if screen open/class changed
    const uiHint = pick(snap, ["ui", "screen"], null);
    const screenOpen = typeof uiHint === "object" && uiHint ? Boolean(uiHint.open || uiHint.screenClass) : Boolean(uiHint);
    if (screenOpen !== state.lastUiOpen) {
      state.lastUiOpen = screenOpen;
      refreshUi();
    }

    // Update viewport overlay readout
    const screenLabel = typeof uiHint === "object" && uiHint
      ? safeStr(pick(uiHint, ["title", "screenClass"], ""), "in-world")
      : (safeStr(uiHint, "") || "in-world");
    $("vpOverlayLeft").textContent = (state.player.hasPos
      ? "XYZ " + fmt(state.player.x, 1) + "," + fmt(state.player.y, 1) + "," + fmt(state.player.z, 1)
      : "No pos") + " · Y/P " + fmt(state.player.yaw, 0) + "°/" + fmt(state.player.pitch, 0) + "°";
    $("vpOverlayRight").textContent = screenLabel + (Number.isFinite(fps) ? " · " + Math.round(fps) + " FPS" : "");

    drawRadar();
  }

  async function pollState() {
    if (!state.token || state.authError) return;
    try {
      const snap = await apiFetch("/state");
      applyStateSnapshot(snap);
    } catch (_e) {
      // Fallback to world.status when outside a world or state.snapshot unavailable
      try {
        const ws = await callRpc("world.status", {});
        if (ws && typeof ws === "object") {
          $("worldVal").textContent = safeStr(pick(ws, ["worldName", "state", "server"], "title"), "title");
          applyStateSnapshot(ws);
        }
      } catch (_ignored) { /* keep silent */ }
    }
  }

  async function refreshSurvivalStatus() {
    if (!state.token || state.authError) return;
    try {
      const res = await callRpc("survival.status", {});
      const enabled = Boolean(pick(res, ["enabled", "active", "globalEnabled"], false));
      state.survivalEnabled = enabled;
      updateSurvivalButton();
    } catch (_e) {
      $("survivalStateLabel").textContent = "n/a";
    }
  }

  function updateSurvivalButton() {
    const btn = $("btnSurvivalToggle");
    const lbl = $("survivalStateLabel");
    const on = Boolean(state.survivalEnabled);
    if (btn) btn.classList.toggle("active", on);
    if (lbl) lbl.textContent = state.survivalEnabled === null ? "?" : (on ? "ON" : "OFF");
  }

  async function toggleSurvivalReflex() {
    const next = !state.survivalEnabled;
    try {
      await callRpc("survival.configure", { enabled: next });
      state.survivalEnabled = next;
      updateSurvivalButton();
      toast("Survival Reflex " + (next ? "enabled" : "paused"), next ? "ok" : "warn");
    } catch (e) {
      toast("Survival toggle failed: " + e.message, "err");
    }
  }

  // ===== 2A. LIVE VIEWPORT =====
  function snapFrame() {
    if (!state.token || state.authError || state.frameInFlight) return;
    state.frameInFlight = true;
    const t0 = performance.now();
    const img = new Image();
    const url = withTokenUrl("/frame.jpg?width=960&height=540&quality=0.78&t=" + Date.now());
    img.onload = function () {
      state.frameInFlight = false;
      state.frameCount++;
      state.lastFrameMs = Math.round(performance.now() - t0);
      const target = $("liveFrameImg");
      target.src = img.src;
      target.classList.remove("hidden");
      $("viewportPlaceholder").classList.add("hidden");
      $("frameStats").textContent = img.naturalWidth + "×" + img.naturalHeight + " · " + state.lastFrameMs + "ms · #" + state.frameCount;
    };
    img.onerror = function () {
      state.frameInFlight = false;
      $("frameStats").textContent = "capture err";
    };
    img.src = url;
  }

  function startFrameLoop() {
    if (state.frameTimer) {
      clearInterval(state.frameTimer);
      state.frameTimer = null;
    }
    const ms = num($("frameRateSelect").value, 0);
    if (ms > 0 && state.token && !state.authError) {
      snapFrame();
      state.frameTimer = setInterval(snapFrame, ms);
    }
  }

  async function saveFramePng() {
    try {
      const res = await callRpc("vision.save", { path: "oalgomind_console_snap_" + Date.now() + ".png" });
      toast("Saved PNG: " + safeStr(pick(res, ["path", "file"], "ok")), "ok");
    } catch (e) {
      toast("Save PNG failed: " + e.message, "err");
    }
  }

  async function capturePanorama() {
    openModal("panoramaModal");
    const body = $("panoramaBody");
    body.textContent = "";
    body.appendChild(el("div", "tiny muted", "Sweeping 4 cardinal directions via vision.panorama…"));
    try {
      const res = await callRpc("vision.panorama", { angles: 4, maxWidth: 640, maxHeight: 360 });
      let taskRes = res;
      if (res && res.taskId && !res.frames && !res.views) {
        taskRes = await waitForTask(res.taskId, 20000);
      }
      const frames = pick(taskRes, ["frames", "views", "captures", "images"], []);
      body.textContent = "";
      if (!Array.isArray(frames) || !frames.length) {
        body.appendChild(el("pre", "json-pre mono", JSON.stringify(taskRes, null, 2)));
        return;
      }
      for (let i = 0; i < frames.length; i++) {
        const f = frames[i];
        const card = el("div", "pano-card");
        const b64 = safeStr(pick(f, ["base64", "data", "image", "imageBase64"], ""), "");
        if (b64) {
          const im = document.createElement("img");
          im.src = b64.startsWith("data:") ? b64 : ("data:image/jpeg;base64," + b64);
          im.alt = "Panorama view " + i;
          card.appendChild(im);
        }
        const label = safeStr(pick(f, ["direction", "label"], "View " + (i + 1)));
        const yawTxt = isFiniteNum(f.yaw) ? " (" + fmt(f.yaw, 0) + "°)" : "";
        const hit = f.hit ? " · " + safeStr(f.hit.blockId || f.hit.type || "", "") : "";
        card.appendChild(el("div", "pano-cap mono", label + yawTxt + hit));
        body.appendChild(card);
      }
    } catch (e) {
      body.textContent = "";
      body.appendChild(el("div", "tiny", "Panorama failed: " + e.message));
      toast("Panorama failed: " + e.message, "err");
    }
  }

  // ===== 2B. INTERACTIVE CANVAS RADAR =====
  function parseSpatialToRadar(raw) {
    if (!raw || typeof raw !== "object") return null;

    // Canonical: SpatialGridScanner.heightmap() response ({ originX, originY, originZ, radiusX, radiusZ, sizeX, sizeZ, palette, heights, surfaceBlocks, surfaceFlags, walkable, hazard })
    if (Array.isArray(raw.heights) && isFiniteNum(raw.sizeX) && isFiniteNum(raw.sizeZ)) {
      const sx = Math.max(1, Math.round(raw.sizeX));
      const sz = Math.max(1, Math.round(raw.sizeZ));
      const rx = num(raw.radiusX, Math.floor((sx - 1) / 2));
      const rz = num(raw.radiusZ, Math.floor((sz - 1) / 2));
      const ox = num(raw.originX, Math.floor(state.player.x));
      const oy = num(raw.originY, Math.floor(state.player.y));
      const oz = num(raw.originZ, Math.floor(state.player.z));
      const pal = Array.isArray(raw.palette) ? raw.palette : [];
      const surfBlocks = Array.isArray(raw.surfaceBlocks) ? raw.surfaceBlocks : [];
      const surfFlags = Array.isArray(raw.surfaceFlags) ? raw.surfaceFlags : [];
      const hazArr = Array.isArray(raw.hazard) ? raw.hazard : [];
      const hmLegend = { 0: "", 1: "water", 2: "void", 3: "falling", 4: "fire", 5: "lava", 6: "unloaded" };
      const cells = [];
      for (let iz = 0; iz < sz; iz++) {
        for (let ix = 0; ix < sx; ix++) {
          const idx = iz * sx + ix;
          const hVal = raw.heights[idx];
          const hzCode = num(hazArr[idx], 0);
          if (hVal === null || hVal === undefined || hzCode === 6) continue;
          const fl = num(surfFlags[idx], 0);
          const pIdx = num(surfBlocks[idx], -1);
          const blk = (pIdx >= 0 && pIdx < pal.length) ? safeStr(pal[pIdx], "") : "";
          const hazLabel = hmLegend[hzCode] || "";
          let extraFlags = fl;
          if (hzCode === 1) extraFlags |= FLAG_WATER;
          else if (hzCode === 2) extraFlags |= FLAG_VOID_DROP;
          else if (hzCode === 3) extraFlags |= FLAG_FALLING_OVERHEAD;
          else if (hzCode === 4) extraFlags |= FLAG_FIRE;
          else if (hzCode === 5) extraFlags |= FLAG_LAVA;
          cells.push({
            dx: ix - rx,
            dz: iz - rz,
            y: num(hVal, oy),
            flags: extraFlags,
            hazard: hazLabel,
            block: blk
          });
        }
      }
      if (cells.length) {
        return { originX: ox, originY: oy, originZ: oz, radius: Math.max(1, rx, rz), cells: cells };
      }
    }

    // Alternate: object-list heightmap response ({ cells: [...] })
    const cellsArr = pick(raw, ["cells", "grid", "map", "heightmap"], null);
    if (Array.isArray(cellsArr) && cellsArr.length > 0 && typeof cellsArr[0] === "object" && !Array.isArray(cellsArr[0])) {
      const ox = num(pick(raw, ["originX", "cx"], state.player.x), 0);
      const oy = num(pick(raw, ["originY", "cy"], state.player.y), 0);
      const oz = num(pick(raw, ["originZ", "cz"], state.player.z), 0);
      const r = num(pick(raw, ["radius", "radiusX", "rx"], state.radarRadius), state.radarRadius);
      const norm = [];
      for (let i = 0; i < cellsArr.length; i++) {
        const c = cellsArr[i];
        const x = num(pick(c, ["x"], NaN), NaN);
        const z = num(pick(c, ["z"], NaN), NaN);
        const dx = isFiniteNum(c.dx) ? c.dx : (Number.isFinite(x) ? x - Math.floor(ox) : NaN);
        const dz = isFiniteNum(c.dz) ? c.dz : (Number.isFinite(z) ? z - Math.floor(oz) : NaN);
        if (!Number.isFinite(dx) || !Number.isFinite(dz)) continue;
        norm.push({
          dx: dx,
          dz: dz,
          y: num(pick(c, ["y", "height", "elevation"], oy), oy),
          flags: num(pick(c, ["flags", "flagMask"], 0), 0),
          hazard: safeStr(pick(c, ["hazard", "risk"], ""), ""),
          block: safeStr(pick(c, ["block", "blockId", "id"], ""), "")
        });
      }
      if (norm.length) {
        return { originX: Math.floor(ox), originY: Math.floor(oy), originZ: Math.floor(oz), radius: Math.max(1, r), cells: norm };
      }
    }

    // Fallback: full palette-compressed SpatialSnapshot from GET /spatial
    if (Array.isArray(raw.flags) && Array.isArray(raw.indices) && isFiniteNum(raw.sizeX) && isFiniteNum(raw.sizeY) && isFiniteNum(raw.sizeZ)) {
      const sx = Math.max(1, Math.round(raw.sizeX));
      const sy = Math.max(1, Math.round(raw.sizeY));
      const sz = Math.max(1, Math.round(raw.sizeZ));
      const rx = num(raw.radiusX, Math.floor((sx - 1) / 2));
      const ry = num(raw.radiusY, Math.floor((sy - 1) / 2));
      const rz = num(raw.radiusZ, Math.floor((sz - 1) / 2));
      const ox = num(raw.originX, Math.floor(state.player.x));
      const oy = num(raw.originY, Math.floor(state.player.y));
      const oz = num(raw.originZ, Math.floor(state.player.z));
      const palette = Array.isArray(raw.palette) ? raw.palette : [];
      const stride = sx * sz;
      const cells = [];

      // Try standard MC y-x-z order (index = (iy * sz + iz) * sx + ix)
      for (let iz = 0; iz < sz; iz++) {
        for (let ix = 0; ix < sx; ix++) {
          let bestY = oy;
          let bestFlags = 0;
          let bestBlock = "";
          let aggFlags = 0;
          for (let iy = sy - 1; iy >= 0; iy--) {
            const idx = iy * stride + iz * sx + ix;
            if (idx >= raw.flags.length) continue;
            const fl = num(raw.flags[idx], 0);
            aggFlags |= fl & (FLAG_LAVA | FLAG_FIRE | FLAG_VOID_DROP | FLAG_MACHINE | FLAG_CONTAINER | FLAG_ORE);
            if (bestFlags === 0 && (fl & (FLAG_SOLID | FLAG_WATER | FLAG_LAVA | FLAG_FIRE | FLAG_WALKABLE))) {
              bestY = oy + (iy - ry);
              bestFlags = fl;
              const pIdx = num(raw.indices[idx], -1);
              if (pIdx >= 0 && pIdx < palette.length) bestBlock = safeStr(palette[pIdx], "");
            }
          }
          cells.push({
            dx: ix - rx,
            dz: iz - rz,
            y: bestY,
            flags: bestFlags | aggFlags,
            hazard: (aggFlags & (FLAG_LAVA | FLAG_FIRE)) ? "lava" : (aggFlags & FLAG_VOID_DROP ? "void" : ""),
            block: bestBlock
          });
        }
      }
      return { originX: ox, originY: oy, originZ: oz, radius: Math.max(1, rx, rz), cells: cells };
    }

    return null;
  }

  async function refreshRadar() {
    if (!state.token || state.authError) return;
    const r = clamp(num($("radarRadius").value, 16), 4, 24);
    state.radarRadius = r;
    $("radarMeta").textContent = "r=" + r;

    const tasks = [];
    if (state.radarLayers.map) {
      tasks.push(
        callRpc("spatial.heightmap", { radius: r, rx: r, rz: r })
          .then(function (res) {
            const parsed = parseSpatialToRadar(res);
            if (parsed) state.radarData = parsed;
            else throw new Error("empty heightmap");
          })
          .catch(function () {
            return apiFetch("/spatial?rx=" + r + "&ry=8&rz=" + r).then(function (raw) {
              const parsed = parseSpatialToRadar(raw);
              if (parsed) state.radarData = parsed;
            });
          })
          .catch(function () { /* ignore */ })
      );
    }
    if (state.radarLayers.entities) {
      tasks.push(
        callRpc("entity.scan", { radius: Math.max(24, r * 2) })
          .then(function (res) {
            const list = pick(res, ["entities", "items", "list"], []);
            if (Array.isArray(list)) state.entities = list;
          })
          .catch(function () { /* ignore */ })
      );
    }
    if (state.radarLayers.hazards) {
      tasks.push(
        callRpc("hazard.scan", { radius: r })
          .then(function (res) {
            const list = pick(res, ["hazards", "risks", "alerts"], []);
            const explosives = Array.isArray(res && res.explosiveEntities) ? res.explosiveEntities : [];
            const combined = Array.isArray(list) ? list.slice() : [];
            for (let i = 0; i < explosives.length; i++) {
              const ex = explosives[i];
              if (ex && typeof ex === "object") {
                combined.push(Object.assign({ _explosive: true }, ex));
              }
            }
            state.hazards = combined;
          })
          .catch(function () { /* ignore */ })
      );
    }
    await Promise.allSettled(tasks);
    drawRadar();
  }

  function resizeRadarCanvas() {
    const wrap = $("radarCanvasWrap");
    const canvas = $("radarCanvas");
    if (!wrap || !canvas) return null;
    const rect = wrap.getBoundingClientRect();
    const w = Math.max(1, rect.width);
    const h = Math.max(1, rect.height);
    const dpr = clamp(window.devicePixelRatio || 1, 1, 3);
    const pw = Math.max(1, Math.round(w * dpr));
    const ph = Math.max(1, Math.round(h * dpr));
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx: ctx, w: w, h: h };
  }

  function cellColor(cell, originY) {
    const fl = num(cell.flags, 0);
    const haz = safeStr(cell.hazard, "").toLowerCase();
    const blk = safeStr(cell.block, "").toLowerCase();
    if ((fl & FLAG_LAVA) || (fl & FLAG_FIRE) || haz.indexOf("lava") >= 0 || haz.indexOf("fire") >= 0 || blk.indexOf("lava") >= 0) {
      return "#ef4444";
    }
    if ((fl & FLAG_WATER) || blk.indexOf("water") >= 0) {
      return "#0284c7";
    }
    if ((fl & FLAG_VOID_DROP) || haz.indexOf("void") >= 0) {
      return "#6b21a8";
    }
    if ((fl & FLAG_ORE) || blk.indexOf("_ore") >= 0 || blk.indexOf("ancient_debris") >= 0) {
      return "#2dd4bf";
    }
    if (fl & FLAG_MACHINE) {
      return "#f59e0b";
    }
    if (fl & FLAG_CONTAINER) {
      return "#d97706";
    }
    const dy = clamp(num(cell.y, originY) - originY, -10, 10);
    const shade = Math.round(48 + dy * 5);
    const s = clamp(shade, 18, 118);
    const b = clamp(s + 16, 28, 142);
    return "rgb(" + Math.round(s * 0.72) + "," + s + "," + b + ")";
  }

  function drawRadar() {
    const surf = resizeRadarCanvas();
    if (!surf) return;
    const ctx = surf.ctx;
    const w = surf.w;
    const h = surf.h;
    const cx = w / 2;
    const cy = h / 2;
    const radiusBlocks = Math.max(4, num(state.radarRadius, 16));
    const maxPx = Math.max(20, Math.min(w, h) * 0.46);
    const scale = maxPx / radiusBlocks;

    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = "#060a10";
    ctx.fillRect(0, 0, w, h);

    state.radarHitTargets = [];

    // 1. Heightmap tiles
    if (state.radarLayers.map && state.radarData && Array.isArray(state.radarData.cells)) {
      const oy = num(state.radarData.originY, state.player.y);
      const tileSize = Math.max(2, Math.ceil(scale));
      for (let i = 0; i < state.radarData.cells.length; i++) {
        const c = state.radarData.cells[i];
        const dx = num(c.dx, NaN);
        const dz = num(c.dz, NaN);
        if (!Number.isFinite(dx) || !Number.isFinite(dz)) continue;
        const sx = cx + dx * scale - tileSize / 2;
        const sy = cy + dz * scale - tileSize / 2;
        if (!Number.isFinite(sx) || !Number.isFinite(sy)) continue;
        ctx.fillStyle = cellColor(c, oy);
        ctx.fillRect(sx, sy, tileSize, tileSize);
      }
    }

    // 2. Range rings & compass axes
    ctx.strokeStyle = "rgba(56, 189, 248, 0.2)";
    ctx.lineWidth = 1;
    const rings = [0.33, 0.66, 1];
    for (let i = 0; i < rings.length; i++) {
      ctx.beginPath();
      ctx.arc(cx, cy, maxPx * rings[i], 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.strokeStyle = "rgba(148, 163, 184, 0.16)";
    ctx.beginPath();
    ctx.moveTo(cx, cy - maxPx);
    ctx.lineTo(cx, cy + maxPx);
    ctx.moveTo(cx - maxPx, cy);
    ctx.lineTo(cx + maxPx, cy);
    ctx.stroke();

    ctx.fillStyle = "rgba(148, 163, 184, 0.85)";
    ctx.font = "bold 10px ui-monospace, Consolas, monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("N (-Z)", cx, cy - maxPx - 9);
    ctx.fillText("S (+Z)", cx, cy + maxPx + 9);
    ctx.fillText("W", cx - maxPx - 10, cy);
    ctx.fillText("E", cx + maxPx + 10, cy);

    // 3. Hazards
    if (state.radarLayers.hazards && Array.isArray(state.hazards)) {
      for (let i = 0; i < state.hazards.length; i++) {
        const hz = state.hazards[i];
        const hx = num(pick(hz, ["x"], NaN), NaN);
        const hzPos = num(pick(hz, ["z"], NaN), NaN);
        if (!Number.isFinite(hx) || !Number.isFinite(hzPos) || !state.player.hasPos) continue;
        const sx = cx + (hx - state.player.x) * scale;
        const sy = cy + (hzPos - state.player.z) * scale;
        if (!Number.isFinite(sx) || !Number.isFinite(sy)) continue;
        if (hz._explosive) {
          ctx.strokeStyle = "#fb7185";
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(sx, sy, 9, 0, Math.PI * 2);
          ctx.stroke();
        }
        ctx.strokeStyle = "rgba(239, 68, 68, 0.9)";
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(sx - 4, sy - 4);
        ctx.lineTo(sx + 4, sy + 4);
        ctx.moveTo(sx + 4, sy - 4);
        ctx.lineTo(sx - 4, sy + 4);
        ctx.stroke();
        const hzLabel = hz._explosive
          ? ("EXPLOSIVE: " + safeStr(pick(hz, ["type", "typeId", "name"], "tnt/creeper")) + (isFiniteNum(hz.fuseTicks) ? " fuse=" + hz.fuseTicks : ""))
          : ("HAZARD: " + safeStr(pick(hz, ["code", "type", "kind", "reason"], "risk")));
        state.radarHitTargets.push({
          sx: sx, sy: sy, r: 9,
          text: hzLabel + "\n(" + fmt(hx, 0) + ", " + fmt(hzPos, 0) + ")"
        });
      }
    }

    // 4. Entities
    if (state.radarLayers.entities && Array.isArray(state.entities)) {
      for (let i = 0; i < state.entities.length; i++) {
        const e = state.entities[i];
        const ex = num(pick(e, ["x"], NaN), NaN);
        const ez = num(pick(e, ["z"], NaN), NaN);
        if (!Number.isFinite(ex) || !Number.isFinite(ez) || !state.player.hasPos) continue;
        const dx = ex - state.player.x;
        const dz = ez - state.player.z;
        const sx = cx + dx * scale;
        const sy = cy + dz * scale;
        if (!Number.isFinite(sx) || !Number.isFinite(sy)) continue;
        if (Math.hypot(sx - cx, sy - cy) > maxPx + 6) continue;

        const typeId = safeStr(pick(e, ["typeId", "type", "name"], ""), "");
        const isCreeper = typeId.toLowerCase().indexOf("creeper") >= 0;
        const isHostile = Boolean(e.isHostile || e.hostile || isCreeper);
        const isProjectile = Boolean(e.isProjectile || e.projectile);
        const isPlayer = Boolean(e.isPlayer);
        const isVehicle = Boolean(e.isVehicle || e.vehicle);

        if (isHostile) {
          ctx.fillStyle = isCreeper ? "#fb7185" : "#ef4444";
          ctx.beginPath();
          ctx.moveTo(sx, sy - 5);
          ctx.lineTo(sx + 4.5, sy + 4);
          ctx.lineTo(sx - 4.5, sy + 4);
          ctx.closePath();
          ctx.fill();
          if (isCreeper) {
            ctx.strokeStyle = "rgba(251, 113, 133, 0.75)";
            ctx.lineWidth = 1.2;
            ctx.beginPath();
            ctx.arc(sx, sy, 8, 0, Math.PI * 2);
            ctx.stroke();
          }
        } else if (isProjectile) {
          ctx.fillStyle = "#f59e0b";
          ctx.beginPath();
          ctx.arc(sx, sy, 3, 0, Math.PI * 2);
          ctx.fill();
        } else if (isPlayer) {
          ctx.fillStyle = "#38bdf8";
          ctx.beginPath();
          ctx.arc(sx, sy, 4, 0, Math.PI * 2);
          ctx.fill();
        } else if (isVehicle) {
          ctx.fillStyle = "#a78bfa";
          ctx.beginPath();
          ctx.moveTo(sx, sy - 4.5);
          ctx.lineTo(sx + 4.5, sy);
          ctx.lineTo(sx, sy + 4.5);
          ctx.lineTo(sx - 4.5, sy);
          ctx.closePath();
          ctx.fill();
        } else if (e.isItem) {
          ctx.fillStyle = "#facc15";
          ctx.fillRect(sx - 2, sy - 2, 4, 4);
        } else {
          ctx.fillStyle = "#22c55e";
          ctx.beginPath();
          ctx.arc(sx, sy, 3.2, 0, Math.PI * 2);
          ctx.fill();
        }

        const label = safeStr(e.customName, "") || shortId(typeId) || "entity";
        const hpTxt = isFiniteNum(e.hp) ? " HP " + fmt(e.hp, 1) : "";
        const distTxt = isFiniteNum(e.distance) ? " · " + fmt(e.distance, 1) + "m" : "";
        state.radarHitTargets.push({ sx: sx, sy: sy, r: 8, text: label + hpTxt + distTxt });
      }
    }

    // 5. Directional audio blips (fading ring waves)
    const now = Date.now();
    state.audioBlips = state.audioBlips.filter(function (b) { return now - b.ts < AUDIO_BLIP_TTL_MS; });
    if (state.radarLayers.audio) {
      for (let i = 0; i < state.audioBlips.length; i++) {
        const b = state.audioBlips[i];
        const age = clamp((now - b.ts) / AUDIO_BLIP_TTL_MS, 0, 1);
        const alpha = Math.max(0.08, 1 - age);
        let sx = cx;
        let sy = cy;

        if (state.player.hasPos && isFiniteNum(b.x) && isFiniteNum(b.z)) {
          sx = cx + (b.x - state.player.x) * scale;
          sy = cy + (b.z - state.player.z) * scale;
        } else if (isFiniteNum(b.bearing)) {
          // Minecraft yaw: 0=+Z (south), 90=-X (west), 180=-Z (north), -90=+X (east)
          const absYawDeg = num(state.player.yaw, 0) + num(b.bearing, 0);
          const rad = (absYawDeg * Math.PI) / 180;
          const dist = Math.min(radiusBlocks * 0.92, Math.max(2, num(b.distance, radiusBlocks * 0.6)));
          sx = cx + (-Math.sin(rad)) * dist * scale;
          sy = cy + Math.cos(rad) * dist * scale;
        }
        if (!Number.isFinite(sx) || !Number.isFinite(sy)) continue;

        const dFromCenter = Math.hypot(sx - cx, sy - cy);
        if (dFromCenter > maxPx) {
          const k = maxPx / dFromCenter;
          sx = cx + (sx - cx) * k;
          sy = cy + (sy - cy) * k;
        }

        const cat = safeStr(b.category, "AMBIENT").toUpperCase();
        const rgb = cat === "DANGER" ? "239,68,68"
          : cat === "GUNSHOT" ? "249,115,22"
            : cat === "HOSTILE" ? "244,63,94"
              : cat === "MACHINE" ? "56,189,248"
                : "250,204,21";

        ctx.strokeStyle = "rgba(" + rgb + "," + alpha.toFixed(2) + ")";
        ctx.lineWidth = cat === "DANGER" || cat === "GUNSHOT" ? 2.2 : 1.5;
        ctx.beginPath();
        ctx.arc(sx, sy, 5 + age * 11, 0, Math.PI * 2);
        ctx.stroke();

        ctx.fillStyle = "rgba(" + rgb + "," + alpha.toFixed(2) + ")";
        ctx.beginPath();
        ctx.arc(sx, sy, 2.5, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 6. Player arrow (exact MC yaw orientation)
    const yawRad = (num(state.player.yaw, 0) * Math.PI) / 180;
    const fx = -Math.sin(yawRad);
    const fz = Math.cos(yawRad);
    const angle = Math.atan2(fz, fx);
    if (Number.isFinite(angle)) {
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(angle);
      ctx.fillStyle = "rgba(56, 189, 248, 0.14)";
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.arc(0, 0, Math.min(maxPx, 48), -0.52, 0.52);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = "#38bdf8";
      ctx.strokeStyle = "#07101b";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(9, 0);
      ctx.lineTo(-6, -5.5);
      ctx.lineTo(-3, 0);
      ctx.lineTo(-6, 5.5);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }
  }

  function recordAudioBlip(data) {
    if (!data || typeof data !== "object") return;
    const blip = {
      ts: num(data.ts, Date.now()),
      soundId: safeStr(data.soundId, ""),
      category: safeStr(data.category, "AMBIENT"),
      bearing: num(data.relativeBearingDeg, NaN),
      distance: num(data.distance, NaN),
      x: num(data.x, NaN),
      z: num(data.z, NaN)
    };
    state.audioBlips.push(blip);
    if (state.audioBlips.length > MAX_AUDIO_BLIPS) {
      state.audioBlips.splice(0, state.audioBlips.length - MAX_AUDIO_BLIPS);
    }
    drawRadar();
  }

  // ===== 3. LIVE EVENT CONSOLE (SSE) + REPL =====
  function topicToStream(topic, severity) {
    const t = safeStr(topic, "general").toLowerCase();
    const s = safeStr(severity, "INFO").toUpperCase();
    if (t === "error" || t === "errors" || s === "ERROR" || s === "FATAL") return "ERRORS";
    if (t === "audio" || t === "alert") return "AUDIO";
    if (t === "chat" || t === "toast" || t === "title" || t === "session" || t === "companion.chat" || t === "companion.voice_heard") return "CHAT";
    if (t === "task" || t === "survival" || t === "macro" || t === "companion.task") return "TASK";
    if (t === "companion.alert") return "AUDIO";
    return "LOG";
  }

  function formatEventMessage(topic, data) {
    if (!data || typeof data !== "object") return safeStr(data, "");
    const t = safeStr(topic, "").toLowerCase();
    if (t === "audio" || t === "alert") {
      const cat = safeStr(data.category, "AUDIO");
      const sid = shortId(data.soundId || "");
      const sub = data.subtitle ? " \"" + safeStr(data.subtitle) + "\"" : "";
      const brg = isFiniteNum(data.relativeBearingDeg) ? " brg=" + fmt(data.relativeBearingDeg, 0) + "°" : "";
      const dist = isFiniteNum(data.distance) ? " d=" + fmt(data.distance, 1) + "m" : "";
      return "[" + cat + "] " + sid + sub + brg + dist;
    }
    if (t === "companion.chat") {
      const cname = safeStr(pick(data, ["companionName", "companion", "name"], "AI"));
      const speaker = safeStr(pick(data, ["playerName", "sender", "speaker"], "player"));
      const msg = safeStr(pick(data, ["text", "message"], ""));
      return "[" + cname + "] <" + speaker + "> " + msg;
    }
    if (t === "companion.voice_heard") {
      const speaker = safeStr(pick(data, ["speaker_name", "speakerName", "speaker"], "player"));
      const dur = num(pick(data, ["duration_ms", "durationMs"], 0), 0);
      return "[VOICE] <" + speaker + "> " + dur + "ms (id=" + safeStr(pick(data, ["utterance_id", "utteranceId"], "")) + ")";
    }
    if (t === "companion.task" || t === "companion.alert") {
      const cname = safeStr(pick(data, ["companionName", "name"], "AI"));
      const msg = safeStr(pick(data, ["message", "status", "task", "summary"], ""), "");
      return "[" + cname + "] " + (msg || JSON.stringify(data));
    }
    if (t === "chat" || t === "title" || t === "toast") {
      const sender = data.sender ? "<" + safeStr(data.sender) + "> " : "";
      const title = data.title ? safeStr(data.title) + " " : "";
      const msg = safeStr(pick(data, ["message", "text", "subtitle", "description"], ""), "");
      return (sender + title + msg).trim() || JSON.stringify(data);
    }
    if (t === "task") {
      const tid = safeStr(pick(data, ["id", "taskId", "type"], "task"));
      const st = safeStr(pick(data, ["status", "event", "state"], ""));
      const prog = isFiniteNum(data.progress) ? " " + Math.round(data.progress * 100) + "%" : "";
      const err = data.error ? " — " + safeStr(data.error) : "";
      return tid + " [" + st + "]" + prog + err;
    }
    if (t === "error" || t === "errors") {
      const cls = safeStr(pick(data, ["class", "logger", "source"], ""), "");
      const msg = safeStr(pick(data, ["message", "error", "summary"], ""), "");
      return (cls ? cls + ": " : "") + (msg || JSON.stringify(data));
    }
    if (data.message !== undefined) {
      const lgr = data.logger ? "[" + shortId(String(data.logger).split(".").pop()) + "] " : "";
      return lgr + safeStr(data.message);
    }
    return JSON.stringify(data);
  }

  function stripSuppressedPrefix(msg) {
    const s = safeStr(msg, "");
    const m = SUPPRESSED_PREFIX_RE.exec(s);
    if (!m) return { text: s, suppressed: 0 };
    return { text: s.slice(m[0].length), suppressed: num(m[1], 0) };
  }

  function detectNoiseTag(topic, severity, data, msg) {
    if (data && typeof data.noiseTag === "string" && data.noiseTag.trim() !== "") {
      return data.noiseTag.trim();
    }
    const t = safeStr(topic, "").toLowerCase();
    const sev = safeStr(severity, "").toUpperCase();
    if (sev === "FATAL" || sev === "OFF") return "";
    const loggerLower = safeStr(data && data.logger, "").trim().toLowerCase();
    if (loggerLower.indexOf("com.oalgocraft") === 0 || loggerLower.indexOf("oalgomind") === 0 || loggerLower.indexOf("oalgocraft") === 0) {
      return "";
    }
    if (t !== "log" && t !== "error" && t !== "errors" && sev !== "WARN" && sev !== "ERROR") {
      return "";
    }
    const hay = safeStr(msg, "") + "\n" + safeStr(data && (data.stacktrace || data.throwable), "");
    for (let i = 0; i < OFFLINE_AUTH_PATTERNS.length; i++) {
      if (OFFLINE_AUTH_PATTERNS[i].test(hay)) return "offline_auth";
    }
    return "";
  }

  function normalizeLogSignature(topic, severity, logger, message) {
    const stripped = stripSuppressedPrefix(message);
    let base = stripped.text.replace(/[\r\n]+/g, " ");
    const t = safeStr(topic, "").toLowerCase();
    const sev = safeStr(severity, "").toUpperCase();
    if (t === "error" || t === "errors" || sev === "WARN" || sev === "ERROR" || sev === "FATAL") {
      base = base
        .replace(/\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?\b/g, "<ts>")
        .replace(/\b\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\b/g, "<ts>")
        .replace(/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b/gi, "<uuid>")
        .replace(/BlockPos\{[^}]*\}/g, "BlockPos{*}")
        .replace(/\(\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?\s*\)/g, "(*,*,*)")
        .replace(/Thread\[#\d+,/g, "Thread[#N,")
        .replace(/(?:0x|@)[0-9a-f]{4,}\b/gi, "<hex>")
        .replace(/-?\d+(?:\.\d+)?/g, "#");
    }
    base = base.replace(/\s+/g, " ").trim().toLowerCase();
    if (base.length > 180) base = base.slice(0, 180);
    return t + "|" + sev + "|" + safeStr(logger, "").toLowerCase() + "|" + base;
  }

  function formatCompactDetail(entry) {
    const lines = [];
    if (entry.count > 1) {
      lines.push("Burst summary: " + entry.count + " occurrences (" + formatTime(entry.firstTs) + " -> " + formatTime(entry.lastTs) + ")");
    }
    if (entry.noiseTag) {
      lines.push("Noise tag: " + entry.noiseTag);
    }
    if (entry.detail) {
      lines.push(entry.detail);
    }
    return lines.join("\n");
  }

  function pushConsoleEntry(ev) {
    const topic = safeStr(ev.topic, "log").toLowerCase();
    const severity = safeStr(ev.severity || (ev.data && ev.data.level) || "INFO", "INFO").toUpperCase();
    const data = ev.data && typeof ev.data === "object" ? ev.data : { message: safeStr(ev.message || ev.data, "") };
    const stream = topicToStream(topic, severity);
    const ts = num(ev.ts, Date.now());
    const seq = num(ev.seq, 0);
    const rawMessage = ev.message !== undefined ? safeStr(ev.message) : formatEventMessage(topic, data);
    const stripped = stripSuppressedPrefix(rawMessage);
    const dataSuppressed = Math.max(0, num(data.suppressedCount, 0));
    const prefixSuppressed = stripped.suppressed;
    const isSummary = Boolean(data.isBurstSummary) || dataSuppressed > 0 || prefixSuppressed > 0;
    const addCount = isSummary ? Math.max(dataSuppressed, prefixSuppressed) : Math.max(1, num(data.repeatCount || data.count, 1));
    const cleanMsg = isSummary ? stripped.text : rawMessage;
    const noiseTag = detectNoiseTag(topic, severity, data, cleanMsg);
    const logger = safeStr(data.logger || data.modHint || data.mod || "", "");
    const sigBaseMsg = data.message !== undefined ? stripSuppressedPrefix(safeStr(data.message)).text : cleanMsg;
    const sig = (topic === "log" || topic === "error" || topic === "errors")
      ? normalizeLogSignature(topic, severity, logger, sigBaseMsg)
      : "";

    if (seq > state.sseLastSeq) state.sseLastSeq = seq;
    if (topic === "audio" || topic === "alert") recordAudioBlip(data);
    if (topic === "task" && !state.ssePaused) loadTasksDebounced();
    if (topic.indexOf("companion.") === 0 && !state.ssePaused) refreshCompanionsDebounced();

    // Collapse identical SSE 'error' mirror immediately following a matching 'log' ERROR.
    if (topic === "error") {
      const logMirrorSig = normalizeLogSignature("log", severity, logger, sigBaseMsg);
      const mirrorEntry = state.burstIndex[logMirrorSig];
      if (mirrorEntry && Math.abs(ts - mirrorEntry.lastTs) <= 250) {
        return;
      }
    }

    // Burst collapse consecutive or windowed duplicates into an expandable xN badge.
    if (sig) {
      const existing = state.burstIndex[sig];
      if (existing && (isSummary || sig === state.lastBurstSig || (ts - existing.lastTs) <= BURST_WINDOW_MS)) {
        existing.count += addCount > 0 ? addCount : 0;
        existing.lastTs = Math.max(existing.lastTs, ts);
        existing.ts = existing.lastTs;
        if (!existing.noiseTag && noiseTag) existing.noiseTag = noiseTag;
        if (!existing.detail && data.stacktrace) existing.detail = safeStr(data.stacktrace);
        if (existing._domBadge) {
          existing._domBadge.textContent = "x" + existing.count;
          existing._domBadge.classList.remove("hidden");
        }
        if (existing._domTs) {
          existing._domTs.textContent = formatTime(existing.lastTs);
        }
        if (existing._domDetail) {
          existing._domDetail.textContent = formatCompactDetail(existing);
        }
        state.lastBurstSig = sig;
        updateTabCounts();
        return;
      }
    }

    const entry = {
      seq: seq,
      ts: ts,
      firstTs: ts,
      lastTs: ts,
      topic: topic,
      severity: severity,
      stream: stream,
      sig: sig,
      noiseTag: noiseTag,
      count: isSummary ? Math.max(1, addCount + 1) : addCount,
      message: cleanMsg,
      detail: data.stacktrace ? safeStr(data.stacktrace) : JSON.stringify(data, null, 2),
      isError: severity === "ERROR" || severity === "FATAL" || topic === "error" || topic === "errors",
      _domBadge: null,
      _domTs: null,
      _domDetail: null
    };

    state.entries.push(entry);
    if (sig) {
      state.burstIndex[sig] = entry;
      state.lastBurstSig = sig;
    } else {
      state.lastBurstSig = "";
    }

    if (state.entries.length > MAX_CONSOLE_ENTRIES) {
      const removed = state.entries.shift();
      if (removed && removed.sig && state.burstIndex[removed.sig] === removed) {
        delete state.burstIndex[removed.sig];
      }
    }

    updateTabCounts();
    if (!state.ssePaused && entryMatchesFilter(entry)) {
      appendLogRow(entry, true);
    }
  }

  function entryMatchesFilter(entry) {
    if (!state.showNoise && entry.noiseTag === "offline_auth") {
      return false;
    }
    if (state.activeStream !== "ALL") {
      if (state.activeStream === "ERRORS") {
        if (!entry.isError && entry.stream !== "ERRORS") return false;
      } else if (entry.stream !== state.activeStream) {
        return false;
      }
    }
    if (state.logLevel !== "ALL") {
      const minOrd = SEV_ORDER[state.logLevel] || 0;
      const curOrd = SEV_ORDER[entry.severity] !== undefined ? SEV_ORDER[entry.severity] : 1;
      if (curOrd < minOrd) return false;
    }
    if (state.logSearch) {
      const q = state.logSearch;
      const hay = (entry.topic + " " + entry.severity + " " + entry.noiseTag + " " + entry.message + " " + entry.detail).toLowerCase();
      if (hay.indexOf(q) < 0) return false;
    }
    return true;
  }

  function injectDedupeStyles() {
    if ($("oalgomind-dedupe-style")) return;
    const style = document.createElement("style");
    style.id = "oalgomind-dedupe-style";
    style.textContent =
      ".burst-badge{display:inline-block;margin-left:6px;padding:0 6px;border-radius:999px;font-size:10px;font-weight:700;" +
      "background:rgba(239,68,68,.24);color:#fecaca;border:1px solid rgba(239,68,68,.45);vertical-align:middle;cursor:pointer;}" +
      ".burst-badge.sev-warn{background:rgba(245,158,11,.22);color:#fde68a;border-color:rgba(245,158,11,.45);}" +
      ".burst-badge.sev-info{background:rgba(56,189,248,.18);color:#bae6fd;border-color:rgba(56,189,248,.4);}" +
      ".noise-pill{display:inline-block;margin-right:6px;padding:0 5px;border-radius:4px;font-size:9.5px;font-weight:700;" +
      "background:rgba(148,163,184,.16);color:#94a3b8;border:1px solid rgba(148,163,184,.3);}";
    document.head.appendChild(style);
  }

  function ensureNoiseToggleButton() {
    if ($("btnToggleNoise")) return;
    const clearBtn = $("btnClearConsole");
    if (!clearBtn || !clearBtn.parentNode) return;
    const btn = el("button", "btn btn-sm btn-toggle", "Noise: OFF (0)");
    btn.type = "button";
    btn.id = "btnToggleNoise";
    btn.title = "Show/hide tagged offline_auth log noise";
    btn.addEventListener("click", function () {
      state.showNoise = !state.showNoise;
      btn.classList.toggle("active", state.showNoise);
      updateTabCounts();
      renderConsoleFeed();
    });
    clearBtn.parentNode.insertBefore(btn, clearBtn);
  }

  function appendLogRow(entry, trimDom) {
    const feed = $("consoleFeed");
    if (!feed) return;
    const row = el("div", "log-row sev-" + entry.severity);
    const tsEl = el("span", "log-ts", formatTime(entry.lastTs || entry.ts));
    row.appendChild(tsEl);
    row.appendChild(el("span", "log-topic t-" + entry.topic.replace(/[^a-z0-9_-]/g, ""), entry.topic));
    row.appendChild(el("span", "log-sev s-" + entry.severity, entry.severity));

    const msgWrap = el("span", "log-msg", "");
    if (entry.noiseTag) {
      msgWrap.appendChild(el("span", "noise-pill mono", entry.noiseTag));
    }
    msgWrap.appendChild(document.createTextNode(entry.message));

    const badgeCls = "burst-badge mono" +
      (entry.severity === "WARN" ? " sev-warn" : entry.isError ? "" : " sev-info") +
      (entry.count > 1 ? "" : " hidden");
    const badge = el("span", badgeCls, "x" + entry.count);
    badge.title = "Click to expand burst details";
    msgWrap.appendChild(badge);
    row.appendChild(msgWrap);

    entry._domBadge = badge;
    entry._domTs = tsEl;
    entry._domDetail = null;

    const toggleDetail = function () {
      const existing = row.querySelector(".log-detail");
      if (existing) {
        existing.remove();
        entry._domDetail = null;
      } else {
        const pre = el("pre", "log-detail mono", formatCompactDetail(entry));
        entry._domDetail = pre;
        row.appendChild(pre);
      }
    };
    badge.addEventListener("click", function (ev) {
      ev.stopPropagation();
      toggleDetail();
    });
    row.addEventListener("click", toggleDetail);
    feed.appendChild(row);
    if (trimDom) {
      while (feed.childNodes.length > 600) {
        feed.removeChild(feed.firstChild);
      }
    }
    if (state.autoScroll) {
      feed.scrollTop = feed.scrollHeight;
    }
  }

  function renderConsoleFeed() {
    const feed = $("consoleFeed");
    if (!feed) return;
    for (let i = 0; i < state.entries.length; i++) {
      state.entries[i]._domBadge = null;
      state.entries[i]._domTs = null;
      state.entries[i]._domDetail = null;
    }
    feed.textContent = "";
    const filtered = state.entries.filter(entryMatchesFilter);
    const start = Math.max(0, filtered.length - 600);
    for (let i = start; i < filtered.length; i++) {
      appendLogRow(filtered[i], false);
    }
    if (state.autoScroll) {
      feed.scrollTop = feed.scrollHeight;
    }
  }

  function updateTabCounts() {
    const counts = { ALL: 0, LOG: 0, CHAT: 0, AUDIO: 0, ERRORS: 0, TASK: 0, NOISE: 0 };
    for (let i = 0; i < state.entries.length; i++) {
      const e = state.entries[i];
      if (e.noiseTag === "offline_auth") {
        counts.NOISE += Math.max(1, e.count);
        if (!state.showNoise) continue;
      }
      counts.ALL++;
      counts[e.stream] = (counts[e.stream] || 0) + 1;
      if (e.isError && e.stream !== "ERRORS") {
        counts.ERRORS = (counts.ERRORS || 0) + 1;
      }
    }
    state.counts = counts;
    const keys = ["ALL", "LOG", "CHAT", "AUDIO", "ERRORS", "TASK"];
    for (let i = 0; i < keys.length; i++) {
      const k = keys[i];
      const node = $("cnt-" + k);
      if (node) node.textContent = String(state.counts[k] || 0);
    }
    const noiseBtn = $("btnToggleNoise");
    if (noiseBtn) {
      noiseBtn.textContent = "Noise: " + (state.showNoise ? "ON" : "OFF") + " (" + counts.NOISE + ")";
    }
  }

  function disconnectSse() {
    if (state.sse) {
      try { state.sse.close(); } catch (_e) { /* ignore */ }
      state.sse = null;
    }
    state.sseConnected = false;
    $("sseStatus").textContent = "sse: off";
  }

  function connectSse() {
    disconnectSse();
    if (!state.token || state.authError) return;
    const sinceParam = state.sseLastSeq > 0 ? "&since=" + state.sseLastSeq : "&since=0";
    const url = withTokenUrl("/events?topics=*" + sinceParam);
    $("sseStatus").textContent = "sse: connecting…";
    const es = new EventSource(url);
    state.sse = es;

    const topics = ["message", "log", "chat", "toast", "title", "session", "audio", "alert", "error", "errors", "task", "survival", "macro", "general", "companion.chat", "companion.task", "companion.alert", "companion.voice_heard", "companion.voice_ptt", "companion.roster"];
    const handler = function (ev) {
      if (!ev || !ev.data) return;
      try {
        const parsed = JSON.parse(ev.data);
        if (ev.lastEventId) {
          const eid = num(ev.lastEventId, 0);
          if (eid > state.sseLastSeq) state.sseLastSeq = eid;
        }
        pushConsoleEntry(parsed);
      } catch (_e) {
        pushConsoleEntry({ topic: ev.type || "log", severity: "INFO", message: ev.data, data: { raw: ev.data } });
      }
    };
    for (let i = 0; i < topics.length; i++) {
      es.addEventListener(topics[i], handler);
    }
    es.onopen = function () {
      state.sseConnected = true;
      $("sseStatus").textContent = "sse: live";
      setConnBadge("live", "LIVE SSE");
    };
    es.onerror = function () {
      state.sseConnected = false;
      $("sseStatus").textContent = "sse: retrying…";
      if (state.connected && state.token && !state.authError) {
        setConnBadge("warn", "POLLING");
      }
    };
  }

  async function submitRepl(rawInput) {
    const line = (rawInput || "").trim();
    if (!line) return;
    state.replHistory.unshift(line);
    if (state.replHistory.length > 50) state.replHistory.pop();
    state.replHistIdx = -1;

    pushConsoleEntry({ topic: "repl", severity: "INFO", message: "> " + line, data: { input: line } });
    try {
      if (line.startsWith("/")) {
        const cmd = line.slice(1).trim();
        const res = await callRpc("world.command", { command: cmd, cmd: cmd });
        pushConsoleEntry({ topic: "repl", severity: "OK", message: "cmd ok: " + JSON.stringify(res), data: res || {} });
      } else if (line.startsWith("rpc ") || line.startsWith("!")) {
        const body = line.startsWith("rpc ") ? line.slice(4).trim() : line.slice(1).trim();
        const sp = body.indexOf(" ");
        const method = sp >= 0 ? body.slice(0, sp).trim() : body;
        const paramStr = sp >= 0 ? body.slice(sp + 1).trim() : "{}";
        let params = {};
        if (paramStr) {
          params = JSON.parse(paramStr);
        }
        const res = await callRpc(method, params);
        const summary = JSON.stringify(res);
        pushConsoleEntry({
          topic: "repl",
          severity: "OK",
          message: method + " -> " + (summary.length > 180 ? summary.slice(0, 180) + "…" : summary),
          data: res || {}
        });
      } else {
        const msg = line.toLowerCase().startsWith("chat ") ? line.slice(5) : line;
        const res = await callRpc("chat.send", { message: msg, text: msg });
        pushConsoleEntry({ topic: "repl", severity: "OK", message: "sent chat: " + msg, data: res || {} });
      }
    } catch (e) {
      pushConsoleEntry({ topic: "repl", severity: "ERROR", message: "ERR: " + e.message, data: { error: e.message } });
    }
  }

  // ===== 4. UNIVERSAL UI INSPECTOR & CONTROLLER =====
  async function refreshUi() {
    if (!state.token || state.authError) return;
    try {
      const ui = await apiFetch("/ui?includeTooltips=true");
      state.uiSnapshot = ui;
      renderUiSnapshot(ui);
    } catch (_e) { /* quiet when disconnected */ }
  }

  function renderUiSnapshot(ui) {
    if (!ui || !ui.open) {
      $("uiStatusBadge").textContent = "closed";
      $("uiScreenTitle").textContent = "No active screen";
      $("uiScreenClass").textContent = "";
      $("uiScreenDims").textContent = "—";
      $("uiWidgetCount").textContent = "0";
      $("uiSlotCount").textContent = "0";
      $("uiWidgetsList").textContent = "";
      $("uiWidgetsList").appendChild(el("div", "empty-state tiny muted", "No open Screen. Press E / open a machine / click Inv."));
      $("uiSlotsGrid").textContent = "";
      $("uiSlotsGrid").appendChild(el("div", "empty-state tiny muted", "No container menu open."));
      $("uiExtrasPre").textContent = "{}";
      return;
    }

    const widgets = Array.isArray(ui.widgets) ? ui.widgets : [];
    const slots = Array.isArray(ui.slots) ? ui.slots : [];
    $("uiStatusBadge").textContent = ui.isContainer ? ("container #" + num(ui.containerId, -1)) : "screen";
    $("uiScreenTitle").textContent = safeStr(ui.title, "(untitled)") || "(untitled)";
    $("uiScreenClass").textContent = safeStr(ui.screenClass, "");
    $("uiScreenDims").textContent = num(ui.screenWidth, 0) + "×" + num(ui.screenHeight, 0) +
      (ui.isContainer ? (" · gui " + num(ui.imageWidth, 0) + "×" + num(ui.imageHeight, 0)) : "");
    $("uiWidgetCount").textContent = String(widgets.length);
    $("uiSlotCount").textContent = String(slots.length);

    // EditBox selector
    const editSel = $("uiEditTarget");
    const prevVal = editSel.value;
    editSel.textContent = "";
    editSel.appendChild(new Option("Focused box", ""));
    for (let i = 0; i < widgets.length; i++) {
      const w = widgets[i];
      const cls = safeStr(pick(w, ["class", "type", "widgetClass", "simpleClass"], ""), "").toLowerCase();
      if (cls.indexOf("editbox") >= 0 || cls.indexOf("textfield") >= 0 || w.value !== undefined) {
        const idx = num(pick(w, ["index", "widgetIndex"], i), i);
        editSel.appendChild(new Option("#" + idx + " " + safeStr(w.value || w.message || "EditBox").slice(0, 18), String(idx)));
      }
    }
    editSel.value = prevVal;

    // Widgets list
    const wList = $("uiWidgetsList");
    wList.textContent = "";
    if (!widgets.length) {
      wList.appendChild(el("div", "empty-state tiny muted", "No widgets detected on this screen."));
    } else {
      for (let i = 0; i < widgets.length; i++) {
        const w = widgets[i];
        const idx = num(pick(w, ["index", "widgetIndex"], i), i);
        const active = w.active !== false;
        const row = el("div", "widget-row" + (active ? "" : " inactive"));
        const info = el("div", "widget-info");
        const label = safeStr(pick(w, ["message", "text", "label", "value"], ""), "") || "(no label)";
        const clsName = safeStr(pick(w, ["simpleClass", "type", "class"], "Widget"), "Widget");
        info.appendChild(el("div", "widget-title", "#" + idx + " " + label));
        info.appendChild(el("div", "widget-sub mono",
          clsName.split(".").pop() + " · (" + num(w.x, 0) + "," + num(w.y, 0) + " " + num(w.width, 0) + "×" + num(w.height, 0) + ")" +
          (w.focused ? " · FOCUS" : "") + (w.hovered ? " · HOVER" : "") + (w.value !== undefined ? " · val=\"" + safeStr(w.value) + "\"" : "")));
        const btns = el("div", "widget-btns");
        const btnL = el("button", "btn btn-sm btn-primary", "Click");
        btnL.type = "button";
        btnL.addEventListener("click", function () { clickUiWidget(idx, 0); });
        const btnR = el("button", "btn btn-sm btn-ghost", "R");
        btnR.type = "button";
        btnR.title = "Right-click widget";
        btnR.addEventListener("click", function () { clickUiWidget(idx, 1); });
        btns.appendChild(btnL);
        btns.appendChild(btnR);
        row.appendChild(info);
        row.appendChild(btns);
        wList.appendChild(row);
      }
    }

    // Carried item
    const carried = ui.carriedItem && typeof ui.carriedItem === "object" ? ui.carriedItem : {};
    const cId = safeStr(pick(carried, ["itemId", "id"], ""), "");
    $("uiCarriedLabel").textContent = cId ? ("Carried: " + shortId(cId) + " ×" + num(carried.count, 1)) : "Carried: empty";

    // Slots grid
    const grid = $("uiSlotsGrid");
    grid.textContent = "";
    if (!slots.length) {
      grid.appendChild(el("div", "empty-state tiny muted", "No container slots."));
    } else {
      for (let i = 0; i < slots.length; i++) {
        const s = slots[i];
        const sIdx = num(pick(s, ["index", "slotIndex"], i), i);
        const itemId = safeStr(pick(s, ["itemId", "id"], ""), "");
        const count = num(s.count, 0);
        const isEmpty = !itemId || itemId === "minecraft:air" || count <= 0;
        const cell = el("button", "slot-cell" + (isEmpty ? " empty" : ""));
        cell.type = "button";
        cell.appendChild(el("span", "slot-idx mono", "#" + sIdx + (s.section ? " " + safeStr(s.section).slice(0, 3) : "")));
        const dName = isEmpty ? "empty" : (safeStr(s.displayName, "") || shortId(itemId));
        cell.appendChild(el("span", "slot-name", dName));
        const foot = el("span", "slot-foot mono", isEmpty ? "" : ("×" + count));
        cell.appendChild(foot);

        const maxDmg = num(s.maxDamage, 0);
        const dmg = num(s.damage, 0);
        if (maxDmg > 0 && dmg > 0) {
          const pct = clamp(((maxDmg - dmg) / maxDmg) * 100, 0, 100);
          const dur = el("div", "slot-dur");
          const bar = document.createElement("span");
          bar.style.width = pct + "%";
          bar.style.background = pct < 25 ? "#ef4444" : pct < 60 ? "#f59e0b" : "#22c55e";
          dur.appendChild(bar);
          cell.appendChild(dur);
        }

        cell.addEventListener("mouseenter", function () {
          const tip = Array.isArray(s.tooltipLines) && s.tooltipLines.length ? " | " + s.tooltipLines.join(" / ") : "";
          $("uiSlotHover").textContent = "Slot #" + sIdx + " " + (isEmpty ? "empty" : (itemId + " ×" + count + tip));
        });
        cell.addEventListener("click", function () {
          clickUiSlot(sIdx);
        });
        grid.appendChild(cell);
      }
    }

    // Mod extras
    $("uiExtrasPre").textContent = JSON.stringify(ui.modExtras || {}, null, 2);
  }

  async function clickUiWidget(widgetIndex, button) {
    try {
      await callRpc("ui.click", { widgetIndex: widgetIndex, button: button });
      setTimeout(refreshUi, 140);
    } catch (e) {
      toast("ui.click failed: " + e.message, "err");
    }
  }

  async function clickUiSlot(slotIndex) {
    const action = $("slotActionSelect").value || "pickup";
    try {
      await callRpc("ui.slot", { slotIndex: slotIndex, action: action, button: action === "right_click" ? 1 : 0 });
      setTimeout(refreshUi, 120);
    } catch (e) {
      toast("ui.slot failed: " + e.message, "err");
    }
  }

  async function sendUiKey(keyName) {
    try {
      await callRpc("ui.key", { key: keyName, action: "tap" });
      setTimeout(refreshUi, 180);
    } catch (e) {
      toast("ui.key " + keyName + " failed: " + e.message, "err");
    }
  }

  // ===== 4B. AI COMPANIONS, VOICE & CO-OP DEBUG =====
  let companionDebounce = null;
  function refreshCompanionsDebounced() {
    if (companionDebounce) return;
    companionDebounce = setTimeout(function () {
      companionDebounce = null;
      refreshCompanions();
    }, 500);
  }

  async function refreshCompanions() {
    if (!state.token || state.authError) return;
    try {
      const res = await callRpc("companion.list", {});
      const list = Array.isArray(res && res.companions) ? res.companions : [];
      state.companions = list;
      if (res && res.voice && typeof res.voice === "object") {
        state.voiceStatus = res.voice;
      }
      renderCompanions();
    } catch (_e) {
      renderCompanions();
    }
    try {
      const vs = await callRpc("companion.voice_status", {});
      if (vs && typeof vs === "object") {
        state.voiceStatus = vs;
        renderVoiceStatus();
      }
    } catch (_e) { /* optional */ }
  }

  function renderVoiceStatus() {
    const v = state.voiceStatus || {};
      const avail = Boolean(v.available);
    const listening = Boolean(pick(v, ["hearingEnabled", "hearing_enabled"], true));
    const muted = Boolean(pick(v, ["mutedByMe", "muted"], false));
    const badge = $("svcStatusBadge");
    if (badge) badge.textContent = avail ? "svc: live" : "svc: off";
    const btnL = $("btnVoiceListenToggle");
    const lblL = $("voiceListenLabel");
    if (btnL) btnL.classList.toggle("active", listening);
    if (lblL) lblL.textContent = "Listen: " + (listening ? "ON" : "OFF");
    const btnM = $("btnVoiceMuteToggle");
    if (btnM) {
      btnM.textContent = muted ? "Unmute Me" : "Mute Me";
      btnM.classList.toggle("btn-danger", muted);
    }
    const meta = $("compVoiceRecentMeta");
    if (meta) meta.textContent = num(pick(v, ["recentCount", "recent_utterance_count"], 0), 0) + " heard";
  }

  function renderCompanions() {
    renderVoiceStatus();
    const list = state.companions || [];
    const cnt = $("companionCountBadge");
    if (cnt) cnt.textContent = list.length + " active";

    const sel = $("compTargetSelect");
    if (sel) {
      const prev = sel.value;
      sel.textContent = "";
      sel.appendChild(new Option("Nearest / Default", ""));
      for (let i = 0; i < list.length; i++) {
        const c = list[i];
        const cname = safeStr(c.name, "AI");
        sel.appendChild(new Option(cname, cname));
      }
      sel.value = prev;
    }

    const wrap = $("companionCardsList");
    if (!wrap) return;
    wrap.textContent = "";
    if (!list.length) {
      wrap.appendChild(el("div", "empty-state tiny muted", "No active companions. Pick a preset and click Summon."));
      return;
    }

    for (let i = 0; i < list.length; i++) {
      const c = list[i];
      const name = safeStr(c.name, "Companion");
      const role = safeStr(c.role, "assistant");
      const aiMode = safeStr(c.aiMode, "hybrid");
      const hp = num(pick(c, ["hp", "health"], 20), 20);
      const maxHp = Math.max(1, num(pick(c, ["maxHp", "maxHealth"], 20), 20));
      const food = num(pick(c, ["food", "foodLevel"], 20), 20);
      const speaking = Boolean(c.speaking);
      const hearing = Boolean(c.voiceHearing);
      const task = safeStr(c.activeTask, "idle");
      const statusText = safeStr(c.statusText, "");
      const dist = isFiniteNum(c.distance) ? fmt(c.distance, 1) + "m" : (isFiniteNum(c.x) ? fmt(c.x, 0) + "," + fmt(c.y, 0) + "," + fmt(c.z, 0) : "—");

      const card = el("div", "comp-card" + (speaking ? " is-speaking" : hearing ? " is-hearing" : ""));
      const head = el("div", "comp-card-head");
      const nameWrap = el("div", "comp-card-name-wrap");
      const dot = el("span", "comp-speak-dot" + (speaking ? " speaking" : hearing ? " hearing" : ""));
      dot.title = speaking ? "Speaking" : hearing ? "Hearing" : "Idle";
      nameWrap.appendChild(dot);
      nameWrap.appendChild(el("span", "comp-name", name));
      head.appendChild(nameWrap);

      const badges = el("div", "comp-badges");
      badges.appendChild(el("span", "comp-role-pill", role));
      badges.appendChild(el("span", "comp-mode-pill", aiMode));
      head.appendChild(badges);
      card.appendChild(head);

      const vRow = el("div", "comp-vitals-row");
      const hpBox = el("div", "comp-mini-meter");
      hpBox.appendChild(el("span", "muted", "HP"));
      const hpTrack = el("div", "meter-track");
      const hpFill = el("div", "meter-fill meter-hp");
      hpFill.style.width = clamp((hp / maxHp) * 100, 0, 100) + "%";
      hpTrack.appendChild(hpFill);
      hpBox.appendChild(hpTrack);
      hpBox.appendChild(el("span", "mono", fmt(hp, 0)));

      const foodBox = el("div", "comp-mini-meter");
      foodBox.appendChild(el("span", "muted", "FD"));
      const fdTrack = el("div", "meter-track");
      const fdFill = el("div", "meter-fill meter-food");
      fdFill.style.width = clamp((food / 20) * 100, 0, 100) + "%";
      fdTrack.appendChild(fdFill);
      foodBox.appendChild(fdTrack);
      foodBox.appendChild(el("span", "mono", fmt(food, 0)));
      vRow.appendChild(hpBox);
      vRow.appendChild(foodBox);
      card.appendChild(vRow);

      card.appendChild(el("div", "comp-task-line mono", task + (statusText ? " · " + statusText : "") + " · " + dist));

      const acts = el("div", "comp-card-actions");
      const mkBtn = function (label, cls, method, params) {
        const b = el("button", "btn btn-sm " + cls, label);
        b.type = "button";
        b.addEventListener("click", function () {
          callRpc(method, params)
            .then(function () { toast(name + ": " + label, "ok"); refreshCompanions(); })
            .catch(function (err) { toast(method + " failed: " + err.message, "err"); });
        });
        return b;
      };
      acts.appendChild(mkBtn("TP", "btn-ghost", "companion.teleport", { name: name }));
      acts.appendChild(mkBtn("Follow", "btn-secondary", "companion.follow", { name: name }));
      acts.appendChild(mkBtn("Stay", "btn-ghost", "companion.stay", { name: name }));
      acts.appendChild(mkBtn("Guard", "btn-secondary", "companion.guard", { name: name }));
      acts.appendChild(mkBtn("Stop", "btn-ghost", "companion.stop", { name: name }));
      acts.appendChild(mkBtn("Dismiss", "btn-danger", "companion.dismiss", { name: name }));
      card.appendChild(acts);
      wrap.appendChild(card);
    }
  }

  function arrayBufferToBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    const chunk = 8192;
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(binary);
  }

  function showCompDebugResult(obj) {
    const pre = $("compDebugOut");
    if (pre) pre.textContent = JSON.stringify(obj, null, 2);
    if (obj && isFiniteNum(obj.tps)) {
      const mini = $("compPerfMini");
      if (mini) mini.textContent = "TPS: " + fmt(obj.tps, 1) + (isFiniteNum(obj.meanMspt) ? " (" + fmt(obj.meanMspt, 1) + "ms)" : "");
    }
  }

  // ===== 5. FACTORIES (49), KNOWLEDGE & TASKS =====
  async function loadFactoryManifest(silent) {
    try {
      const res = await callRpc("factory.load_manifest", {});
      const list = pick(res, ["factories", "schematics", "items"], []);
      if (Array.isArray(list)) {
        state.factories = list;
        if (isFiniteNum(res.floor_y)) state.floorY = res.floor_y;
      } else if (res && res.part1 || res.part2) {
        const merged = [];
        if (res.part1 && Array.isArray(res.part1.schematics)) merged.push.apply(merged, res.part1.schematics);
        if (res.part2 && Array.isArray(res.part2.schematics)) merged.push.apply(merged, res.part2.schematics);
        state.factories = merged;
      }
      $("factoryTotalBadge").textContent = String(state.factories.length);
      buildDistrictChips();
      renderFactories();
      if (!silent) toast("Loaded " + state.factories.length + " factories", "ok");
    } catch (e) {
      if (!silent) toast("Manifest load failed: " + e.message, "err");
    }
  }

  function buildDistrictChips() {
    const bar = $("districtFilterBar");
    bar.textContent = "";
    const districts = ["ALL"];
    for (let i = 1; i <= 14; i++) districts.push("D" + i);
    for (let i = 0; i < districts.length; i++) {
      const d = districts[i];
      const chip = el("button", "chip" + (state.factoryDistrict === d ? " active" : ""), d);
      chip.type = "button";
      chip.addEventListener("click", function () {
        state.factoryDistrict = d;
        buildDistrictChips();
        renderFactories();
      });
      bar.appendChild(chip);
    }
  }

  function renderFactories() {
    const grid = $("factoriesGrid");
    grid.textContent = "";
    let passCnt = 0;
    let failCnt = 0;
    let pendingCnt = 0;

    for (let i = 0; i < state.factories.length; i++) {
      const f = state.factories[i];
      const st = (state.factoryStatus[f.name] && state.factoryStatus[f.name].status) || "pending";
      if (st === "pass") passCnt++;
      else if (st === "fail") failCnt++;
      else pendingCnt++;
    }
    $("factoryStatsBar").textContent = "PASS: " + passCnt + " · FAIL: " + failCnt + " · Pending: " + pendingCnt;

    const q = state.factorySearch.toLowerCase();
    const filtered = state.factories.filter(function (f) {
      if (state.factoryDistrict !== "ALL" && safeStr(f.district, "").toUpperCase() !== state.factoryDistrict) return false;
      if (q) {
        const hay = (safeStr(f.name) + " " + safeStr(f.mod) + " " + safeStr(f.district)).toLowerCase();
        if (hay.indexOf(q) < 0) return false;
      }
      return true;
    });

    if (!filtered.length) {
      grid.appendChild(el("div", "empty-state tiny muted", state.factories.length ? "No factories match filter." : "Click Load Manifest to load all 49 factories."));
      return;
    }

    for (let i = 0; i < filtered.length; i++) {
      const f = filtered[i];
      const name = safeStr(f.name, "factory");
      const rec = state.factoryStatus[name] || { status: "pending" };
      const card = el("div", "factory-card st-" + rec.status);

      const head = el("div", "fc-head");
      const titleWrap = el("div", "");
      titleWrap.appendChild(el("span", "fc-dist", safeStr(f.district, "D?")));
      titleWrap.appendChild(el("span", "fc-title", name));
      head.appendChild(titleWrap);
      head.appendChild(el("span", "fc-status st-" + rec.status, rec.status.toUpperCase()));
      card.appendChild(head);

      const ox = num(f.grid_x, 0);
      const oy = num(pick(f, ["floor_y", "grid_y"], state.floorY), state.floorY);
      const oz = num(f.grid_z, 0);
      const sz = Array.isArray(f.size) ? f.size.join("×") : "?";
      const checks = Array.isArray(f.machines_to_verify) ? f.machines_to_verify : [];
      const guis = Array.isArray(f.gui_targets) ? f.gui_targets : [];
      card.appendChild(el("div", "fc-meta mono", safeStr(f.mod, "") + " · (" + ox + "," + oy + "," + oz + ") · " + sz));
      card.appendChild(el("div", "tiny muted", checks.length + " checks · " + guis.length + " GUI targets"));

      const actions = el("div", "fc-actions");
      const bBuild = el("button", "btn btn-sm btn-primary", "Build");
      bBuild.type = "button";
      bBuild.addEventListener("click", function () { buildFactory(f); });
      const bVerify = el("button", "btn btn-sm btn-success", "Verify");
      bVerify.type = "button";
      bVerify.addEventListener("click", function () { verifyFactory(f); });
      const bTp = el("button", "btn btn-sm btn-ghost", "TP");
      bTp.type = "button";
      bTp.addEventListener("click", function () {
        callRpc("world.set_state", { teleport: { x: ox + 6, y: oy + 10, z: oz - 8 } })
          .then(function () { toast("Teleported to " + name, "ok"); })
          .catch(function (e) { toast("TP failed: " + e.message, "err"); });
      });
      const bExp = el("button", "btn btn-sm btn-ghost", state.factoryExpanded[name] ? "Hide" : "Checks");
      bExp.type = "button";
      bExp.addEventListener("click", function () {
        state.factoryExpanded[name] = !state.factoryExpanded[name];
        renderFactories();
      });
      actions.appendChild(bBuild);
      actions.appendChild(bVerify);
      actions.appendChild(bTp);
      actions.appendChild(bExp);
      card.appendChild(actions);

      if (state.factoryExpanded[name]) {
        const det = el("div", "fc-details");
        if (rec.detail) det.appendChild(el("div", "tiny muted mono", rec.detail));
        for (let c = 0; c < checks.length; c++) {
          const chk = checks[c];
          const resChk = rec.checks && rec.checks[c];
          const row = el("div", "fc-check-row");
          row.appendChild(el("span", "", safeStr(chk.label, "Check " + (c + 1)) + " (" + safeStr(chk.proof_type) + ")"));
          const ok = resChk ? (resChk.passed === true || resChk.ok === true) : null;
          row.appendChild(el("span", "mono tiny " + (ok === true ? "btn-success" : ok === false ? "btn-danger" : "muted"),
            ok === true ? "PASS" : ok === false ? "FAIL" : "—"));
          det.appendChild(row);
        }
        for (let g = 0; g < guis.length; g++) {
          const gt = guis[g];
          const row = el("div", "fc-check-row");
          row.appendChild(el("span", "", "GUI: " + safeStr(gt.label, "target")));
          const bOpen = el("button", "btn btn-sm btn-ghost", "Open");
          bOpen.type = "button";
          bOpen.addEventListener("click", function () {
            callRpc("block.interact", {
              x: ox + num(gt.dx, 0),
              y: oy + num(gt.dy, 0),
              z: oz + num(gt.dz, 0),
              assemble_clicks: num(gt.assemble_clicks, 0)
            }).then(function (r) {
              toast("Opened " + safeStr(r && r.screenClass || gt.label), "ok");
              setTimeout(refreshUi, 200);
            }).catch(function (e) { toast("Open GUI failed: " + e.message, "err"); });
          });
          row.appendChild(bOpen);
          det.appendChild(row);
        }
        card.appendChild(det);
      }

      grid.appendChild(card);
    }
  }

  async function buildFactory(f) {
    const name = f.name;
    const ox = num(f.grid_x, 0);
    const oy = num(pick(f, ["floor_y", "grid_y"], state.floorY), state.floorY);
    const oz = num(f.grid_z, 0);
    state.factoryStatus[name] = { status: "running", detail: "Building…" };
    renderFactories();
    try {
      const res = await callRpc("schematic.build", {
        name: name,
        x: ox, y: oy, z: oz,
        originX: ox, originY: oy, originZ: oz,
        mode: "test",
        postPlaceCmds: Array.isArray(f.post_place_cmds) ? f.post_place_cmds : []
      });
      state.factoryStatus[name] = {
        status: "built",
        detail: "Built " + safeStr(res && (res.matched !== undefined ? res.matched + "/" + res.total : res.taskId || "ok"))
      };
      toast("Build requested: " + name, "ok");
    } catch (e) {
      state.factoryStatus[name] = { status: "fail", detail: e.message };
      toast("Build failed: " + e.message, "err");
    }
    renderFactories();
  }

  async function verifyFactory(f) {
    const name = f.name;
    const ox = num(f.grid_x, 0);
    const oy = num(pick(f, ["floor_y", "grid_y"], state.floorY), state.floorY);
    const oz = num(f.grid_z, 0);
    state.factoryStatus[name] = { status: "running", detail: "Verifying BEFORE→AFTER…" };
    state.factoryExpanded[name] = true;
    renderFactories();
    try {
      const res = await callRpc("factory.verify", {
        name: name,
        originX: ox, originY: oy, originZ: oz,
        x: ox, y: oy, z: oz,
        waitTicks: 120,
        checks: Array.isArray(f.machines_to_verify) ? f.machines_to_verify : []
      });
      const checks = Array.isArray(res && (res.checks || res.results)) ? (res.checks || res.results) : [];
      const passed = Boolean(res && (res.passed === true || res.allPassed === true));
      state.factoryStatus[name] = {
        status: passed ? "pass" : "fail",
        detail: safeStr(res && (res.summary || (passed ? "All checks passed" : "Check(s) failed"))),
        checks: checks
      };
      toast(name + ": " + (passed ? "PASS" : "FAIL"), passed ? "ok" : "err");
    } catch (e) {
      state.factoryStatus[name] = { status: "fail", detail: e.message };
      toast("Verify failed: " + e.message, "err");
    }
    renderFactories();
  }

  // ===== KNOWLEDGE SEARCH =====
  async function runKnowledgeSearch() {
    const mode = $("knowledgeMode").value || "all";
    const q = ($("knowledgeQuery").value || "").trim();
    const out = $("knowledgeResults");
    out.textContent = "";
    out.appendChild(el("div", "empty-state tiny muted", "Querying " + mode + "…"));
    try {
      let data;
      if (mode === "recipe") {
        data = await apiFetch("/knowledge/recipe?item=" + encodeURIComponent(q));
      } else if (mode === "uses") {
        data = await callRpc("knowledge.uses", { item: q, limit: 40 });
      } else if (mode === "tree") {
        data = await callRpc("knowledge.recipe_tree", { item: q, depth: 3 });
      } else if (mode === "playbook") {
        data = await apiFetch("/knowledge/playbook?topic=" + encodeURIComponent(q));
      } else if (mode === "quests") {
        data = await callRpc("knowledge.quests", { query: q, limit: 30 });
      } else if (mode === "guides") {
        data = await callRpc("knowledge.guides", { query: q, limit: 25 });
      } else if (mode === "kubejs") {
        data = await callRpc("knowledge.kubejs", { query: q, limit: 30 });
      } else if (mode === "ages") {
        data = await callRpc("knowledge.ages", { query: q });
      } else {
        data = await apiFetch("/knowledge/search?q=" + encodeURIComponent(q) + "&type=" + encodeURIComponent(mode) + "&limit=40");
      }
      renderKnowledgeResults(data, mode);
    } catch (e) {
      out.textContent = "";
      out.appendChild(el("div", "empty-state tiny", "Error: " + e.message));
    }
  }

  function renderKnowledgeResults(data, mode) {
    const out = $("knowledgeResults");
    out.textContent = "";
    const list = pick(data, ["results", "recipes", "uses", "quests", "guides", "scripts", "mods", "items", "entries", "ages", "topics"], null);
    if (Array.isArray(list) && list.length > 0) {
      $("bottomSummary").textContent = list.length + " results (" + mode + ")";
      for (let i = 0; i < list.length; i++) {
        const it = list[i];
        const card = el("div", "k-card");
        if (typeof it === "string") {
          card.appendChild(el("div", "k-title mono", it));
        } else {
          const head = el("div", "k-head");
          const title = safeStr(pick(it, ["displayName", "name", "title", "id", "modId", "output", "file", "topic"], "entry"));
          head.appendChild(el("span", "k-title", title));
          head.appendChild(el("span", "k-kind", safeStr(pick(it, ["kind", "type", "chapter", "modId"], mode))));
          card.appendChild(head);
          const idLine = pick(it, ["id", "recipeId", "path"], "");
          if (idLine && idLine !== title) card.appendChild(el("div", "tiny muted mono", safeStr(idLine)));
          const desc = pick(it, ["description", "excerpt", "summary", "text"], "");
          if (desc) card.appendChild(el("div", "k-body", safeStr(desc)));
          else card.appendChild(el("pre", "k-body mono", JSON.stringify(it, null, 2)));
        }
        out.appendChild(card);
      }
      return;
    }
    const card = el("div", "k-card k-card-wide");
    card.appendChild(el("div", "k-head", ""));
    card.appendChild(el("pre", "k-body mono", JSON.stringify(data, null, 2)));
    out.appendChild(card);
  }

  // ===== TASKS =====
  let taskDebounce = null;
  function loadTasksDebounced() {
    if (taskDebounce) return;
    taskDebounce = setTimeout(function () {
      taskDebounce = null;
      loadTasks();
    }, 350);
  }

  async function loadTasks() {
    if (!state.token || state.authError) return;
    try {
      const inc = $("tasksIncludeDone").checked;
      const res = await apiFetch("/tasks?includeDone=" + (inc ? "true" : "false"));
      const tasks = Array.isArray(res && res.tasks) ? res.tasks : [];
      renderTasks(tasks);
    } catch (_e) { /* quiet */ }
  }

  function renderTasks(tasks) {
    const list = $("tasksList");
    list.textContent = "";
    let active = 0;
    for (let i = 0; i < tasks.length; i++) {
      const st = safeStr(tasks[i].status, "").toUpperCase();
      if (st === "RUNNING" || st === "PENDING") active++;
    }
    $("taskActiveBadge").textContent = String(active);
    if (!tasks.length) {
      list.appendChild(el("div", "empty-state tiny muted", "No tasks reported."));
      return;
    }
    for (let i = 0; i < tasks.length; i++) {
      const t = tasks[i];
      const row = el("div", "task-row");
      const info = el("div", "");
      info.appendChild(el("div", "fc-title mono", safeStr(t.type, "task")));
      info.appendChild(el("div", "tiny muted mono", safeStr(t.id, "")));
      row.appendChild(info);

      const st = safeStr(t.status, "UNKNOWN").toUpperCase();
      row.appendChild(el("span", "fc-status " + (st === "SUCCEEDED" ? "st-pass" : st === "FAILED" ? "st-fail" : st === "RUNNING" ? "st-running" : ""), st));

      const pct = Math.round(clamp(num(t.progress, 0) * 100, 0, 100));
      const pWrap = el("div", "");
      const track = el("div", "progress-track");
      const fill = el("div", "progress-fill");
      fill.style.width = pct + "%";
      track.appendChild(fill);
      pWrap.appendChild(track);
      pWrap.appendChild(el("div", "tiny muted mono", pct + "%"));
      row.appendChild(pWrap);

      row.appendChild(el("div", "tiny muted mono", safeStr(t.error || "", "") || (t.result ? JSON.stringify(t.result).slice(0, 90) : "—")));

      const canCancel = st === "RUNNING" || st === "PENDING";
      const btn = el("button", "btn btn-sm " + (canCancel ? "btn-danger" : "btn-ghost"), "Cancel");
      btn.type = "button";
      btn.disabled = !canCancel;
      btn.addEventListener("click", function () {
        apiFetch("/tasks/cancel", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: t.id })
        }).then(function () { toast("Cancelled " + t.id, "warn"); loadTasks(); })
          .catch(function (e) { toast("Cancel failed: " + e.message, "err"); });
      });
      row.appendChild(btn);
      list.appendChild(row);
    }
  }

  async function waitForTask(taskId, timeoutMs) {
    const deadline = Date.now() + (timeoutMs || 20000);
    while (Date.now() < deadline) {
      await new Promise(function (r) { setTimeout(r, 400); });
      const res = await callRpc("task.status", { id: taskId });
      const st = safeStr(res && (res.status || (res.task && res.task.status)), "").toUpperCase();
      if (st === "SUCCEEDED" || st === "FAILED" || st === "CANCELLED") {
        return (res && res.result) || (res && res.task && res.task.result) || res;
      }
    }
    throw new Error("Task timed out: " + taskId);
  }

  // ===== MODALS & WORLDS =====
  function openModal(id) {
    const m = $(id);
    if (m) m.classList.remove("hidden");
  }

  function closeModal(id) {
    const m = $(id);
    if (m) m.classList.add("hidden");
  }

  async function openWorldsModal() {
    openModal("worldsModal");
    const box = $("savesList");
    box.textContent = "";
    box.appendChild(el("div", "tiny muted", "Loading saves…"));
    try {
      const res = await callRpc("world.list_saves", {});
      const saves = pick(res, ["saves", "worlds", "list"], []);
      box.textContent = "";
      if (!Array.isArray(saves) || !saves.length) {
        box.appendChild(el("div", "tiny muted", "No saves found."));
        return;
      }
      for (let i = 0; i < saves.length; i++) {
        const s = saves[i];
        const name = safeStr(typeof s === "string" ? s : pick(s, ["name", "folder"], "world"));
        const row = el("div", "save-row");
        row.appendChild(el("span", "mono", name));
        const btn = el("button", "btn btn-sm btn-primary", "Open");
        btn.type = "button";
        btn.addEventListener("click", function () {
          callRpc("world.open", { name: name, world: name })
            .then(function () { toast("Opening " + name + "…", "ok"); closeModal("worldsModal"); })
            .catch(function (e) { toast("Open failed: " + e.message, "err"); });
        });
        row.appendChild(btn);
        box.appendChild(row);
      }
    } catch (e) {
      box.textContent = "";
      box.appendChild(el("div", "tiny", "Failed: " + e.message));
    }
  }

  // ===== EVENT WIRING =====
  function bindEvents() {
    $("authForm").addEventListener("submit", function (e) {
      e.preventDefault();
      saveToken($("tokenInput").value);
      connectAll();
    });
    $("btnClearToken").addEventListener("click", function () {
      saveToken("");
      disconnectSse();
      toast("Token cleared", "warn");
    });

    $("btnSurvivalToggle").addEventListener("click", toggleSurvivalReflex);
    $("btnDismissPause").addEventListener("click", function () {
      callRpc("world.dismiss_pause", {})
        .then(function () { toast("Pause dismissed", "ok"); })
        .catch(function (e) { toast("Failed: " + e.message, "err"); });
    });
    $("btnWorldsModal").addEventListener("click", openWorldsModal);
    $("btnRespawn").addEventListener("click", function () {
      callRpc("world.respawn", {})
        .then(function () { toast("Respawn requested", "ok"); })
        .catch(function (e) { toast("Respawn failed: " + e.message, "err"); });
    });
    $("btnDisconnect").addEventListener("click", function () {
      callRpc("world.disconnect", {})
        .then(function () { toast("Disconnected to TitleScreen", "warn"); })
        .catch(function (e) { toast("Disconnect failed: " + e.message, "err"); });
    });

    // Viewport controls
    $("frameRateSelect").addEventListener("change", startFrameLoop);
    $("btnSnap").addEventListener("click", snapFrame);
    $("btnSaveFrame").addEventListener("click", saveFramePng);
    $("btnPanorama").addEventListener("click", capturePanorama);

    // Radar controls
    $("radarRadius").addEventListener("change", refreshRadar);
    $("btnRadarRefresh").addEventListener("click", refreshRadar);
    const layerBtns = document.querySelectorAll("[data-layer]");
    for (let i = 0; i < layerBtns.length; i++) {
      layerBtns[i].addEventListener("click", function () {
        const layer = this.getAttribute("data-layer");
        state.radarLayers[layer] = !state.radarLayers[layer];
        this.classList.toggle("active", state.radarLayers[layer]);
        drawRadar();
      });
    }

    const rCanvas = $("radarCanvas");
    rCanvas.addEventListener("mousemove", function (ev) {
      const rect = rCanvas.getBoundingClientRect();
      const mx = ev.clientX - rect.left;
      const my = ev.clientY - rect.top;
      let hit = null;
      let best = 9999;
      for (let i = 0; i < state.radarHitTargets.length; i++) {
        const t = state.radarHitTargets[i];
        const d = Math.hypot(mx - t.sx, my - t.sy);
        if (d <= t.r && d < best) { best = d; hit = t; }
      }
      const tt = $("radarTooltip");
      if (hit) {
        tt.textContent = hit.text;
        tt.classList.remove("hidden");
      } else if (state.player.hasPos) {
        const scale = Math.max(20, Math.min(rect.width, rect.height) * 0.46) / Math.max(4, state.radarRadius);
        const wx = state.player.x + (mx - rect.width / 2) / scale;
        const wz = state.player.z + (my - rect.height / 2) / scale;
        tt.textContent = "Cursor: X " + fmt(wx, 1) + ", Z " + fmt(wz, 1);
        tt.classList.remove("hidden");
      }
    });
    rCanvas.addEventListener("mouseleave", function () {
      $("radarTooltip").classList.add("hidden");
    });
    rCanvas.addEventListener("click", function (ev) {
      if (!state.player.hasPos) return;
      const rect = rCanvas.getBoundingClientRect();
      const scale = Math.max(20, Math.min(rect.width, rect.height) * 0.46) / Math.max(4, state.radarRadius);
      const tx = Math.round(state.player.x + (ev.clientX - rect.left - rect.width / 2) / scale);
      const ty = Math.round(state.player.y);
      const tz = Math.round(state.player.z + (ev.clientY - rect.top - rect.height / 2) / scale);
      $("replInput").value = "rpc nav.goto {\"x\":" + tx + ",\"y\":" + ty + ",\"z\":" + tz + "}";
      $("replInput").focus();
      toast("Prepared nav.goto (" + tx + ", " + ty + ", " + tz + ")", "");
    });

    if (typeof ResizeObserver !== "undefined") {
      const ro = new ResizeObserver(function () { drawRadar(); });
      ro.observe($("radarCanvasWrap"));
    } else {
      window.addEventListener("resize", drawRadar);
    }

    // Console tabs & controls
    const streamTabs = document.querySelectorAll("[data-stream]");
    for (let i = 0; i < streamTabs.length; i++) {
      streamTabs[i].addEventListener("click", function () {
        for (let j = 0; j < streamTabs.length; j++) streamTabs[j].classList.remove("active");
        this.classList.add("active");
        state.activeStream = this.getAttribute("data-stream");
        renderConsoleFeed();
      });
    }
    $("logLevelFilter").addEventListener("change", function () {
      state.logLevel = this.value;
      renderConsoleFeed();
    });
    $("logSearchInput").addEventListener("input", function () {
      state.logSearch = (this.value || "").trim().toLowerCase();
      renderConsoleFeed();
    });
    $("btnAutoScroll").addEventListener("click", function () {
      state.autoScroll = !state.autoScroll;
      this.classList.toggle("active", state.autoScroll);
    });
    $("btnSsePause").addEventListener("click", function () {
      state.ssePaused = !state.ssePaused;
      this.textContent = state.ssePaused ? "Resume" : "Pause";
      this.classList.toggle("btn-danger", state.ssePaused);
      if (!state.ssePaused) renderConsoleFeed();
    });
    $("btnSseReconnect").addEventListener("click", connectSse);
    $("btnClearConsole").addEventListener("click", function () {
      state.entries = [];
      state.burstIndex = {};
      state.lastBurstSig = "";
      state.counts = { ALL: 0, LOG: 0, CHAT: 0, AUDIO: 0, ERRORS: 0, TASK: 0, NOISE: 0 };
      updateTabCounts();
      renderConsoleFeed();
    });

    // REPL
    $("replForm").addEventListener("submit", function (e) {
      e.preventDefault();
      const inp = $("replInput");
      const val = inp.value;
      inp.value = "";
      submitRepl(val);
    });
    $("replInput").addEventListener("keydown", function (e) {
      if (e.key === "ArrowUp") {
        if (state.replHistory.length) {
          state.replHistIdx = Math.min(state.replHistory.length - 1, state.replHistIdx + 1);
          this.value = state.replHistory[state.replHistIdx];
          e.preventDefault();
        }
      } else if (e.key === "ArrowDown") {
        if (state.replHistIdx > 0) {
          state.replHistIdx--;
          this.value = state.replHistory[state.replHistIdx];
        } else {
          state.replHistIdx = -1;
          this.value = "";
        }
        e.preventDefault();
      }
    });
    const hints = document.querySelectorAll(".hint-chip");
    for (let i = 0; i < hints.length; i++) {
      hints[i].addEventListener("click", function () {
        $("replInput").value = this.getAttribute("data-fill") || "";
        $("replInput").focus();
      });
    }

    // UI Inspector
    $("btnUiRefresh").addEventListener("click", refreshUi);
    $("btnUiOpenInv").addEventListener("click", function () {
      callRpc("ui.open_inventory", {}).then(function () { setTimeout(refreshUi, 180); })
        .catch(function (e) { toast("Open inv failed: " + e.message, "err"); });
    });
    $("btnUiClose").addEventListener("click", function () {
      callRpc("ui.close", {}).then(function () { setTimeout(refreshUi, 150); })
        .catch(function (e) { toast("Close UI failed: " + e.message, "err"); });
    });

    const kbdBtns = document.querySelectorAll(".kbd-btn");
    for (let i = 0; i < kbdBtns.length; i++) {
      kbdBtns[i].addEventListener("click", function () {
        sendUiKey(this.getAttribute("data-key"));
      });
    }
    $("jeiSearchForm").addEventListener("submit", function (e) {
      e.preventDefault();
      const q = $("jeiSearchInput").value.trim();
      callRpc("ui.jei_search", { query: q, text: q })
        .then(function () { toast("JEI filter: " + (q || "(cleared)"), "ok"); })
        .catch(function (err) { toast("JEI search failed: " + err.message, "err"); });
    });
    $("uiTypeForm").addEventListener("submit", function (e) {
      e.preventDefault();
      const text = $("uiTypeText").value;
      const target = $("uiEditTarget").value;
      const params = {
        text: text,
        clear: $("uiTypeClear").checked,
        enter: $("uiTypeEnter").checked
      };
      if (target !== "") params.widgetIndex = num(target, 0);
      callRpc("ui.type", params)
        .then(function () { setTimeout(refreshUi, 140); })
        .catch(function (err) { toast("ui.type failed: " + err.message, "err"); });
    });

    const uiTabs = document.querySelectorAll("[data-uitab]");
    for (let i = 0; i < uiTabs.length; i++) {
      uiTabs[i].addEventListener("click", function () {
        for (let j = 0; j < uiTabs.length; j++) uiTabs[j].classList.remove("active");
        this.classList.add("active");
        const tab = this.getAttribute("data-uitab");
        $("uiPaneWidgets").classList.toggle("hidden", tab !== "widgets");
        $("uiPaneSlots").classList.toggle("hidden", tab !== "slots");
        $("uiPaneExtras").classList.toggle("hidden", tab !== "extras");
      });
    }

    // Bottom tabs
    const bTabs = document.querySelectorAll("[data-btab]");
    for (let i = 0; i < bTabs.length; i++) {
      bTabs[i].addEventListener("click", function () {
        for (let j = 0; j < bTabs.length; j++) bTabs[j].classList.remove("active");
        this.classList.add("active");
        const tab = this.getAttribute("data-btab");
        $("btabFactories").classList.toggle("hidden", tab !== "factories");
        $("btabKnowledge").classList.toggle("hidden", tab !== "knowledge");
        $("btabTasks").classList.toggle("hidden", tab !== "tasks");
        if (tab === "tasks") loadTasks();
      });
    }

    $("btnLoadManifest").addEventListener("click", function () { loadFactoryManifest(false); });
    $("factorySearchInput").addEventListener("input", function () {
      state.factorySearch = this.value.trim();
      renderFactories();
    });

    $("knowledgeForm").addEventListener("submit", function (e) {
      e.preventDefault();
      runKnowledgeSearch();
    });
    $("btnKnowledgeStats").addEventListener("click", function () {
      callRpc("knowledge.stats", {})
        .then(function (d) { renderKnowledgeResults(d, "stats"); })
        .catch(function (e) { toast("Stats failed: " + e.message, "err"); });
    });
    $("btnPlaybookTopics").addEventListener("click", function () {
      callRpc("knowledge.topics", {})
        .then(function (d) { renderKnowledgeResults(d, "topics"); })
        .catch(function (e) { toast("Topics failed: " + e.message, "err"); });
    });

    $("btnTasksRefresh").addEventListener("click", loadTasks);
    $("tasksIncludeDone").addEventListener("change", loadTasks);
    $("btnTasksCancelAll").addEventListener("click", function () {
      apiFetch("/tasks/cancel", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ all: true })
      }).then(function () { toast("Cancelled all tasks", "warn"); loadTasks(); })
        .catch(function (e) { toast("Cancel all failed: " + e.message, "err"); });
    });
    $("btnTasksClearHistory").addEventListener("click", function () {
      callRpc("task.clear_history", {}).then(loadTasks)
        .catch(function (e) { toast("Clear history failed: " + e.message, "err"); });
    });

    // Companion, Voice & Co-op Debug controls
    $("btnCompanionRefresh").addEventListener("click", refreshCompanions);
    $("btnCompSummon").addEventListener("click", function () {
      const preset = $("compPresetSelect").value || "Antigravity";
      const customName = $("compCustomName").value.trim();
      const aiMode = $("compAiModeSelect").value || "hybrid";
      const params = { preset: preset, aiMode: aiMode };
      if (customName) params.name = customName;
      callRpc("companion.spawn", params)
        .then(function (r) {
          toast("Summoned " + safeStr(pick(r, ["name"], preset)), "ok");
          $("compCustomName").value = "";
          refreshCompanions();
        })
        .catch(function (err) { toast("Summon failed: " + err.message, "err"); });
    });
    $("btnCompDismissAll").addEventListener("click", function () {
      callRpc("companion.dismiss", { all: true })
        .then(function () { toast("Dismissed companions", "warn"); refreshCompanions(); })
        .catch(function (err) { toast("Dismiss failed: " + err.message, "err"); });
    });
    $("btnVoiceListenToggle").addEventListener("click", function () {
      const next = !Boolean(pick(state.voiceStatus, ["hearingEnabled", "hearing_enabled"], true));
      callRpc("companion.voice_config", { hearingEnabled: next })
        .then(function () { toast("Voice hearing " + (next ? "ON" : "OFF"), next ? "ok" : "warn"); refreshCompanions(); })
        .catch(function (err) { toast("Voice config failed: " + err.message, "err"); });
    });
    $("btnVoiceMuteToggle").addEventListener("click", function () {
      const next = !Boolean(pick(state.voiceStatus, ["mutedByMe", "muted"], false));
      callRpc("companion.voice_config", { muted: next })
        .then(function () { toast(next ? "Voice muted for you" : "Voice unmuted", next ? "warn" : "ok"); refreshCompanions(); })
        .catch(function (err) { toast("Mute toggle failed: " + err.message, "err"); });
    });
    $("btnVoiceStopAll").addEventListener("click", function () {
      callRpc("companion.voice_stop", { all: true })
        .then(function () { toast("Stopped companion speech", "warn"); refreshCompanions(); })
        .catch(function (err) { toast("Voice stop failed: " + err.message, "err"); });
    });
    $("btnCompOrder").addEventListener("click", function () {
      const text = $("compOrderInput").value.trim();
      if (!text) return;
      const name = $("compTargetSelect").value;
      const params = { text: text };
      if (name) params.name = name;
      callRpc("companion.order", params)
        .then(function (r) {
          showCompDebugResult(r);
          $("compOrderInput").value = "";
          refreshCompanions();
        })
        .catch(function (err) { toast("Order failed: " + err.message, "err"); });
    });
    $("compOrderForm").addEventListener("submit", function (e) {
      e.preventDefault();
      const text = $("compOrderInput").value.trim();
      if (!text) return;
      const name = $("compTargetSelect").value;
      const params = { text: text };
      if (name) params.name = name;
      callRpc("companion.say", params)
        .then(function (r) {
          showCompDebugResult(r);
          $("compOrderInput").value = "";
          refreshCompanions();
        })
        .catch(function (err) { toast("Say failed: " + err.message, "err"); });
    });
    $("compTtsForm").addEventListener("submit", function (e) {
      e.preventDefault();
      const text = $("compTtsInput").value.trim();
      if (!text) return;
      const name = $("compTargetSelect").value;
      const params = { text: text, speak: true };
      if (name) params.name = name;
      callRpc("companion.say", params)
        .then(function (r) {
          showCompDebugResult(r);
          toast("Dispatched TTS text", "ok");
          $("compTtsInput").value = "";
        })
        .catch(function (err) { toast("TTS dispatch failed: " + err.message, "err"); });
    });
    $("compWavFileInput").addEventListener("change", function () {
      const file = this.files && this.files[0];
      if (!file) return;
      if (file.size > 2 * 1024 * 1024) {
        toast("WAV file exceeds 2 MiB limit", "err");
        this.value = "";
        return;
      }
      const reader = new FileReader();
      const inputEl = this;
      reader.onload = function () {
        const b64 = arrayBufferToBase64(reader.result);
        const name = $("compTargetSelect").value;
        const label = $("compTtsInput").value.trim() || file.name;
        const params = { audioBase64: b64, format: "wav", label: label, interrupt: true };
        if (name) params.name = name;
        callRpc("companion.speak_audio", params)
          .then(function (r) { showCompDebugResult(r); toast("Streaming WAV to SVC", "ok"); })
          .catch(function (err) { toast("speak_audio failed: " + err.message, "err"); });
        inputEl.value = "";
      };
      reader.readAsArrayBuffer(file);
    });
    $("btnDbgInspect").addEventListener("click", function () {
      callRpc("debug.inspect_block", {})
        .then(function (r) { showCompDebugResult(r); toast(safeStr(r && r.summary, "Block inspected"), "ok"); })
        .catch(function (err) { toast("Inspect failed: " + err.message, "err"); });
    });
    $("btnDbgArea").addEventListener("click", function () {
      callRpc("debug.inspect_area", { radius: 32 })
        .then(function (r) { showCompDebugResult(r); toast(safeStr(r && r.summary, "Area audited"), "ok"); })
        .catch(function (err) { toast("Area audit failed: " + err.message, "err"); });
    });
    $("btnDbgPerf").addEventListener("click", function () {
      callRpc("debug.server_perf", {})
        .then(function (r) { showCompDebugResult(r); toast("Perf updated", "ok"); })
        .catch(function (err) { toast("Server perf failed: " + err.message, "err"); });
    });

    // Modals
    const closers = document.querySelectorAll(".modal-close");
    for (let i = 0; i < closers.length; i++) {
      closers[i].addEventListener("click", function () {
        closeModal(this.getAttribute("data-close"));
      });
    }
    const backs = document.querySelectorAll(".modal-backdrop");
    for (let i = 0; i < backs.length; i++) {
      backs[i].addEventListener("click", function (ev) {
        if (ev.target === this) this.classList.add("hidden");
      });
    }
    $("createFlatForm").addEventListener("submit", function (e) {
      e.preventDefault();
      const name = $("flatWorldName").value.trim() || "OalgoMind_QA_Arena";
      callRpc("world.create_flat", { name: name, world: name })
        .then(function () { toast("Creating superflat " + name + "…", "ok"); closeModal("worldsModal"); })
        .catch(function (err) { toast("Create flat failed: " + err.message, "err"); });
    });
    $("joinServerForm").addEventListener("submit", function (e) {
      e.preventDefault();
      const addr = $("serverAddrInput").value.trim();
      if (!addr) return;
      callRpc("world.join_server", { address: addr, addr: addr })
        .then(function () { toast("Connecting to " + addr + "…", "ok"); closeModal("worldsModal"); })
        .catch(function (err) { toast("Join failed: " + err.message, "err"); });
    });
  }

  function startTimers() {
    if (state.timersStarted) return;
    state.timersStarted = true;
    state.pollTimer = setInterval(function () {
      checkHealth();
      if (state.token && !state.authError) {
        pollState();
      }
    }, 2000);
    state.radarTimer = setInterval(function () {
      if (state.token && !state.authError) {
        refreshRadar();
      }
    }, 3000);
  }

  function boot() {
    injectDedupeStyles();
    ensureNoiseToggleButton();
    initToken();
    buildDistrictChips();
    bindEvents();
    drawRadar();
    startTimers();
    connectAll();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
