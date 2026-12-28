using System.Collections.Concurrent;
using System.Diagnostics;
using System.Text;
using System.Text.RegularExpressions;
using System.Drawing.Drawing2D;
using NeoForgeServerManager.Services;

namespace NeoForgeServerManager;

public sealed class MainForm : Form
{
    private static readonly Color Canvas = OalgoTheme.Bg;
    private static readonly Color Sidebar = OalgoTheme.Sidebar;
    private static readonly Color Surface = OalgoTheme.Panel;
    private static readonly Color SurfaceRaised = OalgoTheme.Face;
    private static readonly Color Border = OalgoTheme.EdgeSubtle;
    private static readonly Color PrimaryText = OalgoTheme.Ink;
    private static readonly Color MutedText = OalgoTheme.Muted;
    private static readonly Color Accent = OalgoTheme.Edge;
    private static readonly Color Good = OalgoTheme.Good;
    private static readonly Color Warning = OalgoTheme.Warning;
    private static readonly Color Danger = OalgoTheme.Danger;

    private readonly AppSettings _settings = SettingsStore.Load();
    private readonly NeoForgeService _neoForge = new();
    private readonly ServerProcessService _server = new();
    private readonly HostMonitorService _hostMonitor = new();
    private readonly ServerResourceSampler _serverSampler = new();
    private readonly ServerWatchdogService _watchdog = new();
    private readonly ToolTip _toolTip = new() { AutoPopDelay = 10000, InitialDelay = 250, ReshowDelay = 100, ShowAlways = true };
    private readonly System.Windows.Forms.Timer _timer = new() { Interval = 1800 };
    private readonly Queue<string> _logLines = new();
    // OalgoCraft: console lines are queued from any thread and flushed to the UI in batches. GPUcraft appended each line
    // with its own BeginInvoke + RichTextBox.AppendText; with ~400 mods the server prints thousands of lines at start
    // and the console (and the Online/Offline state) fell minutes behind the server.
    private readonly ConcurrentQueue<string> _pendingLog = new();
    private int _pendingLogCount;
    private const int MaxPendingLogLines = 5000;
    private readonly System.Windows.Forms.Timer _logTimer = new() { Interval = 250 };
    private const int ConsoleLines = 700;
    private readonly NavButton[] _navigationButtons = new NavButton[5];
    private Panel _pageHost = null!;
    private StatusPill _headerState = null!;
    private Label _sidebarGpu = null!;
    private Label _installStatus = null!;
    private Label _eulaStatus = null!;
    private TextBox _serverPathBox = null!;
    private ComboBox _versionBox = null!;
    private CheckBox? _gitPullCheck;
    private bool _packOperationInProgress;
    private bool _startInProgress;
    private bool _backupOrRestoreInProgress;
    private long _lastConsoleOutputUtcTicks;
    private Button? _backupCreateButton;
    private Button? _backupRestoreButton;
    private Button _installButton = null!;
    private CheckBox _eulaCheck = null!;
    private Button _acceptEulaButton = null!;
    private Button _prepareEulaButton = null!;
    private Button? _dashStartButton;
    private Button? _dashStopButton;
    private Button? _dashRestartButton;
    private Button? _dashKillButton;
    private TextBox _javaPathBox = null!;
    private NumericUpDown _heapBox = null!;
    private ListBox _modsList = null!;
    private TextBox? _modsSearchBox;
    private Button? _modsSearchClearButton;
    private Label? _modsCountLabel;
    private List<ModItem> _allMods = new();
    private ComboBox _worldList = null!;
    private TextBox _worldNameBox = null!;
    private RichTextBox? _consoleBox;
    private TextBox? _commandBox;
    private MetricTile? _dashCpuTile;
    private MetricTile? _dashRamTile;
    private MetricTile? _dashServerCpuTile;
    private MetricTile? _dashGpuTile;
    private MetricTile? _dashCpuTempTile;
    private Label? _dashState;
    private Label? _dashPlayers;
    private Label? _dashTps;
    private Label? _dashMspt;
    private Label? _dashCpu;
    private Label? _dashRam;
    private Label? _dashServerCpu;
    private Label? _dashServerRam;
    private Label? _dashGpu;
    private Label? _dashGpuTemp;
    private Label? _dashGpuClock;
    private Label? _dashGpuMemory;
    private Label? _dashGpuPower;
    private Label? _dashGpuDriver;
    private Label? _dashComputeCapability;
    private Label? _dashCpuTemp;
    private Label? _hardwareSummary;
    private Label? _cudaStatus;
    private Label? _cudaServerStatus;
    private Label? _cudaToolkitStatus;
    private Button? _installGpuCraftButton;
    private Label? _cudaTestResult;
    // Watchdog UI fields
    private Label? _wdState;
    private Label? _wdUptime;
    private Label? _wdLastCheck;
    private Label? _wdCountdown;
    private Label? _wdDetail;
    private CheckBox? _wdAutoRestartCheck;
    private NumericUpDown? _wdRestartMinutesBox;
    private TextBox? _wdRconMsg5MinBox;
    private TextBox? _wdRconMsg1MinBox;
    private TextBox? _wdRconMsg30SecBox;
    private TextBox? _wdRconMsg10SecBox;
    private TextBox? _wdRconMsgRestartBox;
    // Giocatori (Players) tab fields
    private ListBox? _playersList;
    private Label? _playersSummaryLabel;
    private LiveServerMetrics _latestMetrics = new(false, "none", DateTimeOffset.MinValue, 0, null, null, 0, 0, 0, 80, 0, Array.Empty<PlayerTelemetry>());
    private string _lastCpuTempTooltip = "";
    private bool _pollInProgress;
    private bool _restartAfterExit;
    private bool _watchdogAutoRestart;
    private bool _closeAfterStop;
    private bool _userRequestedStop;
    private long _crashReportSeenUtcTicks;
    private long _clearingModLoaderSeenUtcTicks;
    private long _aotAssemblySeenUtcTicks;
    private bool _hangForceKillTriggered;

    // Strictly anchored NeoForge/MC/JVM logger regexes — immune to in-game player chat (<Player> ...) spoofing.
    private static readonly Regex CrashReportLogRegex = new(
        @"^\[[^\]]+\]\s+\[[^\]]+/(?:FATAL|ERROR)\]\s+\[[^\]]*(?:MinecraftServer|NeoForgeMod)[^\]]*\]:\s+(?:This crash report has been saved to:|Preparing crash report\b)",
        RegexOptions.Compiled);
    private static readonly Regex ClearingModLoaderLogRegex = new(
        @"^\[[^\]]+\]\s+\[[^\]]+/INFO\]\s+\[[^\]]*ModLoader[^\]]*\]:\s+Clearing ModLoader\s*$",
        RegexOptions.Compiled);
    private static readonly Regex AotAssemblyLogRegex = new(
        @"^(?:\[[^\]]+\]\s*)*(?:Temporary AOTConfiguration recorded:|Launching child process .+ to assemble AOT cache)",
        RegexOptions.Compiled);
    private DateTime _serverStartedAt;
    private DateTime _lastStatusQuery = DateTime.MinValue;
    private DateTime _lastRconMetricsQuery = DateTime.MinValue;
    private int _heapGigabytes;

    public MainForm()
    {
        Text = "OalgoCraft Server";
        MinimumSize = new Size(1120, 740);
        Size = new Size(1440, 920);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Canvas;
        ForeColor = PrimaryText;
        Font = new Font("Segoe UI", 10f, FontStyle.Regular, GraphicsUnit.Point);
        FormBorderStyle = FormBorderStyle.Sizable;
        DoubleBuffered = true;
        if (OalgoBackdrop.GetIcon() is { } icon) Icon = icon;
        _server.OutputReceived += AppendLog;
        _server.RunningChanged += OnRunningChanged;
        BuildShell();
        SelectPage(0);
        UpdateServerState();
        _timer.Tick += async (_, _) => await RefreshTelemetryAsync();
        _timer.Start();
        _logTimer.Tick += (_, _) => FlushLog();
        _logTimer.Start();
        FormClosing += MainForm_FormClosing;
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        DarkModeHelper.EnableDarkTitleBar(Handle);
    }

    private void BuildShell()
    {
        var root = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, RowCount = 1, BackColor = Canvas, Margin = Padding.Empty };
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 248));
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        Controls.Add(root);

        var side = new BufferedPanel { Dock = DockStyle.Fill, BackColor = Sidebar, Padding = new Padding(16, 20, 16, 16) };
        side.Paint += (_, e) => { using var pen = new Pen(OalgoTheme.Rule, 2f); e.Graphics.DrawLine(pen, side.Width - 1, 0, side.Width - 1, side.Height); };
        root.Controls.Add(side, 0, 0);
        var brand = MakeLabel("OALGOCRAFT", 18, FontStyle.Bold, OalgoTheme.Ink);
        brand.Location = new Point(14, 14);
        side.Controls.Add(brand);
        var subBrand = MakeLabel("SERVER  ·  SIXTEEN AGES", 8f, FontStyle.Bold, OalgoTheme.Tag);
        subBrand.Location = new Point(16, 46);
        side.Controls.Add(subBrand);
        var line = new Panel { BackColor = OalgoTheme.Rule, Location = new Point(14, 76), Size = new Size(202, 2) };
        side.Controls.Add(line);

        var navItems = new (string Label, string Glyph)[]
        {
            ("Overview", "◉"),
            ("Server", "▶"),
            ("Giocatori", "♟"),
            ("Mods & Worlds", "◈"),
            ("Settings", "⚙")
        };
        var navY = 98;
        for (var i = 0; i < navItems.Length; i++)
        {
            var index = i;
            var button = MakeNavButton(navItems[i].Label, navItems[i].Glyph);
            button.Location = new Point(10, navY + i * 48);
            button.Click += (_, _) => SelectPage(index);
            _navigationButtons[i] = button;
            side.Controls.Add(button);
        }

        var gpuCard = new OalgoCard
        {
            FillColor = Surface,
            BorderColor = OalgoTheme.EdgeSubtle,
            TopHighlightColor = OalgoTheme.InsetLine,
            AccentBarColor = Good,
            Size = new Size(216, 114),
            Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Bottom
        };
        gpuCard.Location = new Point(14, Math.Max(420, ClientSize.Height - 156));
        side.Controls.Add(gpuCard);
        var gpuTitle = MakeLabel("NVIDIA GPU", 8f, FontStyle.Bold, OalgoTheme.Tag);
        gpuTitle.Location = new Point(16, 14);
        gpuCard.Controls.Add(gpuTitle);
        _sidebarGpu = MakeLabel("Checking driver…", 9f, FontStyle.Regular, PrimaryText);
        _sidebarGpu.AutoSize = false;
        _sidebarGpu.Location = new Point(16, 36);
        _sidebarGpu.Size = new Size(186, 66);
        _sidebarGpu.AutoEllipsis = true;
        gpuCard.Controls.Add(_sidebarGpu);
        side.Resize += (_, _) => gpuCard.Top = side.ClientSize.Height - gpuCard.Height - 14;

        var main = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 2, BackColor = Canvas, Margin = Padding.Empty };
        main.RowStyles.Add(new RowStyle(SizeType.Absolute, 76));
        main.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        root.Controls.Add(main, 1, 0);

        var header = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            RowCount = 1,
            BackColor = Canvas,
            Padding = new Padding(26, 10, 24, 8),
            Margin = Padding.Empty
        };
        header.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        header.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        header.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        header.Paint += (_, e) =>
        {
            OalgoBackdrop.PaintBackdrop(e.Graphics, header.ClientSize, 130);
            using var pen = new Pen(OalgoTheme.EdgeSubtle, 2f);
            e.Graphics.DrawLine(pen, 0, header.Height - 1, header.Width, header.Height - 1);
        };
        main.Controls.Add(header, 0, 0);

        var headerTitles = new BufferedPanel { Dock = DockStyle.Fill, BackColor = Color.Transparent, Margin = Padding.Empty };
        var headline = MakeLabel("OalgoCraft Dedicated Server", 14.5f, FontStyle.Bold, OalgoTheme.Ink);
        headline.Location = new Point(2, 4);
        headerTitles.Controls.Add(headline);
        var serverFolder = MakeLabel($"Minecraft {PackPlatform.Minecraft}  ·  NeoForge {PackPlatform.NeoForge}  ·  OalgoCraft Pack", 9f, FontStyle.Regular, OalgoTheme.Ink2);
        serverFolder.Location = new Point(3, 30);
        headerTitles.Controls.Add(serverFolder);
        header.Controls.Add(headerTitles, 0, 0);

        _headerState = new StatusPill { Margin = new Padding(12, 13, 0, 0) };
        _headerState.SetStatus("SERVER OFFLINE", MutedText);
        header.Controls.Add(_headerState, 1, 0);

        _pageHost = new BufferedPanel { Dock = DockStyle.Fill, BackColor = Canvas, Padding = Padding.Empty };
        main.Controls.Add(_pageHost, 0, 1);
    }

    private void SelectPage(int index)
    {
        SaveCurrentSettings();
        for (var i = 0; i < _navigationButtons.Length; i++)
        {
            if (_navigationButtons[i] is { } button)
            {
                button.IsActive = i == index;
            }
        }
        switch (index)
        {
            case 0: BuildDashboardPage(); break;
            case 1: BuildServerPage(); break;
            case 2: BuildPlayersPage(); break;
            case 3: BuildModsPage(); break;
            case 4: BuildSettingsPage(); break;
        }
    }

    private FlowLayoutPanel BeginPage(string title, string subtitle)
    {
        _pageHost.Controls.Clear();
        _serverPathBox = null!; _versionBox = null!; _installButton = null!; _installStatus = null!; _gitPullCheck = null;
        _eulaStatus = null!; _eulaCheck = null!; _acceptEulaButton = null!; _prepareEulaButton = null!;
        _javaPathBox = null!; _heapBox = null!; _modsList = null!; _modsSearchBox = null; _modsSearchClearButton = null; _modsCountLabel = null; _allMods.Clear(); _worldList = null!; _worldNameBox = null!;
        _dashState = null; _dashPlayers = null; _dashTps = null; _dashMspt = null;
        _dashCpu = null; _dashRam = null; _dashServerCpu = null; _dashServerRam = null;
        _dashCpuTile = null; _dashRamTile = null; _dashServerCpuTile = null; _dashGpuTile = null; _dashCpuTempTile = null;
        _dashGpu = null; _dashGpuTemp = null; _dashGpuClock = null; _dashGpuMemory = null;
        _dashGpuPower = null; _dashGpuDriver = null; _dashComputeCapability = null; _dashCpuTemp = null;
        _hardwareSummary = null;
        _dashStartButton = null; _dashStopButton = null; _dashRestartButton = null; _dashKillButton = null;
        _cudaStatus = null; _cudaTestResult = null;
        _cudaServerStatus = null;
        _cudaToolkitStatus = null; _installGpuCraftButton = null;
        _wdState = null; _wdUptime = null; _wdLastCheck = null; _wdCountdown = null; _wdDetail = null;
        _wdAutoRestartCheck = null; _wdRestartMinutesBox = null;
        _wdRconMsg5MinBox = null; _wdRconMsg1MinBox = null; _wdRconMsg30SecBox = null;
        _wdRconMsg10SecBox = null; _wdRconMsgRestartBox = null;
        _playersList = null; _playersSummaryLabel = null;
        _backupCreateButton = null; _backupRestoreButton = null;
        _consoleBox = null;
        _commandBox = null;
        var page = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 1,
            RowCount = 2,
            BackColor = Canvas,
            Margin = Padding.Empty,
            Padding = Padding.Empty
        };
        page.RowStyles.Add(new RowStyle(SizeType.Absolute, 78));
        page.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _pageHost.Controls.Add(page);

        var header = new BufferedPanel { Dock = DockStyle.Fill, BackColor = Canvas, Padding = new Padding(26, 12, 26, 6), Margin = Padding.Empty };
        header.Paint += (_, e) => OalgoBackdrop.PaintBackdrop(e.Graphics, new Size(header.Width, Math.Max(header.Height, 620)), 162);
        page.Controls.Add(header, 0, 0);
        var heading = MakeLabel(title, 20, FontStyle.Bold, OalgoTheme.Ink);
        heading.Location = new Point(26, 10);
        header.Controls.Add(heading);
        var hint = MakeLabel(subtitle, 9.5f, FontStyle.Regular, OalgoTheme.Ink2);
        hint.Location = new Point(28, 44);
        header.Controls.Add(hint);

        var scroll = new BufferedPanel { Dock = DockStyle.Fill, AutoScroll = true, BackColor = Canvas, Padding = new Padding(26, 6, 26, 26), Margin = Padding.Empty };
        scroll.Paint += (_, e) => OalgoBackdrop.PaintBackdrop(e.Graphics, scroll.ClientSize, 155);
        page.Controls.Add(scroll, 0, 1);

        var flow = new BufferedFlowLayoutPanel
        {
            FlowDirection = FlowDirection.TopDown,
            WrapContents = false,
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
            BackColor = Color.Transparent,
            Margin = Padding.Empty,
            Padding = new Padding(0, 0, 0, 16),
            Location = new Point(26, 6)
        };
        scroll.Controls.Add(flow);
        void SetFlowWidth()
        {
            var availableWidth = Math.Max(520, scroll.ClientSize.Width - SystemInformation.VerticalScrollBarWidth - 44);
            flow.Width = availableWidth;
            foreach (Control control in flow.Controls) control.Width = availableWidth - 4;
        }
        scroll.Resize += (_, _) => SetFlowWidth();
        scroll.Layout += (_, _) => SetFlowWidth();
        flow.SizeChanged += (_, _) => SetFlowWidth();
        SetFlowWidth();
        return flow;
    }

    private (OalgoCard Card, FlowLayoutPanel Body) AddCard(FlowLayoutPanel stack, string title, string description, int height)
    {
        var card = new OalgoCard
        {
            FillColor = Color.FromArgb(238, 33, 25, 19),
            BorderColor = OalgoTheme.EdgeSubtle,
            TopHighlightColor = OalgoTheme.InsetLine,
            Height = height,
            Width = Math.Max(520, stack.ClientSize.Width - 4),
            Margin = new Padding(0, 0, 0, 14),
            Padding = Padding.Empty
        };
        var titleLabel = MakeLabel(title, 11, FontStyle.Bold, OalgoTheme.Ink);
        titleLabel.Location = new Point(20, 14);
        card.Controls.Add(titleLabel);
        var descriptionLabel = MakeLabel(description, 8.5f, FontStyle.Regular, OalgoTheme.Ink2);
        descriptionLabel.Location = new Point(21, 36);
        card.Controls.Add(descriptionLabel);
        var body = new BufferedFlowLayoutPanel
        {
            Location = new Point(20, 60),
            Width = card.ClientSize.Width - 40,
            Height = height - 74,
            Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Bottom,
            FlowDirection = FlowDirection.TopDown,
            WrapContents = false,
            AutoScroll = false,
            BackColor = Surface,
            Margin = Padding.Empty,
            Padding = Padding.Empty
        };
        card.Controls.Add(body);
        card.SizeChanged += (_, _) =>
        {
            body.Width = card.ClientSize.Width - 40;
            foreach (Control child in body.Controls) child.Width = body.ClientSize.Width;
        };
        stack.Controls.Add(card);
        return (card, body);
    }

    private void BuildDashboardPage()
    {
        var stack = BeginPage("Overview", "Server activity, Watchdog health, system resources, and NVIDIA GPU readiness at a glance.");
        var (controlsCard, controls) = AddCard(stack, "Server controls", "Start, gracefully stop, restart, or terminate the selected server.", 126);
        controlsCard.AccentBarColor = Accent;
        _dashStartButton = MakeActionButton("▶  Start server", Good, () => StartServerAsync());
        _dashStopButton = MakeActionButton("■  Stop", SurfaceRaised, StopServer);
        _toolTip.SetToolTip(_dashStopButton, "Stop (Graceful): sends /stop to save all chunks, players, and (if enabled) commit the Leyden AOT cache cleanly before exiting.");
        _dashRestartButton = MakeActionButton("↻  Restart", SurfaceRaised, RestartServer);
        _dashKillButton = MakeActionButton("✕  Kill server", Danger, ForceStopServer);
        _toolTip.SetToolTip(_dashKillButton, "Kill server: immediately terminates the Java process without saving.");
        var openConsoleBtn = MakeActionButton("Console →", SurfaceRaised, () => SelectPage(1));
        var openPlayersBtn = MakeActionButton("Giocatori →", SurfaceRaised, () => SelectPage(2));
        AddActionButtons(controls, _dashStartButton, _dashStopButton, _dashRestartButton, _dashKillButton, openConsoleBtn, openPlayersBtn);

        var (_, serverMetrics) = AddCard(stack, "Server metrics", "Live TPS, MSPT, and online players streamed from GPUCraft (.oalgo-metrics.json) with automatic RCON fallback.", 162);
        var metricRow = new TableLayoutPanel { Width = 930, Height = 76, ColumnCount = 4, RowCount = 1, BackColor = Surface, Margin = Padding.Empty };
        for (var i = 0; i < 4; i++) metricRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 25));
        metricRow.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _dashState = AddMetricTile(metricRow, 0, 0, "SERVER", "Offline").ValueLabel;
        _dashPlayers = AddMetricTile(metricRow, 1, 0, "PLAYERS", "—").ValueLabel;
        _dashTps = AddMetricTile(metricRow, 2, 0, "TPS", "—").ValueLabel;
        _dashMspt = AddMetricTile(metricRow, 3, 0, "MSPT", "—").ValueLabel;
        serverMetrics.Controls.Add(metricRow);

        AddWatchdogCard(stack, includeRconMessages: false);

        var (_, resources) = AddCard(stack, "Hardware", "Live host CPU, RAM, NVIDIA GPU telemetry, and CPU thermal sensor reading (LibreHardwareMonitor / HWiNFO / AMD ADL2 / ACPI).", 332);
        _hardwareSummary = MakeLabel("Detecting CPU and GPU…", 8.5f, FontStyle.Regular, MutedText);
        _hardwareSummary.AutoSize = true;
        _hardwareSummary.Margin = new Padding(0, 0, 0, 6);
        resources.Controls.Add(_hardwareSummary);
        var hardwareGrid = new TableLayoutPanel { Width = 930, Height = 230, ColumnCount = 4, RowCount = 3, BackColor = Surface, Margin = Padding.Empty };
        for (var i = 0; i < 4; i++) hardwareGrid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 25));
        for (var i = 0; i < 3; i++) hardwareGrid.RowStyles.Add(new RowStyle(SizeType.Percent, 33.333f));
        _dashCpuTile = AddMetricTile(hardwareGrid, 0, 0, "HOST CPU", "—");
        _dashCpu = _dashCpuTile.ValueLabel;
        _dashRamTile = AddMetricTile(hardwareGrid, 1, 0, "HOST RAM", "—");
        _dashRam = _dashRamTile.ValueLabel;
        _dashServerCpuTile = AddMetricTile(hardwareGrid, 2, 0, "SERVER CPU · HOST %", "—");
        _dashServerCpu = _dashServerCpuTile.ValueLabel;
        _dashServerRam = AddMetricTile(hardwareGrid, 3, 0, "SERVER RAM", "—").ValueLabel;
        _dashGpuTile = AddMetricTile(hardwareGrid, 0, 1, "GPU UTILIZATION", "—");
        _dashGpu = _dashGpuTile.ValueLabel;
        _dashGpuTemp = AddMetricTile(hardwareGrid, 1, 1, "GPU TEMPERATURE", "—").ValueLabel;
        _dashGpuClock = AddMetricTile(hardwareGrid, 2, 1, "GPU CLOCK", "—").ValueLabel;
        _dashGpuMemory = AddMetricTile(hardwareGrid, 3, 1, "GPU MEMORY", "—").ValueLabel;
        _dashGpuPower = AddMetricTile(hardwareGrid, 0, 2, "GPU POWER", "—").ValueLabel;
        _dashGpuDriver = AddMetricTile(hardwareGrid, 1, 2, "NVIDIA DRIVER", "—").ValueLabel;
        _dashComputeCapability = AddMetricTile(hardwareGrid, 2, 2, "COMPUTE CAPABILITY", "—").ValueLabel;
        _dashCpuTempTile = AddMetricTile(hardwareGrid, 3, 2, "CPU TEMPERATURE", "Reading…");
        _dashCpuTemp = _dashCpuTempTile.ValueLabel;
        resources.Controls.Add(hardwareGrid);

        var (cudaCard, cuda) = AddCard(stack, "GPUCraft CUDA Engine", "Custom CUDA C++ terrain & noise acceleration (sm_61) for Minecraft 26.4. Unsupported modded nodes safely fall back to CPU.", 206);
        cudaCard.AccentBarColor = Good;
        _cudaStatus = MakeLabel("Checking NVIDIA CUDA driver…", 9.5f, FontStyle.Regular, PrimaryText);
        _cudaStatus.AutoSize = true;
        _cudaStatus.MaximumSize = new Size(850, 0);
        cuda.Controls.Add(_cudaStatus);
        _cudaServerStatus = MakeLabel("Checking custom GPUCraft mod & native CUDA DLL status…", 9, FontStyle.Regular, MutedText);
        _cudaServerStatus.AutoSize = true;
        _cudaServerStatus.MaximumSize = new Size(850, 0);
        cuda.Controls.Add(_cudaServerStatus);
        var cudaActions = new BufferedFlowLayoutPanel { Width = 900, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, Margin = new Padding(0, 8, 0, 0), BackColor = Surface };
        var smoke = MakeButton("Run CUDA kernel smoke test", Accent);
        smoke.Click += async (_, _) => await RunGpuBackendSmokeTestAsync();
        _cudaTestResult = MakeLabel("No test run yet.", 9, FontStyle.Regular, MutedText);
        _cudaTestResult.AutoSize = true;
        _cudaTestResult.Padding = new Padding(10, 10, 0, 0);
        cudaActions.Controls.Add(smoke);
        cudaActions.Controls.Add(_cudaTestResult);
        cuda.Controls.Add(cudaActions);

        var (_, activity) = AddCard(stack, "Recent server output", "The last server console messages are kept here while the manager is open.", 214);
        var log = MakeLogBox(126);
        activity.Controls.Add(log);
        _consoleBox = log;
        RenderLog();
        _ = RefreshTelemetryAsync();
    }

    private void AddWatchdogCard(FlowLayoutPanel stack, bool includeRconMessages)
    {
        var cardHeight = includeRconMessages ? 480 : 244;
        var (watchdogCard, watchdogBody) = AddCard(stack, "Watchdog", "Monitors server health, auto-restarts on crash/freeze, and schedules enforced graceful restarts with in-game /say warnings.", cardHeight);
        watchdogCard.AccentBarColor = Good;
        var wdMetrics = new TableLayoutPanel { Width = 930, Height = 74, ColumnCount = 4, RowCount = 1, BackColor = Surface, Margin = new Padding(0, 0, 0, 10) };
        for (var i = 0; i < 4; i++) wdMetrics.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 25));
        wdMetrics.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _wdState = AddMetricTile(wdMetrics, 0, 0, "WATCHDOG STATUS", _settings.WatchdogEnabled ? "ARMED · IDLE" : "DISABLED").ValueLabel;
        _wdUptime = AddMetricTile(wdMetrics, 1, 0, "UPTIME", "—").ValueLabel;
        _wdLastCheck = AddMetricTile(wdMetrics, 2, 0, "LAST CHECK", "—").ValueLabel;
        _wdCountdown = AddMetricTile(wdMetrics, 3, 0, "NEXT RESTART", _settings.WatchdogScheduledRestartMinutes > 0 ? $"{_settings.WatchdogScheduledRestartMinutes}m armed" : "Disabled").ValueLabel;
        watchdogBody.Controls.Add(wdMetrics);

        var wdControls = new BufferedFlowLayoutPanel { Width = 930, Height = 46, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 0, 0, 6) };
        var autoRestartCheck = new CheckBox
        {
            Text = "Auto-restart on crash / freeze",
            Checked = _settings.WatchdogAutoRestartOnCrash,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = Surface,
            Font = new Font("Segoe UI", 9.5f),
            Margin = new Padding(0, 10, 18, 0)
        };
        autoRestartCheck.CheckedChanged += (_, _) =>
        {
            if (autoRestartCheck.IsDisposed || !ReferenceEquals(_wdAutoRestartCheck, autoRestartCheck)) return;
            _settings.WatchdogAutoRestartOnCrash = autoRestartCheck.Checked;
            SettingsStore.Save(_settings);
        };
        _wdAutoRestartCheck = autoRestartCheck;
        var wdIntervalLbl = MakeLabel("Scheduled restart (minutes, 0 = off):", 9.5f, FontStyle.Regular, PrimaryText);
        wdIntervalLbl.Margin = new Padding(0, 11, 8, 0);
        _wdRestartMinutesBox = new NumericUpDown
        {
            Minimum = 0,
            Maximum = 10080,
            Value = Math.Clamp(_settings.WatchdogScheduledRestartMinutes, 0, 10080),
            Width = 96,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = new Font("Segoe UI", 9.5f),
            Margin = new Padding(0, 7, 10, 0)
        };
        _toolTip.SetToolTip(_wdRestartMinutesBox, "Enforced scheduled restart interval in minutes (0 = disabled). Sends /say warnings at 5m, 1m, 30s, and 10s before graceful /stop + restart.");
        var saveWdBtn = MakeButton("Save interval", Accent);
        saveWdBtn.Margin = new Padding(0, 2, 0, 0);
        saveWdBtn.Click += (_, _) => SaveWatchdogSettings();
        wdControls.Controls.Add(_wdAutoRestartCheck);
        wdControls.Controls.Add(wdIntervalLbl);
        wdControls.Controls.Add(_wdRestartMinutesBox);
        wdControls.Controls.Add(saveWdBtn);
        watchdogBody.Controls.Add(wdControls);

        _wdDetail = MakeLabel("Watchdog standing by.", 8.75f, FontStyle.Regular, MutedText);
        _wdDetail.AutoSize = true;
        _wdDetail.MaximumSize = new Size(900, 0);
        _wdDetail.Margin = new Padding(0, 0, 0, 4);
        watchdogBody.Controls.Add(_wdDetail);

        if (!includeRconMessages) return;

        var wdRconRule = new Panel
        {
            Width = 930,
            Height = 1,
            BackColor = OalgoTheme.Rule,
            Margin = new Padding(0, 8, 0, 8)
        };
        watchdogBody.Controls.Add(wdRconRule);

        var wdRconHeader = new BufferedFlowLayoutPanel
        {
            Width = 930,
            Height = 22,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 6)
        };
        var wdRconTitle = MakeLabel("RCON", 9.5f, FontStyle.Bold, OalgoTheme.Tag);
        wdRconTitle.Margin = new Padding(0, 2, 10, 0);
        var wdRconHint = MakeLabel("Messaggi inviati in chat Minecraft prima del riavvio programmato (lascia vuoto per saltare).", 8.5f, FontStyle.Regular, MutedText);
        wdRconHint.Margin = new Padding(0, 3, 0, 0);
        wdRconHeader.Controls.Add(wdRconTitle);
        wdRconHeader.Controls.Add(wdRconHint);
        watchdogBody.Controls.Add(wdRconHeader);

        var wdRconTable = new TableLayoutPanel
        {
            Width = 930,
            Height = 180,
            ColumnCount = 2,
            RowCount = 5,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 4),
            Padding = Padding.Empty
        };
        wdRconTable.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 108));
        wdRconTable.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        for (var i = 0; i < 5; i++) wdRconTable.RowStyles.Add(new RowStyle(SizeType.Absolute, 36));

        _wdRconMsg5MinBox = AddWatchdogRconRow(wdRconTable, 0, "5 minuti", _settings.WatchdogRconMessage5Min, v => _settings.WatchdogRconMessage5Min = v, () => _wdRconMsg5MinBox);
        _wdRconMsg1MinBox = AddWatchdogRconRow(wdRconTable, 1, "1 minuto", _settings.WatchdogRconMessage1Min, v => _settings.WatchdogRconMessage1Min = v, () => _wdRconMsg1MinBox);
        _wdRconMsg30SecBox = AddWatchdogRconRow(wdRconTable, 2, "30 secondi", _settings.WatchdogRconMessage30Sec, v => _settings.WatchdogRconMessage30Sec = v, () => _wdRconMsg30SecBox);
        _wdRconMsg10SecBox = AddWatchdogRconRow(wdRconTable, 3, "10 secondi", _settings.WatchdogRconMessage10Sec, v => _settings.WatchdogRconMessage10Sec = v, () => _wdRconMsg10SecBox);
        _wdRconMsgRestartBox = AddWatchdogRconRow(wdRconTable, 4, "Riavvio", _settings.WatchdogRconMessageRestart, v => _settings.WatchdogRconMessageRestart = v, () => _wdRconMsgRestartBox);
        watchdogBody.Controls.Add(wdRconTable);
    }

    private TextBox AddWatchdogRconRow(TableLayoutPanel table, int row, string timingLabel, string initialValue, Action<string> assignSetting, Func<TextBox?> activeBox)
    {
        var label = new Label
        {
            Text = timingLabel,
            AutoSize = false,
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft,
            UseMnemonic = false,
            BackColor = Surface,
            ForeColor = OalgoTheme.Ink2,
            Font = new Font("Segoe UI", 9f, FontStyle.Bold, GraphicsUnit.Point),
            Margin = new Padding(0, 2, 10, 2)
        };
        var box = MakeTextBox(initialValue);
        box.Anchor = AnchorStyles.Left | AnchorStyles.Right;
        box.MaxLength = 240;
        box.Margin = new Padding(0, 4, 0, 4);
        box.TextChanged += (_, _) =>
        {
            if (box.IsDisposed || !ReferenceEquals(activeBox(), box)) return;
            assignSetting(ServerWatchdogService.SanitizeChatMessage(box.Text));
            try { SettingsStore.Save(_settings); } catch { }
        };
        table.Controls.Add(label, 0, row);
        table.Controls.Add(box, 1, row);
        return box;
    }

    private void SyncWatchdogRconSettingsFromUi()
    {
        if (_wdRconMsg5MinBox is { IsDisposed: false }) _settings.WatchdogRconMessage5Min = ServerWatchdogService.SanitizeChatMessage(_wdRconMsg5MinBox.Text);
        if (_wdRconMsg1MinBox is { IsDisposed: false }) _settings.WatchdogRconMessage1Min = ServerWatchdogService.SanitizeChatMessage(_wdRconMsg1MinBox.Text);
        if (_wdRconMsg30SecBox is { IsDisposed: false }) _settings.WatchdogRconMessage30Sec = ServerWatchdogService.SanitizeChatMessage(_wdRconMsg30SecBox.Text);
        if (_wdRconMsg10SecBox is { IsDisposed: false }) _settings.WatchdogRconMessage10Sec = ServerWatchdogService.SanitizeChatMessage(_wdRconMsg10SecBox.Text);
        if (_wdRconMsgRestartBox is { IsDisposed: false }) _settings.WatchdogRconMessageRestart = ServerWatchdogService.SanitizeChatMessage(_wdRconMsgRestartBox.Text);
    }

    private void SaveWatchdogSettings()
    {
        if (_wdRestartMinutesBox is not null)
            _settings.WatchdogScheduledRestartMinutes = (int)_wdRestartMinutesBox.Value;
        if (_wdAutoRestartCheck is not null)
            _settings.WatchdogAutoRestartOnCrash = _wdAutoRestartCheck.Checked;
        SyncWatchdogRconSettingsFromUi();
        SettingsStore.Save(_settings);
        _watchdog.UpdateScheduledRestartMinutes(_settings.WatchdogScheduledRestartMinutes, _server.IsRunning);
        var msg = _settings.WatchdogScheduledRestartMinutes > 0
            ? $"Watchdog scheduled restart saved: every {_settings.WatchdogScheduledRestartMinutes} minute(s)."
            : "Watchdog scheduled restart disabled (0 minutes).";
        if (_wdDetail is not null) { _wdDetail.Text = msg; _wdDetail.ForeColor = Good; }
        AppendLog(msg);
    }

    private void BuildServerPage()
    {
        var stack = BeginPage("Server", "Install or update OalgoCraft, review the EULA, and use the live server console.");
        var (_, install) = AddCard(stack, "OalgoCraft installation", "Installs NeoForge, the pack's server-side mods, oalgocraft-core and the pack's configs from this clone. The world, server.properties and your own mods are never touched.", 246);
        _serverPathBox = MakeTextBox(_settings.ServerDirectory);
        var browse = MakeButton("Browse…", SurfaceRaised);
        browse.Click += (_, _) => BrowseServerDirectory();
        AddFieldRow(install, "Server folder", _serverPathBox, browse);
        // OalgoCraft: the NeoForge build is pinned by the pack (scripts/modlist.lock.json), so there is no version picker.
        var installRow = MakeButton("Install / update OalgoCraft", Accent);
        _installButton = installRow;
        installRow.Click += async (_, _) => await InstallOalgoCraftAsync();
        _gitPullCheck = new CheckBox { Text = "Get the latest pack from GitHub first (git pull)", AutoSize = true, ForeColor = PrimaryText, BackColor = Surface, Font = new Font("Segoe UI", 9f), Margin = new Padding(12, 10, 0, 0) };
        var installActions = new FlowLayoutPanel { Width = 900, Height = 46, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 6, 0, 4) };
        installActions.Controls.Add(installRow);
        installActions.Controls.Add(_gitPullCheck);
        install.Controls.Add(installActions);
        _installStatus = MakeLabel("A NeoForge server has not been detected in this folder.", 9, FontStyle.Regular, MutedText);
        _installStatus.AutoSize = true;
        install.Controls.Add(_installStatus);

        var (_, eula) = AddCard(stack, "Minecraft EULA", "Starting a Minecraft server requires the owner to review and accept the EULA.", 238);
        var link = new LinkLabel { Text = "Open the official Minecraft EULA", LinkColor = Accent, ActiveLinkColor = Accent, AutoSize = true, Font = new Font("Segoe UI", 9f), BackColor = Surface, Margin = new Padding(0, 3, 0, 8) };
        link.LinkClicked += (_, _) => OpenUrl("https://www.minecraft.net/en-us/eula");
        eula.Controls.Add(link);
        _prepareEulaButton = MakeButton("Prepare eula.txt (still false)", SurfaceRaised);
        _prepareEulaButton.Margin = new Padding(0, 0, 0, 6);
        _prepareEulaButton.Click += (_, _) => PrepareEula();
        eula.Controls.Add(_prepareEulaButton);
        _eulaCheck = new CheckBox { Text = "I have reviewed and accept the Minecraft EULA for this server.", AutoSize = true, ForeColor = PrimaryText, BackColor = Surface, Font = new Font("Segoe UI", 9f), Margin = new Padding(0, 3, 10, 6) };
        eula.Controls.Add(_eulaCheck);
        _acceptEulaButton = MakeButton("Record my acceptance", SurfaceRaised);
        _acceptEulaButton.Margin = new Padding(0, 0, 0, 6);
        _acceptEulaButton.Click += (_, _) => AcceptEula();
        eula.Controls.Add(_acceptEulaButton);
        _eulaStatus = MakeLabel("EULA status: not accepted.", 9, FontStyle.Regular, Warning);
        _eulaStatus.AutoSize = true;
        eula.Controls.Add(_eulaStatus);

        var (_, consoleCard) = AddCard(stack, "Server console", "Commands are sent to the running server process (or via RCON if external). Output is local to this manager.", 396);
        _consoleBox = MakeLogBox(250);
        consoleCard.Controls.Add(_consoleBox);
        // 3-column TableLayoutPanel guarantees Send and Clear buttons NEVER overlap the command input box at any width or DPI
        var commandRow = new TableLayoutPanel
        {
            Width = 900,
            Height = 44,
            ColumnCount = 3,
            RowCount = 1,
            Margin = new Padding(0, 10, 0, 0),
            Padding = Padding.Empty,
            BackColor = Surface
        };
        commandRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        commandRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        commandRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        commandRow.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _commandBox = MakeTextBox("");
        _commandBox.Dock = DockStyle.Fill;
        _commandBox.Margin = new Padding(0, 5, 10, 5);
        _commandBox.PlaceholderText = "Enter a server command (e.g. say Hello, stop, gpucraft status)…";
        _commandBox.KeyDown += (_, e) => { if (e.KeyCode == Keys.Enter) { e.SuppressKeyPress = true; SendCommand(); } };
        var send = MakeButton("Send", Accent);
        send.Margin = new Padding(0, 2, 8, 2);
        send.Click += (_, _) => SendCommand();
        var clearLog = MakeButton("Clear", SurfaceRaised);
        clearLog.Margin = new Padding(0, 2, 0, 2);
        clearLog.Click += (_, _) => { _logLines.Clear(); if (_consoleBox is not null) _consoleBox.Clear(); };
        commandRow.Controls.Add(_commandBox, 0, 0);
        commandRow.Controls.Add(send, 1, 0);
        commandRow.Controls.Add(clearLog, 2, 0);
        consoleCard.Controls.Add(commandRow);

        AddWatchdogCard(stack, includeRconMessages: true);

        RenderLog();
        UpdateServerState();
        _ = RefreshTelemetryAsync();
    }

    private void BuildPlayersPage()
    {
        var stack = BeginPage("Giocatori", "Online players with live 5-bar ping, latency (ms), stats, and instant admin action popup.");
        var (playersCard, playersBody) = AddCard(stack, "Online players (Giocatori)", "Click any player to open admin actions (Kick, Ban, Pardon, Heal, Feed, Clear Effects, Kill, XP, Gamemode, OP, TP Spawn, Clear Inv, Whisper).", 560);
        playersCard.AccentBarColor = Good;

        var topBar = new BufferedFlowLayoutPanel { Width = 920, Height = 46, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 0, 0, 10) };
        var refreshBtn = MakeButton("↻  Refresh", Accent);
        refreshBtn.Margin = new Padding(0, 0, 10, 0);
        refreshBtn.Click += async (_, _) => await RefreshTelemetryAsync();
        var actionsBtn = MakeButton("⚙  Open player actions…", SurfaceRaised);
        actionsBtn.Margin = new Padding(0, 0, 10, 0);
        actionsBtn.Click += (_, _) => OpenSelectedPlayerActions();
        var pardonBtn = MakeButton("✓  Pardon / Unban player…", SurfaceRaised);
        pardonBtn.Margin = new Padding(0, 0, 14, 0);
        pardonBtn.Click += async (_, _) => await PromptPardonPlayerAsync();
        _playersSummaryLabel = MakeLabel("Checking connected players…", 9.5f, FontStyle.Regular, OalgoTheme.Ink2);
        _playersSummaryLabel.Padding = new Padding(4, 10, 0, 0);
        topBar.Controls.Add(refreshBtn);
        topBar.Controls.Add(actionsBtn);
        topBar.Controls.Add(pardonBtn);
        topBar.Controls.Add(_playersSummaryLabel);
        playersBody.Controls.Add(topBar);

        _playersList = new ListBox
        {
            Width = 920,
            Height = 420,
            BackColor = OalgoTheme.Slot,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = new Font("Segoe UI", 10f),
            DrawMode = DrawMode.OwnerDrawFixed,
            ItemHeight = 52,
            IntegralHeight = false,
            Cursor = Cursors.Hand
        };
        _playersList.DrawItem += DrawPlayerListItem;
        _playersList.MouseClick += (_, e) =>
        {
            if (_playersList is null) return;
            var idx = _playersList.IndexFromPoint(e.Location);
            if (idx >= 0 && idx < _playersList.Items.Count)
            {
                _playersList.SelectedIndex = idx;
                OpenSelectedPlayerActions();
            }
        };
        playersBody.Controls.Add(_playersList);
        RenderPlayersList(_latestMetrics);
        _ = RefreshTelemetryAsync();
    }

    private void OpenSelectedPlayerActions()
    {
        if (_playersList?.SelectedItem is not PlayerTelemetry player)
        {
            ShowError("Select an online player first.");
            return;
        }
        using var dlg = new PlayerActionsDialog(
            player,
            _latestMetrics.SpawnX,
            _latestMetrics.SpawnY,
            _latestMetrics.SpawnZ,
            SendServerCommandWithReplyAsync);
        dlg.ShowDialog(this);
        _ = RefreshTelemetryAsync();
    }

    private async Task PromptPardonPlayerAsync()
    {
        using var prompt = new Form
        {
            Text = "Pardon / Unban Player",
            Size = new Size(420, 170),
            StartPosition = FormStartPosition.CenterParent,
            FormBorderStyle = FormBorderStyle.FixedDialog,
            MaximizeBox = false,
            MinimizeBox = false,
            BackColor = OalgoTheme.Bg,
            ForeColor = OalgoTheme.Ink,
            Font = new Font("Segoe UI", 9.5f)
        };
        var lbl = MakeLabel("Enter exact player username to pardon/unban:", 9.5f, FontStyle.Regular, OalgoTheme.Ink);
        lbl.Location = new Point(16, 16);
        var box = MakeTextBox("");
        box.Location = new Point(16, 44);
        box.Width = 370;
        var ok = MakeButton("Pardon", Good);
        ok.Location = new Point(16, 86);
        ok.DialogResult = DialogResult.OK;
        var cancel = MakeButton("Cancel", SurfaceRaised);
        cancel.Location = new Point(136, 86);
        cancel.DialogResult = DialogResult.Cancel;
        prompt.Controls.AddRange(new Control[] { lbl, box, ok, cancel });
        prompt.AcceptButton = ok;
        prompt.CancelButton = cancel;
        if (prompt.ShowDialog(this) != DialogResult.OK) return;
        var target = box.Text.Trim();
        if (string.IsNullOrEmpty(target) || target.Any(ch => !(char.IsLetterOrDigit(ch) || ch == '_')))
        {
            ShowError("Enter a valid Minecraft player name (letters, digits, underscore).");
            return;
        }
        try
        {
            var reply = await SendServerCommandWithReplyAsync($"pardon {target}");
            MessageBox.Show(this, string.IsNullOrWhiteSpace(reply) ? $"Sent: /pardon {target}" : reply, "Pardon Player", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void RenderPlayersList(LiveServerMetrics metrics)
    {
        if (_playersList is null || _playersList.IsDisposed) return;
        var selectedName = (_playersList.SelectedItem as PlayerTelemetry)?.Name;
        _playersList.BeginUpdate();
        try
        {
            _playersList.Items.Clear();
            foreach (var p in metrics.Players) _playersList.Items.Add(p);
            if (selectedName is not null)
            {
                for (var i = 0; i < _playersList.Items.Count; i++)
                {
                    if (_playersList.Items[i] is PlayerTelemetry pt && pt.Name.Equals(selectedName, StringComparison.OrdinalIgnoreCase))
                    {
                        _playersList.SelectedIndex = i;
                        break;
                    }
                }
            }
        }
        finally { _playersList.EndUpdate(); }

        if (_playersSummaryLabel is not null)
        {
            if (!IsSelectedServerBusy)
            {
                _playersSummaryLabel.Text = "Server offline — start the server to monitor players.";
                _playersSummaryLabel.ForeColor = MutedText;
            }
            else if (metrics.Available)
            {
                var srcLabel = metrics.Source == "gpucraft-json" ? "GPUCraft Live" : "RCON Fallback";
                _playersSummaryLabel.Text = $"{metrics.OnlinePlayers} / {metrics.MaxPlayers} online  ·  Source: {srcLabel}";
                _playersSummaryLabel.ForeColor = metrics.OnlinePlayers > 0 ? Good : OalgoTheme.Ink2;
            }
            else
            {
                _playersSummaryLabel.Text = "Waiting for live server metrics…";
                _playersSummaryLabel.ForeColor = Warning;
            }
        }
    }

    private static void DrawPlayerListItem(object? sender, DrawItemEventArgs e)
    {
        if (sender is not ListBox list || e.Index < 0 || e.Index >= list.Items.Count) return;
        if (list.Items[e.Index] is not PlayerTelemetry p) return;

        var selected = (e.State & DrawItemState.Selected) != 0;
        var bg = selected ? OalgoTheme.FaceHi : (e.Index % 2 == 0 ? OalgoTheme.Tile : OalgoTheme.Slot);
        using var bgBrush = new SolidBrush(bg);
        e.Graphics.FillRectangle(bgBrush, e.Bounds);

        using var sepPen = new Pen(OalgoTheme.Rule, 1f);
        e.Graphics.DrawLine(sepPen, e.Bounds.Left, e.Bounds.Bottom - 1, e.Bounds.Right, e.Bounds.Bottom - 1);

        var nameText = p.IsOp ? $"{p.Name}  [OP]" : p.Name;
        var dimShort = p.Dimension.Contains(':') ? p.Dimension[(p.Dimension.IndexOf(':') + 1)..] : p.Dimension;
        var subText = p.PingMs >= 0
            ? $"{dimShort}  ·  {p.Gamemode}  ·  HP {p.Health:0.#}/{p.MaxHealth:0.#}  ·  Food {p.Food}/20  ·  XP Lv {p.XpLevel}"
            : "Connected (RCON basic mode — install GPUCraft for exact ping & stats)";

        var rightReserve = 128;
        var nameRect = new Rectangle(e.Bounds.X + 14, e.Bounds.Y + 6, Math.Max(100, e.Bounds.Width - rightReserve - 20), 22);
        var subRect = new Rectangle(e.Bounds.X + 14, e.Bounds.Y + 28, Math.Max(100, e.Bounds.Width - rightReserve - 20), 20);

        using var nameFont = new Font("Segoe UI", 10.5f, FontStyle.Bold);
        using var subFont = new Font("Segoe UI", 8.5f, FontStyle.Regular);
        using var pingFont = new Font("Segoe UI", 9.5f, FontStyle.Bold);

        TextRenderer.DrawText(e.Graphics, nameText, nameFont, nameRect, selected ? OalgoTheme.EdgeHi : OalgoTheme.Ink, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
        TextRenderer.DrawText(e.Graphics, subText, subFont, subRect, OalgoTheme.Ink2, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);

        // 5-bar Minecraft ping signal icon + exact ms
        var pingIconX = e.Bounds.Right - 118;
        var pingIconY = e.Bounds.Y + (e.Bounds.Height - 20) / 2;
        PingSignalRenderer.Draw(e.Graphics, pingIconX, pingIconY, 26, 20, p.PingMs);

        var (_, pingColor, pingText) = PingSignalRenderer.Classify(p.PingMs);
        var pingRect = new Rectangle(pingIconX + 32, e.Bounds.Y, 80, e.Bounds.Height);
        TextRenderer.DrawText(e.Graphics, pingText, pingFont, pingRect, pingColor, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix);
    }

    private void BuildModsPage()
    {
        var stack = BeginPage("Mods & worlds", "Manage server-side mod files, select the active world, and create safe backups.");
        var (_, mods) = AddCard(stack, "Server mods", $"Add .jar files from trusted sources. Confirm each mod supports Minecraft {PackPlatform.Minecraft} and NeoForge.", 434);
        var searchRow = new TableLayoutPanel
        {
            Width = mods.ClientSize.Width,
            Height = 40,
            ColumnCount = 4,
            RowCount = 1,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 8),
            Padding = Padding.Empty
        };
        searchRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        searchRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        searchRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        searchRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        searchRow.RowStyles.Add(new RowStyle(SizeType.Percent, 100));

        var searchLabel = MakeLabel("Search mods", 9f, FontStyle.Bold, OalgoTheme.Tag);
        searchLabel.Anchor = AnchorStyles.Left;
        searchLabel.Margin = new Padding(0, 0, 10, 0);

        _modsSearchBox = MakeTextBox("");
        _modsSearchBox.PlaceholderText = "Filter by mod name or filename… (Esc to clear)";
        _modsSearchBox.Dock = DockStyle.Fill;
        _modsSearchBox.Margin = new Padding(0, 5, 8, 5);
        _modsSearchBox.TextChanged += (_, _) => ApplyModsFilter();
        _modsSearchBox.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Escape && _modsSearchBox is not null && !string.IsNullOrEmpty(_modsSearchBox.Text))
            {
                _modsSearchBox.Clear();
                e.SuppressKeyPress = true;
            }
        };

        _modsSearchClearButton = MakeButton("Clear", SurfaceRaised);
        _modsSearchClearButton.MinimumSize = new Size(76, 30);
        _modsSearchClearButton.Height = 30;
        _modsSearchClearButton.Padding = new Padding(12, 0, 12, 0);
        _modsSearchClearButton.Font = new Font("Segoe UI", 8.5f, FontStyle.Bold);
        _modsSearchClearButton.Margin = new Padding(0, 4, 10, 4);
        _modsSearchClearButton.Enabled = false;
        _modsSearchClearButton.Click += (_, _) =>
        {
            if (_modsSearchBox is null) return;
            _modsSearchBox.Clear();
            _modsSearchBox.Focus();
        };

        _modsCountLabel = MakeLabel("0 mods", 9f, FontStyle.Regular, OalgoTheme.Ink2);
        _modsCountLabel.Anchor = AnchorStyles.Left;
        _modsCountLabel.Margin = new Padding(0, 0, 2, 0);

        searchRow.Controls.Add(searchLabel, 0, 0);
        searchRow.Controls.Add(_modsSearchBox, 1, 0);
        searchRow.Controls.Add(_modsSearchClearButton, 2, 0);
        searchRow.Controls.Add(_modsCountLabel, 3, 0);
        mods.Controls.Add(searchRow);

        _modsList = new ListBox
        {
            Width = mods.ClientSize.Width,
            Height = 228,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = new Font("Segoe UI", 9.5f),
            DrawMode = DrawMode.OwnerDrawFixed,
            ItemHeight = 30,
            IntegralHeight = false,
            Margin = Padding.Empty
        };
        _modsList.DrawItem += DrawModListItem;
        _modsList.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Escape && _modsSearchBox is not null && !string.IsNullOrEmpty(_modsSearchBox.Text))
            {
                _modsSearchBox.Clear();
                _modsSearchBox.Focus();
                e.SuppressKeyPress = true;
            }
        };
        mods.Controls.Add(_modsList);
        var modButtons = new BufferedFlowLayoutPanel { Width = mods.ClientSize.Width, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, Margin = new Padding(0, 10, 0, 0), BackColor = Surface };
        var add = MakeButton("Add mod files…", Accent);
        add.Margin = new Padding(0, 2, 10, 2);
        add.Click += (_, _) => AddMods();
        var remove = MakeButton("Remove selected…", SurfaceRaised);
        remove.Margin = new Padding(0, 2, 10, 2);
        remove.Click += (_, _) => RemoveSelectedMod();
        var refresh = MakeButton("Refresh", SurfaceRaised);
        refresh.Margin = new Padding(0, 2, 0, 2);
        refresh.Click += (_, _) => RefreshMods();
        modButtons.Controls.Add(add); modButtons.Controls.Add(remove); modButtons.Controls.Add(refresh);
        mods.Controls.Add(modButtons);
        RefreshMods();

        var (_, world) = AddCard(stack, "World selection", "Changing the level name changes which world the server opens on its next start.", 176);
        var fields = new BufferedFlowLayoutPanel { Width = 900, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 4, 0, 0) };
        _worldList = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 260, BackColor = SurfaceRaised, ForeColor = PrimaryText, FlatStyle = FlatStyle.Flat, Margin = new Padding(0, 6, 10, 0) };
        _worldList.SelectedIndexChanged += (_, _) => { if (_worldList.SelectedItem is string name) _worldNameBox.Text = name; };
        _worldNameBox = MakeTextBox("");
        _worldNameBox.Width = 230;
        _worldNameBox.Margin = new Padding(0, 5, 10, 0);
        var saveWorld = MakeButton("Set active world", Accent);
        saveWorld.Margin = new Padding(0, 2, 10, 2);
        saveWorld.Click += (_, _) => SaveWorldName();
        var refreshWorlds = MakeButton("Refresh worlds", SurfaceRaised);
        refreshWorlds.Margin = new Padding(0, 2, 0, 2);
        refreshWorlds.Click += (_, _) => RefreshWorlds();
        fields.Controls.Add(_worldList); fields.Controls.Add(_worldNameBox); fields.Controls.Add(saveWorld); fields.Controls.Add(refreshWorlds);
        world.Controls.Add(fields);
        RefreshWorlds();

        var (_, backups) = AddCard(stack, "Backup and restore", "Backups include the complete server folder except previous backups. Stop the server before backing up or restoring.", 168);
        var backupActions = new BufferedFlowLayoutPanel { Width = 900, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 4, 0, 0) };
        var create = MakeButton("Create backup", Accent);
        create.Margin = new Padding(0, 2, 10, 2);
        create.Click += async (_, _) => await CreateBackupAsync();
        _backupCreateButton = create;
        var restore = MakeButton("Restore backup…", SurfaceRaised);
        restore.Margin = new Padding(0, 2, 0, 2);
        restore.Click += async (_, _) => await RestoreBackupAsync();
        _backupRestoreButton = restore;
        backupActions.Controls.Add(create); backupActions.Controls.Add(restore);
        backups.Controls.Add(backupActions);
        UpdateServerState();
    }

    private void BuildSettingsPage()
    {
        var stack = BeginPage("Settings", $"Set the Java {PackPlatform.JavaMajor} runtime and heap size. Hardware metrics remain optional.");
        var (_, runtime) = AddCard(stack, "Java runtime", $"Minecraft {PackPlatform.Minecraft} needs Java {PackPlatform.JavaMajor} or newer.", 196);
        _javaPathBox = MakeTextBox(_settings.JavaPath);
        var browse = MakeButton("Browse…", SurfaceRaised);
        browse.Click += (_, _) => BrowseJava();
        AddFieldRow(runtime, "Java executable", _javaPathBox, browse);
        var javaActions = new BufferedFlowLayoutPanel { Width = 900, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 6, 0, 0) };
        var inspect = MakeButton($"Check Java {PackPlatform.JavaMajor}", Accent);
        inspect.Margin = new Padding(0, 2, 0, 2);
        inspect.Click += async (_, _) => await CheckJavaAsync();
        javaActions.Controls.Add(inspect);
        runtime.Controls.Add(javaActions);

        var (_, memory) = AddCard(stack, "Memory allocation", "Writes tuned -Xms/-Xmx (and SoftMaxHeapSize for JDK 25 ZGC) into user_jvm_args.txt; pack GC and timeout flags stay. 8 GB min, 12 GB recommended.", 160);
        var heapRow = new BufferedFlowLayoutPanel { Width = 900, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 4, 0, 0) };
        var heapLabel = MakeLabel("Maximum server heap", 9.5f, FontStyle.Regular, PrimaryText);
        heapLabel.Width = 190; heapLabel.Padding = new Padding(0, 10, 0, 0);
        _heapBox = new NumericUpDown { Minimum = 2, Maximum = 128, Value = Math.Clamp(_settings.HeapGigabytes, 2, 128), Width = 100, BackColor = SurfaceRaised, ForeColor = PrimaryText, BorderStyle = BorderStyle.FixedSingle, Font = new Font("Segoe UI", 9.5f), Margin = new Padding(0, 7, 0, 0) };
        var gb = MakeLabel("GB", 9, FontStyle.Regular, MutedText); gb.Padding = new Padding(7, 10, 14, 0);
        var saveHeap = MakeButton("Save heap setting", Accent);
        saveHeap.Margin = new Padding(0, 2, 0, 2);
        saveHeap.Click += (_, _) => SaveHeapSetting();
        heapRow.Controls.Add(heapLabel); heapRow.Controls.Add(_heapBox); heapRow.Controls.Add(gb); heapRow.Controls.Add(saveHeap);
        memory.Controls.Add(heapRow);

        var (_, cuda) = AddCard(stack, "GPUCraft CUDA Engine", "Custom CUDA C++ terrain & noise engine (CUDA 12.x, sm_61) built for Minecraft 26.4 / NeoForge.", 294);
        _cudaStatus = MakeLabel("Checking NVIDIA CUDA driver…", 9.5f, FontStyle.Regular, PrimaryText);
        _cudaStatus.AutoSize = true;
        _cudaStatus.MaximumSize = new Size(850, 0);
        cuda.Controls.Add(_cudaStatus);
        _cudaServerStatus = MakeLabel("Checking custom GPUCraft mod & native CUDA DLL status…", 9, FontStyle.Regular, MutedText);
        _cudaServerStatus.AutoSize = true;
        _cudaServerStatus.MaximumSize = new Size(850, 0);
        cuda.Controls.Add(_cudaServerStatus);
        _cudaToolkitStatus = MakeLabel("Checking CUDA Toolkit 12.x runtime…", 9, FontStyle.Regular, MutedText);
        _cudaToolkitStatus.AutoSize = true;
        _cudaToolkitStatus.MaximumSize = new Size(850, 0);
        cuda.Controls.Add(_cudaToolkitStatus);
        var smokeRow = new BufferedFlowLayoutPanel { Width = 900, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, Margin = new Padding(0, 8, 0, 0), BackColor = Surface };
        var smoke = MakeButton("Run CUDA kernel smoke test", Accent);
        smoke.Click += async (_, _) => await RunGpuBackendSmokeTestAsync();
        _installGpuCraftButton = MakeButton("Install / update GPUCraft mod", SurfaceRaised);
        _installGpuCraftButton.Margin = new Padding(10, 0, 0, 0);
        _installGpuCraftButton.Click += (_, _) => InstallGpuCraftMod();
        _cudaTestResult = MakeLabel("No test run yet.", 9, FontStyle.Regular, MutedText);
        _cudaTestResult.AutoSize = true; _cudaTestResult.Padding = new Padding(10, 10, 0, 0);
        smokeRow.Controls.Add(smoke); smokeRow.Controls.Add(_installGpuCraftButton); smokeRow.Controls.Add(_cudaTestResult);
        cuda.Controls.Add(smokeRow);
        _ = RefreshTelemetryAsync();
    }

    private async Task RefreshTelemetryAsync()
    {
        if (_pollInProgress || IsDisposed) return;
        _pollInProgress = true;
        try
        {
            var serverDir = GetCurrentServerDirectory();
            var externalActive = await Task.Run(() => !_server.IsRunning && ServerFilesService.IsServerSessionActive(serverDir));
            _cachedExternalActive = externalActive;
            var busy = _server.IsRunning || externalActive;
            var allowRcon = busy && (DateTime.UtcNow - _lastRconMetricsQuery > TimeSpan.FromSeconds(5));
            if (allowRcon) _lastRconMetricsQuery = DateTime.UtcNow;

            var snapshotTask = Task.Run(_hostMonitor.GetSnapshot);
            var resourcesTask = Task.Run(() => _serverSampler.Sample(_server.ProcessId));
            var integrationTask = _cudaServerStatus is null ? null : Task.Run(() => WorldgenIntegrationMonitor.Read(serverDir));
            var metricsTask = busy ? ServerMetricsService.ReadAsync(serverDir, allowRcon) : null;

            var snapshot = await snapshotTask;
            var resources = await resourcesTask;
            if (IsDisposed || Disposing) return;
            UpdateHardware(snapshot, resources);

            LiveServerMetrics liveMetrics = metricsTask is not null
                ? await metricsTask
                : new LiveServerMetrics(false, "none", DateTimeOffset.MinValue, 0, null, null, 0, 0, 0, 80, 0, Array.Empty<PlayerTelemetry>());
            if (IsDisposed || Disposing) return;
            _latestMetrics = liveMetrics;

            WorldgenIntegrationStatus? integration = null;
            if (integrationTask is not null)
            {
                integration = await integrationTask;
                if (_cudaServerStatus is not null)
                {
                    _cudaServerStatus.Text = integration.Summary;
                    _cudaServerStatus.ForeColor = integration.NativeDllBundled && integration.ParityPassed ? Good : integration.ModInstalled ? Warning : MutedText;
                }
            }

            // Live TPS & MSPT (prefer live .oalgo-metrics.json / RCON, fall back to log regex)
            if (_dashTps is not null)
            {
                if (!busy) { _dashTps.Text = "—"; _dashTps.ForeColor = PrimaryText; }
                else if (liveMetrics.Tps is { } tps)
                {
                    _dashTps.Text = $"{tps:F1}";
                    _dashTps.ForeColor = tps >= 18.0 ? Good : tps >= 15.0 ? Warning : Danger;
                }
                else
                {
                    _dashTps.Text = integration?.ObservedTps ?? "Starting…";
                    _dashTps.ForeColor = OalgoTheme.Ink2;
                }
            }
            if (_dashMspt is not null)
            {
                if (!busy) { _dashMspt.Text = "—"; _dashMspt.ForeColor = PrimaryText; }
                else if (liveMetrics.Mspt is { } mspt)
                {
                    _dashMspt.Text = $"{mspt:F1} ms";
                    _dashMspt.ForeColor = mspt < 35.0 ? Good : mspt < 50.0 ? Warning : Danger;
                }
                else
                {
                    _dashMspt.Text = integration?.ObservedMspt ?? "Starting…";
                    _dashMspt.ForeColor = OalgoTheme.Ink2;
                }
            }

            if (_cudaToolkitStatus is not null)
            {
                var nvrtc = NvidiaToolkitDetector.Detect();
                _cudaToolkitStatus.Text = !nvrtc.Available
                    ? "CUDA Toolkit 12.x not found. Install CUDA 12.x (not 13.x) to compile gpucraft_cuda.dll for sm_61."
                    : nvrtc.SupportedForGpuCraft
                        ? $"CUDA Toolkit {nvrtc.Version} found: {nvrtc.DllPath} (ready for sm_61 native build)."
                        : $"CUDA Toolkit {nvrtc.Version} found, but GPUCraft requires CUDA 12.x for sm_61 compatibility.";
                _cudaToolkitStatus.ForeColor = nvrtc.SupportedForGpuCraft ? Good : Warning;
            }

            UpdateServerState(externalActive);

            var statusResponsive = liveMetrics.Available;
            if (busy && liveMetrics.Available && liveMetrics.MaxPlayers > 0)
            {
                if (_dashPlayers is not null) _dashPlayers.Text = $"{liveMetrics.OnlinePlayers} / {liveMetrics.MaxPlayers}";
            }
            else if (busy && DateTime.UtcNow - _lastStatusQuery > TimeSpan.FromSeconds(4))
            {
                _lastStatusQuery = DateTime.UtcNow;
                try
                {
                    using var timeout = new CancellationTokenSource(TimeSpan.FromMilliseconds(2500));
                    var status = await ServerStatusService.QueryLocalAsync(serverDir, timeout.Token);
                    statusResponsive = true;
                    if (_dashPlayers is not null) _dashPlayers.Text = $"{status.OnlinePlayers} / {status.MaxPlayers}";
                }
                catch { if (_dashPlayers is not null) _dashPlayers.Text = "Starting…"; }
            }
            else if (!busy && _dashPlayers is not null)
            {
                _dashPlayers.Text = "—";
            }

            // Update Giocatori tab list if visible
            RenderPlayersList(liveMetrics);

            // Guard against wedged JVM exit (e.g. non-daemon Distant Horizons worker threads stuck in DestroyJavaVM).
            // Defense-in-depth: strictly requires !statusResponsive (confirmed server is no longer ticking/responding)
            // in addition to anchored NeoForge logger markers, so a live healthy server can NEVER be force-killed.
            if (_server.IsRunning && !_hangForceKillTriggered && !statusResponsive)
            {
                var nowUtc = DateTime.UtcNow;
                var crashTicks = Interlocked.Read(ref _crashReportSeenUtcTicks);
                var clearTicks = Interlocked.Read(ref _clearingModLoaderSeenUtcTicks);
                var aotAssemblyTicks = Interlocked.Read(ref _aotAssemblySeenUtcTicks);
                var cleanDeadlineSec = aotAssemblyTicks > 0 ? 60 : 25;
                var crashHung = crashTicks > 0 &&
                    ((clearTicks > 0 && (nowUtc - new DateTime(clearTicks, DateTimeKind.Utc)).TotalSeconds >= 15) ||
                     (nowUtc - new DateTime(crashTicks, DateTimeKind.Utc)).TotalSeconds >= 45);
                var cleanShutdownHung = crashTicks == 0 && clearTicks > 0 &&
                    (nowUtc - new DateTime(clearTicks, DateTimeKind.Utc)).TotalSeconds >= cleanDeadlineSec;

                if (crashHung || cleanShutdownHung)
                {
                    // Perform one final live status probe before force-terminating to guarantee zero false kills
                    var stillAlive = false;
                    try
                    {
                        using var verifyCts = new CancellationTokenSource(TimeSpan.FromMilliseconds(1000));
                        _ = await ServerStatusService.QueryLocalAsync(serverDir, verifyCts.Token);
                        stillAlive = true;
                    }
                    catch { }

                    if (!stillAlive)
                    {
                        _hangForceKillTriggered = true;
                        if (crashHung)
                        {
                            AppendLog("[Watchdog] Server JVM wedged after crash (stuck non-daemon mod threads) — force-terminating for automatic Watchdog recovery…");
                        }
                        else
                        {
                            // Clean shutdown marker ('Clearing ModLoader') with no crash report means an intentional
                            // /stop (e.g. run in-game by an OP) wedged during teardown; do not count it as a crash.
                            _userRequestedStop = true;
                            AppendLog($"[Watchdog] Server JVM still alive {cleanDeadlineSec}s after 'Clearing ModLoader' (stuck non-daemon mod threads) — force-terminating cleanly.");
                        }
                        try { _server.ForceStop(); } catch { }
                    }
                }
            }

            // Evaluate Watchdog health, freeze guard, and scheduled restart countdown
            var lastConsoleTicks = Interlocked.Read(ref _lastConsoleOutputUtcTicks);
            DateTimeOffset? lastConsoleActivityUtc = lastConsoleTicks > 0
                ? new DateTimeOffset(lastConsoleTicks, TimeSpan.Zero)
                : null;
            var wdStatus = _watchdog.Evaluate(
                _settings,
                _server.IsRunning,
                externalActive,
                statusResponsive,
                sayMsg =>
                {
                    try { if (_server.IsRunning) _server.SendCommand($"say {sayMsg}"); }
                    catch { }
                    AppendLog($"[Watchdog] {sayMsg}");
                },
                () =>
                {
                    _userRequestedStop = true;
                    _restartAfterExit = true;
                    _watchdogAutoRestart = false;
                    StopServer();
                },
                () =>
                {
                    var shouldRestart = _watchdog.ShouldAutoRestartAfterUnexpectedExit(_settings);
                    _userRequestedStop = true; // already counted above; prevent double-counting in OnRunningChanged
                    _restartAfterExit = shouldRestart;
                    _watchdogAutoRestart = shouldRestart;
                    AppendLog(shouldRestart
                        ? "[Watchdog] Freeze timeout exceeded — force-stopping and auto-restarting server…"
                        : "[Watchdog] Freeze timeout exceeded — force-stopping server (auto-restart disabled or crash-loop limit reached).");
                    try { _server.ForceStop(); } catch { }
                },
                isStoppingGracefully: _userRequestedStop || _stopRequestedAt is not null,
                lastConsoleActivityUtc: lastConsoleActivityUtc);
            UpdateWatchdogUi(wdStatus);
        }
        catch { }
        finally { _pollInProgress = false; }
    }

    private void UpdateWatchdogUi(WatchdogStatus wd)
    {
        if (_wdState is not null)
        {
            _wdState.Text = wd.StateText;
            _wdState.ForeColor = wd.IsWarning ? Danger : wd.IsHealthy ? Good : Warning;
        }
        if (_wdUptime is not null)
            _wdUptime.Text = wd.Uptime is { } up ? ServerWatchdogService.FormatDuration(up) : "—";
        if (_wdLastCheck is not null)
            _wdLastCheck.Text = wd.LastHealthyCheckUtc is { } last ? last.ToLocalTime().ToString("HH:mm:ss") : "—";
        if (_wdCountdown is not null)
        {
            _wdCountdown.Text = wd.NextScheduledRestartIn is { } rem
                ? ServerWatchdogService.FormatDuration(rem)
                : _settings.WatchdogScheduledRestartMinutes > 0
                    ? $"{_settings.WatchdogScheduledRestartMinutes}m armed"
                    : "Disabled";
        }
        if (_wdDetail is not null)
        {
            _wdDetail.Text = wd.Detail;
            _wdDetail.ForeColor = wd.IsWarning ? Warning : MutedText;
        }
    }

    private void UpdateHardware(HostSnapshot host, ServerResources server)
    {
        if (_dashCpu is not null) _dashCpu.Text = $"{host.CpuPercent:F0}%";
        _dashCpuTile?.SetProgress(host.CpuPercent, host.CpuPercent >= 85 ? Warning : Accent);
        if (_dashRam is not null) _dashRam.Text = $"{host.MemoryUsedGb:F1} / {host.MemoryTotalGb:F1} GB";
        if (host.MemoryTotalGb > 0)
        {
            var ramPct = host.MemoryUsedGb / host.MemoryTotalGb * 100.0;
            _dashRamTile?.SetProgress(ramPct, ramPct >= 85 ? Warning : Good);
        }
        if (_dashServerCpu is not null) _dashServerCpu.Text = server.Available ? $"{server.CpuPercent:F1}%" : "Offline";
        _dashServerCpuTile?.SetProgress(server.Available ? server.CpuPercent : null, server.CpuPercent >= 85 ? Warning : Good);
        if (_dashServerRam is not null) _dashServerRam.Text = server.Available ? $"{server.MemoryGb:F2} GB" : "Offline";
        if (_dashGpu is not null) _dashGpu.Text = host.GpuUtilization;
        _dashGpuTile?.SetProgress(TryParsePercent(host.GpuUtilization), Good);
        if (_dashGpuTemp is not null) _dashGpuTemp.Text = host.GpuTemperature;
        if (_dashGpuClock is not null) _dashGpuClock.Text = host.GpuClock;
        if (_dashGpuMemory is not null) _dashGpuMemory.Text = host.GpuMemory;
        if (_dashGpuPower is not null) _dashGpuPower.Text = host.GpuPower;
        if (_dashGpuDriver is not null) _dashGpuDriver.Text = host.DriverVersion;
        if (_dashComputeCapability is not null) _dashComputeCapability.Text = host.ComputeCapability;
        if (_dashCpuTemp is not null)
        {
            _dashCpuTemp.Text = host.CpuTemperature;
            if (!string.Equals(_lastCpuTempTooltip, host.CpuTemperatureDetail, StringComparison.Ordinal))
            {
                _lastCpuTempTooltip = host.CpuTemperatureDetail;
                if (_dashCpuTempTile is not null) _toolTip.SetToolTip(_dashCpuTempTile, host.CpuTemperatureDetail);
                _toolTip.SetToolTip(_dashCpuTemp, host.CpuTemperatureDetail);
            }
        }
        if (_hardwareSummary is not null) _hardwareSummary.Text = $"CPU: {host.CpuName}  ·  {host.PhysicalCores} cores / {host.LogicalProcessors} logical processors  ·  GPU: {host.GpuName}";
        if (_sidebarGpu is not null)
        {
            var cuda = CudaDriverProbe.Inspect();
            _sidebarGpu.Text = cuda.Available ? $"{cuda.Name}\nDriver {cuda.DriverVersion}  ·  CC {cuda.ComputeCapability}" : $"{host.GpuName}\nDriver {host.DriverVersion}  ·  CUDA unavailable";
            _sidebarGpu.ForeColor = cuda.Available ? Good : MutedText;
        }
        if (_cudaStatus is not null)
        {
            var cuda = CudaDriverProbe.Inspect();
            _cudaStatus.Text = cuda.Available
                ? $"NVIDIA CUDA GPU detected: {cuda.Name}  ·  Compute capability {cuda.ComputeCapability}  ·  Driver API {cuda.DriverVersion}."
                : $"NVIDIA CUDA driver API unavailable: {cuda.Error}.";
            _cudaStatus.ForeColor = cuda.Available ? Good : Warning;
        }
    }

    private static double? TryParsePercent(string? value)
    {
        if (string.IsNullOrWhiteSpace(value)) return null;
        var idx = value.IndexOf('%');
        var span = idx >= 0 ? value[..idx].Trim() : value.Trim();
        return double.TryParse(span, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var parsed) ? parsed : null;
    }

    private void UpdateWorldgenControls()
    {
        var busy = IsSelectedServerBusy;
        var canChangeFiles = !busy;
        if (_installGpuCraftButton is not null)
        {
            _installGpuCraftButton.Enabled = canChangeFiles;
            _installGpuCraftButton.Text = busy ? "Server in use" : "Install / update GPUCraft mod";
        }
    }

    private DateTime? _stopRequestedAt;

    private async Task LoadNeoForgeVersionsAsync()
    {
        try
        {
            _installStatus.Text = $"Loading Minecraft {PackPlatform.Minecraft} builds from NeoForged Maven…";
            _installStatus.ForeColor = MutedText;
            var versions = await _neoForge.GetTargetVersionsAsync();
            _versionBox.Items.Clear();
            foreach (var version in versions) _versionBox.Items.Add(version);
            if (versions.Count > 0) _versionBox.Text = versions[0];
            _settings.NeoForgeVersion = _versionBox.Text;
            SettingsStore.Save(_settings);
            _installStatus.Text = versions.Count == 0 ? "No builds were returned." : $"Loaded {versions.Count} build(s); newest listed: {versions[0]}.";
        }
        catch (Exception ex) { _installStatus.Text = $"Could not load versions: {ex.Message}"; _installStatus.ForeColor = Warning; }
    }

    private async Task InstallOalgoCraftAsync()
    {
        if (HasExclusiveFileOperation) return;
        var directory = _serverPathBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(directory)) { ShowError("Choose a server folder first."); return; }
        if (!EnsureServerStoppedFor(directory, "install or update OalgoCraft")) return;
        _restartAfterExit = false;
        _watchdogAutoRestart = false;
        _settings.ServerDirectory = directory;
        _settings.JavaPath = _javaPathBox?.Text.Trim() is { Length: > 0 } java ? java : _settings.JavaPath;
        SettingsStore.Save(_settings);
        var gitPull = _gitPullCheck?.Checked == true;
        _packOperationInProgress = true;
        UpdateServerState();
        var progress = new Progress<string>(message =>
        {
            AppendLog(message);
            if (_installStatus is null) return;
            _installStatus.Text = message.Length > 140 ? message[..140] + "…" : message;
            _installStatus.ForeColor = MutedText;
        });
        try
        {
            var javaInfo = await JavaDiscovery.InspectAsync(_settings.JavaPath);
            if (!javaInfo.IsCompatible) throw new InvalidOperationException($"OalgoCraft needs Java {PackPlatform.JavaMajor} or newer. Found Java {javaInfo.VersionText}. Choose it in Settings.");
            AppendLog($"Installing/updating OalgoCraft in {directory}. The first install downloads about 1.7 GB and takes several minutes.");
            await OalgoPackService.InstallOrUpdateAsync(directory, _settings.JavaPath, gitPull, progress);
            ServerFilesService.PrepareEulaFile(directory);   // creates eula=false only when missing; never accepts it
            if (_installStatus is not null)
            {
                _installStatus.Text = ServerFilesService.IsEulaAccepted(directory) ? "OalgoCraft is installed and up to date." : "OalgoCraft is installed. Review and accept the EULA below, then start the server.";
                _installStatus.ForeColor = Good;
            }
        }
        catch (Exception ex) { if (_installStatus is not null) { _installStatus.Text = ex.Message; _installStatus.ForeColor = Danger; } ShowError(ex.Message); }
        finally
        {
            _packOperationInProgress = false;
            UpdateServerState();
        }
    }

    // GPUcraft's generic NeoForge install, kept for reference; OalgoCraft installs through InstallOalgoCraftAsync.
    private async Task InstallServerAsync()
    {
        if (!EnsureServerStoppedFor(_serverPathBox.Text.Trim(), "install or update NeoForge")) return;
        _settings.ServerDirectory = _serverPathBox.Text.Trim();
        _settings.NeoForgeVersion = _versionBox.Text.Trim();
        _settings.JavaPath = _javaPathBox?.Text.Trim() ?? _settings.JavaPath;
        SettingsStore.Save(_settings);
        if (ServerFilesService.IsInstalled(_settings.ServerDirectory))
        {
            var answer = MessageBox.Show(this, "This folder already contains a NeoForge server. The manager will create a backup before running the installer again. Continue?", "Protect current server", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
            if (answer != DialogResult.Yes) return;
        }
        _installButton.Enabled = false;
        var progress = new Progress<string>(message => { _installStatus.Text = message; _installStatus.ForeColor = MutedText; AppendLog(message); });
        try
        {
            var wasInstalled = ServerFilesService.IsInstalled(_settings.ServerDirectory);
            if (wasInstalled)
            {
                _installStatus.Text = "Creating a safety backup before update…";
                await ServerFilesService.CreateBackupAsync(_settings.ServerDirectory);
            }
            await _neoForge.InstallServerAsync(_settings.NeoForgeVersion, _settings.ServerDirectory, _settings.JavaPath, progress);
            if (!wasInstalled) ServerFilesService.ResetEulaToFalse(_settings.ServerDirectory);
            _installStatus.Text = "Server files installed. Review the EULA, then accept it before starting.";
            _installStatus.ForeColor = Good;
            UpdateServerState();
        }
        catch (Exception ex) { _installStatus.Text = ex.Message; _installStatus.ForeColor = Danger; ShowError(ex.Message); }
        finally { _installButton.Enabled = true; }
    }

    private async Task ImportServerPackAsync()
    {
        if (!EnsureSelectedServerStopped("import a server pack")) return;
        using var dialog = new OpenFileDialog { Filter = "Windows server pack (*.zip)|*.zip", Title = "Choose a NeoForge server-pack ZIP" };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        var directory = GetCurrentServerDirectory();
        var hasFiles = Directory.Exists(directory) && Directory.EnumerateFileSystemEntries(directory).Any();
        if (hasFiles)
        {
            var answer = MessageBox.Show(this, "The selected server folder contains files. A safety backup will be created before the pack is imported, and matching file names may be replaced. Continue?", "Protect current server", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
            if (answer != DialogResult.Yes) return;
        }
        _installButton.Enabled = false;
        try
        {
            if (hasFiles)
            {
                _installStatus.Text = "Creating a safety backup before import…";
                await ServerFilesService.CreateBackupAsync(directory);
            }
            _installStatus.Text = "Importing server-pack files…";
            await ServerFilesService.ImportServerPackAsync(dialog.FileName, directory);
            _installStatus.Text = "Server pack imported. Review the EULA before starting.";
            _installStatus.ForeColor = Good;
            _settings.ServerDirectory = directory;
            SettingsStore.Save(_settings);
            UpdateServerState();
        }
        catch (Exception ex) { _installStatus.Text = ex.Message; _installStatus.ForeColor = Danger; ShowError(ex.Message); }
        finally { _installButton.Enabled = true; }
    }

    private void BrowseServerDirectory()
    {
        using var dialog = new FolderBrowserDialog { Description = "Choose the NeoForge server folder", UseDescriptionForTitle = true, SelectedPath = Directory.Exists(_serverPathBox.Text) ? _serverPathBox.Text : Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments) };
        if (dialog.ShowDialog(this) == DialogResult.OK)
        {
            _serverPathBox.Text = dialog.SelectedPath;
            _settings.ServerDirectory = dialog.SelectedPath;
            SettingsStore.Save(_settings);
            UpdateServerState();
        }
    }

    private void AcceptEula()
    {
        if (!EnsureSelectedServerStopped("change its EULA file")) return;
        if (!_eulaCheck.Checked) { ShowError("Read the official Minecraft EULA and check the box before recording acceptance."); return; }
        try
        {
            var directory = GetCurrentServerDirectory();
            if (string.IsNullOrWhiteSpace(directory)) { ShowError("Choose a server folder first."); return; }
            ServerFilesService.AcceptEula(directory);
            _settings.ServerDirectory = directory;
            _eulaStatus.Text = "EULA accepted by server owner.";
            _eulaStatus.ForeColor = Good;
            UpdateServerState();
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void PrepareEula()
    {
        if (!EnsureSelectedServerStopped("prepare its EULA file")) return;
        try
        {
            var directory = GetCurrentServerDirectory();
            if (!ServerFilesService.IsInstalled(directory)) throw new InvalidOperationException("Install NeoForge server files first.");
            if (!ServerFilesService.IsTargetNeoForge(directory)) throw new InvalidOperationException($"The selected server folder is not a {PackPlatform.Label} installation.");
            ServerFilesService.PrepareEulaFile(directory);
            UpdateServerState();
            _eulaStatus.Text = "eula.txt is prepared with eula=false. Review the EULA before accepting.";
            _eulaStatus.ForeColor = Warning;
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task StartServerAsync(bool resetCrashLoop = true)
    {
        if (_server.IsRunning || _startInProgress) return;
        if (HasExclusiveFileOperation)
        {
            ShowError("Wait for the current backup, restore, or pack update operation to finish.");
            return;
        }
        _startInProgress = true;
        UpdateServerState();
        try
        {
            var directory = GetCurrentServerDirectory();
            if (ServerFilesService.IsServerSessionActive(directory))
                throw new InvalidOperationException("The selected world is already open by a server outside this manager. Shut that server down there before starting another instance.");
            if (!ServerFilesService.IsInstalled(directory)) throw new InvalidOperationException("Install NeoForge server files first.");
            if (!ServerFilesService.IsTargetNeoForge(directory)) throw new InvalidOperationException($"The selected server folder is not a {PackPlatform.Label} installation.");
            if (!ServerFilesService.IsEulaAccepted(directory)) throw new InvalidOperationException("Review and accept the Minecraft EULA in the Server page before starting.");
            if (OalgoPackService.LastUpdate(directory) is null)
                AppendLog("This folder was not installed with Install / update OalgoCraft; starting it as it is.");
            var javaPath = _javaPathBox?.Text.Trim();
            if (!string.IsNullOrWhiteSpace(javaPath)) _settings.JavaPath = javaPath;
            var java = await JavaDiscovery.InspectAsync(_settings.JavaPath);
            if (!java.IsCompatible) throw new InvalidOperationException($"Java {PackPlatform.JavaMajor} or newer is required. Found {java.VersionText}.");
            if (HasExclusiveFileOperation || _server.IsRunning) return;
            var runtime = NvidiaToolkitDetector.Detect(refresh: true);
            string? cudaBin = runtime.SupportedForGpuCraft ? runtime.BinDirectory : null;
            _heapGigabytes = Math.Clamp(_heapBox is not null ? (int)_heapBox.Value : _settings.HeapGigabytes, 2, 128);
            ServerFilesService.EnsureDefaultServerProperties(directory);
            ServerFilesService.SetHeap(directory, _heapGigabytes);
            SaveCurrentSettings();
            _serverStartedAt = DateTime.Now;
            _stopRequestedAt = null;
            _userRequestedStop = false;
            Interlocked.Exchange(ref _crashReportSeenUtcTicks, 0);
            Interlocked.Exchange(ref _clearingModLoaderSeenUtcTicks, 0);
            Interlocked.Exchange(ref _aotAssemblySeenUtcTicks, 0);
            Interlocked.Exchange(ref _lastConsoleOutputUtcTicks, DateTime.UtcNow.Ticks);
            _hangForceKillTriggered = false;
            if (resetCrashLoop) _watchdog.ResetCrashLoop();
            _watchdog.OnServerStarted(_settings.WatchdogScheduledRestartMinutes);
            _server.Start(directory, _settings.JavaPath, cudaBin, java.MajorVersion);
        }
        catch (Exception ex) { ShowError(ex.Message); }
        finally
        {
            _startInProgress = false;
            UpdateServerState();
        }
    }

    private void StopServer() => TryStopServer();

    private bool TryStopServer()
    {
        if (!_server.IsRunning) return false;
        try
        {
            _userRequestedStop = true;
            _watchdog.OnGracefulStopRequested();
            _server.RequestStop();
            _stopRequestedAt = DateTime.UtcNow;
            AppendLog("Graceful stop requested (/stop). Waiting for the server to save chunks and shut down cleanly…");
            return true;
        }
        catch (Exception ex) { ShowError(ex.Message); return false; }
    }

    private void RestartServer()
    {
        if (!_server.IsRunning) { _ = StartServerAsync(); return; }
        _userRequestedStop = true;
        _restartAfterExit = true;
        if (!TryStopServer())
            _restartAfterExit = false;
    }

    private void ForceStopServer()
    {
        if (!_server.IsRunning) return;
        var answer = MessageBox.Show(this, "Immediately kill the Minecraft server process? Unsaved world changes may be lost. Continue?", "Kill server", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
        if (answer != DialogResult.Yes) return;
        try { _userRequestedStop = true; _server.ForceStop(); _stopRequestedAt = null; }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task<string> SendServerCommandWithReplyAsync(string command)
    {
        var sanitized = (command ?? "").Replace('\r', ' ').Replace('\n', ' ').Trim().TrimStart('/').Trim();
        if (string.IsNullOrEmpty(sanitized))
            throw new InvalidOperationException("Command cannot be empty.");

        if (_server.IsRunning)
        {
            if (sanitized.Equals("stop", StringComparison.OrdinalIgnoreCase))
            {
                _userRequestedStop = true;
                _watchdog.OnGracefulStopRequested();
                _stopRequestedAt = DateTime.UtcNow;
            }
            _server.SendCommand(sanitized);
            AppendLog($"> {sanitized}");
            return $"Sent to console: /{sanitized}";
        }
        var dir = GetCurrentServerDirectory();
        if (ServerFilesService.IsServerSessionActive(dir))
        {
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(3));
            var reply = await RconClient.ExecuteAsync(dir, sanitized, cts.Token);
            if (reply is null)
                throw new InvalidOperationException("Server runs outside this manager and RCON is disabled in server.properties.");
            AppendLog($"> [RCON] {sanitized}");
            return string.IsNullOrWhiteSpace(reply) ? $"Executed via RCON: /{sanitized}" : reply.Trim();
        }
        throw new InvalidOperationException("The server is not running.");
    }

    private async void SendCommand()
    {
        var command = _commandBox?.Text.Trim();
        if (string.IsNullOrEmpty(command)) return;
        try
        {
            await SendServerCommandWithReplyAsync(command);
            _commandBox!.Clear();
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void OnRunningChanged(bool running)
    {
        if (IsDisposed || !IsHandleCreated) return;
        BeginInvoke(new Action(async () =>
        {
            try
            {
                if (!running)
                {
                    _stopRequestedAt = null;
                    Interlocked.Exchange(ref _crashReportSeenUtcTicks, 0);
                    Interlocked.Exchange(ref _clearingModLoaderSeenUtcTicks, 0);
                    Interlocked.Exchange(ref _aotAssemblySeenUtcTicks, 0);
                    _hangForceKillTriggered = false;
                }
                UpdateServerState();
                if (running)
                {
                    _serverStartedAt = DateTime.Now;
                    if (!_watchdog.HasActiveSession)
                        _watchdog.OnServerStarted(_settings.WatchdogScheduledRestartMinutes);
                }
                else
                {
                    var wasExpected = _userRequestedStop || _restartAfterExit || _closeAfterStop;
                    _watchdog.OnServerStopped(wasExpected);
                    if (!wasExpected && !HasExclusiveFileOperation && _watchdog.ShouldAutoRestartAfterUnexpectedExit(_settings))
                    {
                        AppendLog("[Watchdog] Unexpected server exit detected — auto-restarting in 2 seconds…");
                        _restartAfterExit = true;
                        _watchdogAutoRestart = true;
                    }
                    _userRequestedStop = false;
                }
                if (!running && _closeAfterStop)
                {
                    _restartAfterExit = false;
                    _watchdogAutoRestart = false;
                    Close();
                    return;
                }
                if (!running && _restartAfterExit)
                {
                    var keepCrashHistory = _watchdogAutoRestart;
                    _restartAfterExit = false;
                    _watchdogAutoRestart = false;
                    await Task.Delay(1800);
                    if (IsDisposed || Disposing || _closeAfterStop || HasExclusiveFileOperation || _server.IsRunning || _startInProgress)
                        return;
                    await StartServerAsync(resetCrashLoop: !keepCrashHistory);
                }
            }
            catch (Exception ex)
            {
                AppendLog($"[Manager] Error handling server state transition: {ex.Message}");
            }
        }));
    }

    private bool _cachedExternalActive;

    private void UpdateServerState(bool? externalActiveOverride = null)
    {
        var directory = _serverPathBox?.Text.Trim();
        if (string.IsNullOrWhiteSpace(directory)) directory = _settings.ServerDirectory;
        var externalActive = externalActiveOverride ?? (!_server.IsRunning && _cachedExternalActive);
        var serverBusy = _server.IsRunning || externalActive;
        var installed = ServerFilesService.IsInstalled(directory);
        var supportedServer = installed && ServerFilesService.IsTargetNeoForge(directory);
        var accepted = ServerFilesService.IsEulaAccepted(directory);
        if (_installStatus is not null && !_packOperationInProgress)
        {
            var packUpdated = OalgoPackService.LastUpdate(directory);
            _installStatus.Text = supportedServer && packUpdated is not null ? $"OalgoCraft server found (pack last installed/updated {packUpdated})."
                : supportedServer ? $"A NeoForge {PackPlatform.NeoForgePrefix}x server is here, but OalgoCraft was not installed by this app: use Install / update OalgoCraft."
                : installed ? $"run.bat found, but this folder is not a recognized {PackPlatform.Label} install."
                : "OalgoCraft is not installed in this folder yet. Use Install / update OalgoCraft.";
            _installStatus.ForeColor = supportedServer && packUpdated is not null ? Good : installed ? Warning : MutedText;
        }
        if (_eulaStatus is not null)
        {
            _eulaStatus.Text = accepted ? "EULA accepted by server owner." : File.Exists(Path.Combine(directory, "eula.txt")) ? "EULA not accepted." : "Prepare eula.txt, then review and accept.";
            _eulaStatus.ForeColor = accepted ? Good : Warning;
        }
        var opBusy = HasExclusiveFileOperation || _startInProgress;
        if (_acceptEulaButton is not null) _acceptEulaButton.Enabled = !serverBusy && !opBusy && !accepted && File.Exists(Path.Combine(directory, "eula.txt"));
        if (_prepareEulaButton is not null) _prepareEulaButton.Enabled = !serverBusy && !opBusy && supportedServer && !accepted && !File.Exists(Path.Combine(directory, "eula.txt"));
        if (_installButton is not null) _installButton.Enabled = !serverBusy && !opBusy;
        if (_dashStartButton is not null) _dashStartButton.Enabled = !serverBusy && supportedServer && accepted && !opBusy;
        if (_dashStopButton is not null) _dashStopButton.Enabled = _server.IsRunning;
        if (_dashRestartButton is not null) _dashRestartButton.Enabled = (_server.IsRunning || (!externalActive && supportedServer && accepted)) && !opBusy;
        if (_dashKillButton is not null) _dashKillButton.Enabled = _server.IsRunning;
        if (_backupCreateButton is not null) _backupCreateButton.Enabled = !serverBusy && !opBusy;
        if (_backupRestoreButton is not null) _backupRestoreButton.Enabled = !serverBusy && !opBusy;
        if (_headerState is not null)
        {
            _headerState.SetStatus(
                _server.IsRunning ? "SERVER ONLINE" : externalActive ? "SERVER IN USE" : "SERVER OFFLINE",
                _server.IsRunning ? Good : externalActive ? Warning : MutedText);
            if (_headerState.Parent is { } header)
            {
                _headerState.Left = Math.Max(300, header.ClientSize.Width - _headerState.Width - 28);
            }
        }
        if (_dashState is not null) _dashState.Text = _server.IsRunning ? "Running" : externalActive ? "Active outside manager" : supportedServer ? "Installed · offline" : installed ? "Wrong version" : "Not installed";
        UpdateWorldgenControls();
    }

    private async Task CheckJavaAsync()
    {
        try
        {
            _settings.JavaPath = _javaPathBox.Text.Trim();
            var java = await JavaDiscovery.InspectAsync(_settings.JavaPath);
            SettingsStore.Save(_settings);
            MessageBox.Show(this, $"Executable: {java.Executable}\nVersion: {java.VersionText}\nJava {PackPlatform.JavaMajor}+ compatible: {(java.IsCompatible ? "Yes" : "No")}", "Java check", MessageBoxButtons.OK, java.IsCompatible ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void BrowseJava()
    {
        using var dialog = new OpenFileDialog { Filter = "Java executable (java.exe)|java.exe|All files (*.*)|*.*", Title = $"Select the Java {PackPlatform.JavaMajor} executable", FileName = "java.exe" };
        if (dialog.ShowDialog(this) == DialogResult.OK) _javaPathBox.Text = dialog.FileName;
    }

    private void SaveHeapSetting()
    {
        if (!EnsureSelectedServerStopped("change its Java memory settings")) return;
        try
        {
            _settings.HeapGigabytes = (int)_heapBox.Value;
            _settings.JavaPath = _javaPathBox.Text.Trim();
            SettingsStore.Save(_settings);
            if (ServerFilesService.IsInstalled(GetCurrentServerDirectory())) ServerFilesService.SetHeap(GetCurrentServerDirectory(), _settings.HeapGigabytes);
            var lowHeap = _settings.HeapGigabytes < 8
                ? "\n\nBelow 8 GB OalgoCraft's server ran out of memory in testing with several players joining (documentation/SERVER.md)."
                : "";
            MessageBox.Show(this, "Heap setting saved. It will apply on the next server launch." + lowHeap, "Settings saved", MessageBoxButtons.OK, lowHeap.Length > 0 ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task RunGpuBackendSmokeTestAsync()
    {
        if (_cudaTestResult is not null) { _cudaTestResult.Text = "Running CUDA driver smoke test…"; _cudaTestResult.ForeColor = Warning; }
        var (result, _) = await Task.Run(NvidiaGpuBackendProbe.TestPreferredBackend);
        if (_cudaTestResult is not null)
        {
            _cudaTestResult.Text = result.Passed ? $"Passed · {result.Backend} kernel · {result.Elapsed.TotalMilliseconds:F1} ms" : $"Failed · {result.Message}";
            _cudaTestResult.ForeColor = result.Passed ? Good : Danger;
        }
        AppendLog(result.Passed ? $"{result.Backend} diagnostic: {result.Message} ({result.Elapsed.TotalMilliseconds:F1} ms)." : $"CUDA diagnostic failed: {result.Message}");
    }

    private void InstallGpuCraftMod()
    {
        if (!EnsureSelectedServerStopped("install or update the GPUCraft mod")) return;
        var directory = GetCurrentServerDirectory();
        if (!ServerFilesService.IsInstalled(directory)) { ShowError($"Install or import the {PackPlatform.Label} server first."); return; }
        try
        {
            var installedPath = WorldgenIntegrationMonitor.InstallGpuCraftMod(directory);
            var status = WorldgenIntegrationMonitor.Read(directory);
            if (_cudaServerStatus is not null)
            {
                _cudaServerStatus.Text = status.Summary;
                _cudaServerStatus.ForeColor = status.NativeDllBundled ? Good : Warning;
            }
            AppendLog($"Installed custom GPUCraft mod: {installedPath}");
            MessageBox.Show(this, $"Installed:\n{installedPath}\n\n{status.Summary}", "GPUCraft mod installed", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void RefreshMods()
    {
        if (_modsList is null) return;
        _allMods = ServerFilesService.ListMods(GetCurrentServerDirectory())
            .Select(path => new ModItem(Path.GetFileName(path), path))
            .ToList();
        ApplyModsFilter();
    }

    private void ApplyModsFilter()
    {
        if (_modsList is null) return;
        var rawQuery = _modsSearchBox?.Text ?? "";
        var trimmedQuery = rawQuery.Trim();
        var hasFilter = trimmedQuery.Length > 0;
        var selectedPath = (_modsList.SelectedItem as ModItem)?.Path;

        var filtered = hasFilter
            ? _allMods.Where(item => ServerFilesService.MatchesModFilter(item.Name, trimmedQuery)).ToList()
            : _allMods;

        _modsList.BeginUpdate();
        try
        {
            _modsList.Items.Clear();
            if (filtered.Count == 0)
            {
                var emptyText = _allMods.Count == 0
                    ? "No .jar mod files installed in this server's mods folder."
                    : $"No mods match \"{trimmedQuery}\" — press Esc or click Clear to show all {_allMods.Count} mods.";
                _modsList.Items.Add(new ModListPlaceholder(emptyText));
            }
            else
            {
                var restoredIndex = -1;
                for (var i = 0; i < filtered.Count; i++)
                {
                    _modsList.Items.Add(filtered[i]);
                    if (selectedPath is not null && string.Equals(filtered[i].Path, selectedPath, StringComparison.OrdinalIgnoreCase))
                        restoredIndex = i;
                }
                if (restoredIndex >= 0) _modsList.SelectedIndex = restoredIndex;
            }
        }
        finally
        {
            _modsList.EndUpdate();
        }

        if (_modsSearchClearButton is not null)
            _modsSearchClearButton.Enabled = rawQuery.Length > 0;

        if (_modsCountLabel is not null)
        {
            var totalLabel = _allMods.Count == 1 ? "1 mod" : $"{_allMods.Count} mods";
            _modsCountLabel.Text = hasFilter ? $"{filtered.Count} / {totalLabel}" : totalLabel;
            _modsCountLabel.ForeColor = !hasFilter
                ? OalgoTheme.Ink2
                : (filtered.Count == 0 ? Warning : OalgoTheme.Tag);
        }
    }

    private void AddMods()
    {
        if (!EnsureSelectedServerStopped("change its mods")) return;
        using var dialog = new OpenFileDialog { Filter = "Mod files (*.jar)|*.jar", Multiselect = true, Title = "Choose server mod files" };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        try { ServerFilesService.AddMods(GetCurrentServerDirectory(), dialog.FileNames); RefreshMods(); }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void RemoveSelectedMod()
    {
        if (!EnsureSelectedServerStopped("change its mods")) return;
        if (_modsList.SelectedItem is not ModItem selected) return;
        if (MessageBox.Show(this, $"Remove {selected.Name} from this server? The file will be deleted from the server's mods folder.", "Remove mod", MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes) return;
        try { ServerFilesService.RemoveMod(selected.Path); RefreshMods(); }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void RefreshWorlds()
    {
        if (_worldList is null) return;
        var current = ServerFilesService.ReadProperties(GetCurrentServerDirectory()).GetValueOrDefault("level-name", "world");
        _worldList.Items.Clear();
        foreach (var world in ServerFilesService.ListWorlds(GetCurrentServerDirectory())) _worldList.Items.Add(world);
        if (_worldList.Items.Contains(current)) _worldList.SelectedItem = current;
        else _worldNameBox.Text = current;
    }

    private void SaveWorldName()
    {
        if (!EnsureSelectedServerStopped("change the active world")) return;
        var name = _worldNameBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(name) || name is "." or ".." || name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || name.Contains('/') || name.Contains('\\'))
        { ShowError("Enter a valid world folder name."); return; }
        try { ServerFilesService.UpdateProperties(GetCurrentServerDirectory(), new Dictionary<string, string> { ["level-name"] = name }); MessageBox.Show(this, $"The server will open '{name}' on its next start.", "World setting saved", MessageBoxButtons.OK, MessageBoxIcon.Information); }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private bool HasExclusiveFileOperation => _packOperationInProgress || _backupOrRestoreInProgress;

    private async Task CreateBackupAsync()
    {
        if (HasExclusiveFileOperation || _startInProgress)
        {
            ShowError("Wait for the current operation to finish before creating a backup.");
            return;
        }
        if (!EnsureSelectedServerStopped("create a consistent backup")) return;
        _restartAfterExit = false;
        _watchdogAutoRestart = false;
        _backupOrRestoreInProgress = true;
        UpdateServerState();
        try
        {
            var path = await ServerFilesService.CreateBackupAsync(GetCurrentServerDirectory());
            MessageBox.Show(this, $"Backup created:\n{path}", "Backup complete", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex) { ShowError(ex.Message); }
        finally
        {
            _backupOrRestoreInProgress = false;
            UpdateServerState();
        }
    }

    private async Task RestoreBackupAsync()
    {
        if (HasExclusiveFileOperation || _startInProgress)
        {
            ShowError("Wait for the current operation to finish before restoring a backup.");
            return;
        }
        if (!EnsureSelectedServerStopped("restore a backup")) return;
        using var dialog = new OpenFileDialog { Filter = "Server backup (*.zip)|*.zip", Title = "Choose a server backup" };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        var answer = MessageBox.Show(this, "Restoring will overwrite files in the selected server folder. The current server folder will first be backed up. Continue?", "Restore backup", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
        if (answer != DialogResult.Yes) return;
        if (!EnsureSelectedServerStopped("restore a backup")) return;
        _restartAfterExit = false;
        _watchdogAutoRestart = false;
        _backupOrRestoreInProgress = true;
        UpdateServerState();
        try
        {
            var safetyCopy = await ServerFilesService.CreateBackupAsync(GetCurrentServerDirectory());
            await ServerFilesService.RestoreBackupAsync(dialog.FileName, GetCurrentServerDirectory());
            MessageBox.Show(this, $"Backup restored. Previous files were saved to:\n{safetyCopy}", "Restore complete", MessageBoxButtons.OK, MessageBoxIcon.Information);
            RefreshMods(); RefreshWorlds();
        }
        catch (Exception ex) { ShowError(ex.Message); }
        finally
        {
            _backupOrRestoreInProgress = false;
            UpdateServerState();
        }
    }

    private void AppendLog(string message)
    {
        if (IsDisposed) return;
        if (!string.IsNullOrEmpty(message))
        {
            Interlocked.Exchange(ref _lastConsoleOutputUtcTicks, DateTime.UtcNow.Ticks);
            if (CrashReportLogRegex.IsMatch(message))
                Interlocked.CompareExchange(ref _crashReportSeenUtcTicks, DateTime.UtcNow.Ticks, 0);
            else if (ClearingModLoaderLogRegex.IsMatch(message))
                Interlocked.CompareExchange(ref _clearingModLoaderSeenUtcTicks, DateTime.UtcNow.Ticks, 0);
            else if (AotAssemblyLogRegex.IsMatch(message))
                Interlocked.CompareExchange(ref _aotAssemblySeenUtcTicks, DateTime.UtcNow.Ticks, 0);
        }
        _pendingLog.Enqueue($"[{DateTime.Now:HH:mm:ss}] {message}");
        if (Interlocked.Increment(ref _pendingLogCount) > MaxPendingLogLines)
        {
            if (_pendingLog.TryDequeue(out _))
                Interlocked.Decrement(ref _pendingLogCount);
        }
    }

    private void FlushLog()
    {
        if (_pendingLog.IsEmpty) return;
        var batch = new List<string>();
        while (_pendingLog.TryDequeue(out var line))
        {
            Interlocked.Decrement(ref _pendingLogCount);
            batch.Add(line);
        }
        foreach (var line in batch) _logLines.Enqueue(line);
        while (_logLines.Count > ConsoleLines) _logLines.Dequeue();
        if (_consoleBox is null || _consoleBox.IsDisposed) return;
        // Rebuild instead of appending when the box would grow past the kept history, so it never holds more than
        // ConsoleLines lines.
        if (batch.Count >= ConsoleLines || _consoleBox.Lines.Length + batch.Count > ConsoleLines * 2) { RenderLog(); return; }
        var text = new StringBuilder();
        foreach (var line in batch) text.Append(line).Append(Environment.NewLine);
        _consoleBox.AppendText(text.ToString());
        _consoleBox.SelectionStart = _consoleBox.TextLength;
        _consoleBox.ScrollToCaret();
    }

    private void RenderLog()
    {
        if (_consoleBox is null) return;
        var text = new StringBuilder();
        foreach (var line in _logLines) text.Append(line).Append(Environment.NewLine);
        _consoleBox.Text = text.ToString();
        _consoleBox.SelectionStart = _consoleBox.TextLength;
        _consoleBox.ScrollToCaret();
    }

    private string GetCurrentServerDirectory()
    {
        var path = _serverPathBox?.Text.Trim();
        return string.IsNullOrWhiteSpace(path) ? _settings.ServerDirectory : path;
    }

    private bool IsSelectedServerBusy => _server.IsRunning || _cachedExternalActive;

    private bool EnsureSelectedServerStopped(string action) => EnsureServerStoppedFor(GetCurrentServerDirectory(), action);

    private bool EnsureServerStoppedFor(string directory, string action)
    {
        var managerRunning = _server.IsRunning;
        var activeOutsideManager = !managerRunning && ServerFilesService.IsServerSessionActive(directory);
        if (!managerRunning && !activeOutsideManager) return true;
        var message = managerRunning
            ? $"Stop the server before you {action}."
            : $"The selected server world is open in another process. Shut that server down there before you {action}. The manager will not stop an external server for you.";
        ShowError(message);
        UpdateServerState();
        return false;
    }

    private void SaveCurrentSettings()
    {
        if (_serverPathBox is not null && !string.IsNullOrWhiteSpace(_serverPathBox.Text)) _settings.ServerDirectory = _serverPathBox.Text.Trim();
        if (_versionBox is not null) _settings.NeoForgeVersion = _versionBox.Text.Trim();
        if (_javaPathBox is not null && !string.IsNullOrWhiteSpace(_javaPathBox.Text)) _settings.JavaPath = _javaPathBox.Text.Trim();
        if (_heapBox is not null) _settings.HeapGigabytes = (int)_heapBox.Value;
        if (_wdAutoRestartCheck is not null) _settings.WatchdogAutoRestartOnCrash = _wdAutoRestartCheck.Checked;
        if (_wdRestartMinutesBox is not null)
        {
            _settings.WatchdogScheduledRestartMinutes = (int)_wdRestartMinutesBox.Value;
            _watchdog.UpdateScheduledRestartMinutes(_settings.WatchdogScheduledRestartMinutes, _server.IsRunning);
        }
        SyncWatchdogRconSettingsFromUi();
        SettingsStore.Save(_settings);
    }

    private void MainForm_FormClosing(object? sender, FormClosingEventArgs e)
    {
        if (_server.IsRunning)
        {
            var answer = MessageBox.Show(this, "The Minecraft server is still running.\n\nYes: send a graceful stop and keep this window open until it exits.\nNo: close the manager and leave the server running.\nCancel: keep the manager open.", "Server is running", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Warning);
            if (answer == DialogResult.Cancel) { e.Cancel = true; return; }
            if (answer == DialogResult.Yes)
            {
                e.Cancel = true;
                _closeAfterStop = true;
                if (!TryStopServer())
                    _closeAfterStop = false;
                return;
            }
        }
        _timer.Stop();
        _logTimer.Stop();
        SaveCurrentSettings();
        _hostMonitor.Dispose();
        _toolTip.Dispose();
        _server.Dispose();
    }

    private static void OpenUrl(string url)
    {
        try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); }
        catch { }
    }

    private static double GetInstalledMemoryGb()
    {
        try { return GC.GetGCMemoryInfo().TotalAvailableMemoryBytes / 1024d / 1024 / 1024; }
        catch { return 16; }
    }

    private void ShowError(string message) => MessageBox.Show(this, message, "OalgoCraft Server", MessageBoxButtons.OK, MessageBoxIcon.Warning);

    private static Label AddMetric(FlowLayoutPanel row, string name, string value)
    {
        var tile = new Panel { Width = 175, Height = 66, BackColor = SurfaceRaised, Margin = new Padding(0, 0, 8, 6), Padding = new Padding(10) };
        var title = MakeLabel(name, 7.5f, FontStyle.Bold, MutedText); title.Location = new Point(10, 8); tile.Controls.Add(title);
        var valueLabel = MakeLabel(value, 11, FontStyle.Bold, PrimaryText); valueLabel.Location = new Point(10, 28); valueLabel.AutoEllipsis = true; valueLabel.Width = 150; tile.Controls.Add(valueLabel);
        row.Controls.Add(tile);
        return valueLabel;
    }

    private static MetricTile AddMetricTile(TableLayoutPanel grid, int column, int row, string name, string value)
    {
        var tile = new MetricTile(name, value)
        {
            Dock = DockStyle.Fill,
            Margin = new Padding(4)
        };
        grid.Controls.Add(tile, column, row);
        return tile;
    }

    private Button MakeActionButton(string text, Color color, Action action)
    {
        var button = MakeButton(text, color);
        button.Click += (_, _) => action();
        return button;
    }

    private Button MakeActionButton(string text, Color color, Func<Task> action)
    {
        var button = MakeButton(text, color);
        button.Click += async (_, _) => await action();
        return button;
    }

    private static void AddActionButtons(FlowLayoutPanel parent, params Button[] buttons)
    {
        var row = new BufferedFlowLayoutPanel { Width = parent.ClientSize.Width, Height = 44, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = Padding.Empty };
        parent.SizeChanged += (_, _) => row.Width = parent.ClientSize.Width;
        foreach (var button in buttons) { button.Margin = new Padding(0, 0, 10, 0); row.Controls.Add(button); }
        parent.Controls.Add(row);
    }

    private static void AddFieldRow(FlowLayoutPanel body, string labelText, Control editor, Button action)
    {
        var row = new TableLayoutPanel
        {
            Width = body.ClientSize.Width,
            Height = 42,
            ColumnCount = 3,
            RowCount = 1,
            BackColor = Surface,
            Margin = new Padding(0, 1, 0, 4),
            Padding = Padding.Empty
        };
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 148));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        row.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        body.SizeChanged += (_, _) => row.Width = body.ClientSize.Width;

        var label = MakeLabel(labelText, 9, FontStyle.Regular, MutedText);
        label.AutoSize = false;
        label.Dock = DockStyle.Fill;
        label.TextAlign = ContentAlignment.MiddleLeft;
        editor.Dock = DockStyle.Fill;
        editor.Margin = new Padding(0, 5, 10, 5);
        action.Margin = new Padding(0, 2, 0, 2);

        row.Controls.Add(label, 0, 0);
        row.Controls.Add(editor, 1, 0);
        row.Controls.Add(action, 2, 0);
        body.Controls.Add(row);
    }

    private static void DrawModListItem(object? sender, DrawItemEventArgs e)
    {
        if (sender is not ListBox list || e.Index < 0 || e.Index >= list.Items.Count) return;
        var item = list.Items[e.Index];
        var textRect = new Rectangle(e.Bounds.X + 12, e.Bounds.Y, e.Bounds.Width - 24, e.Bounds.Height);
        if (item is ModListPlaceholder placeholder)
        {
            using var emptyBrush = new SolidBrush(OalgoTheme.Slot);
            e.Graphics.FillRectangle(emptyBrush, e.Bounds);
            using var italicFont = new Font(e.Font ?? list.Font, FontStyle.Italic);
            TextRenderer.DrawText(e.Graphics, placeholder.Message, italicFont, textRect, OalgoTheme.Muted, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
            return;
        }

        var selected = (e.State & DrawItemState.Selected) != 0;
        var bg = selected ? OalgoTheme.FaceHi : (e.Index % 2 == 0 ? OalgoTheme.Tile : OalgoTheme.Slot);
        using var bgBrush = new SolidBrush(bg);
        e.Graphics.FillRectangle(bgBrush, e.Bounds);

        var text = item?.ToString() ?? "";
        var textColor = selected ? OalgoTheme.Ink : OalgoTheme.Ink2;
        TextRenderer.DrawText(e.Graphics, text, e.Font ?? list.Font, textRect, textColor, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
    }

    private static Label MakeLabel(string text, float size, FontStyle style, Color color) => new()
    {
        Text = text,
        AutoSize = true,
        UseMnemonic = false,
        BackColor = Color.Transparent,
        ForeColor = color,
        Font = new Font("Segoe UI", size, style, GraphicsUnit.Point)
    };

    private static TextBox MakeTextBox(string text) => new()
    {
        Text = text,
        BorderStyle = BorderStyle.FixedSingle,
        BackColor = OalgoTheme.Slot,
        ForeColor = OalgoTheme.Ink,
        Font = new Font("Segoe UI", 9.5f),
        Height = 30
    };

    private static RichTextBox MakeLogBox(int height) => new()
    {
        Width = 920,
        Height = height,
        ReadOnly = true,
        BackColor = OalgoTheme.Slot,
        ForeColor = OalgoTheme.Ink2,
        BorderStyle = BorderStyle.FixedSingle,
        Font = new Font("Cascadia Mono", 8.75f),
        DetectUrls = true,
        WordWrap = false
    };

    private static OalgoButton MakeButton(string text, Color backColor)
    {
        var isAccent = backColor == Accent;
        var isGood = backColor == Good;
        var isDanger = backColor == Danger;
        var fill = isGood ? Color.FromArgb(32, 62, 41)
            : isDanger ? Color.FromArgb(68, 30, 28)
            : isAccent ? Color.FromArgb(58, 41, 27)
            : OalgoTheme.Face;
        var hoverFill = isGood ? Color.FromArgb(44, 86, 56)
            : isDanger ? Color.FromArgb(95, 42, 38)
            : OalgoTheme.FaceHi;
        var border = isGood ? OalgoTheme.Good
            : isDanger ? OalgoTheme.Danger
            : isAccent ? OalgoTheme.EdgeHi
            : OalgoTheme.Edge;
        var topLine = isGood ? Color.FromArgb(182, 232, 156)
            : isDanger ? Color.FromArgb(245, 174, 158)
            : isAccent ? OalgoTheme.InsetLineHi
            : OalgoTheme.InsetLine;

        return new OalgoButton
        {
            Text = text,
            AutoSize = true,
            MinimumSize = new Size(112, 38),
            Height = 38,
            FillColor = fill,
            HoverFillColor = hoverFill,
            BorderColor = border,
            HoverBorderColor = OalgoTheme.EdgeHi,
            TopLineColor = topLine,
            HoverTopLineColor = OalgoTheme.InsetLineHi,
            TextColor = OalgoTheme.Ink,
            Font = new Font("Segoe UI", 9.5f, FontStyle.Bold),
            Padding = new Padding(16, 0, 16, 0),
            Margin = new Padding(0)
        };
    }

    private static NavButton MakeNavButton(string text, string glyph) => new()
    {
        Text = text,
        Glyph = glyph,
        Size = new Size(220, 42),
        SidebarColor = OalgoTheme.Sidebar,
        Font = new Font("Segoe UI", 9.5f, FontStyle.Bold)
    };

    private sealed record ModItem(string Name, string Path)
    {
        public override string ToString() => Name;
    }

    private sealed record ModListPlaceholder(string Message)
    {
        public override string ToString() => Message;
    }
}
