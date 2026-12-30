namespace NeoForgeServerManager.Services;

internal static class WebDashboardHtml
{
    internal static string Build(bool requiresAuth, bool readOnly, string mcVersion, string neoVersion)
    {
        var authFlag = requiresAuth ? "true" : "false";
        var readOnlyFlag = readOnly ? "true" : "false";
        var mcEsc = System.Net.WebUtility.HtmlEncode(mcVersion);
        var neoEsc = System.Net.WebUtility.HtmlEncode(neoVersion);

        return $$"""
<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OalgoCraft Server</title>
<link rel="icon" href="/favicon.ico" />
<style>
  :root {
    --ink: #FFF1D2;
    --ink2: #D9CCB4;
    --muted: #9B9288;
    --tag: #E9C77A;
    --edge: #C59A47;
    --edge-subtle: #765C31;
    --edge-hi: #FFD977;
    --inset: #AD7B39;
    --inset-hi: #FFE6A3;
    --ring: rgba(0, 0, 0, 0.84);
    --bg: #120D0B;
    --sidebar: #16100D;
    --panel: rgba(33, 25, 19, 0.93);
    --panel-solid: #211913;
    --face: #2B211C;
    --face-hi: #4D3021;
    --tile: rgba(24, 18, 14, 0.94);
    --slot: #0B0806;
    --rule: #3B2D22;
    --shadow: #2A251E;
    --good: #9BD37F;
    --good-bg: #2E5638;
    --warn: #E9C77A;
    --danger: #F0907C;
    --danger-bg: #4A211B;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    height: 100%;
    background: var(--bg);
    color: var(--ink);
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    overflow: hidden;
  }

  /* Pixel-art sunset industrial backdrop matching OalgoBackdrop.PaintBackdrop */
  .backdrop-layer {
    position: fixed;
    inset: 0;
    z-index: 0;
    pointer-events: none;
    overflow: hidden;
    background: var(--bg);
  }
  .backdrop-layer .sky {
    position: absolute;
    inset: 0;
    background: url('/assets/sky.png') center / cover no-repeat;
    image-rendering: pixelated;
  }
  .backdrop-layer .far {
    position: absolute;
    left: 0; right: 0; bottom: 0;
    height: 70%;
    background: url('/assets/far.png') center bottom / cover no-repeat;
    image-rendering: pixelated;
  }
  .backdrop-layer .near {
    position: absolute;
    left: 0; right: 0; bottom: 0;
    height: 62%;
    background: url('/assets/near.png') center bottom / cover no-repeat;
    image-rendering: pixelated;
  }
  .backdrop-layer .scrim {
    position: absolute;
    inset: 0;
    background: rgba(14, 10, 8, 0.62);
  }

  /* App shell: exact desktop Sidebar (222px) + Header (84px) + Content */
  .app {
    position: relative;
    z-index: 1;
    display: grid;
    grid-template-columns: 222px 1fr;
    height: 100vh;
    width: 100%;
  }

  /* Sidebar */
  .sidebar {
    background: var(--sidebar);
    border-right: 2px solid var(--edge-subtle);
    display: flex;
    flex-direction: column;
    padding: 14px 10px 12px;
    min-height: 0;
    overflow-y: auto;
    box-shadow: 2px 0 18px rgba(0, 0, 0, 0.55);
  }
  .brand-wrap {
    padding: 0 6px 12px;
    border-bottom: 2px solid var(--rule);
    margin-bottom: 12px;
  }
  .brand {
    font-size: 20px;
    font-weight: 800;
    letter-spacing: 0.04em;
    color: var(--ink);
    text-shadow: 2px 2px 0 var(--shadow);
    line-height: 1.1;
  }
  .subbrand {
    margin-top: 4px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.14em;
    color: var(--tag);
    text-transform: uppercase;
  }
  .nav {
    display: flex;
    flex-direction: column;
    gap: 5px;
  }
  .nav-btn {
    position: relative;
    display: flex;
    align-items: center;
    gap: 10px;
    height: 40px;
    width: 100%;
    padding: 0 12px 0 14px;
    background: transparent;
    border: 1.5px solid transparent;
    color: var(--muted);
    font-size: 13.5px;
    font-weight: 600;
    text-align: left;
    cursor: pointer;
    text-shadow: 1px 1px 0 var(--shadow);
    transition: background 80ms ease, color 80ms ease, border-color 80ms ease;
  }
  .nav-btn .glyph {
    width: 20px;
    text-align: center;
    font-size: 14px;
  }
  .nav-btn:hover {
    background: var(--face);
    border-color: var(--edge-subtle);
    color: var(--ink2);
    box-shadow: inset 0 0 0 1px var(--ring);
  }
  .nav-btn.active {
    background: var(--face-hi);
    border-color: var(--edge);
    color: var(--ink);
    box-shadow: inset 0 0 0 1px var(--ring);
  }
  .nav-btn.active::before {
    content: "";
    position: absolute;
    left: 2px; top: 5px; bottom: 5px;
    width: 4px;
    background: var(--edge-hi);
  }
  .nav-btn.active .glyph { color: var(--edge-hi); }

  .sidebar-infopc {
    margin-top: auto;
    background: var(--tile);
    border: 2px solid var(--edge-subtle);
    box-shadow: 0 0 0 1px var(--ring), inset 0 2px 0 var(--inset);
    padding: 10px 11px;
  }
  .sidebar-infopc .k {
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 0.12em;
    color: var(--tag);
    margin-bottom: 6px;
    text-transform: uppercase;
  }
  .sidebar-infopc .v {
    font-size: 11px;
    line-height: 1.45;
    color: var(--ink2);
    white-space: pre-line;
    word-break: break-word;
  }

  /* Right Main Pane */
  .main {
    display: grid;
    grid-template-rows: 82px 1fr;
    min-width: 0;
    min-height: 0;
  }

  /* Top Header bar matching desktop header with sky/far/near art */
  .topbar {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    padding: 10px 26px;
    border-bottom: 2px solid var(--edge-subtle);
    overflow: hidden;
  }
  .topbar::before {
    content: "";
    position: absolute;
    inset: 0;
    background:
      linear-gradient(rgba(14, 10, 8, 0.48), rgba(14, 10, 8, 0.56)),
      url('/assets/near.png') center bottom / cover no-repeat,
      url('/assets/far.png') center bottom / cover no-repeat,
      url('/assets/sky.png') center / cover no-repeat;
    image-rendering: pixelated;
    z-index: 0;
  }
  .topbar > * { position: relative; z-index: 1; }
  .topbar-left { display: flex; align-items: center; gap: 12px; min-width: 0; }
  .menu-toggle {
    display: none;
    background: var(--face);
    border: 2px solid var(--edge);
    color: var(--ink);
    font-size: 18px;
    width: 38px; height: 38px;
    cursor: pointer;
  }
  .headline {
    font-size: 19px;
    font-weight: 800;
    color: var(--ink);
    text-shadow: 2px 2px 0 rgba(0, 0, 0, 0.85);
    line-height: 1.25;
  }
  .subheadline {
    font-size: 12px;
    color: var(--ink2);
    text-shadow: 1px 1px 0 rgba(0, 0, 0, 0.85);
    margin-top: 2px;
  }
  .topbar-right {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
  }

  /* StatusPill */
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    height: 32px;
    padding: 0 13px;
    background: var(--tile);
    border: 2px solid var(--edge-subtle);
    box-shadow: 0 0 0 1px var(--ring), inset 0 2px 0 rgba(255,255,255,0.05);
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.08em;
    color: var(--muted);
    text-transform: uppercase;
    white-space: nowrap;
  }
  .pill .dot {
    width: 9px; height: 9px;
    background: var(--muted);
    box-shadow: 0 0 0 1px rgba(0,0,0,0.7);
  }
  .pill.on { color: var(--good); border-color: rgba(155, 211, 127, 0.6); }
  .pill.on .dot { background: var(--good); box-shadow: 0 0 8px rgba(155,211,127,0.75); }
  .pill.ro { color: var(--warn); border-color: var(--edge); }
  .pill.ro .dot { background: var(--warn); }

  /* Scrollable page area */
  .content {
    overflow-y: auto;
    padding: 16px 26px 36px;
    min-height: 0;
  }
  .page-header {
    margin-bottom: 14px;
    padding-bottom: 6px;
  }
  .page-title {
    margin: 0;
    font-size: 27px;
    font-weight: 800;
    color: var(--ink);
    text-shadow: 2px 2px 0 rgba(0, 0, 0, 0.85);
    line-height: 1.2;
  }
  .page-subtitle {
    margin: 5px 0 0;
    font-size: 12.5px;
    color: var(--ink2);
    text-shadow: 1px 1px 0 rgba(0, 0, 0, 0.85);
  }
  .page { display: none; max-width: 1100px; }
  .page.active { display: block; }

  /* OalgoCard double-bevel pixel frame */
  .card {
    background: var(--panel);
    border: 2px solid var(--edge-subtle);
    outline: 2px solid var(--ring);
    box-shadow: inset 0 2px 0 var(--inset), 0 8px 24px rgba(0, 0, 0, 0.4);
    padding: 15px 20px 16px;
    margin-bottom: 15px;
  }
  .card.gold { border-color: var(--edge); }
  .card-title {
    margin: 0;
    font-size: 15px;
    font-weight: 800;
    color: var(--ink);
    text-shadow: 1px 1px 0 var(--shadow);
  }
  .card-desc {
    margin: 3px 0 12px;
    font-size: 11.5px;
    color: var(--ink2);
    line-height: 1.4;
  }

  /* Metric Tiles */
  .tiles {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
    gap: 10px;
  }
  .tile {
    background: var(--tile);
    border: 2px solid var(--rule);
    box-shadow: inset 0 2px 0 rgba(173, 123, 57, 0.35);
    padding: 10px 12px;
  }
  .tile .k {
    font-size: 9.5px;
    font-weight: 800;
    letter-spacing: 0.1em;
    color: var(--tag);
    text-transform: uppercase;
    margin-bottom: 6px;
  }
  .tile .v {
    font-size: 17px;
    font-weight: 800;
    color: var(--ink);
    text-shadow: 1px 1px 0 var(--shadow);
    word-break: break-word;
  }
  .tile .v.good { color: var(--good); }
  .tile .v.warn { color: var(--warn); }
  .tile .v.danger { color: var(--danger); }

  /* OalgoButton */
  .btn-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
  .btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    height: 36px;
    padding: 0 16px;
    background: var(--face);
    border: 2px solid var(--edge-subtle);
    outline: 2px solid var(--ring);
    box-shadow: inset 0 2px 0 var(--inset);
    color: var(--ink);
    font-family: inherit;
    font-size: 12.5px;
    font-weight: 700;
    text-shadow: 1px 2px 0 var(--shadow);
    cursor: pointer;
    white-space: nowrap;
  }
  .btn:hover:not(:disabled) {
    background: var(--face-hi);
    border-color: var(--edge-hi);
    box-shadow: inset 0 2px 0 var(--inset-hi);
  }
  .btn:active:not(:disabled) { transform: translateY(1px); }
  .btn.accent { border-color: var(--edge); }
  .btn.green { background: var(--good-bg); border-color: var(--good); }
  .btn.danger { background: var(--danger-bg); border-color: var(--danger); }
  .btn.sm { height: 30px; padding: 0 11px; font-size: 11.5px; }
  .btn:disabled {
    opacity: 0.45;
    cursor: not-allowed;
    color: var(--muted);
  }

  /* Inputs & Form controls matching WinForms dark skin */
  .form-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px 14px;
    margin-bottom: 10px;
  }
  .form-label {
    font-size: 12.5px;
    color: var(--muted);
    min-width: 108px;
  }
  .check-label {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 12.5px;
    color: var(--ink);
    cursor: pointer;
    margin-right: 14px;
  }
  .check-label input[type=checkbox] {
    accent-color: var(--edge);
    width: 15px; height: 15px;
  }
  .input, .select {
    background: var(--slot);
    border: 2px solid var(--edge-subtle);
    color: var(--ink);
    padding: 6px 10px;
    font-family: inherit;
    font-size: 12.5px;
    outline: none;
  }
  .input:focus, .select:focus { border-color: var(--edge); }
  .input.grow { flex: 1; min-width: 180px; }

  /* Console / Log box */
  .console {
    margin: 0;
    background: var(--slot);
    border: 2px solid var(--edge-subtle);
    box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.7);
    padding: 11px 13px;
    height: 290px;
    overflow: auto;
    font-family: Consolas, "Cascadia Mono", ui-monospace, monospace;
    font-size: 11.8px;
    line-height: 1.48;
    color: var(--ink2);
    white-space: pre-wrap;
    word-break: break-word;
  }
  .console.short { height: 170px; }
  .cmd-row { display: flex; gap: 10px; margin-top: 10px; }

  /* Lists / Tables */
  .list-box {
    background: var(--slot);
    border: 2px solid var(--edge-subtle);
    max-height: 280px;
    overflow-y: auto;
    padding: 4px;
  }
  .list-item {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 7px 10px;
    border-bottom: 1px solid var(--rule);
    font-size: 12.5px;
    color: var(--ink);
  }
  .list-item:last-child { border-bottom: none; }
  .list-empty {
    padding: 16px;
    text-align: center;
    color: var(--muted);
    font-size: 12.5px;
  }
  .two-col {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
    gap: 14px;
  }
  .status-line {
    font-size: 12.5px;
    font-weight: 700;
    margin-top: 8px;
    color: var(--muted);
  }
  .status-line.good { color: var(--good); }
  .status-line.warn { color: var(--warn); }
  .status-line.danger { color: var(--danger); }
  .url-list {
    font-size: 11.8px;
    color: var(--muted);
    margin-top: 5px;
    line-height: 1.55;
    word-break: break-all;
  }
  .toast {
    position: fixed;
    right: 22px;
    bottom: 20px;
    z-index: 40;
    display: none;
    background: var(--panel-solid);
    border: 2px solid var(--edge);
    outline: 2px solid var(--ring);
    padding: 10px 16px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--ink);
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.65);
    max-width: 420px;
  }

  /* Auth modal matching desktop OalgoCard */
  .auth {
    position: fixed;
    inset: 0;
    z-index: 60;
    display: none;
    align-items: center;
    justify-content: center;
    padding: 18px;
    background: rgba(11, 8, 6, 0.86);
  }
  .auth-box {
    width: 100%;
    max-width: 420px;
    background: var(--panel-solid);
    border: 2px solid var(--edge);
    outline: 2px solid var(--ring);
    box-shadow: inset 0 2px 0 var(--inset), 0 14px 40px rgba(0,0,0,0.75);
    padding: 22px;
  }
  .auth-box h2 { margin: 0 0 6px; font-size: 18px; color: var(--ink); }
  .auth-box p { margin: 0 0 14px; font-size: 12.5px; color: var(--ink2); line-height: 1.45; }

  /* Responsive */
  @media (max-width: 860px) {
    .app { grid-template-columns: 1fr; }
    .sidebar {
      position: fixed;
      top: 0; left: 0; bottom: 0;
      width: 230px;
      z-index: 50;
      transform: translateX(-105%);
      transition: transform 150ms ease;
    }
    .sidebar.open { transform: translateX(0); }
    .menu-toggle { display: inline-flex; align-items: center; justify-content: center; }
    .topbar { padding: 8px 14px; }
    .content { padding: 14px 14px 32px; }
    .headline { font-size: 15px; }
    .subheadline { font-size: 10.5px; }
  }
</style>
</head>
<body>
<div class="backdrop-layer">
  <div class="sky"></div>
  <div class="far"></div>
  <div class="near"></div>
  <div class="scrim"></div>
</div>

<div class="auth" id="authModal">
  <div class="auth-box">
    <h2>OALGOCRAFT SERVER</h2>
    <p>Inserisci la password web configurata in <strong>Settings → Web Server</strong> del Server Manager.</p>
    <form onsubmit="submitAuth(event)">
      <input class="input" style="width:100%;margin-bottom:12px" id="tokenInput" type="password" placeholder="Password web" autocomplete="current-password" />
      <button class="btn accent" style="width:100%" type="submit">Accedi al Pannello</button>
    </form>
    <div class="status-line danger" id="authErr"></div>
  </div>
</div>

<div class="app">
  <aside class="sidebar" id="sidebar">
    <div class="brand-wrap">
      <div class="brand">OALGOCRAFT</div>
      <div class="subbrand">SERVER · SIXTEEN AGES</div>
    </div>
    <nav class="nav" id="navMenu">
      <button class="nav-btn active" data-tab="overview"><span class="glyph">◉</span><span>Overview</span></button>
      <button class="nav-btn" data-tab="server"><span class="glyph">▶</span><span>Server</span></button>
      <button class="nav-btn" data-tab="players"><span class="glyph">♟</span><span>Giocatori</span></button>
      <button class="nav-btn" data-tab="spark"><span class="glyph">⚡</span><span>Spark</span></button>
      <button class="nav-btn" data-tab="mods"><span class="glyph">◈</span><span>Mods &amp; Worlds</span></button>
      <button class="nav-btn" data-tab="settings"><span class="glyph">⚙</span><span>Settings</span></button>
    </nav>
    <div class="sidebar-infopc">
      <div class="k">INFO PC</div>
      <div class="v" id="sideInfoPc">CPU: …&#10;GPU: …&#10;RAM: …&#10;MB: …</div>
    </div>
  </aside>

  <div class="main">
    <header class="topbar">
      <div class="topbar-left">
        <button class="menu-toggle" onclick="toggleSidebar()" aria-label="Menu">☰</button>
        <div>
          <div class="headline">OalgoCraft Dedicated Server</div>
          <div class="subheadline">Minecraft {{mcEsc}}  ·  NeoForge {{neoEsc}}  ·  OalgoCraft Pack</div>
        </div>
      </div>
      <div class="topbar-right">
        <div class="pill ro" id="roPill" style="display:none"><span class="dot"></span>SOLA LETTURA</div>
        <div class="pill" id="headerState"><span class="dot"></span><span id="headerStateTxt">SERVER OFFLINE</span></div>
      </div>
    </header>

    <main class="content">
      <!-- 1. OVERVIEW -->
      <section class="page active" id="page-overview">
        <div class="page-header">
          <h1 class="page-title">Overview</h1>
          <p class="page-subtitle">Controllo rapido del server, metriche TPS/MSPT, Watchdog, Hardware INFO PC e output live.</p>
        </div>

        <div class="card gold">
          <h2 class="card-title">Server controls</h2>
          <p class="card-desc">Start, gracefully stop, restart, or terminate the selected server.</p>
          <div class="btn-row">
            <button class="btn green mut" onclick="sendAction('start')">Start server</button>
            <button class="btn accent mut" onclick="sendAction('save')">Save world</button>
            <button class="btn accent mut" onclick="sendAction('restart')">Restart</button>
            <button class="btn danger mut" onclick="sendAction('stop')">Stop</button>
            <button class="btn danger mut" onclick="if(confirm('Forzare la chiusura immediata del processo Java?')) sendAction('kill')">Force Kill</button>
            <button class="btn sm" id="logoutBtn" style="display:none;margin-left:auto" onclick="clearToken()">Cambia password</button>
          </div>
        </div>

        <div class="card">
          <h2 class="card-title">Server metrics</h2>
          <p class="card-desc">Live TPS, MSPT, and online players streamed from GPUCraft (.oalgo-metrics.json) with automatic RCON fallback.</p>
          <div class="tiles">
            <div class="tile"><div class="k">Stato</div><div class="v" id="ovState">Offline</div></div>
            <div class="tile"><div class="k">Giocatori</div><div class="v" id="ovPlayers">0 / 20</div></div>
            <div class="tile"><div class="k">TPS</div><div class="v" id="ovTps">—</div></div>
            <div class="tile"><div class="k">MSPT</div><div class="v" id="ovMspt">—</div></div>
          </div>
        </div>

        <div class="two-col">
          <div class="card">
            <h2 class="card-title">WATCHDOG OALGOCRAFT</h2>
            <p class="card-desc">Stato live del server Minecraft, controllo freeze e riavvio programmato.</p>
            <div class="tiles">
              <div class="tile"><div class="k">Stato</div><div class="v good" id="ovWdState">—</div></div>
              <div class="tile"><div class="k">Schedule</div><div class="v" id="ovWdSched">—</div></div>
            </div>
            <div class="status-line" id="ovWdDetail" style="font-weight:400"></div>
          </div>
          <div class="card">
            <h2 class="card-title">WATCHDOG PC</h2>
            <p class="card-desc">Stato live del sistema host e riavvio programmato del PC.</p>
            <div class="tiles">
              <div class="tile"><div class="k">Stato</div><div class="v" id="ovDkState">—</div></div>
              <div class="tile"><div class="k">Schedule</div><div class="v" id="ovDkSched">—</div></div>
            </div>
            <div class="status-line" id="ovDkDetail" style="font-weight:400"></div>
          </div>
        </div>

        <div class="card">
          <h2 class="card-title">Hardware &amp; INFO PC</h2>
          <p class="card-desc" id="ovHwSummary">Live host CPU, RAM, NVIDIA GPU telemetry, and thermal readings.</p>
          <div class="tiles">
            <div class="tile"><div class="k">CPU</div><div class="v" id="ovCpu">—</div></div>
            <div class="tile"><div class="k">CPU Temp</div><div class="v" id="ovCpuTemp">—</div></div>
            <div class="tile"><div class="k">RAM</div><div class="v" id="ovRam">—</div></div>
            <div class="tile"><div class="k">GPU</div><div class="v" id="ovGpu">—</div></div>
            <div class="tile"><div class="k">GPU Temp</div><div class="v" id="ovGpuTemp">—</div></div>
            <div class="tile"><div class="k">VRAM</div><div class="v" id="ovGpuMem">—</div></div>
          </div>
          <div class="status-line" style="white-space:pre-line;font-weight:400;color:var(--ink2);margin-top:10px" id="ovInfoPc"></div>
        </div>

        <div class="card">
          <h2 class="card-title">GPUCraft CUDA Engine</h2>
          <p class="card-desc" id="ovCuda">Stato accelerazione CUDA C++ per Minecraft 26.4 / NeoForge.</p>
        </div>

        <div class="card">
          <h2 class="card-title">Recent server output</h2>
          <p class="card-desc">The last server console messages are kept here while the manager is open.</p>
          <pre class="console short" id="ovLogBox"></pre>
        </div>
      </section>

      <!-- 2. SERVER -->
      <section class="page" id="page-server">
        <div class="page-header">
          <h1 class="page-title">Server</h1>
          <p class="page-subtitle">Percorso server, stato EULA, Watchdog Generale e console live interattiva.</p>
        </div>

        <div class="card">
          <h2 class="card-title">Istanza &amp; EULA</h2>
          <p class="card-desc">Informazioni di configurazione dell'istanza dedicata attiva.</p>
          <div class="tiles">
            <div class="tile"><div class="k">EULA</div><div class="v good" id="srvEula">Accettata</div></div>
            <div class="tile"><div class="k">Heap ZGC</div><div class="v" id="srvHeap">—</div></div>
            <div class="tile"><div class="k">Mondo attivo</div><div class="v" id="srvWorld">—</div></div>
          </div>
          <div class="status-line" style="font-weight:400" id="srvDir">—</div>
        </div>

        <div class="card">
          <h2 class="card-title">Console Live</h2>
          <p class="card-desc">Invia comandi diretti al server tramite console gestita o RCON.</p>
          <div class="btn-row" style="margin-bottom:10px">
            <button class="btn sm mut" onclick="quickCmd('list')">list</button>
            <button class="btn sm mut" onclick="quickCmd('save-all')">save-all</button>
            <button class="btn sm mut" onclick="quickCmd('neoforge tps')">neoforge tps</button>
            <button class="btn sm mut" onclick="quickCmd('spark tps')">spark tps</button>
          </div>
          <pre class="console" id="srvLogBox"></pre>
          <form class="cmd-row" onsubmit="sendCmd(event)">
            <input class="input grow mut" id="cmdInput" placeholder="Comando console (es. list, say ciao, neoforge tps)" autocomplete="off" />
            <button class="btn accent mut" type="submit">Send</button>
          </form>
        </div>
      </section>

      <!-- 3. GIOCATORI -->
      <section class="page" id="page-players">
        <div class="page-header">
          <h1 class="page-title">Giocatori</h1>
          <p class="page-subtitle">Elenco giocatori online, azioni rapide, operatori, whitelist e ban.</p>
        </div>

        <div class="card gold">
          <h2 class="card-title">Giocatori Online</h2>
          <p class="card-desc" id="plSummary">Controllo giocatori connessi…</p>
          <div class="btn-row" style="margin-bottom:10px">
            <button class="btn sm accent" onclick="loadDetails(true)">↻ Refresh</button>
          </div>
          <div class="list-box" id="plOnlineList"><div class="list-empty">Nessun giocatore online.</div></div>
        </div>

        <div class="two-col">
          <div class="card">
            <h2 class="card-title">Operatori (ops.json)</h2>
            <div class="list-box" id="plOpsList"><div class="list-empty">—</div></div>
          </div>
          <div class="card">
            <h2 class="card-title">Whitelist (whitelist.json)</h2>
            <div class="list-box" id="plWhiteList"><div class="list-empty">—</div></div>
          </div>
        </div>

        <div class="card">
          <h2 class="card-title">Giocatori Bannati (banned-players.json)</h2>
          <div class="list-box" id="plBanList"><div class="list-empty">Nessun ban registrato.</div></div>
        </div>
      </section>

      <!-- 4. SPARK -->
      <section class="page" id="page-spark">
        <div class="page-header">
          <h1 class="page-title">Spark</h1>
          <p class="page-subtitle">Profilazione CPU/Tick, stato memoria heap, GC e diagnostica performance live.</p>
        </div>

        <div class="card gold">
          <h2 class="card-title">Controllo Profiler Spark</h2>
          <p class="card-desc">Avvia o ferma sessioni di profiling e interroga TPS, Health, GC e Heap Summary.</p>
          <div class="btn-row">
            <button class="btn green mut" onclick="sendAction('spark_start')">Avvia Profiler</button>
            <button class="btn accent mut" onclick="sendAction('spark_stop')">Ferma &amp; Genera Report</button>
            <button class="btn sm mut" onclick="sendAction('spark_tps')">TPS</button>
            <button class="btn sm mut" onclick="sendAction('spark_health')">Health</button>
            <button class="btn sm mut" onclick="sendAction('spark_gc')">GC</button>
            <button class="btn sm mut" onclick="sendAction('spark_heap')">Heap Summary</button>
          </div>
          <pre class="console short" style="margin-top:12px" id="sparkOut">Premi un pulsante per interrogare Spark…</pre>
        </div>
      </section>

      <!-- 5. MODS & WORLDS -->
      <section class="page" id="page-mods">
        <div class="page-header">
          <h1 class="page-title">Mods &amp; Worlds</h1>
          <p class="page-subtitle">Mod installate nel server dedicato, mondi disponibili e seed configurato.</p>
        </div>

        <div class="card">
          <h2 class="card-title">Worlds &amp; Seed</h2>
          <div class="tiles" style="margin-bottom:10px">
            <div class="tile"><div class="k">Mondo attivo</div><div class="v" id="mwActiveWorld">—</div></div>
            <div class="tile"><div class="k">Level Seed</div><div class="v" id="mwSeed">—</div></div>
          </div>
          <div class="list-box" id="mwWorldsList"><div class="list-empty">—</div></div>
        </div>

        <div class="card">
          <h2 class="card-title" id="mwModsTitle">Installed Mods</h2>
          <div class="form-row" style="margin-top:8px">
            <input class="input grow" id="modSearch" placeholder="Filtra mod (.jar)…" oninput="renderMods()" />
            <button class="btn sm accent" onclick="loadDetails(true)">↻ Refresh</button>
          </div>
          <div class="list-box" id="mwModsList"><div class="list-empty">Caricamento…</div></div>
        </div>
      </section>

      <!-- 6. SETTINGS -->
      <section class="page" id="page-settings">
        <div class="page-header">
          <h1 class="page-title">Settings</h1>
          <p class="page-subtitle">Configura il server web integrato, il runtime Java 25, la memoria ZGC e il motore GPUCraft CUDA.</p>
        </div>

        <div class="card gold">
          <h2 class="card-title">Web Server (Accesso tramite Pagina Web)</h2>
          <p class="card-desc">Abilita il pannello web integrato per gestire e monitorare OalgoCraft Server da qualsiasi browser (locale o LAN/Tailscale). Le modifiche di rete/password si applicano dalla finestra desktop per evitare disconnessioni accidentali.</p>
          <div class="form-row">
            <label class="check-label"><input type="checkbox" checked disabled /> Abilita server web integrato</label>
            <label class="check-label"><input type="checkbox" id="setReqPw" disabled /> Richiedi password di accesso</label>
            <label class="check-label"><input type="checkbox" id="setRo" disabled /> Modalità sola lettura (Read-Only)</label>
          </div>
          <div class="form-row">
            <span class="form-label">Accesso rete:</span>
            <input class="input" id="setBind" style="width:270px" readonly />
            <span class="form-label" style="min-width:86px">Porta HTTP:</span>
            <input class="input" id="setPort" style="width:96px" readonly />
          </div>
          <div class="btn-row" style="margin-top:6px">
            <button class="btn accent" onclick="copyText(window.location.origin + '/', 'URL corrente copiato!')">Copia URL</button>
            <button class="btn" id="copyTsBtn" onclick="copyTailscaleUrl()">Copia URL Tailscale</button>
          </div>
          <div class="status-line good" id="setWebStatus">ATTIVO</div>
          <div class="url-list" id="setWebUrls"></div>
        </div>

        <div class="card">
          <h2 class="card-title">Java runtime</h2>
          <p class="card-desc">Minecraft {{mcEsc}} needs Java 25 or newer.</p>
          <div class="form-row">
            <span class="form-label">Java executable</span>
            <input class="input grow" id="setJava" readonly />
          </div>
        </div>

        <div class="card">
          <h2 class="card-title">Memory allocation</h2>
          <p class="card-desc">Tuned JDK 25 Generational ZGC (-Xms/-Xmx, -XX:+UseCompactObjectHeaders, -XX:AOTMode=off).</p>
          <div class="tiles">
            <div class="tile"><div class="k">Maximum server heap</div><div class="v" id="setHeap">—</div></div>
          </div>
        </div>

        <div class="card">
          <h2 class="card-title">GPUCraft CUDA Engine</h2>
          <p class="card-desc" id="setCuda">—</p>
        </div>
      </section>
    </main>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const REQUIRES_AUTH = {{authFlag}};
const READ_ONLY = {{readOnlyFlag}};
const MAX_LOG_CHARS = 60000;
const STATUS_POLL_MS = 3000;
const LOG_POLL_MS = 2000;

let logSeq = 0;
let lastStatus = null;
let lastMeta = null;
let lastPlayersKey = null;
let lastStatusETag = '';
let cachedMods = [];
let toastTimer = null;
let streamAbort = null;
let streamConnected = false;
let streamRetryMs = 2000;
let streamRetryTimer = null;
let statusPollTimer = null;
let logPollTimer = null;
let statusInFlight = false;
let logsInFlight = false;
let authBlocked = false;

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
function setText(id, val) {
  const el = document.getElementById(id);
  const next = val == null ? '' : String(val);
  if (el && el.textContent !== next) el.textContent = next;
}
function setClass(id, cls) {
  const el = document.getElementById(id);
  if (el && el.className !== cls) el.className = cls;
}
function toast(msg, isErr) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.borderColor = isErr ? 'var(--danger)' : 'var(--edge)';
  el.style.display = 'block';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.style.display = 'none'; }, 3500);
}
function getToken() { return localStorage.getItem('oalgo_web_token') || ''; }
function authHeaders(withJson) {
  const h = {};
  const t = getToken();
  if (t) h['Authorization'] = 'Bearer ' + t;
  if (withJson) h['Content-Type'] = 'application/json';
  return h;
}
function showAuth(err) {
  authBlocked = true;
  stopLiveUpdates();
  document.getElementById('authErr').textContent = err || '';
  document.getElementById('authModal').style.display = 'flex';
}
function submitAuth(ev) {
  ev.preventDefault();
  const val = document.getElementById('tokenInput').value.trim();
  if (!val) return;
  localStorage.setItem('oalgo_web_token', val);
  authBlocked = false;
  lastStatusETag = '';
  document.getElementById('authModal').style.display = 'none';
  startLiveUpdates();
  loadDetails(true);
}
function clearToken() {
  localStorage.removeItem('oalgo_web_token');
  showAuth('');
}
function toggleSidebar() {
  document.getElementById('sidebar').classList.toggle('open');
}
function selectTab(tab) {
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  document.querySelectorAll('.page').forEach(p => p.classList.toggle('active', p.id === 'page-' + tab));
  document.getElementById('sidebar').classList.remove('open');
  if (tab === 'players' || tab === 'mods') loadDetails(false);
}
document.querySelectorAll('.nav-btn').forEach(b => b.addEventListener('click', () => selectTab(b.dataset.tab)));

function bindPlayerListDelegates() {
  const onPlayerClick = ev => {
    const btn = ev.target.closest('button[data-cmd][data-player]');
    if (!btn || btn.disabled) return;
    const cmd = btn.dataset.cmd;
    const player = btn.dataset.player;
    if (cmd === 'ban' && !confirm('Bannare ' + player + '?')) return;
    playerCmd(cmd, player);
  };
  document.getElementById('plOnlineList')?.addEventListener('click', onPlayerClick);
  document.getElementById('plBanList')?.addEventListener('click', onPlayerClick);
}
bindPlayerListDelegates();

function applyReadOnlyUi() {
  document.getElementById('roPill').style.display = READ_ONLY ? 'inline-flex' : 'none';
  if (!READ_ONLY) return;
  document.querySelectorAll('.mut').forEach(el => { el.disabled = true; });
  const ci = document.getElementById('cmdInput');
  if (ci) ci.placeholder = 'Modalità sola lettura (Read-Only) attiva';
}

async function apiFetch(url, opts) {
  const options = opts || {};
  const isPost = (options.method || 'GET').toUpperCase() === 'POST';
  const headers = { ...authHeaders(isPost), ...(options.headers || {}) };
  const res = await fetch(url, { ...options, headers });
  if (res.status === 304) return null;
  if (res.status === 401) {
    showAuth('Password web non valida o mancante.');
    throw new Error('Unauthorized');
  }
  const data = await res.json();
  if (!res.ok && !data.ok) throw new Error(data.error || ('HTTP ' + res.status));
  return data;
}

function applyStatus(r) {
  if (!r || !r.ok) return;
  lastMeta = r;
  const d = r.data;
  lastStatus = d;
  const online = Boolean(d.serverRunning || d.externalActive);
  setClass('headerState', 'pill ' + (online ? 'on' : ''));
  setText('headerStateTxt', online ? 'SERVER ONLINE' : 'SERVER OFFLINE');

  setText('ovState', d.stateLabel || (online ? 'Online' : 'Offline'));
  setClass('ovState', 'v ' + (online ? 'good' : ''));
  setText('ovPlayers', d.onlinePlayers + ' / ' + d.maxPlayers);
  setText('ovTps', d.tps != null ? d.tps.toFixed(2) : '—');
  setText('ovMspt', d.mspt != null ? d.mspt.toFixed(1) + ' ms' : '—');

  setText('ovWdState', d.watchdogOalgoState || '—');
  setText('ovWdSched', d.scheduledRestartMinutes > 0 ? d.scheduledRestartMinutes + 'm' : 'Disabled');
  setText('ovWdDetail', d.watchdogOalgoDetail || '');

  setText('ovDkState', d.watchdogDrakeState || '—');
  setText('ovDkSched', d.watchdogDrakeMinutes > 0 ? d.watchdogDrakeMinutes + 'm' : 'Disabled');
  setText('ovDkDetail', d.watchdogDrakeDetail || '');

  setText('ovCpu', d.cpuSummary || '—');
  setText('ovCpuTemp', d.cpuTemp || '—');
  setText('ovRam', d.ramSummary || '—');
  setText('ovGpu', d.gpuSummary || '—');
  setText('ovGpuTemp', d.gpuTemp || '—');
  setText('ovGpuMem', d.gpuMemory || '—');
  setText('ovHwSummary', d.hardwareSummary || 'Live host CPU, RAM, NVIDIA GPU telemetry.');
  setText('ovInfoPc', d.infoPcSummary || '—');
  setText('sideInfoPc', d.infoPcSummary || '—');
  setText('ovCuda', d.cudaSummary || '—');

  setText('srvEula', d.eulaAccepted ? 'Accettata' : 'Non accettata');
  setClass('srvEula', 'v ' + (d.eulaAccepted ? 'good' : 'warn'));
  setText('srvHeap', d.heapGigabytes + ' GB');
  setText('srvDir', 'Percorso: ' + (d.serverDirectory || '—'));

  const reqPwEl = document.getElementById('setReqPw');
  if (reqPwEl) reqPwEl.checked = Boolean(r.requirePassword);
  const roEl = document.getElementById('setRo');
  if (roEl) roEl.checked = Boolean(r.readOnly);
  const bindTxt = r.bindMode === 'tailscale'
    ? 'Solo Tailscale (100.x.y.z)'
    : (r.bindMode === '0.0.0.0' ? 'Rete LAN / Tailscale (0.0.0.0)' : 'Solo locale (127.0.0.1)');
  const bindEl = document.getElementById('setBind');
  if (bindEl && bindEl.value !== bindTxt) bindEl.value = bindTxt;
  const portEl = document.getElementById('setPort');
  const portTxt = String(r.port || '');
  if (portEl && portEl.value !== portTxt) portEl.value = portTxt;
  setText('setWebStatus',
    'ATTIVO su ' + (r.boundDisplay || '') +
    ' · ' + (r.readOnly ? 'Sola lettura' : 'Controllo completo') +
    ' · ' + (r.requirePassword ? 'Password attiva' : 'Senza password') +
    (r.tailscaleIp ? ' · Tailscale attivo' : ''));
  setText('setWebUrls',
    (r.reachableUrls && r.reachableUrls.length) ? 'URL raggiungibili: ' + r.reachableUrls.join('  ·  ') : '');
  const javaEl = document.getElementById('setJava');
  const javaTxt = d.javaPath || 'java';
  if (javaEl && javaEl.value !== javaTxt) javaEl.value = javaTxt;
  setText('setHeap', d.heapGigabytes + ' GB');
  setText('setCuda', d.cudaSummary || '—');

  renderOnlinePlayers(d.playerNames || []);
}

function renderOnlinePlayers(names) {
  const key = names.join('\u0000');
  if (key === lastPlayersKey) return;
  lastPlayersKey = key;
  const el = document.getElementById('plOnlineList');
  setText('plSummary', names.length + ' giocatori online in questo momento.');
  if (!names.length) {
    el.innerHTML = '<div class="list-empty">Nessun giocatore online.</div>';
    return;
  }
  const dis = READ_ONLY ? 'disabled' : '';
  el.innerHTML = names.map(n => {
    const sn = esc(n);
    return `<div class="list-item"><strong>${sn}</strong><div class="btn-row">` +
      `<button class="btn sm mut" ${dis} data-cmd="op" data-player="${sn}">OP</button>` +
      `<button class="btn sm mut" ${dis} data-cmd="deop" data-player="${sn}">De-OP</button>` +
      `<button class="btn sm danger mut" ${dis} data-cmd="kick" data-player="${sn}">Kick</button>` +
      `<button class="btn sm danger mut" ${dis} data-cmd="ban" data-player="${sn}">Ban</button>` +
      `</div></div>`;
  }).join('');
}

const logLengths = { ovLogBox: 0, srvLogBox: 0 };
function applyLogs(r) {
  if (!r || !r.ok || !r.data) return;
  logSeq = Math.max(logSeq, r.data.latestSeq || 0);
  const lines = r.data.lines;
  if (!lines || !lines.length) return;
  const text = lines.join('\n');
  for (const id of ['ovLogBox', 'srvLogBox']) {
    const box = document.getElementById(id);
    if (!box) continue;
    const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 48;
    const prefix = logLengths[id] > 0 ? '\n' : '';
    const node = document.createTextNode(prefix + text);
    box.appendChild(node);
    logLengths[id] += prefix.length + text.length;
    while (logLengths[id] > MAX_LOG_CHARS && box.firstChild) {
      const firstLen = (box.firstChild.nodeValue || '').length;
      if (box.childNodes.length === 1 && firstLen > MAX_LOG_CHARS) {
        const sliced = box.firstChild.nodeValue.slice(-50000);
        box.firstChild.nodeValue = sliced;
        logLengths[id] = sliced.length;
        break;
      }
      box.removeChild(box.firstChild);
      logLengths[id] -= firstLen;
    }
    if (atBottom) box.scrollTop = box.scrollHeight;
  }
}

async function pollStatus() {
  if (statusInFlight || authBlocked || document.hidden) return;
  statusInFlight = true;
  try {
    const headers = lastStatusETag ? { 'If-None-Match': lastStatusETag } : {};
    const res = await fetch('/api/status', { headers: { ...authHeaders(false), ...headers } });
    if (res.status === 304) return;
    if (res.status === 401) {
      showAuth('Password web non valida o mancante.');
      return;
    }
    const et = res.headers.get('ETag');
    if (et) lastStatusETag = et;
    const r = await res.json();
    if (res.ok) applyStatus(r);
  } catch {}
  finally { statusInFlight = false; }
}

async function pollLogs() {
  if (logsInFlight || authBlocked || document.hidden) return;
  logsInFlight = true;
  try {
    const r = await apiFetch('/api/logs?after=' + logSeq);
    applyLogs(r);
  } catch {}
  finally { logsInFlight = false; }
}

function startFallbackPolling() {
  if (statusPollTimer === null) statusPollTimer = setInterval(pollStatus, STATUS_POLL_MS);
  if (logPollTimer === null) logPollTimer = setInterval(pollLogs, LOG_POLL_MS);
}

function stopFallbackPolling() {
  if (statusPollTimer !== null) { clearInterval(statusPollTimer); statusPollTimer = null; }
  if (logPollTimer !== null) { clearInterval(logPollTimer); logPollTimer = null; }
}

function stopLiveUpdates() {
  clearTimeout(streamRetryTimer);
  streamRetryTimer = null;
  if (streamAbort) { try { streamAbort.abort(); } catch {} streamAbort = null; }
  streamConnected = false;
  stopFallbackPolling();
}

function scheduleStreamReconnect() {
  if (authBlocked || document.hidden || streamRetryTimer !== null) return;
  const delay = streamRetryMs;
  streamRetryMs = Math.min(15000, streamRetryMs * 2);
  streamRetryTimer = setTimeout(() => {
    streamRetryTimer = null;
    connectStream();
  }, delay);
}

async function connectStream() {
  if (authBlocked || document.hidden || streamAbort || typeof ReadableStream === 'undefined') {
    if (!authBlocked && !document.hidden) startFallbackPolling();
    return;
  }
  const ac = new AbortController();
  streamAbort = ac;
  try {
    const res = await fetch('/api/stream?after=' + logSeq, {
      headers: authHeaders(false),
      signal: ac.signal
    });
    if (res.status === 401) {
      showAuth('Password web non valida o mancante.');
      return;
    }
    if (!res.ok || !res.body) throw new Error('SSE unavailable');
    streamConnected = true;
    streamRetryMs = 2000;
    stopFallbackPolling();

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let sep;
      while ((sep = buffer.indexOf('\n\n')) >= 0) {
        const frame = buffer.slice(0, sep);
        buffer = buffer.slice(sep + 2);
        if (!frame || frame.startsWith(':')) continue;
        let evName = 'message';
        let dataLine = '';
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) evName = line.slice(6).trim();
          else if (line.startsWith('data:')) dataLine += (dataLine ? '\n' : '') + line.slice(5).trim();
        }
        if (!dataLine) continue;
        try {
          const payload = JSON.parse(dataLine);
          if (evName === 'status') applyStatus(payload);
          else if (evName === 'logs') applyLogs(payload);
        } catch {}
      }
    }
  } catch (e) {
    if (ac.signal.aborted) return;
  } finally {
    if (streamAbort === ac) streamAbort = null;
    streamConnected = false;
    if (!authBlocked && !document.hidden) {
      startFallbackPolling();
      scheduleStreamReconnect();
    }
  }
}

function startLiveUpdates() {
  if (authBlocked || document.hidden) return;
  connectStream();
}

async function loadDetails(forceRefresh) {
  try {
    const r = await apiFetch(forceRefresh ? '/api/details?refresh=1' : '/api/details');
    if (!r || !r.ok) return;
    const d = r.data;
    setText('srvWorld', d.activeWorld || '—');
    setText('mwActiveWorld', d.activeWorld || '—');
    setText('mwSeed', d.levelSeed || '(Casuale)');

    const wEl = document.getElementById('mwWorldsList');
    const worlds = d.worlds || [];
    wEl.innerHTML = worlds.length
      ? worlds.map(w => `<div class="list-item"><span>${esc(w)}</span>${w === d.activeWorld ? '<span style="color:var(--good);font-weight:700">ATTIVO</span>' : ''}</div>`).join('')
      : '<div class="list-empty">Nessun mondo trovato.</div>';

    cachedMods = d.mods || [];
    setText('mwModsTitle', `Installed Mods (${cachedMods.length} JAR)`);
    renderMods();

    const fillList = (id, arr, emptyMsg, pardonable) => {
      const el = document.getElementById(id);
      el.innerHTML = (arr && arr.length)
        ? arr.map(x => `<div class="list-item"><span>${esc(x)}</span>${pardonable && !READ_ONLY ? `<button class="btn sm mut" data-cmd="pardon" data-player="${esc(x)}">Pardon</button>` : ''}</div>`).join('')
        : `<div class="list-empty">${emptyMsg}</div>`;
    };
    fillList('plOpsList', d.ops, 'Nessun operatore.', false);
    fillList('plWhiteList', d.whitelist, 'Whitelist vuota.', false);
    fillList('plBanList', d.banned, 'Nessun ban registrato.', true);
  } catch (e) {
    toast(e.message, true);
  }
}

function renderMods() {
  const q = (document.getElementById('modSearch').value || '').trim().toLowerCase();
  const filtered = q ? cachedMods.filter(m => m.toLowerCase().includes(q)) : cachedMods;
  const el = document.getElementById('mwModsList');
  el.innerHTML = filtered.length
    ? filtered.map(m => `<div class="list-item"><span>${esc(m)}</span></div>`).join('')
    : '<div class="list-empty">Nessuna mod corrispondente.</div>';
}

async function sendAction(action) {
  try {
    const r = await apiFetch('/api/action', { method: 'POST', body: JSON.stringify({ action }) });
    const msg = r.message || 'Fatto.';
    toast(msg, false);
    if (action.startsWith('spark_')) {
      setText('sparkOut', msg);
    }
    if (!streamConnected) setTimeout(pollStatus, 600);
  } catch (e) {
    toast(e.message, true);
  }
}

async function quickCmd(cmd) {
  try {
    const r = await apiFetch('/api/command', { method: 'POST', body: JSON.stringify({ command: cmd }) });
    toast(r.reply || 'Comando inviato.', false);
    if (!streamConnected) setTimeout(pollLogs, 350);
  } catch (e) {
    toast(e.message, true);
  }
}

async function playerCmd(verb, name) {
  await quickCmd(verb + ' ' + name);
  setTimeout(() => loadDetails(true), 600);
}

async function sendCmd(ev) {
  ev.preventDefault();
  const inp = document.getElementById('cmdInput');
  const cmd = inp.value.trim();
  if (!cmd) return;
  try {
    const r = await apiFetch('/api/command', { method: 'POST', body: JSON.stringify({ command: cmd }) });
    toast(r.reply || 'Comando inviato.', false);
    inp.value = '';
    if (!streamConnected) setTimeout(pollLogs, 350);
  } catch (e) {
    toast(e.message, true);
  }
}

function fallbackCopyText(txt) {
  const ta = document.createElement('textarea');
  ta.value = txt;
  ta.setAttribute('readonly', '');
  ta.style.position = 'fixed';
  ta.style.left = '-9999px';
  ta.style.top = '0';
  document.body.appendChild(ta);
  ta.select();
  ta.setSelectionRange(0, ta.value.length);
  let ok = false;
  try { ok = document.execCommand('copy'); } catch {}
  document.body.removeChild(ta);
  return ok;
}
function copyText(txt, okMsg) {
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(txt)
      .then(() => toast(okMsg, false))
      .catch(() => {
        const ok = fallbackCopyText(txt);
        toast(ok ? okMsg : 'Copia manuale: ' + txt, !ok);
      });
    return;
  }
  if (fallbackCopyText(txt)) {
    toast(okMsg, false);
  } else {
    toast('Copia manuale: ' + txt, true);
  }
}
async function copyTailscaleUrl() {
  const cached = lastMeta && (lastMeta.tailscaleDnsUrl || lastMeta.tailscaleIpUrl);
  if (cached) {
    copyText(cached, 'URL Tailscale copiato: ' + cached);
    return;
  }
  try {
    const r = await apiFetch('/api/status');
    const url = r && (r.tailscaleDnsUrl || r.tailscaleIpUrl);
    if (!url) { toast('URL Tailscale non disponibile.', true); return; }
    copyText(url, 'URL Tailscale copiato: ' + url);
  } catch (e) { toast(e.message, true); }
}

async function pollAll() {
  try { await Promise.all([pollStatus(), pollLogs()]); } catch {}
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    stopLiveUpdates();
  } else if (!authBlocked) {
    pollAll();
    startLiveUpdates();
  }
});
window.addEventListener('beforeunload', stopLiveUpdates);

applyReadOnlyUi();
if (REQUIRES_AUTH) {
  document.getElementById('logoutBtn').style.display = 'inline-flex';
  if (!getToken()) showAuth('');
}
if (!authBlocked) {
  loadDetails(false);
  startLiveUpdates();
}
</script>
</body>
</html>
""";
    }
}
