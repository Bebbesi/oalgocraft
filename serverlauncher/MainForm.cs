using System.Collections.Concurrent;
using System.Diagnostics;
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;
using System.Drawing.Drawing2D;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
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
    private readonly ServerProcessService _server = new();
    private readonly AzyCompanionLauncherService _azyLauncher = new();
    private readonly HostMonitorService _hostMonitor = new();
    private readonly ServerResourceSampler _serverSampler = new();
    private readonly ServerWatchdogService _watchdog = new();
    private readonly DrakeWatchdogService _drakeWatchdog = new();
    private readonly SparkReportHistory _sparkHistory = new();
    private readonly WebControlServerService _webServer = new();
    private readonly bool _autostartServer;
    private readonly ToolTip _toolTip = new() { AutoPopDelay = 10000, InitialDelay = 250, ReshowDelay = 100, ShowAlways = true };
    private ToolTip _pageToolTip = new() { AutoPopDelay = 10000, InitialDelay = 250, ReshowDelay = 100, ShowAlways = true };
    private readonly System.Windows.Forms.Timer _timer = new() { Interval = 1800 };
    private readonly System.Windows.Forms.Timer _watchdogTimer = new() { Interval = 1000 };
    private readonly CancellationTokenSource _closingCts = new();
    private CancellationTokenSource? _restartDelayCts;
    private readonly Queue<string> _logLines = new();
    // OalgoCraft: console lines are queued from any thread and flushed to the UI in batches. GPUcraft appended each line
    // with its own BeginInvoke + RichTextBox.AppendText; with ~400 mods the server prints thousands of lines at start
    // and the console (and the Online/Offline state) fell minutes behind the server.
    private readonly ConcurrentQueue<string> _pendingLog = new();
    private int _pendingLogCount;
    private long _droppedLogLines;
    private int _consoleLineCount;
    private const int MaxPendingLogLines = 4000;
    private const int MaxSparkCaptureLines = 500;
    private readonly System.Windows.Forms.Timer _logTimer = new() { Interval = 250 };
    private const int ConsoleLines = 700;
    private string? _pendingSparkUrl;
    private readonly object _pendingSbLock = new();
    private SimpleBackupsLogEvent? _pendingSbEvent;
    private bool _cachedExternalActive;
    private DateTime _cachedExternalActiveAtUtc = DateTime.MinValue;
    private bool _lastStatusResponsive;
    private bool _startInProgress;
    private bool _sendingCommand;
    private int _inModalDialog;
    private long _saveAllCompletedUtcTicks;
    private int _selectedJavaMajor;
    private bool _leavingServerRunning;
    private readonly NavButton[] _navigationButtons = new NavButton[6];
    private Panel _pageHost = null!;
    private StatusPill _headerState = null!;
    private OalgoCard? _sidebarMetricsCard;
    private Label _sidebarMetrics = null!;
    private Label _sidebarInfoDrake = null!;
    private Label _installStatus = null!;
    private Label _eulaStatus = null!;
    private TextBox _serverPathBox = null!;
    private CheckBox? _gitPullCheck;
    private bool _packOperationInProgress;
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
    private Label? _modsCountLabel;
    private IReadOnlyList<string> _allMods = Array.Empty<string>();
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
    // Web control panel Settings UI & cached status fields
    private CheckBox? _webEnabledCheck;
    private CheckBox? _webRequirePwCheck;
    private CheckBox? _webReadOnlyCheck;
    private ComboBox? _webBindCombo;
    private NumericUpDown? _webPortBox;
    private TextBox? _webTokenBox;
    private Label? _webStatusLabel;
    private Label? _webUrlsLabel;
    private volatile string _latestCpuSummary = "—";
    private volatile string _latestCpuTemp = "—";
    private volatile string _latestRamSummary = "—";
    private volatile string _latestGpuSummary = "—";
    private volatile string _latestGpuTemp = "—";
    private volatile string _latestGpuMemory = "—";
    private volatile string _latestHardwareSummary = "—";
    private volatile string _latestCudaSummary = "—";
    private volatile string _latestWdOalgoState = "—";
    private volatile string _latestWdOalgoDetail = "";
    private volatile string _latestWdDrakeState = "—";
    private volatile string _latestWdDrakeDetail = "";
    private volatile string _latestInfoPcSummary = "CPU: …\nGPU: …\nRAM: …\nMB: …";
    private volatile bool _cachedEulaAccepted = true;
    private volatile string _cachedWebServerDir = OalgoPackService.DefaultServerDirectory;
    private volatile string _cachedWebJavaPath = "java";
    private volatile int _cachedWebHeapGb = 12;
    private volatile int _cachedWebScheduledRestartMin;
    private volatile int _cachedWebDrakeRestartMin;
    private readonly object _webDetailsCacheLock = new();
    private string? _cachedWebDetailsDir;
    private WebPanelDetailsSnapshot? _cachedWebDetails;
    private DateTime _cachedWebDetailsExpiresUtc = DateTime.MinValue;
    private string? _serverStateCacheDir;
    private bool _serverStateCacheInstalled;
    private bool _serverStateCacheSupported;
    private bool _serverStateCacheEulaAccepted;
    private bool _serverStateCacheEulaExists;
    private string? _serverStateCachePackUpdated;
    private DateTime _serverStateCacheExpiresUtc = DateTime.MinValue;
    private DateTime _lastIntegrationReadUtc = DateTime.MinValue;
    private string? _lastIntegrationReadDir;
    private WorldgenIntegrationStatus? _cachedIntegration;
    private DateTime _lastToolkitPollUtc = DateTime.MinValue;
    private DateTime _lastCudaProbePollUtc = DateTime.MinValue;
    private string? _lastPlayersRenderKey;
    private bool _lastPlayersRenderBusy;
    private bool _lastPlayersRenderAvailable;
    private string? _lastPlayersRenderSource;
    private int _lastPlayersRenderOnline = -1;
    private int _lastPlayersRenderMax = -1;
    // Watchdog OalgoCraft UI fields
    private Label? _wdState;
    private Label? _wdUptime;
    private Label? _wdLastCheck;
    private Label? _wdCountdown;
    private Label? _wdDetail;
    private CheckBox? _wdEnabledCheck;
    private CheckBox? _wdAutoRestartCheck;
    private NumericUpDown? _wdFreezeTimeoutBox;
    private NumericUpDown? _wdRestartMinutesBox;
    private TextBox? _wdMsg300Box;
    private TextBox? _wdMsg60Box;
    private TextBox? _wdMsg30Box;
    private TextBox? _wdMsg10Box;
    private TextBox? _wdMsg0Box;
    // Watchdog Drake UI fields
    private Label? _wdDrakeState;
    private Label? _wdDrakeUptime;
    private Label? _wdDrakeLastCheck;
    private Label? _wdDrakeCountdown;
    private Label? _wdDrakeDetail;
    private CheckBox? _wdDrakeEnabledCheck;
    private CheckBox? _wdDrakeWarningsCheck;
    private CheckBox? _wdDrakeAutostartCheck;
    private Label? _wdDrakeAutostartStatus;
    private NumericUpDown? _wdDrakeRestartMinutesBox;
    private Button? _wdDrakeCancelRebootBtn;
    private TextBox? _wdDrakeMsg300Box;
    private TextBox? _wdDrakeMsg60Box;
    private TextBox? _wdDrakeMsg30Box;
    private TextBox? _wdDrakeMsg10Box;
    private TextBox? _wdDrakeMsg0Box;
    // SEED & server.properties editor UI fields
    private TextBox? _seedBox;
    private Label? _seedStatusLabel;
    private ComboBox? _propsCategoryBox;
    private Panel? _propsListPanel;
    private Label? _propsStatusLabel;
    private Dictionary<string, string> _propsDraft = new(StringComparer.OrdinalIgnoreCase);
    private bool _propsDirty;
    private bool _suppressCategoryRender;
    // SimpleBackups UI fields
    private SimpleBackupsConfig _sbConfig = new();
    private SimpleBackupsInventory? _sbInventory;
    private bool _sbPaused;
    private bool _sbDirty;
    private bool _suppressSbCategoryRender;
    private Label? _sbStateVal;
    private Label? _sbChainsVal;
    private Label? _sbSpaceVal;
    private Label? _sbLastVal;
    private Label? _sbStatusLabel;
    private Button? _sbPauseBtn;
    private ListView? _sbListView;
    private ComboBox? _sbCategoryBox;
    private Panel? _sbConfigPanel;
    private Label? _sbConfigStatusLabel;
    // Giocatori (Players) tab fields
    private ListBox? _playersList;
    private Label? _playersSummaryLabel;
    // Spark tab & persistent WebView2 fields
    private WebView2? _sparkWebView;
    private Task? _sparkWebViewInitTask;
    private bool _sparkWebViewInitialized;
    private string? _sparkWebViewError;
    private string? _sparkCurrentUrl;
    private string? _sparkLastNavigatedUrl;
    private string _sparkLastOutput = "";
    private bool _sparkTickMonitorActive;
    private bool _suppressSparkHistoryNav;
    private readonly SemaphoreSlim _sparkCommandGate = new(1, 1);
    private readonly object _sparkCaptureLock = new();
    private bool _sparkCaptureActive;
    private readonly List<string> _sparkCaptureLines = new();
    private int _sparkCaptureScannedIndex;
    private long _sparkCaptureLastLineUtcTicks;
    private ComboBox? _sparkPresetBox;
    private Label? _sparkStatusLabel;
    private Label? _sparkTpsVal;
    private Label? _sparkMsptVal;
    private Label? _sparkHeapVal;
    private Label? _sparkCpuVal;
    private TextBox? _sparkOutputBox;
    private ComboBox? _sparkHistoryBox;
    private TextBox? _sparkUrlBox;
    private Panel? _sparkViewerHost;
    private OalgoButton? _sparkTickMonitorBtn;
    private volatile LiveServerMetrics _latestMetrics = new(false, "none", DateTimeOffset.MinValue, 0, null, null, 0, 0, 0, 80, 0, Array.Empty<PlayerTelemetry>());
    private string _lastCpuTempTooltip = "";
    private bool _pollInProgress;
    private bool _restartAfterExit;
    private bool _watchdogAutoRestart;
    private bool _closeAfterStop;
    private bool _userRequestedStop;
    private long _lastConsoleActivityUtcTicks;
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
        @"^(?:\[[^\]]*aot[^\]]*\]\s+)?(?:Temporary AOTConfiguration recorded:|Launching child process .+ to assemble AOT cache)",
        RegexOptions.Compiled);
    private DateTime _lastStatusQuery = DateTime.MinValue;
    private DateTime _lastRconMetricsQuery = DateTime.MinValue;

    public MainForm(bool autostartServer = false)
    {
        _autostartServer = autostartServer;
        Text = "OalgoCraft Server";
        MinimumSize = new Size(1120, 740);
        Size = new Size(1440, 920);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Canvas;
        ForeColor = PrimaryText;
        Font = OalgoFonts.Get("Segoe UI", 10f, FontStyle.Regular, GraphicsUnit.Point);
        FormBorderStyle = FormBorderStyle.Sizable;
        DoubleBuffered = true;
        if (OalgoBackdrop.GetIcon() is { } icon) Icon = icon;
        _drakeWatchdog.UpdateSchedule(_settings.WatchdogDrakeEnabled, _settings.WatchdogDrakeRestartMinutes);
        ConfigureWebControlServer();
        _server.OutputReceived += AppendLog;
        _server.RunningChanged += OnRunningChanged;
        BuildShell();
        SelectPage(0);
        UpdateServerState();
        _timer.Tick += async (_, _) => await RefreshTelemetryAsync();
        _timer.Start();
        _watchdogTimer.Tick += (_, _) => EvaluateWatchdogsTick();
        _watchdogTimer.Start();
        _logTimer.Tick += (_, _) => FlushLog();
        _logTimer.Start();
        FormClosing += MainForm_FormClosing;
        Shown += async (_, _) =>
        {
            ApplyWebPanelSettings(showErrors: false);
            if (_autostartServer)
            {
                try
                {
                    AppendLog("[Watchdog PC] Flag --autostart-server rilevato: avvio automatico OalgoCraft Server…");
                    await StartServerAsync(resetCrashLoop: true, silentOnAlreadyRunning: true);
                }
                catch (Exception ex)
                {
                    AppendLog($"[Watchdog PC] Errore avvio automatico: {ex.Message}");
                }
            }
        };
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
            ("Spark", "⚡"),
            ("Mods & Worlds", "◈"),
            ("Settings", "⚙")
        };
        var navY = 90;
        for (var i = 0; i < navItems.Length; i++)
        {
            var index = i;
            var button = MakeNavButton(navItems[i].Label, navItems[i].Glyph);
            button.Height = 40;
            button.Location = new Point(10, navY + i * 44);
            button.Click += (_, _) => SelectPage(index);
            _navigationButtons[i] = button;
            side.Controls.Add(button);
        }

        var metricsCard = new OalgoCard
        {
            FillColor = Surface,
            BorderColor = OalgoTheme.EdgeSubtle,
            TopHighlightColor = OalgoTheme.InsetLine,
            AccentBarColor = MutedText,
            Size = new Size(216, 122),
            Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Bottom
        };
        _sidebarMetricsCard = metricsCard;
        side.Controls.Add(metricsCard);
        var metricsTitle = MakeLabel("SERVER METRICS", 8f, FontStyle.Bold, OalgoTheme.Tag);
        metricsTitle.Location = new Point(16, 10);
        metricsCard.Controls.Add(metricsTitle);
        _sidebarMetrics = MakeLabel("Server offline\nGiocatori: 0 / 20\nGPU: —", 8.5f, FontStyle.Regular, MutedText);
        _sidebarMetrics.AutoSize = false;
        _sidebarMetrics.Location = new Point(16, 28);
        _sidebarMetrics.Size = new Size(186, 84);
        _sidebarMetrics.AutoEllipsis = true;
        metricsCard.Controls.Add(_sidebarMetrics);

        var infoDrakeCard = new OalgoCard
        {
            FillColor = Surface,
            BorderColor = OalgoTheme.EdgeSubtle,
            TopHighlightColor = OalgoTheme.InsetLine,
            AccentBarColor = Accent,
            Size = new Size(216, 122),
            Anchor = AnchorStyles.Left | AnchorStyles.Right | AnchorStyles.Bottom
        };
        void PositionSidebarCards()
        {
            var infoTop = Math.Max(492, side.ClientSize.Height - infoDrakeCard.Height - 12);
            infoDrakeCard.Location = new Point(14, infoTop);
            metricsCard.Location = new Point(14, Math.Max(362, infoTop - metricsCard.Height - 8));
        }
        PositionSidebarCards();
        side.Controls.Add(infoDrakeCard);
        var infoDrakeTitle = MakeLabel("INFO PC", 8f, FontStyle.Bold, OalgoTheme.Tag);
        infoDrakeTitle.Location = new Point(16, 10);
        infoDrakeCard.Controls.Add(infoDrakeTitle);
        _sidebarInfoDrake = MakeLabel("CPU: …\nGPU: …\nRAM: …\nMB: …", 8.25f, FontStyle.Regular, PrimaryText);
        _sidebarInfoDrake.AutoSize = false;
        _sidebarInfoDrake.Location = new Point(16, 28);
        _sidebarInfoDrake.Size = new Size(186, 84);
        _sidebarInfoDrake.AutoEllipsis = true;
        infoDrakeCard.Controls.Add(_sidebarInfoDrake);
        side.Resize += (_, _) => PositionSidebarCards();

        var main = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 1, RowCount = 2, BackColor = Canvas, Margin = Padding.Empty };
        main.RowStyles.Add(new RowStyle(SizeType.Absolute, 84));
        main.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        root.Controls.Add(main, 1, 0);

        var header = new TableLayoutPanel
        {
            Dock = DockStyle.Fill,
            ColumnCount = 2,
            RowCount = 1,
            BackColor = Canvas,
            Padding = new Padding(26, 8, 24, 8),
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
        headline.AutoSize = true;
        headline.Location = new Point(2, 6);
        headerTitles.Controls.Add(headline);
        var serverFolder = MakeLabel($"Minecraft {PackPlatform.Minecraft}  ·  NeoForge {PackPlatform.NeoForge}  ·  OalgoCraft Pack", 9f, FontStyle.Regular, OalgoTheme.Ink2);
        serverFolder.AutoSize = true;
        serverFolder.Location = new Point(3, 38);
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
        SaveCurrentSettings(includeWatchdogs: false);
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
            case 3: BuildSparkPage(); break;
            case 4: BuildModsPage(); break;
            case 5: BuildSettingsPage(); break;
        }
    }

    private static void ClearAndDisposeControls(Control container, Control? preserve = null)
    {
        var children = new Control[container.Controls.Count];
        container.Controls.CopyTo(children, 0);
        container.Controls.Clear();
        foreach (var child in children)
        {
            if (ReferenceEquals(child, preserve)) continue;
            try { child.Dispose(); }
            catch { }
        }
    }

    private FlowLayoutPanel BeginPage(string title, string subtitle)
    {
        // Detach persistent Spark WebView2 BEFORE clearing & disposing page controls so switching tabs never disposes it!
        if (_sparkWebView is not null && !_sparkWebView.IsDisposed)
            _sparkWebView.Parent?.Controls.Remove(_sparkWebView);

        ClearAndDisposeControls(_pageHost);
        try { _pageToolTip.Dispose(); } catch { }
        _pageToolTip = new ToolTip { AutoPopDelay = 10000, InitialDelay = 250, ReshowDelay = 100, ShowAlways = true };
        _serverPathBox = null!; _installButton = null!; _installStatus = null!; _gitPullCheck = null;
        _eulaStatus = null!; _eulaCheck = null!; _acceptEulaButton = null!; _prepareEulaButton = null!;
        _javaPathBox = null!; _heapBox = null!; _modsList = null!; _modsSearchBox = null; _modsCountLabel = null; _worldList = null!; _worldNameBox = null!;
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
        _webEnabledCheck = null; _webRequirePwCheck = null; _webReadOnlyCheck = null;
        _webBindCombo = null; _webPortBox = null; _webTokenBox = null; _webStatusLabel = null; _webUrlsLabel = null;
        _wdState = null; _wdUptime = null; _wdLastCheck = null; _wdCountdown = null; _wdDetail = null;
        _wdEnabledCheck = null; _wdAutoRestartCheck = null; _wdFreezeTimeoutBox = null; _wdRestartMinutesBox = null;
        _wdMsg300Box = null; _wdMsg60Box = null; _wdMsg30Box = null; _wdMsg10Box = null; _wdMsg0Box = null;
        _wdDrakeState = null; _wdDrakeUptime = null; _wdDrakeLastCheck = null; _wdDrakeCountdown = null; _wdDrakeDetail = null;
        _wdDrakeEnabledCheck = null; _wdDrakeWarningsCheck = null; _wdDrakeAutostartCheck = null; _wdDrakeAutostartStatus = null;
        _wdDrakeRestartMinutesBox = null; _wdDrakeCancelRebootBtn = null;
        _wdDrakeMsg300Box = null; _wdDrakeMsg60Box = null; _wdDrakeMsg30Box = null; _wdDrakeMsg10Box = null; _wdDrakeMsg0Box = null;
        _seedBox = null; _seedStatusLabel = null;
        _propsCategoryBox = null; _propsListPanel = null; _propsStatusLabel = null;
        _sbStateVal = null; _sbChainsVal = null; _sbSpaceVal = null; _sbLastVal = null;
        _sbStatusLabel = null; _sbPauseBtn = null; _sbListView = null;
        _sbCategoryBox = null; _sbConfigPanel = null; _sbConfigStatusLabel = null;
        _playersList = null; _playersSummaryLabel = null;
        _sparkPresetBox = null; _sparkStatusLabel = null;
        _sparkTpsVal = null; _sparkMsptVal = null; _sparkHeapVal = null; _sparkCpuVal = null;
        _sparkOutputBox = null; _sparkHistoryBox = null; _sparkUrlBox = null;
        _sparkViewerHost = null; _sparkTickMonitorBtn = null;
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
        page.RowStyles.Add(new RowStyle(SizeType.Absolute, 88));
        page.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _pageHost.Controls.Add(page);

        var header = new BufferedPanel { Dock = DockStyle.Fill, BackColor = Canvas, Padding = new Padding(26, 10, 26, 8), Margin = Padding.Empty };
        header.Paint += (_, e) => OalgoBackdrop.PaintBackdrop(e.Graphics, new Size(header.Width, Math.Max(header.Height, 620)), 162);
        page.Controls.Add(header, 0, 0);
        var heading = MakeLabel(title, 20, FontStyle.Bold, OalgoTheme.Ink);
        heading.AutoSize = true;
        heading.Location = new Point(26, 8);
        header.Controls.Add(heading);
        var hint = MakeLabel(subtitle, 9.5f, FontStyle.Regular, OalgoTheme.Ink2);
        hint.AutoSize = true;
        hint.Location = new Point(28, 50);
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
        _pageToolTip.SetToolTip(_dashStopButton, "Stop (Graceful): sends /stop to save all chunks, players, and commit the Leyden AOT cache cleanly before exiting.");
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

        var (watchdogCard, watchdogBody) = AddCard(stack, "WATCHDOG OALGOCRAFT", "Stato live del server Minecraft, uptime, ultimo controllo e prossimo riavvio programmato. Configurazione in Server → WATCHDOG GENERALE.", 184);
        watchdogCard.AccentBarColor = Good;
        var wdMetrics = new TableLayoutPanel { Width = 930, Height = 74, ColumnCount = 4, RowCount = 1, BackColor = Surface, Margin = new Padding(0, 0, 0, 8) };
        for (var i = 0; i < 4; i++) wdMetrics.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 25));
        wdMetrics.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _wdState = AddMetricTile(wdMetrics, 0, 0, "STATO DI FUNZIONAMENTO", _settings.WatchdogEnabled ? "ARMED · IDLE" : "DISABLED").ValueLabel;
        _wdUptime = AddMetricTile(wdMetrics, 1, 0, "UPTIME", "—").ValueLabel;
        _wdLastCheck = AddMetricTile(wdMetrics, 2, 0, "LAST CHECK", "—").ValueLabel;
        _wdCountdown = AddMetricTile(wdMetrics, 3, 0, "NEXT RESTART", _settings.WatchdogScheduledRestartMinutes > 0 ? $"{_settings.WatchdogScheduledRestartMinutes}m armed" : "Disabled").ValueLabel;
        watchdogBody.Controls.Add(wdMetrics);

        _wdDetail = MakeLabel("Watchdog OalgoCraft standing by.", 8.75f, FontStyle.Regular, MutedText);
        _wdDetail.AutoSize = true;
        _wdDetail.MaximumSize = new Size(900, 0);
        watchdogBody.Controls.Add(_wdDetail);

        var (drakeCard, drakeBody) = AddCard(stack, "WATCHDOG PC", "Stato live del sistema Windows (host), uptime sistema, ultimo controllo e prossimo riavvio programmato. Configurazione in Server → WATCHDOG GENERALE.", 184);
        drakeCard.AccentBarColor = Accent;
        var drakeMetrics = new TableLayoutPanel { Width = 930, Height = 74, ColumnCount = 4, RowCount = 1, BackColor = Surface, Margin = new Padding(0, 0, 0, 8) };
        for (var i = 0; i < 4; i++) drakeMetrics.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 25));
        drakeMetrics.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _wdDrakeState = AddMetricTile(drakeMetrics, 0, 0, "STATO DI FUNZIONAMENTO", _settings.WatchdogDrakeEnabled ? "ARMED · IDLE" : "DISABLED").ValueLabel;
        _wdDrakeUptime = AddMetricTile(drakeMetrics, 1, 0, "UPTIME", ServerWatchdogService.FormatDuration(_drakeWatchdog.PowerController.GetSystemUptime())).ValueLabel;
        _wdDrakeLastCheck = AddMetricTile(drakeMetrics, 2, 0, "LAST CHECK", "—").ValueLabel;
        _wdDrakeCountdown = AddMetricTile(drakeMetrics, 3, 0, "NEXT RESTART", _settings.WatchdogDrakeEnabled && _settings.WatchdogDrakeRestartMinutes > 0 ? $"{_settings.WatchdogDrakeRestartMinutes}m armed" : "Disabled").ValueLabel;
        drakeBody.Controls.Add(drakeMetrics);

        _wdDrakeDetail = MakeLabel("Watchdog PC standing by.", 8.75f, FontStyle.Regular, MutedText);
        _wdDrakeDetail.AutoSize = true;
        _wdDrakeDetail.MaximumSize = new Size(900, 0);
        drakeBody.Controls.Add(_wdDrakeDetail);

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

    private void SaveWatchdogSettings()
    {
        if (_wdEnabledCheck is not null)
            _settings.WatchdogEnabled = _wdEnabledCheck.Checked;
        if (_wdAutoRestartCheck is not null)
            _settings.WatchdogAutoRestartOnCrash = _wdAutoRestartCheck.Checked;
        if (_wdFreezeTimeoutBox is not null)
            _settings.WatchdogFreezeTimeoutSeconds = (int)_wdFreezeTimeoutBox.Value;
        if (_wdRestartMinutesBox is not null)
            _settings.WatchdogScheduledRestartMinutes = (int)_wdRestartMinutesBox.Value;
        if (_wdMsg300Box is not null) _settings.WatchdogMsg300s = _wdMsg300Box.Text;
        if (_wdMsg60Box is not null) _settings.WatchdogMsg60s = _wdMsg60Box.Text;
        if (_wdMsg30Box is not null) _settings.WatchdogMsg30s = _wdMsg30Box.Text;
        if (_wdMsg10Box is not null) _settings.WatchdogMsg10s = _wdMsg10Box.Text;
        if (_wdMsg0Box is not null) _settings.WatchdogMsg0s = _wdMsg0Box.Text;
        SettingsStore.Save(_settings);
        _watchdog.UpdateScheduledRestartMinutes(_settings.WatchdogScheduledRestartMinutes, _server.IsRunning);
        var msg = _settings.WatchdogEnabled
            ? (_settings.WatchdogScheduledRestartMinutes > 0
                ? $"Watchdog OalgoCraft salvato: riavvio programmato ogni {_settings.WatchdogScheduledRestartMinutes} min."
                : "Watchdog OalgoCraft salvato: monitoraggio attivo, riavvio programmato disabilitato (0 min).")
            : "Watchdog OalgoCraft disabilitato.";
        if (_wdDetail is not null) { _wdDetail.Text = msg; _wdDetail.ForeColor = Good; }
        AppendLog($"[Watchdog OalgoCraft] {msg}");
    }

    private void SaveDrakeWatchdogSettings()
    {
        if (_wdDrakeEnabledCheck is not null)
            _settings.WatchdogDrakeEnabled = _wdDrakeEnabledCheck.Checked;
        if (_wdDrakeWarningsCheck is not null)
            _settings.WatchdogDrakeRconWarnings = _wdDrakeWarningsCheck.Checked;
        if (_wdDrakeAutostartCheck is not null)
            _settings.WatchdogDrakeWindowsAutostart = _wdDrakeAutostartCheck.Checked;
        if (_wdDrakeRestartMinutesBox is not null)
            _settings.WatchdogDrakeRestartMinutes = (int)_wdDrakeRestartMinutesBox.Value;
        if (_wdDrakeMsg300Box is not null) _settings.WatchdogDrakeMsg300s = _wdDrakeMsg300Box.Text;
        if (_wdDrakeMsg60Box is not null) _settings.WatchdogDrakeMsg60s = _wdDrakeMsg60Box.Text;
        if (_wdDrakeMsg30Box is not null) _settings.WatchdogDrakeMsg30s = _wdDrakeMsg30Box.Text;
        if (_wdDrakeMsg10Box is not null) _settings.WatchdogDrakeMsg10s = _wdDrakeMsg10Box.Text;
        if (_wdDrakeMsg0Box is not null) _settings.WatchdogDrakeMsg0s = _wdDrakeMsg0Box.Text;

        SettingsStore.Save(_settings);
        _drakeWatchdog.UpdateSchedule(_settings.WatchdogDrakeEnabled, _settings.WatchdogDrakeRestartMinutes);

        try
        {
            var exePath = Environment.ProcessPath ?? Application.ExecutablePath;
            _drakeWatchdog.PowerController.SetAutostartRegistered(_settings.WatchdogDrakeWindowsAutostart, exePath);
        }
        catch (Exception ex)
        {
            AppendLog($"[Watchdog PC] Impossibile aggiornare autostart Windows: {ex.Message}");
        }

        UpdateDrakeAutostartStatusLabel();

        var msg = _settings.WatchdogDrakeEnabled
            ? (_settings.WatchdogDrakeRestartMinutes > 0
                ? $"Watchdog PC salvato: riavvio sistema programmato ogni {_settings.WatchdogDrakeRestartMinutes} min."
                : "Watchdog PC attivo: timer riavvio sistema disabilitato (0 min).")
            : "Watchdog PC disabilitato.";
        if (_wdDrakeDetail is not null) { _wdDrakeDetail.Text = msg; _wdDrakeDetail.ForeColor = Good; }
        AppendLog($"[Watchdog PC] {msg}");
    }

    private void UpdateDrakeAutostartStatusLabel()
    {
        if (_wdDrakeAutostartStatus is null) return;
        var registered = _drakeWatchdog.PowerController.IsAutostartRegistered();
        _wdDrakeAutostartStatus.Text = registered ? "Autostart Windows: ATTIVO (HKCU Run)" : "Autostart Windows: NON ATTIVO";
        _wdDrakeAutostartStatus.ForeColor = registered ? Good : MutedText;
    }

    private async Task TriggerDrakeGracefulStopAndRebootAsync()
    {
        var serverDir = GetCurrentServerDirectory();
        var exePath = Environment.ProcessPath ?? Application.ExecutablePath;
        Interlocked.Exchange(ref _saveAllCompletedUtcTicks, 0);
        var lastProbeUtc = DateTime.MinValue;
        var cachedExternal = _cachedExternalActive;

        await _drakeWatchdog.ExecuteGracefulStopAndRebootAsync(
            isServerRunning: () =>
            {
                if (_server.IsRunning) return true;
                if (DateTime.UtcNow - lastProbeUtc >= TimeSpan.FromSeconds(2))
                {
                    lastProbeUtc = DateTime.UtcNow;
                    cachedExternal = ServerFilesService.IsServerSessionActive(serverDir);
                    _cachedExternalActive = cachedExternal;
                    _cachedExternalActiveAtUtc = lastProbeUtc;
                }
                return cachedExternal;
            },
            sendServerCommandAsync: async cmd =>
            {
                if (_server.IsRunning)
                {
                    if (string.Equals(cmd, "stop", StringComparison.OrdinalIgnoreCase))
                    {
                        void PerformStop()
                        {
                            _userRequestedStop = true;
                            _restartAfterExit = false;
                            _watchdogAutoRestart = false;
                            StopServer();
                        }
                        if (InvokeRequired)
                        {
                            if (!IsDisposed && IsHandleCreated) Invoke(PerformStop);
                            else _server.RequestStop();
                        }
                        else
                        {
                            PerformStop();
                        }
                    }
                    else
                    {
                        _server.SendCommand(cmd);
                    }
                }
                else
                {
                    try { await RconClient.ExecuteAsync(serverDir, cmd); }
                    catch (Exception ex) { AppendLog($"[Watchdog PC] RCON '{cmd}' fallito: {ex.Message}"); }
                }
            },
            exePath: exePath,
            log: AppendLog,
            abortRebootOnStopTimeout: true,
            hasSaveCompleted: () => Interlocked.Read(ref _saveAllCompletedUtcTicks) > 0);
    }

    private TextBox AddWatchdogMessageRow(FlowLayoutPanel parent, string labelText, string? value)
    {
        var row = new TableLayoutPanel
        {
            Width = 900,
            Height = 30,
            ColumnCount = 2,
            RowCount = 1,
            BackColor = SurfaceRaised,
            Margin = new Padding(0, 2, 0, 2),
            Padding = Padding.Empty
        };
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 126));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        row.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        var lbl = MakeLabel(labelText, 8.75f, FontStyle.Regular, MutedText);
        lbl.Margin = new Padding(0, 5, 6, 0);
        var box = MakeTextBox(value ?? "");
        box.Dock = DockStyle.Fill;
        box.BackColor = Surface;
        box.Margin = new Padding(0, 1, 0, 1);
        box.PlaceholderText = "(Vuoto = non inviare questo avviso)";
        row.Controls.Add(lbl, 0, 0);
        row.Controls.Add(box, 1, 0);
        parent.Controls.Add(row);
        return box;
    }

    private void BuildServerPage()
    {
        var stack = BeginPage("Server", "Watchdog Generale, editor server.properties, installazione/aggiornamento OalgoCraft, EULA e console server live.");

        // 1. WATCHDOG GENERALE at the very TOP of the SERVER tab
        var (wdGenCard, wdGenBody) = AddCard(stack, "WATCHDOG GENERALE", "Gestione completa di Watchdog OalgoCraft (server Minecraft) e Watchdog PC (riavvio programmato sistema Windows con salvataggio, autostart e messaggi countdown personalizzabili).", 742);
        wdGenCard.AccentBarColor = Good;

        // 1a. WATCHDOG OALGOCRAFT group
        var wdOalgoGroup = new BufferedPanel
        {
            Width = 930,
            Height = 312,
            BackColor = SurfaceRaised,
            Padding = new Padding(12, 8, 12, 8),
            Margin = new Padding(0, 0, 0, 10)
        };
        var wdOalgoFlow = new BufferedFlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false, BackColor = SurfaceRaised };
        var wdOalgoHdr = MakeLabel("WATCHDOG OALGOCRAFT", 9.5f, FontStyle.Bold, Good);
        wdOalgoHdr.Margin = new Padding(0, 0, 0, 4);
        wdOalgoFlow.Controls.Add(wdOalgoHdr);

        var wdOalgoRow1 = new BufferedFlowLayoutPanel { Width = 900, Height = 32, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = SurfaceRaised, Margin = Padding.Empty };
        _wdEnabledCheck = new CheckBox
        {
            Text = "Abilita Watchdog OalgoCraft",
            Checked = _settings.WatchdogEnabled,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = SurfaceRaised,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 5, 18, 0)
        };
        _wdAutoRestartCheck = new CheckBox
        {
            Text = "Auto-restart su crash / freeze",
            Checked = _settings.WatchdogAutoRestartOnCrash,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = SurfaceRaised,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 5, 18, 0)
        };
        var wdFreezeLbl = MakeLabel("Freeze timeout (sec):", 9f, FontStyle.Regular, MutedText);
        wdFreezeLbl.Margin = new Padding(0, 6, 6, 0);
        _wdFreezeTimeoutBox = new NumericUpDown
        {
            Minimum = 30,
            Maximum = 1800,
            Value = Math.Clamp(_settings.WatchdogFreezeTimeoutSeconds, 30, 1800),
            Width = 78,
            BackColor = Surface,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Segoe UI", 9f),
            Margin = new Padding(0, 3, 0, 0)
        };
        wdOalgoRow1.Controls.Add(_wdEnabledCheck);
        wdOalgoRow1.Controls.Add(_wdAutoRestartCheck);
        wdOalgoRow1.Controls.Add(wdFreezeLbl);
        wdOalgoRow1.Controls.Add(_wdFreezeTimeoutBox);
        wdOalgoFlow.Controls.Add(wdOalgoRow1);

        var wdOalgoRow2 = new BufferedFlowLayoutPanel { Width = 900, Height = 40, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = SurfaceRaised, Margin = new Padding(0, 4, 0, 4) };
        var wdIntervalLbl = MakeLabel("Riavvio programmato (minuti, 0 = off):", 9.5f, FontStyle.Regular, PrimaryText);
        wdIntervalLbl.Margin = new Padding(0, 9, 8, 0);
        _wdRestartMinutesBox = new NumericUpDown
        {
            Minimum = 0,
            Maximum = 10080,
            Value = Math.Clamp(_settings.WatchdogScheduledRestartMinutes, 0, 10080),
            Width = 96,
            BackColor = Surface,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 6, 10, 0)
        };
        _pageToolTip.SetToolTip(_wdRestartMinutesBox, "Intervallo di riavvio programmato del server Minecraft in minuti (0 = disabilitato). Invia i 5 avvisi configurati qui sotto prima dello stop pulito.");
        var saveWdBtn = MakeButton("Salva Watchdog OalgoCraft", Accent);
        saveWdBtn.Margin = new Padding(0, 1, 10, 0);
        saveWdBtn.Click += (_, _) => SaveWatchdogSettings();
        var resetWdMsgsBtn = MakeButton("Ripristina messaggi default", Surface);
        resetWdMsgsBtn.Margin = new Padding(0, 1, 0, 0);
        resetWdMsgsBtn.Click += (_, _) =>
        {
            _settings.ResetOalgoMessagesToDefaults();
            if (_wdMsg300Box is not null) _wdMsg300Box.Text = _settings.WatchdogMsg300s ?? "";
            if (_wdMsg60Box is not null) _wdMsg60Box.Text = _settings.WatchdogMsg60s ?? "";
            if (_wdMsg30Box is not null) _wdMsg30Box.Text = _settings.WatchdogMsg30s ?? "";
            if (_wdMsg10Box is not null) _wdMsg10Box.Text = _settings.WatchdogMsg10s ?? "";
            if (_wdMsg0Box is not null) _wdMsg0Box.Text = _settings.WatchdogMsg0s ?? "";
            SettingsStore.Save(_settings);
            AppendLog("[Watchdog OalgoCraft] Messaggi countdown ripristinati ai valori predefiniti.");
        };
        wdOalgoRow2.Controls.Add(wdIntervalLbl);
        wdOalgoRow2.Controls.Add(_wdRestartMinutesBox);
        wdOalgoRow2.Controls.Add(saveWdBtn);
        wdOalgoRow2.Controls.Add(resetWdMsgsBtn);
        wdOalgoFlow.Controls.Add(wdOalgoRow2);

        var wdOalgoMsgsHdr = MakeLabel("Messaggi avviso countdown (in-game /say · svuota un campo per saltare quel timer):", 8.5f, FontStyle.Bold, OalgoTheme.Tag);
        wdOalgoMsgsHdr.Margin = new Padding(0, 2, 0, 2);
        wdOalgoFlow.Controls.Add(wdOalgoMsgsHdr);
        _wdMsg300Box = AddWatchdogMessageRow(wdOalgoFlow, "5 min (300s):", _settings.WatchdogMsg300s ?? AppSettings.DefaultOalgoMsg300s);
        _wdMsg60Box = AddWatchdogMessageRow(wdOalgoFlow, "1 min (60s):", _settings.WatchdogMsg60s ?? AppSettings.DefaultOalgoMsg60s);
        _wdMsg30Box = AddWatchdogMessageRow(wdOalgoFlow, "30 sec:", _settings.WatchdogMsg30s ?? AppSettings.DefaultOalgoMsg30s);
        _wdMsg10Box = AddWatchdogMessageRow(wdOalgoFlow, "10 sec:", _settings.WatchdogMsg10s ?? AppSettings.DefaultOalgoMsg10s);
        _wdMsg0Box = AddWatchdogMessageRow(wdOalgoFlow, "Riavvio (0s):", _settings.WatchdogMsg0s ?? AppSettings.DefaultOalgoMsg0s);

        wdOalgoGroup.Controls.Add(wdOalgoFlow);
        wdOalgoGroup.SizeChanged += (_, _) =>
        {
            var innerW = Math.Max(480, wdOalgoGroup.ClientSize.Width - wdOalgoGroup.Padding.Horizontal);
            foreach (Control c in wdOalgoFlow.Controls) c.Width = innerW;
        };
        wdGenBody.Controls.Add(wdOalgoGroup);

        // 1b. WATCHDOG DRAKE companion group (identical layout)
        var wdDrakeGroup = new BufferedPanel
        {
            Width = 930,
            Height = 322,
            BackColor = SurfaceRaised,
            Padding = new Padding(12, 8, 12, 8),
            Margin = Padding.Empty
        };
        var wdDrakeFlow = new BufferedFlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false, BackColor = SurfaceRaised };
        var wdDrakeHdr = MakeLabel("WATCHDOG PC", 9.5f, FontStyle.Bold, Accent);
        wdDrakeHdr.Margin = new Padding(0, 0, 0, 4);
        wdDrakeFlow.Controls.Add(wdDrakeHdr);

        var wdDrakeRow1 = new BufferedFlowLayoutPanel { Width = 900, Height = 32, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = SurfaceRaised, Margin = Padding.Empty };
        _wdDrakeEnabledCheck = new CheckBox
        {
            Text = "Abilita Watchdog PC (riavvio Windows)",
            Checked = _settings.WatchdogDrakeEnabled,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = SurfaceRaised,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 5, 16, 0)
        };
        _wdDrakeWarningsCheck = new CheckBox
        {
            Text = "Avvisi RCON pre-riavvio",
            Checked = _settings.WatchdogDrakeRconWarnings,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = SurfaceRaised,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 5, 16, 0)
        };
        _wdDrakeAutostartCheck = new CheckBox
        {
            Text = "Autostart Windows (--autostart-server)",
            Checked = _settings.WatchdogDrakeWindowsAutostart,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = SurfaceRaised,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 5, 0, 0)
        };
        wdDrakeRow1.Controls.Add(_wdDrakeEnabledCheck);
        wdDrakeRow1.Controls.Add(_wdDrakeWarningsCheck);
        wdDrakeRow1.Controls.Add(_wdDrakeAutostartCheck);
        wdDrakeFlow.Controls.Add(wdDrakeRow1);

        var wdDrakeRow2 = new BufferedFlowLayoutPanel { Width = 900, Height = 40, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = SurfaceRaised, Margin = new Padding(0, 4, 0, 4) };
        var wdDrakeIntervalLbl = MakeLabel("Riavvio PC (minuti, 0 = off):", 9.5f, FontStyle.Regular, PrimaryText);
        wdDrakeIntervalLbl.Margin = new Padding(0, 9, 8, 0);
        _wdDrakeRestartMinutesBox = new NumericUpDown
        {
            Minimum = 0,
            Maximum = DrakeWatchdogService.MaxRestartMinutes,
            Value = Math.Clamp(_settings.WatchdogDrakeRestartMinutes, 0, DrakeWatchdogService.MaxRestartMinutes),
            Width = 96,
            BackColor = Surface,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 6, 10, 0)
        };
        _pageToolTip.SetToolTip(_wdDrakeRestartMinutesBox, "Intervallo di riavvio programmato del PC host in minuti (0 = disabilitato). Salva il mondo (save-all -> stop), registra l'autostart e riavvia Windows.");
        var saveDrakeBtn = MakeButton("Salva Watchdog PC", Accent);
        saveDrakeBtn.Margin = new Padding(0, 1, 8, 0);
        saveDrakeBtn.Click += (_, _) => SaveDrakeWatchdogSettings();
        var resetDrakeMsgsBtn = MakeButton("Ripristina default", Surface);
        resetDrakeMsgsBtn.Margin = new Padding(0, 1, 8, 0);
        resetDrakeMsgsBtn.Click += (_, _) =>
        {
            _settings.ResetDrakeMessagesToDefaults();
            if (_wdDrakeMsg300Box is not null) _wdDrakeMsg300Box.Text = _settings.WatchdogDrakeMsg300s ?? "";
            if (_wdDrakeMsg60Box is not null) _wdDrakeMsg60Box.Text = _settings.WatchdogDrakeMsg60s ?? "";
            if (_wdDrakeMsg30Box is not null) _wdDrakeMsg30Box.Text = _settings.WatchdogDrakeMsg30s ?? "";
            if (_wdDrakeMsg10Box is not null) _wdDrakeMsg10Box.Text = _settings.WatchdogDrakeMsg10s ?? "";
            if (_wdDrakeMsg0Box is not null) _wdDrakeMsg0Box.Text = _settings.WatchdogDrakeMsg0s ?? "";
            SettingsStore.Save(_settings);
            AppendLog("[Watchdog PC] Messaggi countdown ripristinati ai valori predefiniti.");
        };
        _wdDrakeCancelRebootBtn = MakeButton("Annulla riavvio", Danger);
        _wdDrakeCancelRebootBtn.Margin = new Padding(0, 1, 10, 0);
        _wdDrakeCancelRebootBtn.Enabled = _drakeWatchdog.IsRebootInProgress;
        _wdDrakeCancelRebootBtn.Click += async (_, _) =>
        {
            if (_wdDrakeCancelRebootBtn is not null) _wdDrakeCancelRebootBtn.Enabled = false;
            await Task.Run(() => _drakeWatchdog.CancelPendingReboot(_settings, AppendLog));
        };
        _wdDrakeAutostartStatus = MakeLabel("", 8.25f, FontStyle.Regular, MutedText);
        _wdDrakeAutostartStatus.Margin = new Padding(0, 10, 0, 0);
        UpdateDrakeAutostartStatusLabel();
        wdDrakeRow2.Controls.Add(wdDrakeIntervalLbl);
        wdDrakeRow2.Controls.Add(_wdDrakeRestartMinutesBox);
        wdDrakeRow2.Controls.Add(saveDrakeBtn);
        wdDrakeRow2.Controls.Add(resetDrakeMsgsBtn);
        wdDrakeRow2.Controls.Add(_wdDrakeCancelRebootBtn);
        wdDrakeRow2.Controls.Add(_wdDrakeAutostartStatus);
        wdDrakeFlow.Controls.Add(wdDrakeRow2);

        var wdDrakeMsgsHdr = MakeLabel("Messaggi avviso countdown PC (RCON /say · svuota un campo per saltare quel timer):", 8.5f, FontStyle.Bold, OalgoTheme.Tag);
        wdDrakeMsgsHdr.Margin = new Padding(0, 2, 0, 2);
        wdDrakeFlow.Controls.Add(wdDrakeMsgsHdr);
        _wdDrakeMsg300Box = AddWatchdogMessageRow(wdDrakeFlow, "5 min (300s):", _settings.WatchdogDrakeMsg300s ?? AppSettings.DefaultDrakeMsg300s);
        _wdDrakeMsg60Box = AddWatchdogMessageRow(wdDrakeFlow, "1 min (60s):", _settings.WatchdogDrakeMsg60s ?? AppSettings.DefaultDrakeMsg60s);
        _wdDrakeMsg30Box = AddWatchdogMessageRow(wdDrakeFlow, "30 sec:", _settings.WatchdogDrakeMsg30s ?? AppSettings.DefaultDrakeMsg30s);
        _wdDrakeMsg10Box = AddWatchdogMessageRow(wdDrakeFlow, "10 sec:", _settings.WatchdogDrakeMsg10s ?? AppSettings.DefaultDrakeMsg10s);
        _wdDrakeMsg0Box = AddWatchdogMessageRow(wdDrakeFlow, "Riavvio (0s):", _settings.WatchdogDrakeMsg0s ?? AppSettings.DefaultDrakeMsg0s);

        wdDrakeGroup.Controls.Add(wdDrakeFlow);
        wdDrakeGroup.SizeChanged += (_, _) =>
        {
            var innerW = Math.Max(480, wdDrakeGroup.ClientSize.Width - wdDrakeGroup.Padding.Horizontal);
            foreach (Control c in wdDrakeFlow.Controls) c.Width = innerW;
        };
        wdGenBody.Controls.Add(wdDrakeGroup);

        // 2. Full Categorized server.properties Editor
        BuildServerPropertiesCard(stack);

        var (_, install) = AddCard(stack, "OalgoCraft installation", "Installs NeoForge, the pack's server-side mods, oalgocraft-core and the pack's configs from this clone. The world, server.properties and your own mods are never touched.", 246);
        _serverPathBox = MakeTextBox(_settings.ServerDirectory);
        var browse = MakeButton("Browse…", SurfaceRaised);
        browse.Click += (_, _) => BrowseServerDirectory();
        AddFieldRow(install, "Server folder", _serverPathBox, browse);
        // OalgoCraft: the NeoForge build is pinned by the pack (scripts/modlist.lock.json), so there is no version picker.
        var installRow = MakeButton("Install / update OalgoCraft", Accent);
        _installButton = installRow;
        installRow.Click += async (_, _) => await InstallOalgoCraftAsync();
        _gitPullCheck = new CheckBox { Text = "Get the latest pack from GitHub first (git pull)", AutoSize = true, ForeColor = PrimaryText, BackColor = Surface, Font = OalgoFonts.Get("Segoe UI", 9f), Margin = new Padding(12, 10, 0, 0) };
        var installActions = new FlowLayoutPanel { Width = 900, Height = 46, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 6, 0, 4) };
        installActions.Controls.Add(installRow);
        installActions.Controls.Add(_gitPullCheck);
        install.Controls.Add(installActions);
        _installStatus = MakeLabel("A NeoForge server has not been detected in this folder.", 9, FontStyle.Regular, MutedText);
        _installStatus.AutoSize = true;
        install.Controls.Add(_installStatus);

        var (_, eula) = AddCard(stack, "Minecraft EULA", "Starting a Minecraft server requires the owner to review and accept the EULA.", 238);
        var link = new LinkLabel { Text = "Open the official Minecraft EULA", LinkColor = Accent, ActiveLinkColor = Accent, AutoSize = true, Font = OalgoFonts.Get("Segoe UI", 9f), BackColor = Surface, Margin = new Padding(0, 3, 0, 8) };
        link.LinkClicked += (_, _) => OpenUrl("https://www.minecraft.net/en-us/eula");
        eula.Controls.Add(link);
        _prepareEulaButton = MakeButton("Prepare eula.txt (still false)", SurfaceRaised);
        _prepareEulaButton.Margin = new Padding(0, 0, 0, 6);
        _prepareEulaButton.Click += (_, _) => PrepareEula();
        eula.Controls.Add(_prepareEulaButton);
        _eulaCheck = new CheckBox { Text = "I have reviewed and accept the Minecraft EULA for this server.", AutoSize = true, ForeColor = PrimaryText, BackColor = Surface, Font = OalgoFonts.Get("Segoe UI", 9f), Margin = new Padding(0, 3, 10, 6) };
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
        clearLog.Click += (_, _) => { _logLines.Clear(); _consoleLineCount = 0; if (_consoleBox is not null) _consoleBox.Clear(); };
        commandRow.Controls.Add(_commandBox, 0, 0);
        commandRow.Controls.Add(send, 1, 0);
        commandRow.Controls.Add(clearLog, 2, 0);
        consoleCard.Controls.Add(commandRow);
        RenderLog();
        UpdateServerState();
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
            Font = OalgoFonts.Get("Segoe UI", 10f),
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
            Font = OalgoFonts.Get("Segoe UI", 9.5f)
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
        prompt.HandleCreated += (_, _) => DarkModeHelper.EnableDarkTitleBar(prompt.Handle);
        if (ShowModalDialog(() => prompt.ShowDialog(this)) != DialogResult.OK) return;
        var target = box.Text.Trim();
        if (string.IsNullOrEmpty(target) || target.Length > 32 || target.Any(ch => !(char.IsLetterOrDigit(ch) || ch == '_')))
        {
            ShowError("Enter a valid Minecraft player name (1–32 letters, digits, underscore).");
            return;
        }
        try
        {
            var reply = await SendServerCommandWithReplyAsync($"pardon {target}");
            MessageBox.Show(this, string.IsNullOrWhiteSpace(reply) ? $"Sent: /pardon {target}" : reply, "Pardon Player", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void RenderPlayersList(LiveServerMetrics metrics, bool? serverBusy = null)
    {
        if (_playersList is null || _playersList.IsDisposed) return;
        var busy = serverBusy ?? IsSelectedServerBusy;
        var playersKey = BuildPlayersRenderKey(metrics.Players);
        if (!string.Equals(playersKey, _lastPlayersRenderKey, StringComparison.Ordinal))
        {
            _lastPlayersRenderKey = playersKey;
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
        }

        if (_playersSummaryLabel is not null &&
            (busy != _lastPlayersRenderBusy ||
             metrics.Available != _lastPlayersRenderAvailable ||
             !string.Equals(metrics.Source, _lastPlayersRenderSource, StringComparison.Ordinal) ||
             metrics.OnlinePlayers != _lastPlayersRenderOnline ||
             metrics.MaxPlayers != _lastPlayersRenderMax))
        {
            _lastPlayersRenderBusy = busy;
            _lastPlayersRenderAvailable = metrics.Available;
            _lastPlayersRenderSource = metrics.Source;
            _lastPlayersRenderOnline = metrics.OnlinePlayers;
            _lastPlayersRenderMax = metrics.MaxPlayers;
            if (!busy)
            {
                SetLabel(_playersSummaryLabel, "Server offline — start the server to monitor players.", MutedText);
            }
            else if (metrics.Available)
            {
                var srcLabel = metrics.Source == "gpucraft-json" ? "GPUCraft Live" : "RCON Fallback";
                SetLabel(_playersSummaryLabel, $"{metrics.OnlinePlayers} / {metrics.MaxPlayers} online  ·  Source: {srcLabel}", metrics.OnlinePlayers > 0 ? Good : OalgoTheme.Ink2);
            }
            else
            {
                SetLabel(_playersSummaryLabel, "Waiting for live server metrics…", Warning);
            }
        }
    }

    private static string BuildPlayersRenderKey(IReadOnlyList<PlayerTelemetry>? players)
    {
        if (players is null || players.Count == 0) return "";
        var sb = new StringBuilder(players.Count * 48);
        for (var i = 0; i < players.Count; i++)
        {
            var p = players[i];
            sb.Append(p.Name).Append('|').Append(p.PingMs).Append('|').Append(p.Dimension)
              .Append('|').Append(p.Gamemode).Append('|').Append(p.Health).Append('|').Append(p.MaxHealth)
              .Append('|').Append(p.Food).Append('|').Append(p.XpLevel).Append('|').Append(p.IsOp ? '1' : '0').Append('\n');
        }
        return sb.ToString();
    }

    private static void SetLabel(Label? label, string text, Color? foreColor = null)
    {
        if (label is null || label.IsDisposed) return;
        if (!string.Equals(label.Text, text, StringComparison.Ordinal))
            label.Text = text;
        if (foreColor is { } c && label.ForeColor != c)
            label.ForeColor = c;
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

        var playerName = p.Name ?? "";
        var dimension = p.Dimension ?? "unknown";
        var gamemode = p.Gamemode ?? "unknown";
        var nameText = p.IsOp ? $"{playerName}  [OP]" : playerName;
        var dimShort = dimension.Contains(':') ? dimension[(dimension.IndexOf(':') + 1)..] : dimension;
        var subText = p.PingMs >= 0
            ? $"{dimShort}  ·  {gamemode}  ·  HP {p.Health:0.#}/{p.MaxHealth:0.#}  ·  Food {p.Food}/20  ·  XP Lv {p.XpLevel}"
            : "Connected (RCON basic mode — install GPUCraft for exact ping & stats)";

        var rightReserve = 128;
        var nameRect = new Rectangle(e.Bounds.X + 14, e.Bounds.Y + 6, Math.Max(100, e.Bounds.Width - rightReserve - 20), 22);
        var subRect = new Rectangle(e.Bounds.X + 14, e.Bounds.Y + 28, Math.Max(100, e.Bounds.Width - rightReserve - 20), 20);

        var nameFont = OalgoFonts.Get("Segoe UI", 10.5f, FontStyle.Bold);
        var subFont = OalgoFonts.Get("Segoe UI", 8.5f, FontStyle.Regular);
        var pingFont = OalgoFonts.Get("Segoe UI", 9.5f, FontStyle.Bold);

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

    private static Button MakeCompactFlatButton(string text, int width, Color backColor)
    {
        var btn = new Button
        {
            Text = text,
            Size = new Size(width, 26),
            FlatStyle = FlatStyle.Flat,
            Padding = Padding.Empty,
            TextAlign = ContentAlignment.MiddleCenter,
            BackColor = backColor,
            ForeColor = PrimaryText,
            Font = OalgoFonts.Get("Segoe UI", 8.5f, FontStyle.Bold),
            Cursor = Cursors.Hand,
            UseVisualStyleBackColor = false,
            Margin = new Padding(0, 3, 6, 0)
        };
        btn.FlatAppearance.BorderColor = OalgoTheme.EdgeSubtle;
        btn.FlatAppearance.BorderSize = 1;
        return btn;
    }

    private void BuildSparkPage()
    {
        var stack = BeginPage("Spark", "Profiler CPU/Tick, diagnostica live e viewer integrato spark.lucko.me direttamente in questa finestra.");

        // Card 1: SPARK PROFILER & DIAGNOSTICA
        var (profCard, profBody) = AddCard(
            stack,
            "SPARK PROFILER & DIAGNOSTICA",
            "Avvia/ferma il profiler Spark, ispeziona TPS/MSPT/Heap/GC e cattura automaticamente i link https://spark.lucko.me/...",
            378);
        profCard.AccentBarColor = Accent;

        var profilerRow = new BufferedFlowLayoutPanel
        {
            Width = 930,
            Height = 44,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 6)
        };
        _sparkPresetBox = new ComboBox
        {
            DropDownStyle = ComboBoxStyle.DropDownList,
            Width = 156,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            FlatStyle = FlatStyle.Flat,
            Font = OalgoFonts.Get("Segoe UI", 9f),
            Margin = new Padding(0, 6, 8, 0)
        };
        _sparkPresetBox.Items.AddRange(new object[]
        {
            "Manuale",
            "30s",
            "1 min",
            "5 min",
            "Tick > 50 ms",
            "Tick > 100 ms"
        });
        _sparkPresetBox.SelectedIndex = 1; // 30s default

        var startProfBtn = MakeButton("Avvia Profiler", Good);
        startProfBtn.Margin = new Padding(0, 2, 8, 0);
        startProfBtn.Click += async (_, _) =>
        {
            var preset = _sparkPresetBox?.SelectedIndex switch
            {
                0 => SparkProfilerPreset.Manual,
                1 => SparkProfilerPreset.Seconds30,
                2 => SparkProfilerPreset.Minutes1,
                3 => SparkProfilerPreset.Minutes5,
                4 => SparkProfilerPreset.TicksOver50Ms,
                5 => SparkProfilerPreset.TicksOver100Ms,
                _ => SparkProfilerPreset.Manual
            };
            var cmd = SparkService.BuildProfilerStartCommand(preset);
            await RunSparkCommandAsync(cmd, "Profiler", pollLogForUrl: false);
        };

        var stopProfBtn = MakeButton("Ferma & Apri Report", Accent);
        stopProfBtn.Margin = new Padding(0, 2, 8, 0);
        stopProfBtn.Click += async (_, _) => await RunSparkCommandAsync("spark profiler stop", "Profiler", pollLogForUrl: true);

        var cancelProfBtn = MakeButton("Annulla", SurfaceRaised);
        cancelProfBtn.Margin = new Padding(0, 2, 8, 0);
        cancelProfBtn.Click += async (_, _) => await RunSparkCommandAsync("spark profiler cancel", "Profiler", pollLogForUrl: false);

        var infoProfBtn = MakeButton("Stato", SurfaceRaised);
        infoProfBtn.Margin = new Padding(0, 2, 10, 0);
        infoProfBtn.Click += async (_, _) => await RunSparkCommandAsync("spark profiler info", "Profiler", pollLogForUrl: false);

        _sparkStatusLabel = MakeLabel("Pronto.", 8.75f, FontStyle.Regular, MutedText);
        _sparkStatusLabel.AutoSize = true;
        _sparkStatusLabel.Margin = new Padding(0, 10, 0, 0);

        profilerRow.Controls.Add(_sparkPresetBox);
        profilerRow.Controls.Add(startProfBtn);
        profilerRow.Controls.Add(stopProfBtn);
        profilerRow.Controls.Add(cancelProfBtn);
        profilerRow.Controls.Add(infoProfBtn);
        profilerRow.Controls.Add(_sparkStatusLabel);
        profBody.Controls.Add(profilerRow);

        var diagRow = new BufferedFlowLayoutPanel
        {
            Width = 930,
            Height = 42,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 8)
        };
        var tpsBtn = MakeButton("TPS", SurfaceRaised);
        tpsBtn.Margin = new Padding(0, 1, 8, 0);
        tpsBtn.Click += async (_, _) => await RunSparkCommandAsync("spark tps", "TPS", pollLogForUrl: false);

        var healthBtn = MakeButton("Health", SurfaceRaised);
        healthBtn.Margin = new Padding(0, 1, 8, 0);
        healthBtn.Click += async (_, _) => await RunSparkCommandAsync("spark health --memory --network", "Health", pollLogForUrl: false);

        var gcBtn = MakeButton("GC", SurfaceRaised);
        gcBtn.Margin = new Padding(0, 1, 8, 0);
        gcBtn.Click += async (_, _) => await RunSparkCommandAsync("spark gc", "GC", pollLogForUrl: false);

        var heapBtn = MakeButton("Heap Summary", SurfaceRaised);
        heapBtn.Margin = new Padding(0, 1, 8, 0);
        heapBtn.Click += async (_, _) => await RunSparkCommandAsync("spark heapsummary", "Heap", pollLogForUrl: true);

        _sparkTickMonitorBtn = MakeButton(_sparkTickMonitorActive ? "Tick Monitor: ON" : "Tick Monitor >50ms", _sparkTickMonitorActive ? Warning : SurfaceRaised);
        _sparkTickMonitorBtn.Margin = new Padding(0, 1, 0, 0);
        _sparkTickMonitorBtn.Click += async (_, _) =>
        {
            _sparkTickMonitorActive = !_sparkTickMonitorActive;
            if (_sparkTickMonitorBtn is not null && !_sparkTickMonitorBtn.IsDisposed)
            {
                _sparkTickMonitorBtn.Text = _sparkTickMonitorActive ? "Tick Monitor: ON" : "Tick Monitor >50ms";
                ApplyButtonTone(_sparkTickMonitorBtn, _sparkTickMonitorActive ? Warning : SurfaceRaised);
            }
            await RunSparkCommandAsync("spark tickmonitor --threshold-tick 50", "TickMonitor", pollLogForUrl: false);
        };

        diagRow.Controls.Add(tpsBtn);
        diagRow.Controls.Add(healthBtn);
        diagRow.Controls.Add(gcBtn);
        diagRow.Controls.Add(heapBtn);
        diagRow.Controls.Add(_sparkTickMonitorBtn);
        profBody.Controls.Add(diagRow);

        var summaryRow = new TableLayoutPanel
        {
            Width = 930,
            Height = 72,
            ColumnCount = 4,
            RowCount = 1,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 8)
        };
        for (var i = 0; i < 4; i++) summaryRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 25));
        summaryRow.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _sparkTpsVal = AddMetricTile(summaryRow, 0, 0, "TPS", "—").ValueLabel;
        _sparkMsptVal = AddMetricTile(summaryRow, 1, 0, "TICK MSPT", "—").ValueLabel;
        _sparkHeapVal = AddMetricTile(summaryRow, 2, 0, "HEAP / RAM", "—").ValueLabel;
        _sparkCpuVal = AddMetricTile(summaryRow, 3, 0, "CPU PROC / SYS", "—").ValueLabel;
        profBody.Controls.Add(summaryRow);

        _sparkOutputBox = new TextBox
        {
            Width = 930,
            Height = 114,
            Multiline = true,
            ReadOnly = true,
            ScrollBars = ScrollBars.Vertical,
            WordWrap = true,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Cascadia Mono", 8.5f),
            Text = string.IsNullOrEmpty(_sparkLastOutput)
                ? "Output Spark: premi TPS, Health o Avvia Profiler per interrogare il server."
                : _sparkLastOutput,
            Margin = Padding.Empty
        };
        profBody.Controls.Add(_sparkOutputBox);

        // Card 2: VIEWER SPARK INTEGRATO (spark.lucko.me)
        var (viewerCard, viewerBody) = AddCard(
            stack,
            "VIEWER SPARK INTEGRATO (spark.lucko.me)",
            "Visualizzatore WebView2 persistente: cambiare scheda NON chiude né resetta il flamegraph aperto.",
            584);
        viewerCard.AccentBarColor = Good;

        var viewerToolbar = new BufferedFlowLayoutPanel
        {
            Width = 930,
            Height = 36,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 6)
        };
        _sparkHistoryBox = new ComboBox
        {
            DropDownStyle = ComboBoxStyle.DropDownList,
            Width = 210,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            FlatStyle = FlatStyle.Flat,
            Font = OalgoFonts.Get("Segoe UI", 8.5f),
            Margin = new Padding(0, 4, 6, 0)
        };
        _sparkHistoryBox.SelectedIndexChanged += (_, _) =>
        {
            if (_suppressSparkHistoryNav) return;
            var entries = _sparkHistory.Entries;
            var idx = _sparkHistoryBox.SelectedIndex;
            if (idx >= 0 && idx < entries.Count)
                _ = NavigateSparkViewerAsync(entries[idx].Url);
        };

        _sparkUrlBox = MakeTextBox(_sparkCurrentUrl ?? "");
        _sparkUrlBox.Size = new Size(340, 26);
        _sparkUrlBox.BackColor = SurfaceRaised;
        _sparkUrlBox.Margin = new Padding(0, 3, 6, 0);
        _sparkUrlBox.PlaceholderText = "https://spark.lucko.me/...";
        _sparkUrlBox.KeyDown += (_, e) =>
        {
            if (e.KeyCode == Keys.Enter)
            {
                e.SuppressKeyPress = true;
                _ = NavigateSparkViewerAsync(_sparkUrlBox.Text);
            }
        };

        var goBtn = MakeCompactFlatButton("Vai", 48, Accent);
        goBtn.Click += (_, _) => _ = NavigateSparkViewerAsync(_sparkUrlBox?.Text ?? "");

        var backBtn = MakeCompactFlatButton("◀", 34, SurfaceRaised);
        backBtn.Click += (_, _) => { if (_sparkWebView?.CoreWebView2?.CanGoBack == true) _sparkWebView.CoreWebView2.GoBack(); };

        var fwdBtn = MakeCompactFlatButton("▶", 34, SurfaceRaised);
        fwdBtn.Click += (_, _) => { if (_sparkWebView?.CoreWebView2?.CanGoForward == true) _sparkWebView.CoreWebView2.GoForward(); };

        var reloadBtn = MakeCompactFlatButton("↻", 34, SurfaceRaised);
        reloadBtn.Click += (_, _) => { _sparkWebView?.CoreWebView2?.Reload(); };

        var copyBtn = MakeCompactFlatButton("Copia", 60, SurfaceRaised);
        copyBtn.Click += (_, _) =>
        {
            var u = (_sparkUrlBox?.Text ?? _sparkCurrentUrl ?? "").Trim();
            if (!string.IsNullOrEmpty(u))
            {
                try { Clipboard.SetText(u); SetSparkStatus("URL copiato negli appunti.", Good); }
                catch { }
            }
        };

        var browserBtn = MakeCompactFlatButton("Browser", 72, SurfaceRaised);
        browserBtn.Margin = new Padding(0, 3, 0, 0);
        browserBtn.Click += (_, _) =>
        {
            var u = (_sparkUrlBox?.Text ?? _sparkCurrentUrl ?? "").Trim();
            if (IsAllowedHttpUrl(u)) OpenUrl(u);
            else SetSparkStatus("URL non valido (solo http/https).", Warning);
        };

        viewerToolbar.Controls.Add(_sparkHistoryBox);
        viewerToolbar.Controls.Add(_sparkUrlBox);
        viewerToolbar.Controls.Add(goBtn);
        viewerToolbar.Controls.Add(backBtn);
        viewerToolbar.Controls.Add(fwdBtn);
        viewerToolbar.Controls.Add(reloadBtn);
        viewerToolbar.Controls.Add(copyBtn);
        viewerToolbar.Controls.Add(browserBtn);
        viewerBody.Controls.Add(viewerToolbar);

        _sparkViewerHost = new Panel
        {
            Width = 930,
            Height = 460,
            BackColor = Canvas,
            BorderStyle = BorderStyle.FixedSingle,
            Margin = Padding.Empty
        };
        viewerBody.Controls.Add(_sparkViewerHost);

        RefreshSparkHistoryCombo();
        AttachOrInitializeSparkWebView();
    }

    private void SetSparkStatus(string text, Color color)
    {
        if (_sparkStatusLabel is null || _sparkStatusLabel.IsDisposed) return;
        _sparkStatusLabel.Text = text;
        _sparkStatusLabel.ForeColor = color;
    }

    private void RefreshSparkHistoryCombo()
    {
        if (_sparkHistoryBox is null || _sparkHistoryBox.IsDisposed) return;
        _suppressSparkHistoryNav = true;
        _sparkHistoryBox.BeginUpdate();
        try
        {
            _sparkHistoryBox.Items.Clear();
            var entries = _sparkHistory.Entries;
            if (entries.Count == 0)
            {
                _sparkHistoryBox.Items.Add("Nessun report recente");
                _sparkHistoryBox.SelectedIndex = 0;
            }
            else
            {
                var selected = 0;
                for (var i = 0; i < entries.Count; i++)
                {
                    var e = entries[i];
                    var slug = e.Url.Contains('/') ? e.Url[(e.Url.LastIndexOf('/') + 1)..] : e.Url;
                    _sparkHistoryBox.Items.Add($"{e.CreatedAt.ToLocalTime():HH:mm} · {e.Kind} · {slug}");
                    if (!string.IsNullOrEmpty(_sparkCurrentUrl) && e.Url.Equals(_sparkCurrentUrl, StringComparison.OrdinalIgnoreCase))
                        selected = i;
                }
                _sparkHistoryBox.SelectedIndex = selected;
            }
        }
        finally
        {
            _sparkHistoryBox.EndUpdate();
            _suppressSparkHistoryNav = false;
        }
    }

    private void AttachOrInitializeSparkWebView()
    {
        if (_sparkViewerHost is null || _sparkViewerHost.IsDisposed) return;

        if (_sparkWebViewError is not null)
        {
            ShowSparkFallbackBanner(_sparkWebViewError);
            return;
        }

        if (_sparkWebView is null || _sparkWebView.IsDisposed)
        {
            _sparkWebView = new WebView2
            {
                Dock = DockStyle.Fill,
                DefaultBackgroundColor = Canvas
            };
        }

        ClearAndDisposeControls(_sparkViewerHost, preserve: _sparkWebView);
        _sparkViewerHost.Controls.Add(_sparkWebView);

        if (!_sparkWebViewInitialized && _sparkWebViewInitTask is null)
        {
            _ = EnsureSparkWebViewInitializedAsync();
        }
    }

    private Task EnsureSparkWebViewInitializedAsync()
    {
        if (_sparkWebView is null || _sparkWebView.IsDisposed || _sparkWebViewInitialized)
            return Task.CompletedTask;
        if (_sparkWebViewInitTask is not null)
            return _sparkWebViewInitTask;
        _sparkWebViewInitTask = InitializeSparkWebViewCoreAsync();
        return _sparkWebViewInitTask;
    }

    private async Task InitializeSparkWebViewCoreAsync()
    {
        if (_sparkWebView is null || _sparkWebView.IsDisposed) return;
        try
        {
            var userDataDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "OalgoCraftServer",
                "WebView2");
            Directory.CreateDirectory(userDataDir);
            var env = await CoreWebView2Environment.CreateAsync(null, userDataDir);
            if (_sparkWebView is null || _sparkWebView.IsDisposed) return;
            await _sparkWebView.EnsureCoreWebView2Async(env);
            if (_sparkWebView is null || _sparkWebView.IsDisposed || _sparkWebView.CoreWebView2 is null) return;

            _sparkWebView.CoreWebView2.SourceChanged += (_, _) =>
            {
                var src = _sparkWebView?.CoreWebView2?.Source;
                if (IsAllowedHttpUrl(src))
                {
                    _sparkCurrentUrl = src;
                    _sparkLastNavigatedUrl = src;
                    if (_sparkUrlBox is not null && !_sparkUrlBox.IsDisposed && !_sparkUrlBox.Focused)
                        _sparkUrlBox.Text = src;
                }
            };
            _sparkWebViewInitialized = true;

            if (!string.IsNullOrWhiteSpace(_sparkCurrentUrl) && IsAllowedHttpUrl(_sparkCurrentUrl))
            {
                _sparkLastNavigatedUrl = _sparkCurrentUrl;
                _sparkWebView.CoreWebView2.Navigate(_sparkCurrentUrl);
            }
            else
            {
                _sparkWebView.CoreWebView2.NavigateToString(BuildSparkSplashHtml());
            }
        }
        catch (Exception ex)
        {
            _sparkWebViewError = $"WebView2 non disponibile ({ex.Message}). Usa i pulsanti Copia / Browser per aprire i report spark.lucko.me.";
            ShowSparkFallbackBanner(_sparkWebViewError);
        }
        finally
        {
            _sparkWebViewInitTask = null;
        }
    }

    private void ShowSparkFallbackBanner(string message)
    {
        if (_sparkViewerHost is null || _sparkViewerHost.IsDisposed) return;
        ClearAndDisposeControls(_sparkViewerHost, preserve: _sparkWebView);
        var panel = new BufferedPanel { Dock = DockStyle.Fill, BackColor = SurfaceRaised, Padding = new Padding(24) };
        var banner = new Label
        {
            Text = message,
            Dock = DockStyle.Fill,
            BackColor = SurfaceRaised,
            ForeColor = Warning,
            Font = OalgoFonts.Get("Segoe UI", 9.5f, FontStyle.Regular),
            TextAlign = ContentAlignment.MiddleCenter
        };
        var retryBtn = MakeButton("Riprova WebView2", Accent);
        retryBtn.Dock = DockStyle.Bottom;
        retryBtn.Click += (_, _) =>
        {
            _sparkWebViewError = null;
            AttachOrInitializeSparkWebView();
        };
        panel.Controls.Add(banner);
        panel.Controls.Add(retryBtn);
        _sparkViewerHost.Controls.Add(panel);
    }

    private static bool IsAllowedHttpUrl(string? raw) =>
        Uri.TryCreate(raw?.Trim(), UriKind.Absolute, out var uri) &&
        (uri.Scheme.Equals(Uri.UriSchemeHttp, StringComparison.OrdinalIgnoreCase) ||
         uri.Scheme.Equals(Uri.UriSchemeHttps, StringComparison.OrdinalIgnoreCase));

    private async Task NavigateSparkViewerAsync(string rawUrl)
    {
        var url = (rawUrl ?? "").Trim();
        if (string.IsNullOrEmpty(url)) return;
        var firstSlash = url.IndexOf('/');
        var firstColon = url.IndexOf(':');
        if (firstColon < 0 || (firstSlash >= 0 && firstColon > firstSlash))
        {
            url = "https://" + url;
        }
        if (!IsAllowedHttpUrl(url))
        {
            SetSparkStatus("URL non valido (solo http/https).", Warning);
            return;
        }

        _sparkCurrentUrl = url;
        if (_sparkUrlBox is not null && !_sparkUrlBox.IsDisposed) _sparkUrlBox.Text = url;

        if (_sparkWebViewError is not null)
        {
            SetSparkStatus("WebView2 non disponibile: usa Browser o Copia.", Warning);
            return;
        }
        if (_sparkWebView is not null && !_sparkWebView.IsDisposed)
        {
            if (!_sparkWebViewInitialized) await EnsureSparkWebViewInitializedAsync();
            if (_sparkWebViewInitialized && _sparkWebView is not null && !_sparkWebView.IsDisposed && _sparkWebView.CoreWebView2 is not null)
            {
                _sparkLastNavigatedUrl = url;
                _sparkWebView.CoreWebView2.Navigate(url);
                SetSparkStatus($"Aperto {url}", Good);
            }
        }
    }

    private void OnSparkUrlCaptured(string url, string kind, bool navigateIfChanged = true)
    {
        if (string.IsNullOrWhiteSpace(url) || !IsAllowedHttpUrl(url)) return;
        var alreadyNavigated = string.Equals(_sparkLastNavigatedUrl, url, StringComparison.OrdinalIgnoreCase);
        _sparkHistory.AddOrPromote(kind, url);
        _sparkCurrentUrl = url;
        RefreshSparkHistoryCombo();
        if (_sparkUrlBox is not null && !_sparkUrlBox.IsDisposed) _sparkUrlBox.Text = url;
        if (navigateIfChanged && !alreadyNavigated && _sparkWebViewInitialized && _sparkWebView is not null && !_sparkWebView.IsDisposed && _sparkWebView.CoreWebView2 is not null)
        {
            _sparkLastNavigatedUrl = url;
            _sparkWebView.CoreWebView2.Navigate(url);
        }
        SetSparkStatus($"Report catturato: {url}", Good);
    }

    private async Task RunSparkCommandAsync(string command, string kind, bool pollLogForUrl)
    {
        if (IsDisposed) return;
        bool acquired;
        try
        {
            acquired = await _sparkCommandGate.WaitAsync(0);
        }
        catch (ObjectDisposedException)
        {
            return;
        }
        if (!acquired)
        {
            SetSparkStatus("Comando Spark già in corso — attendi il completamento…", Warning);
            return;
        }
        var serverDir = GetCurrentServerDirectory();
        SetSparkStatus($"Invio /{command}…", Warning);
        try
        {
            var capturedLines = new List<string>();
            string? capturedUrl = null;

            if (_server.IsRunning)
            {
                // Prefer managed stdin so async spark-worker-pool stdout lines are captured directly!
                lock (_sparkCaptureLock)
                {
                    _sparkCaptureLines.Clear();
                    _sparkCaptureScannedIndex = 0;
                    _sparkCaptureLastLineUtcTicks = 0;
                    _sparkCaptureActive = true;
                }
                try
                {
                    _server.SendCommand(command);
                    var maxWaitMs = pollLogForUrl ? 8000 : 2500;
                    var sw = Stopwatch.StartNew();
                    while (sw.ElapsedMilliseconds < maxWaitMs && !IsDisposed && !_closingCts.IsCancellationRequested)
                    {
                        await Task.Delay(100, _closingCts.Token);
                        if (IsDisposed) break;
                        int count;
                        long lastTicks;
                        string? foundUrl = null;
                        lock (_sparkCaptureLock)
                        {
                            count = _sparkCaptureLines.Count;
                            lastTicks = _sparkCaptureLastLineUtcTicks;
                            for (var i = _sparkCaptureScannedIndex; i < count; i++)
                            {
                                if (SparkService.TryExtractSparkUrl(_sparkCaptureLines[i], out var u))
                                    foundUrl = u;
                            }
                            _sparkCaptureScannedIndex = count;
                        }
                        if (foundUrl is not null)
                        {
                            capturedUrl = foundUrl;
                            if (pollLogForUrl) break;
                        }
                        if (!pollLogForUrl && count > 0 && lastTicks > 0 &&
                            (DateTime.UtcNow.Ticks - lastTicks) >= TimeSpan.FromMilliseconds(350).Ticks)
                        {
                            break;
                        }
                    }

                    lock (_sparkCaptureLock)
                    {
                        capturedLines.AddRange(_sparkCaptureLines);
                    }
                }
                finally
                {
                    lock (_sparkCaptureLock)
                    {
                        _sparkCaptureActive = false;
                    }
                }
            }
            else
            {
                // External server fallback: RCON + latest.log delta polling for async spark-worker-pool output.
                var rconCfg = RconClient.ReadConfig(serverDir);
                if (!rconCfg.Enabled)
                    throw new InvalidOperationException("Server non attivo o RCON non abilitato. Avvia il server o abilita RCON in IMPOSTAZIONI AVANZATE.");

                var startOffset = SparkService.GetLatestLogLength(serverDir);
                var reply = await RconClient.ExecuteAsync(serverDir, command, _closingCts.Token);
                var cleanReply = SparkService.StripFormatting(reply).Trim();
                if (!string.IsNullOrEmpty(cleanReply))
                {
                    capturedLines.Add(cleanReply);
                    if (SparkService.TryExtractSparkUrl(cleanReply, out var u))
                        capturedUrl = u;
                }

                if (capturedLines.Count == 0 || (pollLogForUrl && capturedUrl is null))
                {
                    var maxWaitMs = pollLogForUrl ? 8000 : 2000;
                    var sw = Stopwatch.StartNew();
                    var lastCount = 0;
                    var quietMs = 0;
                    while (sw.ElapsedMilliseconds < maxWaitMs && !IsDisposed && !_closingCts.IsCancellationRequested)
                    {
                        await Task.Delay(150, _closingCts.Token);
                        if (IsDisposed) break;
                        var delta = SparkService.ReadLogDelta(serverDir, startOffset);
                        var sparkLines = delta
                            .Where(SparkService.IsSparkConsoleLine)
                            .Select(SparkService.StripLogPrefix)
                            .Where(s => !string.IsNullOrWhiteSpace(s))
                            .ToList();

                        foreach (var l in sparkLines)
                        {
                            if (SparkService.TryExtractSparkUrl(l, out var u))
                                capturedUrl = u;
                        }

                        if (pollLogForUrl && capturedUrl is not null)
                        {
                            capturedLines = sparkLines;
                            break;
                        }
                        if (sparkLines.Count > 0)
                        {
                            if (sparkLines.Count == lastCount)
                            {
                                quietMs += 150;
                                if (!pollLogForUrl && quietMs >= 350)
                                {
                                    capturedLines = sparkLines;
                                    break;
                                }
                            }
                            else
                            {
                                lastCount = sparkLines.Count;
                                quietMs = 0;
                                capturedLines = sparkLines;
                            }
                        }
                    }
                }
            }

            if (IsDisposed) return;

            var combined = string.Join(Environment.NewLine, capturedLines).Trim();
            if (string.IsNullOrEmpty(combined)) combined = $"/{command} eseguito.";
            _sparkLastOutput = $"[{DateTime.Now:HH:mm:ss}] /{command}\r\n{combined}";
            if (_sparkOutputBox is not null && !_sparkOutputBox.IsDisposed)
                _sparkOutputBox.Text = _sparkLastOutput;

            if (kind == "TPS")
            {
                var snap = SparkService.ParseTpsOutput(combined);
                if (snap.TpsSummary is not null && _sparkTpsVal is not null && !_sparkTpsVal.IsDisposed) _sparkTpsVal.Text = snap.TpsSummary;
                if (snap.TickDurationSummary is not null && _sparkMsptVal is not null && !_sparkMsptVal.IsDisposed) _sparkMsptVal.Text = snap.TickDurationSummary;
                if (snap.CpuSummary is not null && _sparkCpuVal is not null && !_sparkCpuVal.IsDisposed) _sparkCpuVal.Text = snap.CpuSummary;
            }
            else if (kind == "Health")
            {
                var snap = SparkService.ParseHealthOutput(combined);
                if (snap.TpsSummary is not null && _sparkTpsVal is not null && !_sparkTpsVal.IsDisposed) _sparkTpsVal.Text = snap.TpsSummary;
                if (snap.TickDurationSummary is not null && _sparkMsptVal is not null && !_sparkMsptVal.IsDisposed) _sparkMsptVal.Text = snap.TickDurationSummary;
                if (snap.MemorySummary is not null && _sparkHeapVal is not null && !_sparkHeapVal.IsDisposed) _sparkHeapVal.Text = snap.MemorySummary;
                if (snap.CpuSummary is not null && _sparkCpuVal is not null && !_sparkCpuVal.IsDisposed) _sparkCpuVal.Text = snap.CpuSummary;
            }

            if (capturedUrl is null && SparkService.TryExtractSparkUrl(combined, out var extracted))
                capturedUrl = extracted;

            if (capturedUrl is not null)
            {
                OnSparkUrlCaptured(capturedUrl, kind, navigateIfChanged: false);
                if (!string.Equals(_sparkLastNavigatedUrl, capturedUrl, StringComparison.OrdinalIgnoreCase))
                    await NavigateSparkViewerAsync(capturedUrl);
                return;
            }

            SetSparkStatus($"/{command} completato.", Good);
        }
        catch (OperationCanceledException) when (_closingCts.IsCancellationRequested)
        {
            return;
        }
        catch (Exception ex)
        {
            SetSparkStatus(ex.Message, Danger);
            _sparkLastOutput = $"[{DateTime.Now:HH:mm:ss}] ERRORE /{command}: {ex.Message}";
            if (_sparkOutputBox is not null && !_sparkOutputBox.IsDisposed)
                _sparkOutputBox.Text = _sparkLastOutput;
        }
        finally
        {
            try { _sparkCommandGate.Release(); }
            catch (ObjectDisposedException) { }
        }
    }

    private static string BuildSparkSplashHtml() => """
<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8" />
<style>
  html, body {
    margin: 0; padding: 0; height: 100%;
    background: #14171c; color: #e2e8f0;
    font-family: 'Segoe UI', system-ui, sans-serif;
    display: flex; align-items: center; justify-content: center;
  }
  .box {
    max-width: 520px; text-align: center;
    padding: 28px 32px; border-radius: 10px;
    background: #1b2028; border: 1px solid #2b3442;
  }
  h2 { margin: 0 0 10px 0; color: #6ee7b7; font-size: 18px; letter-spacing: 0.5px; }
  p { margin: 6px 0; color: #94a3b8; font-size: 13px; line-height: 1.5; }
  code { background: #11151b; color: #93c5fd; padding: 2px 6px; border-radius: 4px; }
</style>
</head>
<body>
  <div class="box">
    <h2>⚡ Viewer Spark Integrato — OalgoCraft</h2>
    <p>Premi <strong>Avvia Profiler</strong> e poi <strong>Ferma &amp; Apri Report</strong> (oppure <strong>Heap Summary</strong>) per catturare e aprire automaticamente il flamegraph <code>spark.lucko.me</code> qui dentro.</p>
    <p>Puoi anche incollare qualsiasi URL <code>https://spark.lucko.me/...</code> nella barra in alto o selezionarlo dalla cronologia.</p>
  </div>
</body>
</html>
""";

    private void BuildModsPage()
    {
        var stack = BeginPage("Mods & worlds", "Manage server-side mod files, select the active world, and create safe backups.");
        var (_, mods) = AddCard(stack, "Server mods", $"Add .jar files from trusted sources. Confirm each mod supports Minecraft {PackPlatform.Minecraft} and NeoForge.", 428);
        var searchRow = new TableLayoutPanel
        {
            Width = 900,
            Height = 36,
            ColumnCount = 3,
            RowCount = 1,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 8),
            Padding = Padding.Empty
        };
        searchRow.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        searchRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        searchRow.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        _modsSearchBox = MakeTextBox("");
        _modsSearchBox.Dock = DockStyle.Fill;
        _modsSearchBox.Margin = new Padding(0, 3, 8, 3);
        _modsSearchBox.PlaceholderText = "Cerca mod (.jar)…";
        _modsSearchBox.TextChanged += (_, _) => ApplyModsFilter();
        var clearSearchBtn = MakeCompactFlatButton("Pulisci", 68, SurfaceRaised);
        clearSearchBtn.Margin = new Padding(0, 4, 10, 0);
        clearSearchBtn.Click += (_, _) => { if (_modsSearchBox is not null) _modsSearchBox.Text = ""; };
        _modsCountLabel = MakeLabel("0 mod", 8.75f, FontStyle.Bold, MutedText);
        _modsCountLabel.Margin = new Padding(0, 8, 0, 0);
        searchRow.Controls.Add(_modsSearchBox, 0, 0);
        searchRow.Controls.Add(clearSearchBtn, 1, 0);
        searchRow.Controls.Add(_modsCountLabel, 2, 0);
        mods.Controls.Add(searchRow);
        _modsList = new ListBox
        {
            Width = 900,
            Height = 216,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            DrawMode = DrawMode.OwnerDrawFixed,
            ItemHeight = 30,
            IntegralHeight = false,
            Margin = Padding.Empty
        };
        _modsList.DrawItem += DrawModListItem;
        mods.Controls.Add(_modsList);
        var modButtons = new BufferedFlowLayoutPanel { Width = 900, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, Margin = new Padding(0, 10, 0, 0), BackColor = Surface };
        var add = MakeButton("Add mod files…", Accent);
        add.Margin = new Padding(0, 2, 10, 2);
        add.Click += async (_, _) => await AddModsAsync(add);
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

        // Dedicated SEED section in Mods & Worlds
        var (seedCard, seedBody) = AddCard(stack, "SEED", "Seed di generazione mondo (level-seed in server.properties). Vuoto = seed casuale; si applica alla generazione di un nuovo mondo o cambiando level-name.", 174);
        seedCard.AccentBarColor = Accent;
        var seedRow = new BufferedFlowLayoutPanel { Width = 900, Height = 44, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 2, 0, 4) };
        var currentSeed = ServerFilesService.ReadProperties(GetCurrentServerDirectory()).GetValueOrDefault("level-seed", "");
        _seedBox = MakeTextBox(currentSeed);
        _seedBox.Width = 420;
        _seedBox.Margin = new Padding(0, 5, 10, 0);
        _seedBox.PlaceholderText = "Lascia vuoto per seed casuale (es. -884682964410704425)";
        var saveSeedBtn = MakeButton("Salva Seed", Accent);
        saveSeedBtn.Margin = new Padding(0, 1, 10, 0);
        saveSeedBtn.Click += (_, _) => SaveWorldSeed();
        var clearSeedBtn = MakeButton("Svuota (Casuale)", SurfaceRaised);
        clearSeedBtn.Margin = new Padding(0, 1, 0, 0);
        clearSeedBtn.Click += (_, _) =>
        {
            if (_seedBox is not null) _seedBox.Text = "";
            SaveWorldSeed();
        };
        seedRow.Controls.Add(_seedBox);
        seedRow.Controls.Add(saveSeedBtn);
        seedRow.Controls.Add(clearSeedBtn);
        seedBody.Controls.Add(seedRow);
        _seedStatusLabel = MakeLabel(
            string.IsNullOrWhiteSpace(currentSeed) ? "Seed attuale: casuale (vuoto)." : $"Seed attuale: {currentSeed}",
            8.75f, FontStyle.Regular, MutedText);
        _seedStatusLabel.AutoSize = true;
        seedBody.Controls.Add(_seedStatusLabel);

        // SimpleBackups Management & Config Suite (replaces legacy 2-button Backup card)
        BuildSimpleBackupsCards(stack);
    }

    private void BuildSimpleBackupsCards(FlowLayoutPanel stack)
    {
        var serverDir = GetCurrentServerDirectory();
        _sbConfig = SimpleBackupsService.ReadConfig(serverDir);

        // Card 1: SIMPLEBACKUPS — GESTIONE & RIPRISTINO
        var (sbCard, sbBody) = AddCard(
            stack,
            "SIMPLEBACKUPS — GESTIONE & RIPRISTINO",
            "Gestione catene incrementali/differenziali/full di SimpleBackups, avvio/pausa/merge live, ripristino sicuro con copia _pre_restore_ e visualizzazione log.",
            488);
        sbCard.AccentBarColor = Good;

        var sbMetrics = new TableLayoutPanel
        {
            Width = 930,
            Height = 72,
            ColumnCount = 4,
            RowCount = 1,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 8)
        };
        for (var i = 0; i < 4; i++) sbMetrics.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 25));
        sbMetrics.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
        _sbStateVal = AddMetricTile(sbMetrics, 0, 0, "STATO", _sbConfig.Enabled ? "ATTIVO" : "DISABILITATO").ValueLabel;
        _sbChainsVal = AddMetricTile(sbMetrics, 1, 0, "CATENE / SNAPSHOT", "—").ValueLabel;
        _sbSpaceVal = AddMetricTile(sbMetrics, 2, 0, "SPAZIO OCCUPATO", "—").ValueLabel;
        _sbLastVal = AddMetricTile(sbMetrics, 3, 0, "ULTIMO BACKUP", "—").ValueLabel;
        sbBody.Controls.Add(sbMetrics);

        var topActions = new BufferedFlowLayoutPanel
        {
            Width = 930,
            Height = 42,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 8)
        };
        var startBackupBtn = MakeButton("Avvia Backup Ora", Accent);
        startBackupBtn.Margin = new Padding(0, 1, 8, 0);
        startBackupBtn.Click += async (_, _) => await TriggerSimpleBackupStartAsync();

        _sbPauseBtn = MakeButton(_sbPaused ? "Riprendi" : "Pausa", SurfaceRaised);
        _sbPauseBtn.Margin = new Padding(0, 1, 8, 0);
        _sbPauseBtn.Click += async (_, _) => await ToggleSimpleBackupPauseAsync();

        var mergeBtn = MakeButton("Unisci Catena (Merge)", SurfaceRaised);
        mergeBtn.Margin = new Padding(0, 1, 8, 0);
        mergeBtn.Click += async (_, _) => await MergeSelectedSimpleBackupChainAsync();

        var openFolderBtn = MakeButton("Apri Cartella", SurfaceRaised);
        openFolderBtn.Margin = new Padding(0, 1, 8, 0);
        openFolderBtn.Click += (_, _) =>
        {
            var dir = _sbInventory?.OutputDirectory ?? Path.Combine(GetCurrentServerDirectory(), string.IsNullOrWhiteSpace(_sbConfig.OutputPath) ? "simplebackups" : _sbConfig.OutputPath);
            try
            {
                Directory.CreateDirectory(dir);
                Process.Start(new ProcessStartInfo("explorer.exe", $"\"{dir}\"") { UseShellExecute = true });
            }
            catch (Exception ex) { ShowError(ex.Message); }
        };

        var refreshBtn = MakeButton("Aggiorna", SurfaceRaised);
        refreshBtn.Margin = new Padding(0, 1, 0, 0);
        refreshBtn.Click += (_, _) => RefreshSimpleBackupsInventory();

        topActions.Controls.Add(startBackupBtn);
        topActions.Controls.Add(_sbPauseBtn);
        topActions.Controls.Add(mergeBtn);
        topActions.Controls.Add(openFolderBtn);
        topActions.Controls.Add(refreshBtn);
        sbBody.Controls.Add(topActions);

        _sbListView = new ListView
        {
            Width = 930,
            Height = 186,
            View = View.Details,
            FullRowSelect = true,
            MultiSelect = false,
            HideSelection = false,
            GridLines = false,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Segoe UI", 8.75f),
            Margin = new Padding(0, 0, 0, 8)
        };
        _sbListView.Columns.Add("Mondo", 120);
        _sbListView.Columns.Add("Catena", 190);
        _sbListView.Columns.Add("Snapshot", 170);
        _sbListView.Columns.Add("Tipo", 130);
        _sbListView.Columns.Add("Dimensione", 110);
        _sbListView.Columns.Add("Data", 185);
        sbBody.Controls.Add(_sbListView);

        var bottomActions = new BufferedFlowLayoutPanel
        {
            Width = 930,
            Height = 42,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 4)
        };
        var restorePointBtn = MakeButton("Ripristina Punto…", Good);
        restorePointBtn.Margin = new Padding(0, 1, 8, 0);
        restorePointBtn.Click += async (_, _) => await RestoreSelectedSimpleBackupPointAsync();

        var viewLogBtn = MakeButton("Vedi Log", SurfaceRaised);
        viewLogBtn.Margin = new Padding(0, 1, 8, 0);
        viewLogBtn.Click += async (_, _) => await ViewSelectedSimpleBackupLogAsync();

        var deleteChainBtn = MakeButton("Elimina Catena…", Danger);
        deleteChainBtn.Margin = new Padding(0, 1, 8, 0);
        deleteChainBtn.Click += async (_, _) => await DeleteSelectedSimpleBackupChainAsync();

        var legacyRestoreBtn = MakeButton("Ripristina ZIP esterno…", SurfaceRaised);
        legacyRestoreBtn.Margin = new Padding(0, 1, 0, 0);
        legacyRestoreBtn.Click += async (_, _) => await RestoreBackupAsync();

        bottomActions.Controls.Add(restorePointBtn);
        bottomActions.Controls.Add(viewLogBtn);
        bottomActions.Controls.Add(deleteChainBtn);
        bottomActions.Controls.Add(legacyRestoreBtn);
        sbBody.Controls.Add(bottomActions);

        _sbStatusLabel = MakeLabel("Pronto.", 8.5f, FontStyle.Regular, MutedText);
        _sbStatusLabel.AutoSize = true;
        _sbStatusLabel.MaximumSize = new Size(920, 0);
        sbBody.Controls.Add(_sbStatusLabel);

        // Card 2: CONFIGURAZIONE SIMPLEBACKUPS (common.toml & server.toml)
        var (cfgCard, cfgBody) = AddCard(
            stack,
            "CONFIGURAZIONE SIMPLEBACKUPS (common.toml & server.toml)",
            "Modifica tutte le opzioni di SimpleBackups preservando commenti e sezioni TOML (salvataggio atomico).",
            520);
        cfgCard.AccentBarColor = Accent;

        var cfgToolbar = new BufferedFlowLayoutPanel
        {
            Width = 930,
            Height = 44,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 8)
        };
        var sbCatLbl = MakeLabel("Sezione:", 9.25f, FontStyle.Bold, PrimaryText);
        sbCatLbl.Margin = new Padding(0, 10, 8, 0);
        _sbCategoryBox = new ComboBox
        {
            DropDownStyle = ComboBoxStyle.DropDownList,
            Width = 250,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            FlatStyle = FlatStyle.Flat,
            Font = OalgoFonts.Get("Segoe UI", 9.25f),
            Margin = new Padding(0, 6, 12, 0)
        };
        _sbCategoryBox.SelectedIndexChanged += (_, _) =>
        {
            if (!_suppressSbCategoryRender) RenderSelectedSimpleBackupsCategory();
        };

        var saveCfgBtn = MakeButton("Salva Configurazione", Accent);
        saveCfgBtn.Margin = new Padding(0, 2, 8, 0);
        saveCfgBtn.Click += (_, _) => SaveSimpleBackupsConfig();

        var reloadCfgBtn = MakeButton("Ricarica", SurfaceRaised);
        reloadCfgBtn.Margin = new Padding(0, 2, 12, 0);
        reloadCfgBtn.Click += (_, _) =>
        {
            if (_sbDirty && ShowModalDialog(() => MessageBox.Show(this, "Ci sono modifiche non salvate alla configurazione SimpleBackups. Ricaricare e scartarle?", "Modifiche non salvate", MessageBoxButtons.YesNo, MessageBoxIcon.Question)) != DialogResult.Yes)
                return;
            ReloadSimpleBackupsConfigEditor();
        };

        _sbConfigStatusLabel = MakeLabel("", 8.75f, FontStyle.Regular, MutedText);
        _sbConfigStatusLabel.AutoSize = true;
        _sbConfigStatusLabel.Margin = new Padding(0, 10, 0, 0);

        cfgToolbar.Controls.Add(sbCatLbl);
        cfgToolbar.Controls.Add(_sbCategoryBox);
        cfgToolbar.Controls.Add(saveCfgBtn);
        cfgToolbar.Controls.Add(reloadCfgBtn);
        cfgToolbar.Controls.Add(_sbConfigStatusLabel);
        cfgBody.Controls.Add(cfgToolbar);

        _sbConfigPanel = new BufferedPanel
        {
            Width = 930,
            Height = 368,
            BackColor = SurfaceRaised,
            AutoScroll = true,
            Padding = new Padding(10, 8, 10, 8),
            Margin = Padding.Empty
        };
        cfgBody.Controls.Add(_sbConfigPanel);

        ReloadSimpleBackupsConfigEditor();
        RefreshSimpleBackupsInventory();
    }

    private int _sbRefreshSeq;

    private void RefreshSimpleBackupsInventory()
    {
        var serverDir = GetCurrentServerDirectory();
        var cfgSnapshot = _sbConfig;
        var seq = Interlocked.Increment(ref _sbRefreshSeq);
        _ = Task.Run(() => SimpleBackupsService.ScanChains(serverDir, cfgSnapshot)).ContinueWith(t =>
        {
            if (t.IsFaulted || seq != Volatile.Read(ref _sbRefreshSeq)) return;
            var inv = t.Result;
            SafeBeginInvoke(() => ApplySimpleBackupsInventory(inv));
        }, TaskScheduler.Default);
    }

    private void ApplySimpleBackupsInventory(SimpleBackupsInventory inv)
    {
        if (IsDisposed) return;
        _sbInventory = inv;

        if (_sbStateVal is not null && !_sbStateVal.IsDisposed)
        {
            _sbStateVal.Text = !_sbConfig.Enabled ? "DISABILITATO" : _sbPaused ? "IN PAUSA" : "ATTIVO";
            _sbStateVal.ForeColor = !_sbConfig.Enabled ? MutedText : _sbPaused ? Warning : Good;
        }
        if (_sbChainsVal is not null && !_sbChainsVal.IsDisposed)
            _sbChainsVal.Text = $"{inv.Chains.Count} / {inv.RestorePoints.Count}";
        if (_sbSpaceVal is not null && !_sbSpaceVal.IsDisposed)
        {
            var used = SimpleBackupsService.FormatBytes(inv.TotalDiskBytes);
            var maxLabel = string.IsNullOrWhiteSpace(_sbConfig.MaxDiskSize) ? "∞" : _sbConfig.MaxDiskSize;
            _sbSpaceVal.Text = $"{used} / {maxLabel}";
            var ratio = inv.MaxDiskBytes > 0 ? (double)inv.TotalDiskBytes / inv.MaxDiskBytes : 0d;
            _sbSpaceVal.ForeColor = ratio >= 0.95 ? Danger : ratio >= 0.85 ? Warning : Good;
        }
        if (_sbLastVal is not null && !_sbLastVal.IsDisposed)
            _sbLastVal.Text = inv.NewestBackupUtc is { } ts ? ts.ToLocalTime().ToString("dd/MM HH:mm") : "Nessuno";

        if (_sbListView is not null && !_sbListView.IsDisposed)
        {
            _sbListView.BeginUpdate();
            try
            {
                _sbListView.Items.Clear();
                foreach (var pt in inv.RestorePoints)
                {
                    var item = new ListViewItem(pt.WorldName);
                    item.SubItems.Add(pt.ChainName);
                    item.SubItems.Add(pt.SnapshotName);
                    item.SubItems.Add(pt.IsFull ? $"{pt.BackupType} (FULL)" : pt.BackupType);
                    item.SubItems.Add(SimpleBackupsService.FormatBytes(pt.SizeBytes));
                    item.SubItems.Add(pt.TimestampUtc.ToLocalTime().ToString("dd/MM/yyyy HH:mm:ss"));
                    item.Tag = pt;
                    _sbListView.Items.Add(item);
                }
            }
            finally { _sbListView.EndUpdate(); }
        }
    }

    private BackupRestorePoint? GetSelectedSimpleBackupPoint()
    {
        if (_sbListView is null || _sbListView.SelectedItems.Count == 0) return null;
        return _sbListView.SelectedItems[0].Tag as BackupRestorePoint;
    }

    private async Task SendSimpleBackupsLiveCommandAsync(string command)
    {
        var serverDir = GetCurrentServerDirectory();
        if (_server.IsRunning)
        {
            _server.SendCommand(command);
            AppendLog($"[SimpleBackups] Comando inviato: /{command}");
            return;
        }
        var rconCfg = RconClient.ReadConfig(serverDir);
        if (rconCfg.Enabled)
        {
            await RconClient.ExecuteAsync(serverDir, command);
            AppendLog($"[SimpleBackups] Comando RCON inviato: /{command}");
            return;
        }
        throw new InvalidOperationException("Server non in esecuzione e RCON non attivo.");
    }

    private async Task TriggerSimpleBackupStartAsync()
    {
        try
        {
            if (IsSelectedServerBusy)
            {
                await SendSimpleBackupsLiveCommandAsync("simplebackups backup start");
                if (_sbStatusLabel is not null) { _sbStatusLabel.Text = "Backup live avviato (simplebackups backup start)…"; _sbStatusLabel.ForeColor = Warning; }
            }
            else
            {
                if (_sbStatusLabel is not null) { _sbStatusLabel.Text = "Server offline: creazione backup ZIP manuale…"; _sbStatusLabel.ForeColor = Warning; }
                await CreateBackupAsync();
                RefreshSimpleBackupsInventory();
            }
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task ToggleSimpleBackupPauseAsync()
    {
        try
        {
            var nextPaused = !_sbPaused;
            var cmd = nextPaused ? "simplebackups backup pause" : "simplebackups backup unpause";
            await SendSimpleBackupsLiveCommandAsync(cmd);
            _sbPaused = nextPaused;
            if (_sbPauseBtn is not null) _sbPauseBtn.Text = _sbPaused ? "Riprendi" : "Pausa";
            if (_sbStatusLabel is not null) { _sbStatusLabel.Text = _sbPaused ? "SimpleBackups messo in pausa." : "SimpleBackups ripreso."; _sbStatusLabel.ForeColor = Good; }
            RefreshSimpleBackupsInventory();
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task MergeSelectedSimpleBackupChainAsync()
    {
        var pt = GetSelectedSimpleBackupPoint();
        if (pt is null) { ShowError("Seleziona prima una riga della catena da unire (Merge)."); return; }
        try
        {
            await SendSimpleBackupsLiveCommandAsync($"simplebackups mergeBackups {pt.ChainName}");
            if (_sbStatusLabel is not null) { _sbStatusLabel.Text = $"Merge richiesto per catena '{pt.ChainName}'…"; _sbStatusLabel.ForeColor = Warning; }
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task RestoreSelectedSimpleBackupPointAsync()
    {
        var pt = GetSelectedSimpleBackupPoint();
        if (pt is null) { ShowError("Seleziona prima un punto di ripristino nella lista."); return; }
        if (IsSelectedServerBusy)
        {
            ShowError("Ferma prima il server Minecraft prima di ripristinare un backup.");
            return;
        }
        var seqText = string.Join("\n  → ", pt.RestoreSequencePaths.Select(Path.GetFileName));
        var confirm = ShowModalDialog(() => MessageBox.Show(
            this,
            $"Ripristinare '{pt.WorldName}' allo snapshot {pt.SnapshotName} (catena {pt.ChainName})?\n\n" +
            $"Sequenza archivi ({pt.RestoreSequencePaths.Count}):\n  → {seqText}\n\n" +
            $"Il mondo attuale verrà prima spostato al sicuro in _pre_restore_{pt.WorldName}_<timestamp>.",
            "Conferma Ripristino SimpleBackups",
            MessageBoxButtons.YesNo,
            MessageBoxIcon.Warning));
        if (confirm != DialogResult.Yes) return;

        try
        {
            if (_sbStatusLabel is not null) { _sbStatusLabel.Text = $"Ripristino di {pt.SnapshotName} in corso…"; _sbStatusLabel.ForeColor = Warning; }
            var safetyDir = await SimpleBackupsService.RestorePointAsync(GetCurrentServerDirectory(), pt, AppendLog);
            var msg = safetyDir is not null
                ? $"Ripristino completato! Copia di sicurezza salvata in: {Path.GetFileName(safetyDir)}"
                : "Ripristino completato!";
            if (_sbStatusLabel is not null) { _sbStatusLabel.Text = msg; _sbStatusLabel.ForeColor = Good; }
            MessageBox.Show(this, msg, "Ripristino SimpleBackups", MessageBoxButtons.OK, MessageBoxIcon.Information);
            RefreshWorlds();
        }
        catch (Exception ex)
        {
            if (_sbStatusLabel is not null) { _sbStatusLabel.Text = $"Errore ripristino: {ex.Message}"; _sbStatusLabel.ForeColor = Danger; }
            ShowError(ex.Message);
        }
    }

    private async Task ViewSelectedSimpleBackupLogAsync()
    {
        var pt = GetSelectedSimpleBackupPoint();
        if (pt is null) { ShowError("Seleziona prima uno snapshot nella lista."); return; }
        if (string.IsNullOrEmpty(pt.LogFilePath) || !File.Exists(pt.LogFilePath))
        {
            ShowError("Nessun file .log associato trovato per questo snapshot.");
            return;
        }
        try
        {
            const int maxLogBytes = 2 * 1024 * 1024;
            var logPath = pt.LogFilePath;
            var content = await Task.Run(() =>
            {
                using var fs = new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                var truncated = fs.Length > maxLogBytes;
                if (truncated) fs.Seek(fs.Length - maxLogBytes, SeekOrigin.Begin);
                using var reader = new StreamReader(fs, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
                var text = reader.ReadToEnd();
                if (truncated)
                {
                    var nl = text.IndexOf('\n');
                    if (nl >= 0) text = text[(nl + 1)..];
                    text = $"[... troncato: mostrati ultimi 2 MiB di {SimpleBackupsService.FormatBytes(fs.Length)} ...]{Environment.NewLine}{text}";
                }
                return text;
            });
            if (IsDisposed) return;
            using var dlg = new Form
            {
                Text = $"Log Backup — {pt.ChainName} / {Path.GetFileName(pt.LogFilePath)}",
                Size = new Size(860, 560),
                StartPosition = FormStartPosition.CenterParent,
                BackColor = Canvas,
                ForeColor = PrimaryText,
                Font = OalgoFonts.Get("Segoe UI", 9.5f)
            };
            dlg.HandleCreated += (_, _) => DarkModeHelper.EnableDarkTitleBar(dlg.Handle);
            var box = new TextBox
            {
                Dock = DockStyle.Fill,
                Multiline = true,
                ReadOnly = true,
                ScrollBars = ScrollBars.Both,
                WordWrap = false,
                BackColor = SurfaceRaised,
                ForeColor = PrimaryText,
                Font = OalgoFonts.Get("Cascadia Mono", 8.75f),
                Text = content
            };
            dlg.Controls.Add(box);
            ShowModalDialog(() => dlg.ShowDialog(this));
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task DeleteSelectedSimpleBackupChainAsync()
    {
        var pt = GetSelectedSimpleBackupPoint();
        if (pt is null || _sbInventory is null) { ShowError("Seleziona prima una catena da eliminare."); return; }
        var chain = _sbInventory.Chains.FirstOrDefault(c => c.ChainDirectory.Equals(pt.ChainDirectory, StringComparison.OrdinalIgnoreCase));
        if (chain is null) return;

        var confirm = ShowModalDialog(() => MessageBox.Show(
            this,
            $"Eliminare definitivamente l'intera catena '{chain.ChainName}' ({chain.RestorePoints.Count} snapshot, {SimpleBackupsService.FormatBytes(chain.TotalSizeBytes)})?\n\n" +
            "Viene rimossa l'intera catena per non lasciare archivi incrementali corrotti.",
            "Elimina Catena SimpleBackups",
            MessageBoxButtons.YesNo,
            MessageBoxIcon.Warning));
        if (confirm != DialogResult.Yes) return;

        try
        {
            var serverDir = GetCurrentServerDirectory();
            var cfg = _sbConfig;
            await Task.Run(() => SimpleBackupsService.DeleteChain(serverDir, cfg, chain));
            AppendLog($"[SimpleBackups] Catena eliminata: {chain.ChainName}");
            if (_sbStatusLabel is not null && !_sbStatusLabel.IsDisposed) { _sbStatusLabel.Text = $"Catena '{chain.ChainName}' eliminata."; _sbStatusLabel.ForeColor = Good; }
            RefreshSimpleBackupsInventory();
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void ReloadSimpleBackupsConfigEditor()
    {
        if (_sbCategoryBox is null || _sbConfigPanel is null) return;
        _sbConfig = SimpleBackupsService.ReadConfig(GetCurrentServerDirectory());
        _sbDirty = false;

        var prev = _sbCategoryBox.SelectedItem as string;
        _suppressSbCategoryRender = true;
        _sbCategoryBox.BeginUpdate();
        try
        {
            _sbCategoryBox.Items.Clear();
            foreach (var cat in SimpleBackupsService.CategoryOrder)
            {
                var cnt = SimpleBackupsService.Schema.Count(o => o.Category == cat);
                _sbCategoryBox.Items.Add($"{cat} ({cnt})");
            }
            _sbCategoryBox.Items.Add($"Tutte le categorie ({SimpleBackupsService.Schema.Count})");

            var idx = 0;
            if (!string.IsNullOrEmpty(prev))
            {
                var pref = prev.Contains(" (") ? prev[..prev.LastIndexOf(" (", StringComparison.Ordinal)] : prev;
                for (var i = 0; i < _sbCategoryBox.Items.Count; i++)
                {
                    if (_sbCategoryBox.Items[i]?.ToString()?.StartsWith(pref, StringComparison.OrdinalIgnoreCase) == true)
                    {
                        idx = i;
                        break;
                    }
                }
            }
            if (_sbCategoryBox.Items.Count > 0) _sbCategoryBox.SelectedIndex = idx;
        }
        finally
        {
            _sbCategoryBox.EndUpdate();
            _suppressSbCategoryRender = false;
        }

        if (_sbConfigStatusLabel is not null)
        {
            _sbConfigStatusLabel.Text = _sbConfig.CommonExists
                ? "Configurazione caricata da config/simplebackups/."
                : "File TOML non ancora presenti: premendo Salva verranno creati.";
            _sbConfigStatusLabel.ForeColor = _sbConfig.CommonExists ? MutedText : Warning;
        }
        RenderSelectedSimpleBackupsCategory();
    }

    private void RenderSelectedSimpleBackupsCategory()
    {
        if (_sbConfigPanel is null || _sbCategoryBox is null) return;
        _sbConfigPanel.SuspendLayout();
        _sbConfigPanel.AutoScroll = false;
        try
        {
            ClearAndDisposeControls(_sbConfigPanel);
            _sbConfigPanel.AutoScrollPosition = Point.Empty;
            _sbConfigPanel.AutoScrollMinSize = Size.Empty;

            var selected = _sbCategoryBox.SelectedItem?.ToString() ?? "";
            var showAll = selected.StartsWith("Tutte le categorie", StringComparison.OrdinalIgnoreCase);

            var flow = new BufferedFlowLayoutPanel
            {
                FlowDirection = FlowDirection.TopDown,
                WrapContents = false,
                AutoSize = true,
                AutoSizeMode = AutoSizeMode.GrowAndShrink,
                BackColor = SurfaceRaised,
                Width = 886,
                Location = new Point(_sbConfigPanel.Padding.Left, _sbConfigPanel.Padding.Top),
                Margin = Padding.Empty,
                Padding = Padding.Empty
            };

            foreach (var cat in SimpleBackupsService.CategoryOrder)
            {
                if (!showAll && !selected.StartsWith(cat + " (", StringComparison.OrdinalIgnoreCase))
                    continue;
                var hdr = MakeLabel(cat.ToUpperInvariant(), 8.5f, FontStyle.Bold, OalgoTheme.Tag);
                hdr.Margin = new Padding(0, flow.Controls.Count == 0 ? 0 : 10, 0, 4);
                flow.Controls.Add(hdr);

                foreach (var opt in SimpleBackupsService.Schema.Where(o => o.Category == cat))
                    flow.Controls.Add(CreateSimpleBackupsOptionRow(opt));
            }
            _sbConfigPanel.Controls.Add(flow);
        }
        finally
        {
            _sbConfigPanel.AutoScroll = true;
            _sbConfigPanel.ResumeLayout(true);
            _sbConfigPanel.PerformLayout();
        }
    }

    private Control CreateSimpleBackupsOptionRow(SimpleBackupsOptionDef opt)
    {
        var row = new TableLayoutPanel
        {
            Width = 882,
            Height = 46,
            ColumnCount = 3,
            RowCount = 1,
            BackColor = SurfaceRaised,
            Margin = Padding.Empty,
            Padding = new Padding(2, 4, 2, 5)
        };
        row.Paint += (_, e) =>
        {
            using var pen = new Pen(OalgoTheme.Rule, 1f);
            e.Graphics.DrawLine(pen, 0, row.Height - 1, row.Width, row.Height - 1);
        };
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 230));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 270));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        row.RowStyles.Add(new RowStyle(SizeType.Percent, 100));

        var keyLabel = new Label
        {
            Text = opt.Key,
            Font = OalgoFonts.Get("Segoe UI", 8.75f, FontStyle.Bold),
            ForeColor = PrimaryText,
            BackColor = Color.Transparent,
            AutoSize = false,
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft,
            Margin = new Padding(2, 0, 8, 0)
        };
        row.Controls.Add(keyLabel, 0, 0);

        var currentVal = opt.Getter(_sbConfig);

        void MarkSbDirty(string v)
        {
            opt.Setter(_sbConfig, v);
            if (!_sbDirty)
            {
                _sbDirty = true;
                if (_sbConfigStatusLabel is not null)
                {
                    _sbConfigStatusLabel.Text = "Modifiche non salvate — premi 'Salva Configurazione'.";
                    _sbConfigStatusLabel.ForeColor = Warning;
                }
            }
        }

        switch (opt.Kind)
        {
            case ServerPropertyKind.Bool:
            {
                var chk = new CheckBox
                {
                    Text = string.Equals(currentVal, "true", StringComparison.OrdinalIgnoreCase) ? "true" : "false",
                    Checked = string.Equals(currentVal, "true", StringComparison.OrdinalIgnoreCase),
                    AutoSize = true,
                    ForeColor = PrimaryText,
                    BackColor = SurfaceRaised,
                    Font = OalgoFonts.Get("Segoe UI", 9f),
                    Anchor = AnchorStyles.Left,
                    Margin = new Padding(0, 7, 0, 0)
                };
                chk.CheckedChanged += (_, _) =>
                {
                    var v = chk.Checked ? "true" : "false";
                    chk.Text = v;
                    MarkSbDirty(v);
                };
                row.Controls.Add(chk, 1, 0);
                break;
            }
            case ServerPropertyKind.Enum when opt.EnumOptions is { Length: > 0 }:
            {
                var cmb = new ComboBox
                {
                    DropDownStyle = ComboBoxStyle.DropDownList,
                    Width = 230,
                    BackColor = Surface,
                    ForeColor = PrimaryText,
                    FlatStyle = FlatStyle.Flat,
                    Font = OalgoFonts.Get("Segoe UI", 9f),
                    Anchor = AnchorStyles.Left,
                    Margin = new Padding(0, 5, 0, 0)
                };
                foreach (var item in opt.EnumOptions) cmb.Items.Add(item);
                var idx = Array.FindIndex(opt.EnumOptions, x => x.Equals(currentVal, StringComparison.OrdinalIgnoreCase));
                cmb.SelectedIndex = idx >= 0 ? idx : 0;
                cmb.SelectedIndexChanged += (_, _) => { if (cmb.SelectedItem is string s) MarkSbDirty(s); };
                cmb.MouseWheel += (_, e) => { if (!cmb.Focused && e is HandledMouseEventArgs hme) hme.Handled = true; };
                row.Controls.Add(cmb, 1, 0);
                break;
            }
            case ServerPropertyKind.Int:
            {
                var parsed = int.TryParse(currentVal, NumberStyles.Integer, CultureInfo.InvariantCulture, out var n) ? n : opt.MinValue;
                var num = new NumericUpDown
                {
                    Minimum = opt.MinValue,
                    Maximum = opt.MaxValue,
                    Value = Math.Clamp(parsed, opt.MinValue, opt.MaxValue),
                    Width = 170,
                    BackColor = Surface,
                    ForeColor = PrimaryText,
                    BorderStyle = BorderStyle.FixedSingle,
                    Font = OalgoFonts.Get("Segoe UI", 9f),
                    Anchor = AnchorStyles.Left,
                    Margin = new Padding(0, 5, 0, 0)
                };
                num.ValueChanged += (_, _) => MarkSbDirty(((int)num.Value).ToString(CultureInfo.InvariantCulture));
                num.MouseWheel += (_, e) => { if (!num.Focused && e is HandledMouseEventArgs hme) hme.Handled = true; };
                row.Controls.Add(num, 1, 0);
                break;
            }
            default:
            {
                var tb = MakeTextBox(currentVal);
                tb.Size = new Size(254, 26);
                tb.BackColor = Surface;
                tb.Anchor = AnchorStyles.Left;
                tb.Margin = new Padding(0, 5, 0, 0);
                tb.TextChanged += (_, _) => MarkSbDirty(tb.Text);
                row.Controls.Add(tb, 1, 0);
                break;
            }
        }

        var descLabel = new Label
        {
            Text = opt.Description,
            Font = OalgoFonts.Get("Segoe UI", 8.25f, FontStyle.Regular),
            ForeColor = MutedText,
            BackColor = Color.Transparent,
            AutoSize = false,
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft,
            Margin = new Padding(8, 0, 4, 0)
        };
        _pageToolTip.SetToolTip(descLabel, opt.Description);
        _pageToolTip.SetToolTip(keyLabel, opt.Description);
        row.Controls.Add(descLabel, 2, 0);
        return row;
    }

    private void SaveSimpleBackupsConfig()
    {
        try
        {
            SimpleBackupsService.SaveConfig(GetCurrentServerDirectory(), _sbConfig);
            _sbDirty = false;
            if (_sbConfigStatusLabel is not null)
            {
                _sbConfigStatusLabel.Text = $"Configurazione salvata alle {DateTime.Now:HH:mm:ss} (common.toml & server.toml).";
                _sbConfigStatusLabel.ForeColor = Good;
            }
            AppendLog("[SimpleBackups] Configurazione common.toml & server.toml salvata.");
            RefreshSimpleBackupsInventory();
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void BuildSettingsPage()
    {
        var stack = BeginPage("Settings", $"Configura il server web integrato, il runtime Java {PackPlatform.JavaMajor}, la memoria ZGC e il motore GPUCraft CUDA.");

        var (webCardOuter, webCard) = AddCard(stack, "Web Server (Accesso tramite Pagina Web)", "Abilita il pannello web integrato per gestire e monitorare OalgoCraft Server da qualsiasi browser (locale o LAN/Tailscale).", 322);
        webCardOuter.BorderColor = OalgoTheme.Edge;

        var webChecksRow = new BufferedFlowLayoutPanel { Width = 920, Height = 32, FlowDirection = FlowDirection.LeftToRight, WrapContents = true, BackColor = Surface, Margin = new Padding(0, 2, 0, 6) };
        _webEnabledCheck = new CheckBox
        {
            Text = "Abilita server web integrato",
            Checked = _settings.WebPanelEnabled,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = Surface,
            Font = OalgoFonts.Get("Segoe UI", 9.5f, FontStyle.Bold),
            Margin = new Padding(0, 2, 22, 2)
        };
        _webRequirePwCheck = new CheckBox
        {
            Text = "Richiedi password di accesso",
            Checked = _settings.WebPanelRequirePassword,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = Surface,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 2, 22, 2)
        };
        _webReadOnlyCheck = new CheckBox
        {
            Text = "Modalità sola lettura (Read-Only)",
            Checked = _settings.WebPanelReadOnly,
            AutoSize = true,
            ForeColor = PrimaryText,
            BackColor = Surface,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 2, 0, 2)
        };
        webChecksRow.Controls.Add(_webEnabledCheck);
        webChecksRow.Controls.Add(_webRequirePwCheck);
        webChecksRow.Controls.Add(_webReadOnlyCheck);
        webCard.Controls.Add(webChecksRow);

        var webBindRow = new BufferedFlowLayoutPanel { Width = 920, Height = 40, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 0, 0, 4) };
        var webBindLabel = MakeLabel("Accesso rete:", 9.5f, FontStyle.Regular, MutedText);
        webBindLabel.Width = 104; webBindLabel.Padding = new Padding(0, 8, 0, 0);
        _webBindCombo = new ComboBox
        {
            DropDownStyle = ComboBoxStyle.DropDownList,
            Width = 280,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            FlatStyle = FlatStyle.Flat,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 3, 20, 0)
        };
        _webBindCombo.Items.Add("Solo locale (127.0.0.1)");
        _webBindCombo.Items.Add("Rete LAN / Tailscale (0.0.0.0)");
        _webBindCombo.Items.Add("Solo Tailscale (100.x.y.z)");
        _webBindCombo.SelectedIndex = _settings.WebPanelBindAddress switch
        {
            AppSettings.WebPanelBindLan => 1,
            AppSettings.WebPanelBindTailscale => 2,
            _ => 0
        };

        var webPortLabel = MakeLabel("Porta HTTP:", 9.5f, FontStyle.Regular, MutedText);
        webPortLabel.AutoSize = true; webPortLabel.Padding = new Padding(0, 8, 10, 0);
        _webPortBox = new NumericUpDown
        {
            Minimum = 1024,
            Maximum = 65535,
            Value = Math.Clamp(_settings.WebPanelPort, 1024, 65535),
            Width = 96,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            BorderStyle = BorderStyle.FixedSingle,
            Font = OalgoFonts.Get("Segoe UI", 9.5f),
            Margin = new Padding(0, 4, 0, 0)
        };
        webBindRow.Controls.Add(webBindLabel); webBindRow.Controls.Add(_webBindCombo); webBindRow.Controls.Add(webPortLabel); webBindRow.Controls.Add(_webPortBox);
        webCard.Controls.Add(webBindRow);

        var webTokenRow = new BufferedFlowLayoutPanel { Width = 920, Height = 42, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 2, 0, 6) };
        var webTokenLabel = MakeLabel("Password web:", 9.5f, FontStyle.Regular, MutedText);
        webTokenLabel.Width = 104; webTokenLabel.Padding = new Padding(0, 9, 0, 0);
        _webTokenBox = MakeTextBox(_settings.WebPanelAccessToken);
        _webTokenBox.Width = 260;
        _webTokenBox.UseSystemPasswordChar = true;
        _webTokenBox.Margin = new Padding(0, 4, 10, 0);
        var toggleTokenBtn = MakeButton("Mostra", SurfaceRaised);
        toggleTokenBtn.Width = 92;
        toggleTokenBtn.Margin = new Padding(0, 1, 8, 0);
        toggleTokenBtn.Click += (_, _) =>
        {
            if (_webTokenBox is null) return;
            _webTokenBox.UseSystemPasswordChar = !_webTokenBox.UseSystemPasswordChar;
            toggleTokenBtn.Text = _webTokenBox.UseSystemPasswordChar ? "Mostra" : "Nascondi";
        };
        var genTokenBtn = MakeButton("Genera", SurfaceRaised);
        genTokenBtn.Width = 96;
        genTokenBtn.Margin = new Padding(0, 1, 8, 0);
        genTokenBtn.Click += (_, _) =>
        {
            if (_webTokenBox is null) return;
            _webTokenBox.Text = WebControlServerService.GenerateSecureToken();
            _webTokenBox.UseSystemPasswordChar = false;
            toggleTokenBtn.Text = "Nascondi";
        };
        var copyPwBtn = MakeButton("Copia password", SurfaceRaised);
        copyPwBtn.Width = 148;
        copyPwBtn.Margin = new Padding(0, 1, 0, 0);
        copyPwBtn.Click += (_, _) =>
        {
            var pw = _webTokenBox?.Text.Trim() ?? "";
            if (string.IsNullOrEmpty(pw))
            {
                UpdateWebStatusLabel("Nessuna password da copiare.", isError: true);
                return;
            }
            try { Clipboard.SetText(pw); UpdateWebStatusLabel("Password web copiata negli appunti."); } catch { }
        };
        webTokenRow.Controls.Add(webTokenLabel); webTokenRow.Controls.Add(_webTokenBox); webTokenRow.Controls.Add(toggleTokenBtn); webTokenRow.Controls.Add(genTokenBtn); webTokenRow.Controls.Add(copyPwBtn);
        webCard.Controls.Add(webTokenRow);

        var webActionsRow = new BufferedFlowLayoutPanel { Width = 920, Height = 46, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 2, 0, 6) };
        var saveWebBtn = MakeButton("Salva & Applica", Accent);
        saveWebBtn.Width = 148;
        saveWebBtn.Margin = new Padding(0, 2, 10, 2);
        saveWebBtn.Click += (_, _) => ApplyWebPanelSettings(showErrors: true, fromUiControls: true);
        var openWebBtn = MakeButton("Apri nel Browser ↗", Color.FromArgb(46, 86, 56));
        openWebBtn.FlatAppearance.BorderColor = Good;
        openWebBtn.Width = 184;
        openWebBtn.Margin = new Padding(0, 2, 10, 2);
        openWebBtn.Click += (_, _) =>
        {
            var url = _webServer.ActiveLocalUrl;
            if (string.IsNullOrWhiteSpace(url))
            {
                ShowError("Abilita prima il server web e clicca 'Salva & Applica'.");
                return;
            }
            OpenUrl(url);
        };
        var copyWebBtn = MakeButton("Copia URL", SurfaceRaised);
        copyWebBtn.Width = 118;
        copyWebBtn.Margin = new Padding(0, 2, 10, 2);
        copyWebBtn.Click += (_, _) =>
        {
            var url = string.IsNullOrWhiteSpace(_webServer.ActiveTailscaleUrl)
                ? (string.IsNullOrWhiteSpace(_webServer.ActiveLanUrl) ? _webServer.ActiveLocalUrl : _webServer.ActiveLanUrl)
                : _webServer.ActiveTailscaleUrl;
            if (string.IsNullOrWhiteSpace(url))
            {
                ShowError("Il server web non è attivo.");
                return;
            }
            try { Clipboard.SetText(url); UpdateWebStatusLabel($"URL copiato: {url}"); } catch { }
        };
        var copyTsBtn = MakeButton("Copia URL Tailscale", SurfaceRaised);
        copyTsBtn.Width = 178;
        copyTsBtn.Margin = new Padding(0, 2, 0, 2);
        _pageToolTip.SetToolTip(copyTsBtn, "Copia direttamente l'indirizzo Tailscale (100.x.y.z o MagicDNS) se Tailscale è connesso.");
        copyTsBtn.Click += (_, _) =>
        {
            var url = _webServer.ActiveTailscaleDnsUrl;
            if (string.IsNullOrWhiteSpace(url)) url = _webServer.ActiveTailscaleUrl;
            if (string.IsNullOrWhiteSpace(url))
            {
                ShowError("URL Tailscale non disponibile (verifica che il server web sia attivo su LAN/Tailscale e che Tailscale sia connesso).");
                return;
            }
            try { Clipboard.SetText(url); UpdateWebStatusLabel($"URL Tailscale copiato: {url}"); } catch { }
        };
        webActionsRow.Controls.Add(saveWebBtn); webActionsRow.Controls.Add(openWebBtn); webActionsRow.Controls.Add(copyWebBtn); webActionsRow.Controls.Add(copyTsBtn);
        webCard.Controls.Add(webActionsRow);

        _webStatusLabel = MakeLabel("", 9.2f, FontStyle.Bold, MutedText);
        _webStatusLabel.AutoSize = true;
        _webStatusLabel.MaximumSize = new Size(880, 0);
        _webStatusLabel.Margin = new Padding(0, 4, 0, 2);
        webCard.Controls.Add(_webStatusLabel);

        _webUrlsLabel = MakeLabel("", 8.8f, FontStyle.Regular, MutedText);
        _webUrlsLabel.AutoSize = true;
        _webUrlsLabel.MaximumSize = new Size(880, 0);
        _webUrlsLabel.Margin = new Padding(0, 2, 0, 0);
        webCard.Controls.Add(_webUrlsLabel);
        UpdateWebStatusLabel();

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

        var (_, memory) = AddCard(stack, "Memory allocation", "Writes tuned -Xms/-Xmx (SoftMaxHeapSize=Xmx-2G on >=16 GB JDK 25 ZGC, ZUncommitDelay=300) into user_jvm_args.txt. 8 GB min, 12 GB recommended.", 168);
        var heapRow = new BufferedFlowLayoutPanel { Width = 900, Height = 48, FlowDirection = FlowDirection.LeftToRight, WrapContents = false, BackColor = Surface, Margin = new Padding(0, 4, 0, 0) };
        var heapLabel = MakeLabel("Maximum server heap", 9.5f, FontStyle.Regular, PrimaryText);
        heapLabel.Width = 190; heapLabel.Padding = new Padding(0, 10, 0, 0);
        _heapBox = new NumericUpDown { Minimum = 2, Maximum = 128, Value = Math.Clamp(_settings.HeapGigabytes, 2, 128), Width = 100, BackColor = SurfaceRaised, ForeColor = PrimaryText, BorderStyle = BorderStyle.FixedSingle, Font = OalgoFonts.Get("Segoe UI", 9.5f), Margin = new Padding(0, 7, 0, 0) };
        var gb = MakeLabel("GB", 9, FontStyle.Regular, MutedText); gb.Padding = new Padding(7, 10, 14, 0);
        var saveHeap = MakeButton("Save heap setting", Accent);
        saveHeap.Margin = new Padding(0, 2, 10, 2);
        saveHeap.Click += (_, _) => SaveHeapSetting();
        var upgradeJvm = MakeButton("Aggiorna flag JVM ZGC", SurfaceRaised);
        upgradeJvm.Margin = new Padding(0, 2, 0, 2);
        _pageToolTip.SetToolTip(upgradeJvm, "Sostituisce user_jvm_args.txt con i flag JDK 25 Generational ZGC v1.0.54 (creando prima user_jvm_args.txt.bak).");
        upgradeJvm.Click += (_, _) => UpgradeJvmArgsSetting();
        heapRow.Controls.Add(heapLabel); heapRow.Controls.Add(_heapBox); heapRow.Controls.Add(gb); heapRow.Controls.Add(saveHeap); heapRow.Controls.Add(upgradeJvm);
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
            SyncWebStatusCache(serverDir);
            var managedRunning = _server.IsRunning;
            var minimizedIdle = WindowState == FormWindowState.Minimized && !_webServer.IsRunning;
            var nowUtc = DateTime.UtcNow;

            var snapshotAndSpecTask = minimizedIdle
                ? null
                : Task.Run(() =>
                {
                    var snap = _hostMonitor.GetSnapshot();
                    var spec = DrakeHardwareInfo.Read(snap);
                    return (snap, spec);
                });
            var resourcesTask = minimizedIdle
                ? null
                : Task.Run(() => _serverSampler.Sample(_server.ProcessId));
            var externalActiveTask = managedRunning || _startInProgress
                ? Task.FromResult(false)
                : Task.Run(() => ServerFilesService.IsServerSessionActive(serverDir));
            var shouldPollIntegration = !minimizedIdle && _cudaServerStatus is not null &&
                (!string.Equals(_lastIntegrationReadDir, serverDir, StringComparison.OrdinalIgnoreCase) ||
                 nowUtc - _lastIntegrationReadUtc >= TimeSpan.FromSeconds(5));
            var integrationTask = shouldPollIntegration
                ? Task.Run(() => WorldgenIntegrationMonitor.Read(serverDir))
                : null;
            var shouldPollToolkit = !minimizedIdle && _cudaToolkitStatus is not null &&
                nowUtc - _lastToolkitPollUtc >= TimeSpan.FromSeconds(15);
            if (shouldPollToolkit) _lastToolkitPollUtc = nowUtc;
            var toolkitTask = shouldPollToolkit ? Task.Run(() => NvidiaToolkitDetector.Detect()) : null;
            var shouldPollCuda = !minimizedIdle && _cudaStatus is not null &&
                nowUtc - _lastCudaProbePollUtc >= TimeSpan.FromSeconds(15);
            if (shouldPollCuda) _lastCudaProbePollUtc = nowUtc;
            var cudaInfoTask = shouldPollCuda ? Task.Run(() => CudaDriverProbe.Inspect()) : null;

            var externalActive = await externalActiveTask;
            _cachedExternalActive = externalActive;
            _cachedExternalActiveAtUtc = DateTime.UtcNow;
            var busy = managedRunning || externalActive;
            var allowRcon = busy && (DateTime.UtcNow - _lastRconMetricsQuery > TimeSpan.FromSeconds(5));
            if (allowRcon) _lastRconMetricsQuery = DateTime.UtcNow;
            var metricsTask = busy ? ServerMetricsService.ReadAsync(serverDir, allowRcon) : null;

            HostSnapshot? snapshot = null;
            ServerResources resources = new(0, 0, false);
            if (snapshotAndSpecTask is not null && resourcesTask is not null)
            {
                var (snapVal, drakeSpec) = await snapshotAndSpecTask;
                snapshot = snapVal;
                resources = await resourcesTask;
                var cudaInfo = cudaInfoTask is not null ? await cudaInfoTask : (CudaDeviceInfo?)null;
                if (IsDisposed) return;
                UpdateHardware(snapVal, drakeSpec, resources, cudaInfo);
            }

            LiveServerMetrics liveMetrics = metricsTask is not null
                ? await metricsTask
                : new LiveServerMetrics(false, "none", DateTimeOffset.MinValue, 0, null, null, 0, 0, 0, 80, 0, Array.Empty<PlayerTelemetry>());
            if (IsDisposed) return;
            _latestMetrics = liveMetrics;

            WorldgenIntegrationStatus? integration = _cachedIntegration;
            if (integrationTask is not null)
            {
                integration = await integrationTask;
                _cachedIntegration = integration;
                _lastIntegrationReadDir = serverDir;
                _lastIntegrationReadUtc = DateTime.UtcNow;
                if (IsDisposed) return;
                SetLabel(_cudaServerStatus, integration.Summary,
                    integration.NativeDllBundled && integration.ParityPassed ? Good : integration.ModInstalled ? Warning : MutedText);
            }

            // Live TPS & MSPT (prefer live .oalgo-metrics.json / RCON, fall back to log regex)
            if (_dashTps is not null && !_dashTps.IsDisposed)
            {
                if (!busy) SetLabel(_dashTps, "—", PrimaryText);
                else if (liveMetrics.Tps is { } tps)
                    SetLabel(_dashTps, $"{tps:F1}", tps >= 18.0 ? Good : tps >= 15.0 ? Warning : Danger);
                else
                    SetLabel(_dashTps, integration?.ObservedTps ?? "Starting…", OalgoTheme.Ink2);
            }
            if (_dashMspt is not null && !_dashMspt.IsDisposed)
            {
                if (!busy) SetLabel(_dashMspt, "—", PrimaryText);
                else if (liveMetrics.Mspt is { } mspt)
                    SetLabel(_dashMspt, $"{mspt:F1} ms", mspt < 35.0 ? Good : mspt < 50.0 ? Warning : Danger);
                else
                    SetLabel(_dashMspt, integration?.ObservedMspt ?? "Starting…", OalgoTheme.Ink2);
            }

            if (toolkitTask is not null)
            {
                var nvrtc = await toolkitTask;
                if (IsDisposed) return;
                var toolkitText = !nvrtc.Available
                    ? "CUDA Toolkit 12.x not found. Install CUDA 12.x (not 13.x) to compile gpucraft_cuda.dll for sm_61."
                    : nvrtc.SupportedForGpuCraft
                        ? $"CUDA Toolkit {nvrtc.Version} found: {nvrtc.DllPath} (ready for sm_61 native build)."
                        : $"CUDA Toolkit {nvrtc.Version} found, but GPUCraft requires CUDA 12.x for sm_61 compatibility.";
                SetLabel(_cudaToolkitStatus, toolkitText, nvrtc.SupportedForGpuCraft ? Good : Warning);
            }

            UpdateServerState(knownExternalActive: externalActive);

            var statusResponsive = liveMetrics.Available;
            if (busy && liveMetrics.Available && liveMetrics.MaxPlayers > 0)
            {
                SetLabel(_dashPlayers, $"{liveMetrics.OnlinePlayers} / {liveMetrics.MaxPlayers}");
            }
            else if (busy && DateTime.UtcNow - _lastStatusQuery > TimeSpan.FromSeconds(4))
            {
                _lastStatusQuery = DateTime.UtcNow;
                try
                {
                    using var timeout = new CancellationTokenSource(TimeSpan.FromMilliseconds(2500));
                    var status = await ServerStatusService.QueryLocalAsync(serverDir, timeout.Token);
                    statusResponsive = true;
                    SetLabel(_dashPlayers, $"{status.OnlinePlayers} / {status.MaxPlayers}");
                }
                catch { SetLabel(_dashPlayers, "Starting…"); }
            }
            else if (!busy)
            {
                SetLabel(_dashPlayers, "—");
            }
            _lastStatusResponsive = statusResponsive;

            if (IsDisposed) return;

            if (!minimizedIdle)
            {
                // Update Giocatori tab list if visible
                RenderPlayersList(liveMetrics, serverBusy: busy);

                // Update bottom-left sidebar SERVER METRICS card live
                UpdateSidebarServerMetrics(busy, liveMetrics, resources, snapshot!, integration);
            }

            // Guard against wedged JVM exit (e.g. non-daemon Distant Horizons worker threads stuck in DestroyJavaVM).
            // Defense-in-depth: strictly requires !statusResponsive (confirmed server is no longer ticking/responding)
            // in addition to anchored NeoForge logger markers, so a live healthy server can NEVER be force-killed.
            if (_server.IsRunning && !_hangForceKillTriggered && !statusResponsive && Volatile.Read(ref _inModalDialog) == 0)
            {
                var hangCheckNowUtc = DateTime.UtcNow;
                var crashTicks = Interlocked.Read(ref _crashReportSeenUtcTicks);
                var clearTicks = Interlocked.Read(ref _clearingModLoaderSeenUtcTicks);
                var aotAssemblyTicks = Interlocked.Read(ref _aotAssemblySeenUtcTicks);
                var cleanDeadlineSec = aotAssemblyTicks > 0 ? 60 : 25;
                var crashHung = crashTicks > 0 &&
                    ((clearTicks > 0 && (hangCheckNowUtc - new DateTime(clearTicks, DateTimeKind.Utc)).TotalSeconds >= 15) ||
                     (hangCheckNowUtc - new DateTime(crashTicks, DateTimeKind.Utc)).TotalSeconds >= 45);
                var cleanShutdownHung = crashTicks == 0 && clearTicks > 0 &&
                    (hangCheckNowUtc - new DateTime(clearTicks, DateTimeKind.Utc)).TotalSeconds >= cleanDeadlineSec;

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

                    if (!stillAlive && !IsDisposed && Volatile.Read(ref _inModalDialog) == 0)
                    {
                        _hangForceKillTriggered = true;
                        if (crashHung)
                        {
                            AppendLog("[Watchdog] Server JVM wedged after crash (stuck non-daemon mod threads) — force-terminating for automatic Watchdog recovery…");
                        }
                        else
                        {
                            AppendLog($"[Watchdog] Server JVM still alive {cleanDeadlineSec}s after 'Clearing ModLoader' (stuck non-daemon mod threads) — force-terminating cleanly.");
                        }
                        try { _server.ForceStop(); } catch { }
                    }
                }
            }
        }
        catch (Exception ex) { Debug.WriteLine($"[Telemetry] {ex.Message}"); }
        finally { _pollInProgress = false; }
    }

    private void EvaluateWatchdogsTick()
    {
        if (IsDisposed || Volatile.Read(ref _inModalDialog) > 0) return;
        try
        {
            var serverDir = GetCurrentServerDirectory();
            var externalActive = !_server.IsRunning && _cachedExternalActive;
            var lastConsoleTicks = Interlocked.Read(ref _lastConsoleActivityUtcTicks);
            DateTimeOffset? lastConsoleActivityUtc = lastConsoleTicks > 0
                ? new DateTimeOffset(lastConsoleTicks, TimeSpan.Zero)
                : null;
            var wdStatus = _watchdog.Evaluate(
                _settings,
                _server.IsRunning,
                externalActive,
                _lastStatusResponsive,
                sayMsg =>
                {
                    try { if (_server.IsRunning) _server.SendCommand($"say {sayMsg}"); }
                    catch (Exception ex) { AppendLog($"[Watchdog] Failed to send /say: {ex.Message}"); }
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
                isStoppingGracefully: _stopRequestedAt is not null || _userRequestedStop,
                lastConsoleActivityUtc: lastConsoleActivityUtc);
            UpdateWatchdogUi(wdStatus);

            var drakeStatus = _drakeWatchdog.Evaluate(
                _settings,
                sayMsg =>
                {
                    try
                    {
                        if (_server.IsRunning) _server.SendCommand($"say {sayMsg}");
                        else
                        {
                            _ = RconClient.ExecuteAsync(serverDir, $"say {sayMsg}", _closingCts.Token)
                                .ContinueWith(t => AppendLog($"[Watchdog PC] RCON /say fallito: {t.Exception?.GetBaseException().Message}"),
                                    TaskContinuationOptions.OnlyOnFaulted);
                        }
                    }
                    catch (Exception ex) { AppendLog($"[Watchdog PC] /say fallito: {ex.Message}"); }
                    AppendLog($"[Watchdog PC] {sayMsg}");
                },
                TriggerDrakeGracefulStopAndRebootAsync);
            UpdateDrakeWatchdogUi(drakeStatus);
        }
        catch (Exception ex) { Debug.WriteLine($"[WatchdogTick] {ex.Message}"); }
    }

    private void UpdateDrakeWatchdogUi(DrakeWatchdogStatus drake)
    {
        _latestWdDrakeState = drake.StateText;
        _latestWdDrakeDetail = drake.Detail;
        SetLabel(_wdDrakeState, drake.StateText, drake.IsWarning ? Warning : drake.StateText == "DISABLED" ? MutedText : Good);
        SetLabel(_wdDrakeUptime, ServerWatchdogService.FormatDuration(drake.SystemUptime));
        SetLabel(_wdDrakeLastCheck, drake.LastCheckUtc.ToLocalTime().ToString("HH:mm:ss"));
        SetLabel(_wdDrakeCountdown, drake.NextScheduledRestartIn is { } rem
            ? ServerWatchdogService.FormatDuration(rem)
            : _settings.WatchdogDrakeEnabled && _settings.WatchdogDrakeRestartMinutes > 0
                ? $"{_settings.WatchdogDrakeRestartMinutes}m armed"
                : "Disabled");
        SetLabel(_wdDrakeDetail, drake.Detail, drake.IsWarning ? Warning : MutedText);
        if (_wdDrakeCancelRebootBtn is not null && _wdDrakeCancelRebootBtn.Enabled != drake.IsRebootActive)
            _wdDrakeCancelRebootBtn.Enabled = drake.IsRebootActive;
    }

    private void UpdateWatchdogUi(WatchdogStatus wd)
    {
        _latestWdOalgoState = wd.StateText;
        _latestWdOalgoDetail = wd.Detail;
        SetLabel(_wdState, wd.StateText, wd.IsWarning ? Danger : wd.IsHealthy ? Good : Warning);
        SetLabel(_wdUptime, wd.Uptime is { } up ? ServerWatchdogService.FormatDuration(up) : "—");
        SetLabel(_wdLastCheck, wd.LastHealthyCheckUtc is { } last ? last.ToLocalTime().ToString("HH:mm:ss") : "—");
        SetLabel(_wdCountdown, wd.NextScheduledRestartIn is { } rem
            ? ServerWatchdogService.FormatDuration(rem)
            : _settings.WatchdogScheduledRestartMinutes > 0
                ? $"{_settings.WatchdogScheduledRestartMinutes}m armed"
                : "Disabled");
        SetLabel(_wdDetail, wd.Detail, wd.IsWarning ? Warning : MutedText);
    }

    private void UpdateHardware(HostSnapshot host, DrakeHardwareSpec drakeSpec, ServerResources server, CudaDeviceInfo? cuda = null)
    {
        var cpuText = $"{host.CpuPercent:F0}%";
        var ramText = $"{host.MemoryUsedGb:F1} / {host.MemoryTotalGb:F1} GB";
        SetLabel(_dashCpu, cpuText);
        _dashCpuTile?.SetProgress(host.CpuPercent, host.CpuPercent >= 85 ? Warning : Accent);
        SetLabel(_dashRam, ramText);
        if (host.MemoryTotalGb > 0)
        {
            var ramPct = host.MemoryUsedGb / host.MemoryTotalGb * 100.0;
            _dashRamTile?.SetProgress(ramPct, ramPct >= 85 ? Warning : Good);
        }
        SetLabel(_dashServerCpu, server.Available ? $"{server.CpuPercent:F1}%" : "Offline");
        _dashServerCpuTile?.SetProgress(server.Available ? server.CpuPercent : null, server.CpuPercent >= 85 ? Warning : Good);
        SetLabel(_dashServerRam, server.Available ? $"{server.MemoryGb:F2} GB" : "Offline");
        SetLabel(_dashGpu, host.GpuUtilization);
        _dashGpuTile?.SetProgress(TryParsePercent(host.GpuUtilization), Good);
        SetLabel(_dashGpuTemp, host.GpuTemperature);
        SetLabel(_dashGpuClock, host.GpuClock);
        SetLabel(_dashGpuMemory, host.GpuMemory);
        SetLabel(_dashGpuPower, host.GpuPower);
        SetLabel(_dashGpuDriver, host.DriverVersion);
        SetLabel(_dashComputeCapability, host.ComputeCapability);
        if (_dashCpuTemp is not null)
        {
            SetLabel(_dashCpuTemp, host.CpuTemperature);
            if (!string.Equals(_lastCpuTempTooltip, host.CpuTemperatureDetail, StringComparison.Ordinal))
            {
                _lastCpuTempTooltip = host.CpuTemperatureDetail;
                if (_dashCpuTempTile is not null) _toolTip.SetToolTip(_dashCpuTempTile, host.CpuTemperatureDetail);
                _toolTip.SetToolTip(_dashCpuTemp, host.CpuTemperatureDetail);
            }
        }
        var hwSummary = $"CPU: {host.CpuName}  ·  {host.PhysicalCores} cores / {host.LogicalProcessors} logical processors  ·  GPU: {host.GpuName}";
        _latestCpuSummary = cpuText;
        _latestCpuTemp = host.CpuTemperature;
        _latestRamSummary = ramText;
        _latestGpuSummary = host.GpuUtilization;
        _latestGpuTemp = host.GpuTemperature;
        _latestGpuMemory = host.GpuMemory;
        _latestHardwareSummary = hwSummary;
        if (cuda is not null)
        {
            var cudaText = cuda.Available
                ? $"NVIDIA CUDA GPU detected: {cuda.Name}  ·  Compute capability {cuda.ComputeCapability}  ·  Driver API {cuda.DriverVersion}."
                : $"NVIDIA CUDA driver API unavailable: {cuda.Error}.";
            _latestCudaSummary = cudaText;
            SetLabel(_cudaStatus, cudaText, cuda.Available ? Good : Warning);
        }
        var infoPcText = DrakeHardwareInfo.FormatInfoDrakeText(drakeSpec);
        _latestInfoPcSummary = infoPcText;
        SetLabel(_hardwareSummary, hwSummary);
        if (_sidebarInfoDrake is not null && !_sidebarInfoDrake.IsDisposed && _sidebarInfoDrake.Text != infoPcText)
        {
            _sidebarInfoDrake.Text = infoPcText;
            _sidebarInfoDrake.ForeColor = PrimaryText;
            _toolTip.SetToolTip(_sidebarInfoDrake, infoPcText);
        }
    }

    private static double? TryParsePercent(string? value)
    {
        if (string.IsNullOrWhiteSpace(value)) return null;
        var idx = value.IndexOf('%');
        var span = idx >= 0 ? value[..idx].Trim() : value.Trim();
        return double.TryParse(span, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var parsed) ? parsed : null;
    }

    private void UpdateWorldgenControls(bool? knownBusy = null)
    {
        var busy = knownBusy ?? IsSelectedServerBusy;
        var canChangeFiles = !busy;
        if (_installGpuCraftButton is not null)
        {
            _installGpuCraftButton.Enabled = canChangeFiles;
            _installGpuCraftButton.Text = busy ? "Server in use" : "Install / update GPUCraft mod";
        }
    }

    private DateTime? _stopRequestedAt;

    private async Task InstallOalgoCraftAsync()
    {
        if (_packOperationInProgress) return;
        var directory = _serverPathBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(directory)) { ShowError("Choose a server folder first."); return; }
        if (!EnsureServerStoppedFor(directory, "install or update OalgoCraft")) return;
        _settings.ServerDirectory = directory;
        _settings.JavaPath = _javaPathBox?.Text.Trim() is { Length: > 0 } java ? java : _settings.JavaPath;
        SettingsStore.Save(_settings);
        var gitPull = _gitPullCheck?.Checked == true;
        _packOperationInProgress = true;
        if (_installButton is not null) _installButton.Enabled = false;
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
            UpdateServerState(forceRefresh: true);
        }
    }

    private void BrowseServerDirectory()
    {
        using var dialog = new FolderBrowserDialog { Description = "Choose the NeoForge server folder", UseDescriptionForTitle = true, SelectedPath = Directory.Exists(_serverPathBox.Text) ? _serverPathBox.Text : Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments) };
        if (dialog.ShowDialog(this) == DialogResult.OK)
        {
            _serverPathBox.Text = dialog.SelectedPath;
            _settings.ServerDirectory = dialog.SelectedPath;
            SettingsStore.Save(_settings);
            InvalidateWebDetailsCache();
            UpdateServerState(forceRefresh: true);
        }
    }

    private void AcceptEula()
    {
        if (!EnsureSelectedServerStopped("change its EULA file")) return;
        if (!_eulaCheck.Checked) { ShowError("Read the official Minecraft EULA and check the box before recording acceptance."); return; }
        try
        {
            _settings.ServerDirectory = _serverPathBox.Text.Trim();
            ServerFilesService.AcceptEula(_settings.ServerDirectory);
            _eulaStatus.Text = "EULA accepted by server owner.";
            _eulaStatus.ForeColor = Good;
            UpdateServerState(forceRefresh: true);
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
            UpdateServerState(forceRefresh: true);
            _eulaStatus.Text = "eula.txt is prepared with eula=false. Review the EULA before accepting.";
            _eulaStatus.ForeColor = Warning;
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task StartServerAsync(bool resetCrashLoop = true, bool silentOnAlreadyRunning = false)
    {
        if (_startInProgress || _server.IsRunning) return;
        _startInProgress = true;
        UpdateServerState(knownExternalActive: false);
        ServerInstanceLock? instanceLock = null;
        try
        {
            var directory = GetCurrentServerDirectory();
            if (!ServerFilesService.IsInstalled(directory)) throw new InvalidOperationException("Install NeoForge server files first.");
            if (!ServerFilesService.IsTargetNeoForge(directory)) throw new InvalidOperationException($"The selected server folder is not a {PackPlatform.Label} installation.");
            if (!ServerFilesService.IsEulaAccepted(directory)) throw new InvalidOperationException("Review and accept the Minecraft EULA in the Server page before starting.");
            if (_packOperationInProgress) throw new InvalidOperationException("Wait for the OalgoCraft install/update to finish.");

            // Acquire per-directory OS lock BEFORE any async await (JavaDiscovery / NvidiaToolkit / IsServerSessionActive)
            // so double-clicking Start or racing --autostart-server can never launch two concurrent JVMs on the same folder.
            if (!ServerInstanceLock.TryAcquire(directory, out instanceLock, out var conflictReason))
            {
                _cachedExternalActive = true;
                _cachedExternalActiveAtUtc = DateTime.UtcNow;
                var msg = conflictReason ?? "Another OalgoCraft server instance is already starting or running in this folder.";
                if (silentOnAlreadyRunning)
                {
                    AppendLog($"[SingleInstance] {msg}");
                    return;
                }
                throw new InvalidOperationException(msg);
            }

            var externalActive = await Task.Run(() => ServerFilesService.IsServerSessionActive(directory, includeInstanceLock: false));
            _cachedExternalActive = externalActive;
            _cachedExternalActiveAtUtc = DateTime.UtcNow;
            if (externalActive)
            {
                const string msg = "The selected world is already open by a server outside this manager. Shut that server down there before starting another instance.";
                if (silentOnAlreadyRunning)
                {
                    AppendLog($"[SingleInstance] {msg}");
                    return;
                }
                throw new InvalidOperationException(msg);
            }
            if (OalgoPackService.LastUpdate(directory) is null)
                AppendLog("This folder was not installed with Install / update OalgoCraft; starting it as it is.");
            var javaPath = _javaPathBox?.Text.Trim();
            if (!string.IsNullOrWhiteSpace(javaPath)) _settings.JavaPath = javaPath;
            var java = await JavaDiscovery.InspectAsync(_settings.JavaPath);
            if (!java.IsCompatible) throw new InvalidOperationException($"Java {PackPlatform.JavaMajor} or newer is required. Found {java.VersionText}.");
            _selectedJavaMajor = java.MajorVersion;
            var runtime = await Task.Run(() => NvidiaToolkitDetector.Detect(refresh: true));
            string? cudaBin = runtime.SupportedForGpuCraft ? runtime.BinDirectory : null;
            var heapGb = _heapBox is not null ? (int)_heapBox.Value : _settings.HeapGigabytes;
            _settings.HeapGigabytes = heapGb;
            ServerFilesService.EnsureDefaultServerProperties(directory);
            var jvmArgsPath = Path.Combine(directory, "user_jvm_args.txt");
            if (!File.Exists(jvmArgsPath) || ServerFilesService.ReadConfiguredMaxHeapGb(directory) != heapGb)
                ServerFilesService.SetHeap(directory, heapGb, java.MajorVersion);
            SaveCurrentSettings(includeWatchdogs: false);
            CancelPendingRestartDelay();
            _stopRequestedAt = null;
            _userRequestedStop = false;
            _lastStatusResponsive = false;
            Interlocked.Exchange(ref _lastConsoleActivityUtcTicks, DateTimeOffset.UtcNow.Ticks);
            Interlocked.Exchange(ref _crashReportSeenUtcTicks, 0);
            Interlocked.Exchange(ref _clearingModLoaderSeenUtcTicks, 0);
            Interlocked.Exchange(ref _aotAssemblySeenUtcTicks, 0);
            _hangForceKillTriggered = false;
            if (resetCrashLoop) _watchdog.ResetCrashLoop();
            _watchdog.OnServerStarted(_settings.WatchdogScheduledRestartMinutes);
            var lockToHandOff = instanceLock;
            instanceLock = null;
            _server.Start(directory, _settings.JavaPath, cudaBin, java.MajorVersion, lockToHandOff);
            UpdateServerState(knownExternalActive: false);
            await Task.Run(() => _azyLauncher.TryEnsureStarted(directory, AppendLog));
        }
        catch (Exception ex) { ShowError(ex.Message); }
        finally
        {
            instanceLock?.ClearAndDispose();
            _startInProgress = false;
            if (!IsDisposed) UpdateServerState();
        }
    }

    private void CancelPendingRestartDelay()
    {
        var prev = Interlocked.Exchange(ref _restartDelayCts, null);
        if (prev is not null)
        {
            try { prev.Cancel(); } catch { }
            try { prev.Dispose(); } catch { }
        }
    }

    private void StopServer()
    {
        if (!_server.IsRunning) return;
        try
        {
            CancelPendingRestartDelay();
            _userRequestedStop = true;
            _stopRequestedAt = DateTime.UtcNow;
            _watchdog.OnGracefulStopRequested();
            if (!_server.TryRequestStop())
            {
                _userRequestedStop = false;
                _stopRequestedAt = null;
                _watchdog.CancelGracefulStop();
                AppendLog("[Watchdog] Impossibile inviare /stop (processo non accetta comandi su stdin) — monitoraggio ripreso.");
                return;
            }
            AppendLog("Graceful stop requested (/stop). Waiting for the server to save chunks and AOT cache cleanly…");
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void RestartServer()
    {
        if (!_server.IsRunning) { _ = StartServerAsync(); return; }
        _userRequestedStop = true;
        _restartAfterExit = true;
        StopServer();
    }

    private void ForceStopServer()
    {
        if (!_server.IsRunning) return;
        var answer = ShowModalDialog(() => MessageBox.Show(this, "Immediately kill the Minecraft server process? Unsaved world changes may be lost. Continue?", "Kill server", MessageBoxButtons.YesNo, MessageBoxIcon.Warning));
        if (answer != DialogResult.Yes) return;
        try { CancelPendingRestartDelay(); _userRequestedStop = true; _server.ForceStop(); _stopRequestedAt = null; }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task<string> SendServerCommandWithReplyAsync(string command)
    {
        var sanitized = (command ?? "").Replace('\r', ' ').Replace('\n', ' ').Trim();
        if (string.IsNullOrEmpty(sanitized))
            throw new InvalidOperationException("Command cannot be empty.");

        if (_server.IsRunning)
        {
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
        if (_sendingCommand) return;
        var box = _commandBox;
        var command = box?.Text.Trim();
        if (string.IsNullOrEmpty(command)) return;
        _sendingCommand = true;
        try
        {
            await SendServerCommandWithReplyAsync(command);
            if (box is not null && !box.IsDisposed) box.Clear();
        }
        catch (Exception ex) { ShowError(ex.Message); }
        finally { _sendingCommand = false; }
    }

    private void SafeBeginInvoke(Action action)
    {
        if (IsDisposed || !IsHandleCreated) return;
        try { BeginInvoke(action); }
        catch (Exception ex) when (ex is ObjectDisposedException or InvalidOperationException) { }
    }

    private T ShowModalDialog<T>(Func<T> show)
    {
        Interlocked.Increment(ref _inModalDialog);
        try { return show(); }
        finally { Interlocked.Decrement(ref _inModalDialog); }
    }

    private void OnRunningChanged(bool running)
    {
        SafeBeginInvoke(new Action(async () =>
        {
            try
            {
                if (IsDisposed) return;
                if (!running)
                {
                    _stopRequestedAt = null;
                    _lastStatusResponsive = false;
                    Interlocked.Exchange(ref _lastConsoleActivityUtcTicks, 0);
                    Interlocked.Exchange(ref _crashReportSeenUtcTicks, 0);
                    Interlocked.Exchange(ref _clearingModLoaderSeenUtcTicks, 0);
                    Interlocked.Exchange(ref _aotAssemblySeenUtcTicks, 0);
                    _hangForceKillTriggered = false;
                }
                UpdateServerState(knownExternalActive: false);
                if (running)
                {
                    Interlocked.Exchange(ref _lastConsoleActivityUtcTicks, DateTimeOffset.UtcNow.Ticks);
                    if (!_watchdog.HasActiveSession)
                        _watchdog.OnServerStarted(_settings.WatchdogScheduledRestartMinutes);
                }
                else
                {
                    if (_closeAfterStop)
                    {
                        _restartAfterExit = false;
                        _watchdogAutoRestart = false;
                        _userRequestedStop = false;
                        _watchdog.OnServerStopped(expectedStop: true);
                        CancelPendingRestartDelay();
                        if (!IsDisposed) Close();
                        return;
                    }
                    var wasExpected = _userRequestedStop || _restartAfterExit;
                    _watchdog.OnServerStopped(wasExpected);
                    if (!wasExpected && _watchdog.ShouldAutoRestartAfterUnexpectedExit(_settings))
                    {
                        AppendLog("[Watchdog] Unexpected server exit detected — auto-restarting in 2 seconds…");
                        _restartAfterExit = true;
                        _watchdogAutoRestart = true;
                    }
                    _userRequestedStop = false;
                }
                if (!running && _restartAfterExit)
                {
                    var keepCrashHistory = _watchdogAutoRestart;
                    _restartAfterExit = false;
                    _watchdogAutoRestart = false;
                    CancelPendingRestartDelay();
                    var delayCts = CancellationTokenSource.CreateLinkedTokenSource(_closingCts.Token);
                    _restartDelayCts = delayCts;
                    try
                    {
                        await Task.Delay(1800, delayCts.Token);
                    }
                    catch (OperationCanceledException)
                    {
                        return;
                    }
                    finally
                    {
                        if (ReferenceEquals(_restartDelayCts, delayCts)) _restartDelayCts = null;
                        delayCts.Dispose();
                    }
                    if (!IsDisposed && !_closeAfterStop && !_closingCts.IsCancellationRequested)
                        await StartServerAsync(resetCrashLoop: !keepCrashHistory);
                }
            }
            catch (Exception ex)
            {
                AppendLog($"[Watchdog] Error handling server state transition: {ex.Message}");
            }
        }));
    }

    private void UpdateServerState(bool? knownExternalActive = null, bool forceRefresh = false)
    {
        var directory = _serverPathBox?.Text.Trim();
        if (string.IsNullOrWhiteSpace(directory)) directory = _settings.ServerDirectory;
        var externalActive = knownExternalActive ?? (!_server.IsRunning && !_startInProgress && _cachedExternalActive);
        var serverBusy = _server.IsRunning || _startInProgress || externalActive;
        var nowUtc = DateTime.UtcNow;
        bool installed, supportedServer, accepted, eulaExists;
        string? packUpdated;
        if (!forceRefresh &&
            string.Equals(_serverStateCacheDir, directory, StringComparison.OrdinalIgnoreCase) &&
            nowUtc < _serverStateCacheExpiresUtc)
        {
            installed = _serverStateCacheInstalled;
            supportedServer = _serverStateCacheSupported;
            accepted = _serverStateCacheEulaAccepted;
            eulaExists = _serverStateCacheEulaExists;
            packUpdated = _serverStateCachePackUpdated;
        }
        else
        {
            installed = ServerFilesService.IsInstalled(directory);
            supportedServer = installed && ServerFilesService.IsTargetNeoForge(directory);
            accepted = ServerFilesService.IsEulaAccepted(directory);
            eulaExists = File.Exists(Path.Combine(directory, "eula.txt"));
            packUpdated = supportedServer ? OalgoPackService.LastUpdate(directory) : null;
            _serverStateCacheDir = directory;
            _serverStateCacheInstalled = installed;
            _serverStateCacheSupported = supportedServer;
            _serverStateCacheEulaAccepted = accepted;
            _serverStateCacheEulaExists = eulaExists;
            _serverStateCachePackUpdated = packUpdated;
            _serverStateCacheExpiresUtc = nowUtc.AddSeconds(10);
        }
        _cachedEulaAccepted = accepted;
        SyncWebStatusCache(directory);
        if (_installStatus is not null && !_packOperationInProgress)
        {
            SetLabel(_installStatus,
                supportedServer && packUpdated is not null ? $"OalgoCraft server found (pack last installed/updated {packUpdated})."
                : supportedServer ? $"A NeoForge {PackPlatform.NeoForgePrefix}x server is here, but OalgoCraft was not installed by this app: use Install / update OalgoCraft."
                : installed ? $"run.bat found, but this folder is not a recognized {PackPlatform.Label} install."
                : "OalgoCraft is not installed in this folder yet. Use Install / update OalgoCraft.",
                supportedServer && packUpdated is not null ? Good : installed ? Warning : MutedText);
        }
        if (_eulaStatus is not null)
        {
            SetLabel(_eulaStatus,
                accepted ? "EULA accepted by server owner." : eulaExists ? "EULA not accepted." : "Prepare eula.txt, then review and accept.",
                accepted ? Good : Warning);
        }
        if (_acceptEulaButton is not null) _acceptEulaButton.Enabled = !serverBusy && !accepted && eulaExists;
        if (_prepareEulaButton is not null) _prepareEulaButton.Enabled = !serverBusy && supportedServer && !accepted && !eulaExists;
        if (_installButton is not null) _installButton.Enabled = !serverBusy && !_packOperationInProgress;
        if (_dashStartButton is not null) _dashStartButton.Enabled = !serverBusy && supportedServer && accepted && !_packOperationInProgress;
        if (_dashStopButton is not null) _dashStopButton.Enabled = _server.IsRunning;
        if (_dashRestartButton is not null) _dashRestartButton.Enabled = !_startInProgress;
        if (_dashKillButton is not null) _dashKillButton.Enabled = _server.IsRunning;
        if (_headerState is not null)
        {
            _headerState.SetStatus(
                _server.IsRunning ? "SERVER ONLINE" : _startInProgress ? "STARTING..." : externalActive ? "SERVER IN USE" : "SERVER OFFLINE",
                _server.IsRunning ? Good : (_startInProgress || externalActive) ? Warning : MutedText);
            if (_headerState.Parent is { } header)
            {
                _headerState.Left = Math.Max(300, header.ClientSize.Width - _headerState.Width - 28);
            }
        }
        SetLabel(_dashState, _server.IsRunning ? "Running" : _startInProgress ? "Starting…" : externalActive ? "Active outside manager" : supportedServer ? "Installed · offline" : installed ? "Wrong version" : "Not installed");
        UpdateWorldgenControls(knownBusy: serverBusy);
    }

    private void SyncWebStatusCache(string? serverDir = null)
    {
        _cachedWebServerDir = string.IsNullOrWhiteSpace(serverDir) ? _settings.ServerDirectory : serverDir;
        _cachedWebJavaPath = _settings.JavaPath;
        _cachedWebHeapGb = _settings.HeapGigabytes;
        _cachedWebScheduledRestartMin = _settings.WatchdogScheduledRestartMinutes;
        _cachedWebDrakeRestartMin = _settings.WatchdogDrakeRestartMinutes;
    }

    private void InvalidateWebDetailsCache()
    {
        lock (_webDetailsCacheLock)
        {
            _cachedWebDetails = null;
            _cachedWebDetailsExpiresUtc = DateTime.MinValue;
        }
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
            if (ServerFilesService.IsInstalled(GetCurrentServerDirectory()))
                ServerFilesService.SetHeap(GetCurrentServerDirectory(), _settings.HeapGigabytes, _selectedJavaMajor);
            var lowHeap = _settings.HeapGigabytes < 8
                ? "\n\nBelow 8 GB OalgoCraft's server ran out of memory in testing with several players joining (documentation/SERVER.md)."
                : "";
            MessageBox.Show(this, "Heap setting saved. It will apply on the next server launch." + lowHeap, "Settings saved", MessageBoxButtons.OK, lowHeap.Length > 0 ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void UpgradeJvmArgsSetting()
    {
        if (!EnsureSelectedServerStopped("upgrade its JVM flags")) return;
        var dir = GetCurrentServerDirectory();
        var heapGb = _heapBox is not null ? (int)_heapBox.Value : _settings.HeapGigabytes;
        var answer = ShowModalDialog(() => MessageBox.Show(
            this,
            $"Sostituire user_jvm_args.txt con i flag consigliati JDK 25 Generational ZGC ({heapGb} GB max, ZUncommitDelay=300)?\n\nIl file precedente verrà salvato come user_jvm_args.txt.bak.",
            "Aggiorna flag JVM",
            MessageBoxButtons.YesNo,
            MessageBoxIcon.Question));
        if (answer != DialogResult.Yes) return;
        try
        {
            var backup = ServerFilesService.UpgradeJvmArgsToRecommended(dir, heapGb, useZgc: true, javaMajor: _selectedJavaMajor);
            _settings.HeapGigabytes = heapGb;
            SettingsStore.Save(_settings);
            AppendLog($"[JVM] user_jvm_args.txt aggiornato al template JDK 25 Generational ZGC (backup: {Path.GetFileName(backup)}).");
            MessageBox.Show(this, $"Flag JVM aggiornati!\nBackup salvato in:\n{backup}", "Flag JVM aggiornati", MessageBoxButtons.OK, MessageBoxIcon.Information);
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
            _cachedIntegration = status;
            _lastIntegrationReadDir = directory;
            _lastIntegrationReadUtc = DateTime.UtcNow;
            InvalidateWebDetailsCache();
            SetLabel(_cudaServerStatus, status.Summary, status.NativeDllBundled ? Good : Warning);
            AppendLog($"Installed custom GPUCraft mod: {installedPath}");
            MessageBox.Show(this, $"Installed:\n{installedPath}\n\n{status.Summary}", "GPUCraft mod installed", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void RefreshMods()
    {
        InvalidateWebDetailsCache();
        if (_modsList is null) return;
        _allMods = ServerFilesService.ListMods(GetCurrentServerDirectory());
        ApplyModsFilter();
    }

    private void ApplyModsFilter()
    {
        if (_modsList is null || _modsList.IsDisposed) return;
        var query = _modsSearchBox?.Text;
        var filtered = ServerFilesService.FilterMods(_allMods, query);
        _modsList.BeginUpdate();
        try
        {
            _modsList.Items.Clear();
            foreach (var path in filtered)
                _modsList.Items.Add(new ModItem(Path.GetFileName(path), path));
        }
        finally { _modsList.EndUpdate(); }
        if (_modsCountLabel is not null && !_modsCountLabel.IsDisposed)
        {
            _modsCountLabel.Text = string.IsNullOrWhiteSpace(query)
                ? $"{_allMods.Count} mod"
                : $"{filtered.Count} / {_allMods.Count}";
        }
    }

    private async Task AddModsAsync(Button triggerButton)
    {
        if (!EnsureSelectedServerStopped("change its mods")) return;
        using var dialog = new OpenFileDialog { Filter = "Mod files (*.jar)|*.jar", Multiselect = true, Title = "Choose server mod files" };
        if (ShowModalDialog(() => dialog.ShowDialog(this)) != DialogResult.OK) return;
        var serverDir = GetCurrentServerDirectory();
        var files = dialog.FileNames;
        triggerButton.Enabled = false;
        try
        {
            await Task.Run(() => ServerFilesService.AddMods(serverDir, files));
            if (!IsDisposed) RefreshMods();
        }
        catch (Exception ex) { ShowError(ex.Message); }
        finally { if (!triggerButton.IsDisposed) triggerButton.Enabled = true; }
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

    private async Task CreateBackupAsync()
    {
        if (!EnsureSelectedServerStopped("create a consistent backup")) return;
        try
        {
            var path = await ServerFilesService.CreateBackupAsync(GetCurrentServerDirectory());
            MessageBox.Show(this, $"Backup created:\n{path}", "Backup complete", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private async Task RestoreBackupAsync()
    {
        if (!EnsureSelectedServerStopped("restore a backup")) return;
        using var dialog = new OpenFileDialog { Filter = "Server backup (*.zip)|*.zip", Title = "Choose a server backup" };
        if (dialog.ShowDialog(this) != DialogResult.OK) return;
        var answer = MessageBox.Show(this, "Restoring will overwrite files in the selected server folder. The current server folder will first be backed up. Continue?", "Restore backup", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
        if (answer != DialogResult.Yes) return;
        try
        {
            var safetyCopy = await ServerFilesService.CreateBackupAsync(GetCurrentServerDirectory());
            await ServerFilesService.RestoreBackupAsync(dialog.FileName, GetCurrentServerDirectory());
            MessageBox.Show(this, $"Backup restored. Previous files were saved to:\n{safetyCopy}", "Restore complete", MessageBoxButtons.OK, MessageBoxIcon.Information);
            RefreshMods(); RefreshWorlds(); UpdateServerState();
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private static bool IsPlayerChatLogLine(string message)
    {
        var stripped = SparkService.StripLogPrefix(message).TrimStart();
        return stripped.StartsWith('<') || stripped.StartsWith("[Not Secure] <", StringComparison.OrdinalIgnoreCase);
    }

    private void AppendLog(string message)
    {
        if (IsDisposed) return;
        if (!string.IsNullOrEmpty(message))
        {
            _webServer.RecordLogLine(message);
            var nowTicks = DateTimeOffset.UtcNow.Ticks;
            Interlocked.Exchange(ref _lastConsoleActivityUtcTicks, nowTicks);
            // Cheap substring pre-checks avoid running compiled regexes on every line of a 400-mod boot.
            if (message.Contains("Saved the game", StringComparison.OrdinalIgnoreCase) ||
                message.Contains("Nothing changed", StringComparison.OrdinalIgnoreCase))
            {
                Interlocked.Exchange(ref _saveAllCompletedUtcTicks, nowTicks);
            }
            if (message.Contains("crash report", StringComparison.OrdinalIgnoreCase) && CrashReportLogRegex.IsMatch(message))
                Interlocked.CompareExchange(ref _crashReportSeenUtcTicks, DateTime.UtcNow.Ticks, 0);
            else if (message.Contains("Clearing ModLoader", StringComparison.Ordinal) && ClearingModLoaderLogRegex.IsMatch(message))
                Interlocked.CompareExchange(ref _clearingModLoaderSeenUtcTicks, DateTime.UtcNow.Ticks, 0);
            else if ((message.Contains("AOT", StringComparison.OrdinalIgnoreCase)) && AotAssemblyLogRegex.IsMatch(message))
                Interlocked.CompareExchange(ref _aotAssemblySeenUtcTicks, DateTime.UtcNow.Ticks, 0);

            var capturedByActiveSparkCommand = false;
            if (Volatile.Read(ref _sparkCaptureActive) && SparkService.IsSparkConsoleLine(message))
            {
                lock (_sparkCaptureLock)
                {
                    if (_sparkCaptureActive)
                    {
                        capturedByActiveSparkCommand = true;
                        var stripped = SparkService.StripLogPrefix(message);
                        if (!string.IsNullOrWhiteSpace(stripped))
                        {
                            if (_sparkCaptureLines.Count >= MaxSparkCaptureLines)
                            {
                                _sparkCaptureLines.RemoveAt(0);
                                if (_sparkCaptureScannedIndex > 0) _sparkCaptureScannedIndex--;
                            }
                            _sparkCaptureLines.Add(stripped);
                            _sparkCaptureLastLineUtcTicks = DateTime.UtcNow.Ticks;
                        }
                    }
                }
            }

            // Coalesce Spark URL and SimpleBackups UI updates onto _logTimer (zero per-line BeginInvoke storms).
            if (!capturedByActiveSparkCommand &&
                message.Contains("spark.lucko.me", StringComparison.OrdinalIgnoreCase) &&
                !IsPlayerChatLogLine(message) &&
                SparkService.TryExtractSparkUrl(message, out var sparkUrl))
            {
                Interlocked.Exchange(ref _pendingSparkUrl, sparkUrl);
            }

            if (message.Contains("simplebackups", StringComparison.OrdinalIgnoreCase) &&
                SimpleBackupsService.TryParseSimpleBackupsLogLine(message, out var sbEvt))
            {
                lock (_pendingSbLock) { _pendingSbEvent = sbEvt; }
            }
        }

        if (Interlocked.Increment(ref _pendingLogCount) > MaxPendingLogLines)
        {
            if (_pendingLog.TryDequeue(out _))
                Interlocked.Increment(ref _droppedLogLines);
            Interlocked.Decrement(ref _pendingLogCount);
        }
        _pendingLog.Enqueue($"[{DateTime.Now:HH:mm:ss}] {message}");
    }

    private void FlushLog()
    {
        var sparkUrl = Interlocked.Exchange(ref _pendingSparkUrl, null);
        if (sparkUrl is not null)
            OnSparkUrlCaptured(sparkUrl, "Profiler");

        SimpleBackupsLogEvent? sbEvt;
        lock (_pendingSbLock)
        {
            sbEvt = _pendingSbEvent;
            _pendingSbEvent = null;
        }
        if (sbEvt is not null)
        {
            if (_sbStatusLabel is not null && !_sbStatusLabel.IsDisposed)
            {
                _sbStatusLabel.Text = sbEvt.StatusText;
                _sbStatusLabel.ForeColor = sbEvt.IsError ? Danger : sbEvt.IsCompleted ? Good : Warning;
            }
            if (sbEvt.IsCompleted)
                RefreshSimpleBackupsInventory();
        }

        var dropped = Interlocked.Exchange(ref _droppedLogLines, 0);
        if (_pendingLog.IsEmpty && dropped == 0) return;

        var batch = new List<string>();
        if (dropped > 0)
            batch.Add($"[{DateTime.Now:HH:mm:ss}] [Manager] ({dropped} console lines dropped under heavy spam to cap memory)");
        while (_pendingLog.TryDequeue(out var line))
        {
            Interlocked.Decrement(ref _pendingLogCount);
            batch.Add(line);
        }
        foreach (var line in batch) _logLines.Enqueue(line);
        while (_logLines.Count > ConsoleLines) _logLines.Dequeue();
        if (_consoleBox is null || _consoleBox.IsDisposed) return;

        var nearBottom = _consoleBox.SelectionStart >= Math.Max(0, _consoleBox.TextLength - 8);
        // Track _consoleLineCount in O(1) instead of calling _consoleBox.Lines.Length (which allocates a full string[] every tick).
        if (batch.Count >= ConsoleLines || _consoleLineCount + batch.Count > ConsoleLines * 2)
        {
            RenderLog(scrollToEnd: nearBottom);
            return;
        }
        var text = new StringBuilder(batch.Count * 96);
        foreach (var line in batch) text.Append(line).Append(Environment.NewLine);
        var prevSelStart = _consoleBox.SelectionStart;
        var prevSelLen = _consoleBox.SelectionLength;
        _consoleBox.AppendText(text.ToString());
        _consoleLineCount += batch.Count;
        if (nearBottom)
        {
            _consoleBox.SelectionStart = _consoleBox.TextLength;
            _consoleBox.ScrollToCaret();
        }
        else
        {
            _consoleBox.SelectionStart = Math.Min(prevSelStart, _consoleBox.TextLength);
            _consoleBox.SelectionLength = Math.Min(prevSelLen, Math.Max(0, _consoleBox.TextLength - _consoleBox.SelectionStart));
        }
    }

    private void RenderLog(bool scrollToEnd = true)
    {
        if (_consoleBox is null || _consoleBox.IsDisposed) return;
        var text = new StringBuilder(_logLines.Count * 96);
        foreach (var line in _logLines) text.Append(line).Append(Environment.NewLine);
        _consoleBox.Text = text.ToString();
        _consoleLineCount = _logLines.Count;
        if (scrollToEnd)
        {
            _consoleBox.SelectionStart = _consoleBox.TextLength;
            _consoleBox.ScrollToCaret();
        }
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

    private void BuildServerPropertiesCard(FlowLayoutPanel stack)
    {
        var (propsCard, propsBody) = AddCard(
            stack,
            "IMPOSTAZIONI AVANZATE",
            "Editor completo e categorizzato di tutte le proprietà MC 26.4 di server.properties con descrizione in italiano (salvataggio atomico, preserva escaping Java come minecraft\\:normal).",
            560);
        propsCard.AccentBarColor = Accent;

        var toolbar = new BufferedFlowLayoutPanel
        {
            Width = 930,
            Height = 44,
            FlowDirection = FlowDirection.LeftToRight,
            WrapContents = false,
            BackColor = Surface,
            Margin = new Padding(0, 0, 0, 8)
        };
        var catLbl = MakeLabel("Categoria:", 9.25f, FontStyle.Bold, PrimaryText);
        catLbl.Margin = new Padding(0, 10, 8, 0);
        _propsCategoryBox = new ComboBox
        {
            DropDownStyle = ComboBoxStyle.DropDownList,
            Width = 260,
            BackColor = SurfaceRaised,
            ForeColor = PrimaryText,
            FlatStyle = FlatStyle.Flat,
            Font = OalgoFonts.Get("Segoe UI", 9.25f),
            Margin = new Padding(0, 6, 12, 0)
        };
        _propsCategoryBox.SelectedIndexChanged += (_, _) =>
        {
            if (!_suppressCategoryRender) RenderSelectedPropertiesCategory();
        };

        var savePropsBtn = MakeButton("Salva impostazioni", Accent);
        savePropsBtn.Margin = new Padding(0, 2, 8, 0);
        savePropsBtn.Click += (_, _) => SaveServerPropertiesEditor();

        var reloadPropsBtn = MakeButton("Ricarica", SurfaceRaised);
        reloadPropsBtn.Margin = new Padding(0, 2, 8, 0);
        reloadPropsBtn.Click += (_, _) =>
        {
            if (_propsDirty && ShowModalDialog(() => MessageBox.Show(this, "Ci sono modifiche non salvate a server.properties. Ricaricare e scartarle?", "Modifiche non salvate", MessageBoxButtons.YesNo, MessageBoxIcon.Question)) != DialogResult.Yes)
                return;
            ReloadServerPropertiesEditor();
        };

        var applyPerfBtn = MakeButton("Default chunk/IO", SurfaceRaised);
        applyPerfBtn.Margin = new Padding(0, 2, 12, 0);
        _pageToolTip.SetToolTip(applyPerfBtn, "Applica i parametri consigliati OalgoCraft: view-distance=12, simulation-distance=8, region-file-compression=lz4, sync-chunk-writes=false, network-compression-threshold=512, entity-broadcast-range-percentage=75.");
        applyPerfBtn.Click += (_, _) => ApplyRecommendedServerProperties();

        _propsStatusLabel = MakeLabel("", 8.75f, FontStyle.Regular, MutedText);
        _propsStatusLabel.AutoSize = true;
        _propsStatusLabel.Margin = new Padding(0, 10, 0, 0);

        toolbar.Controls.Add(catLbl);
        toolbar.Controls.Add(_propsCategoryBox);
        toolbar.Controls.Add(savePropsBtn);
        toolbar.Controls.Add(reloadPropsBtn);
        toolbar.Controls.Add(applyPerfBtn);
        toolbar.Controls.Add(_propsStatusLabel);
        propsBody.Controls.Add(toolbar);

        _propsListPanel = new BufferedPanel
        {
            Width = 930,
            Height = 408,
            BackColor = SurfaceRaised,
            AutoScroll = true,
            Padding = new Padding(10, 8, 10, 8),
            Margin = Padding.Empty
        };
        propsBody.Controls.Add(_propsListPanel);

        ReloadServerPropertiesEditor();
    }

    private void ReloadServerPropertiesEditor()
    {
        if (_propsListPanel is null || _propsCategoryBox is null) return;
        var serverDir = GetCurrentServerDirectory();
        var propsPath = Path.Combine(serverDir, "server.properties");
        _propsDirty = false;
        _propsDraft = File.Exists(propsPath)
            ? ServerFilesService.ReadProperties(serverDir)
            : new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

        var groups = ServerPropertiesSchema.BuildGroups(_propsDraft);
        var prevCategory = _propsCategoryBox.SelectedItem as string;
        _suppressCategoryRender = true;
        _propsCategoryBox.BeginUpdate();
        try
        {
            _propsCategoryBox.Items.Clear();
            foreach (var (category, defs) in groups)
                _propsCategoryBox.Items.Add($"{category} ({defs.Count})");
            _propsCategoryBox.Items.Add($"Tutte le categorie ({groups.Sum(g => g.Properties.Count)})");

            var selectIdx = 0;
            if (!string.IsNullOrEmpty(prevCategory))
            {
                var prefix = prevCategory.Contains(" (") ? prevCategory[..prevCategory.LastIndexOf(" (", StringComparison.Ordinal)] : prevCategory;
                for (var i = 0; i < _propsCategoryBox.Items.Count; i++)
                {
                    if (_propsCategoryBox.Items[i]?.ToString()?.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) == true)
                    {
                        selectIdx = i;
                        break;
                    }
                }
            }
            if (_propsCategoryBox.Items.Count > 0) _propsCategoryBox.SelectedIndex = selectIdx;
        }
        finally
        {
            _propsCategoryBox.EndUpdate();
            _suppressCategoryRender = false;
        }

        if (_propsStatusLabel is not null)
        {
            if (!File.Exists(propsPath))
            {
                _propsStatusLabel.Text = "server.properties non ancora generato (avvia il server una volta).";
                _propsStatusLabel.ForeColor = Warning;
            }
            else
            {
                _propsStatusLabel.Text = $"Caricate {_propsDraft.Count} proprietà.";
                _propsStatusLabel.ForeColor = MutedText;
            }
        }
        RenderSelectedPropertiesCategory();
    }

    private void RenderSelectedPropertiesCategory()
    {
        if (_propsListPanel is null || _propsCategoryBox is null) return;
        _propsListPanel.SuspendLayout();
        _propsListPanel.AutoScroll = false;
        try
        {
            ClearAndDisposeControls(_propsListPanel);
            _propsListPanel.AutoScrollPosition = Point.Empty;
            _propsListPanel.AutoScrollMinSize = Size.Empty;
            var serverDir = GetCurrentServerDirectory();
            var propsPath = Path.Combine(serverDir, "server.properties");
            if (!File.Exists(propsPath))
            {
                var emptyLbl = MakeLabel("server.properties non esiste ancora nella cartella del server. Avvia il server una volta per generarlo, poi premi Ricarica.", 9.25f, FontStyle.Regular, Warning);
                emptyLbl.AutoSize = true;
                emptyLbl.MaximumSize = new Size(880, 0);
                emptyLbl.Location = new Point(_propsListPanel.Padding.Left, _propsListPanel.Padding.Top + 4);
                _propsListPanel.Controls.Add(emptyLbl);
                return;
            }

            var groups = ServerPropertiesSchema.BuildGroups(_propsDraft);
            var selectedText = _propsCategoryBox.SelectedItem?.ToString() ?? "";
            var showAll = selectedText.StartsWith("Tutte le categorie", StringComparison.OrdinalIgnoreCase);

            var flow = new BufferedFlowLayoutPanel
            {
                FlowDirection = FlowDirection.TopDown,
                WrapContents = false,
                AutoSize = true,
                AutoSizeMode = AutoSizeMode.GrowAndShrink,
                BackColor = SurfaceRaised,
                Width = 886,
                Location = new Point(_propsListPanel.Padding.Left, _propsListPanel.Padding.Top),
                Margin = Padding.Empty,
                Padding = Padding.Empty
            };

            foreach (var (category, defs) in groups)
            {
                if (!showAll && !selectedText.StartsWith(category + " (", StringComparison.OrdinalIgnoreCase))
                    continue;

                var header = MakeLabel(category.ToUpperInvariant(), 8.5f, FontStyle.Bold, OalgoTheme.Tag);
                header.Margin = new Padding(0, flow.Controls.Count == 0 ? 0 : 10, 0, 4);
                flow.Controls.Add(header);

                foreach (var def in defs)
                {
                    flow.Controls.Add(CreatePropertyRow(def));
                }
            }
            _propsListPanel.Controls.Add(flow);
        }
        finally
        {
            _propsListPanel.AutoScroll = true;
            _propsListPanel.ResumeLayout(true);
            _propsListPanel.PerformLayout();
        }
    }

    private Control CreatePropertyRow(ServerPropertyDef def)
    {
        var row = new TableLayoutPanel
        {
            Width = 882,
            Height = 46,
            ColumnCount = 3,
            RowCount = 1,
            BackColor = SurfaceRaised,
            Margin = Padding.Empty,
            Padding = new Padding(2, 4, 2, 5)
        };
        row.Paint += (_, e) =>
        {
            using var pen = new Pen(OalgoTheme.Rule, 1f);
            e.Graphics.DrawLine(pen, 0, row.Height - 1, row.Width, row.Height - 1);
        };
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 250));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 280));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        row.RowStyles.Add(new RowStyle(SizeType.Percent, 100));

        var keyLabel = new Label
        {
            Text = def.Key,
            Font = OalgoFonts.Get("Segoe UI", 8.75f, FontStyle.Bold),
            ForeColor = PrimaryText,
            BackColor = Color.Transparent,
            AutoSize = false,
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft,
            Margin = new Padding(2, 0, 8, 0)
        };
        row.Controls.Add(keyLabel, 0, 0);

        var currentVal = _propsDraft.TryGetValue(def.Key, out var live) ? live : def.DefaultValue;

        void MarkDirty(string newVal)
        {
            _propsDraft[def.Key] = newVal;
            if (!_propsDirty)
            {
                _propsDirty = true;
                if (_propsStatusLabel is not null)
                {
                    _propsStatusLabel.Text = "Modifiche non salvate — premi 'Salva impostazioni'.";
                    _propsStatusLabel.ForeColor = Warning;
                }
            }
        }

        switch (def.Kind)
        {
            case ServerPropertyKind.Bool:
            {
                var chk = new CheckBox
                {
                    Text = string.Equals(currentVal, "true", StringComparison.OrdinalIgnoreCase) ? "true" : "false",
                    Checked = string.Equals(currentVal, "true", StringComparison.OrdinalIgnoreCase),
                    AutoSize = true,
                    ForeColor = PrimaryText,
                    BackColor = SurfaceRaised,
                    Font = OalgoFonts.Get("Segoe UI", 9f),
                    Anchor = AnchorStyles.Left,
                    Margin = new Padding(0, 7, 0, 0)
                };
                chk.CheckedChanged += (_, _) =>
                {
                    var v = chk.Checked ? "true" : "false";
                    chk.Text = v;
                    MarkDirty(v);
                };
                row.Controls.Add(chk, 1, 0);
                break;
            }
            case ServerPropertyKind.Enum when def.EnumOptions is { Length: > 0 }:
            {
                var cmb = new ComboBox
                {
                    DropDownStyle = ComboBoxStyle.DropDownList,
                    Width = 240,
                    BackColor = Surface,
                    ForeColor = PrimaryText,
                    FlatStyle = FlatStyle.Flat,
                    Font = OalgoFonts.Get("Segoe UI", 9f),
                    Anchor = AnchorStyles.Left,
                    Margin = new Padding(0, 5, 0, 0)
                };
                foreach (var opt in def.EnumOptions) cmb.Items.Add(opt);
                var matched = Array.FindIndex(def.EnumOptions, o => o.Equals(currentVal, StringComparison.OrdinalIgnoreCase));
                if (matched >= 0) cmb.SelectedIndex = matched;
                else if (!string.IsNullOrWhiteSpace(currentVal))
                {
                    cmb.Items.Add(currentVal);
                    cmb.SelectedIndex = cmb.Items.Count - 1;
                }
                else cmb.SelectedIndex = 0;
                cmb.SelectedIndexChanged += (_, _) =>
                {
                    if (cmb.SelectedItem is string s) MarkDirty(s);
                };
                cmb.MouseWheel += (_, e) =>
                {
                    if (!cmb.Focused && e is HandledMouseEventArgs hme) hme.Handled = true;
                };
                row.Controls.Add(cmb, 1, 0);
                break;
            }
            case ServerPropertyKind.Int:
            {
                var parsed = int.TryParse(currentVal, NumberStyles.Integer, CultureInfo.InvariantCulture, out var iv)
                    ? iv
                    : (int.TryParse(def.DefaultValue, NumberStyles.Integer, CultureInfo.InvariantCulture, out var dv) ? dv : 0);
                var clamped = Math.Clamp(parsed, def.MinValue, def.MaxValue);
                var num = new NumericUpDown
                {
                    Minimum = def.MinValue,
                    Maximum = def.MaxValue,
                    Value = clamped,
                    Width = 170,
                    BackColor = Surface,
                    ForeColor = PrimaryText,
                    BorderStyle = BorderStyle.FixedSingle,
                    Font = OalgoFonts.Get("Segoe UI", 9f),
                    Anchor = AnchorStyles.Left,
                    Margin = new Padding(0, 5, 0, 0)
                };
                num.ValueChanged += (_, _) => MarkDirty(((int)num.Value).ToString(CultureInfo.InvariantCulture));
                num.MouseWheel += (_, e) =>
                {
                    if (!num.Focused && e is HandledMouseEventArgs hme) hme.Handled = true;
                };
                row.Controls.Add(num, 1, 0);
                break;
            }
            case ServerPropertyKind.Secret:
            {
                var secretPanel = new Panel
                {
                    Size = new Size(270, 28),
                    BackColor = SurfaceRaised,
                    Anchor = AnchorStyles.Left,
                    Margin = new Padding(0, 4, 0, 0),
                    Padding = Padding.Empty
                };
                var tb = MakeTextBox(currentVal);
                tb.Location = new Point(0, 1);
                tb.Size = new Size(176, 26);
                tb.BackColor = Surface;
                tb.UseSystemPasswordChar = true;
                tb.TextChanged += (_, _) => MarkDirty(tb.Text);

                var revealBtn = new Button
                {
                    Text = "Mostra",
                    Location = new Point(182, 1),
                    Size = new Size(88, 26),
                    FlatStyle = FlatStyle.Flat,
                    Padding = Padding.Empty,
                    TextAlign = ContentAlignment.MiddleCenter,
                    BackColor = Surface,
                    ForeColor = PrimaryText,
                    Font = OalgoFonts.Get("Segoe UI", 8.5f, FontStyle.Bold),
                    Cursor = Cursors.Hand,
                    UseVisualStyleBackColor = false
                };
                revealBtn.FlatAppearance.BorderColor = OalgoTheme.EdgeSubtle;
                revealBtn.FlatAppearance.BorderSize = 1;
                revealBtn.Click += (_, _) =>
                {
                    tb.UseSystemPasswordChar = !tb.UseSystemPasswordChar;
                    revealBtn.Text = tb.UseSystemPasswordChar ? "Mostra" : "Nascondi";
                };
                secretPanel.Controls.Add(tb);
                secretPanel.Controls.Add(revealBtn);
                row.Controls.Add(secretPanel, 1, 0);
                break;
            }
            default:
            {
                var tb = MakeTextBox(currentVal);
                tb.Size = new Size(264, 26);
                tb.BackColor = Surface;
                tb.Anchor = AnchorStyles.Left;
                tb.Margin = new Padding(0, 5, 0, 0);
                tb.TextChanged += (_, _) => MarkDirty(tb.Text);
                row.Controls.Add(tb, 1, 0);
                break;
            }
        }

        var descText = string.IsNullOrWhiteSpace(def.Description)
            ? ServerPropertiesSchema.ExtraPropertyDescription
            : def.Description;
        var descLabel = new Label
        {
            Text = descText,
            Font = OalgoFonts.Get("Segoe UI", 8.25f, FontStyle.Regular),
            ForeColor = MutedText,
            BackColor = Color.Transparent,
            AutoSize = false,
            Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft,
            Margin = new Padding(8, 0, 4, 0)
        };
        _pageToolTip.SetToolTip(descLabel, descText);
        _pageToolTip.SetToolTip(keyLabel, descText);
        row.Controls.Add(descLabel, 2, 0);

        return row;
    }

    private void SaveServerPropertiesEditor()
    {
        try
        {
            var serverDir = GetCurrentServerDirectory();
            ServerFilesService.UpdateProperties(serverDir, _propsDraft);
            _propsDirty = false;
            if (_propsStatusLabel is not null)
            {
                _propsStatusLabel.Text = $"Salvato ({_propsDraft.Count} proprietà) alle {DateTime.Now:HH:mm:ss}. Riavvia il server per applicare.";
                _propsStatusLabel.ForeColor = Good;
            }
            AppendLog($"[server.properties] Salvate {_propsDraft.Count} proprietà in {Path.Combine(serverDir, "server.properties")}.");
        }
        catch (Exception ex)
        {
            ShowError(ex.Message);
        }
    }

    private void SaveWorldSeed()
    {
        try
        {
            var serverDir = GetCurrentServerDirectory();
            var seed = (_seedBox?.Text ?? "").Trim();
            ServerFilesService.UpdateProperties(serverDir, new Dictionary<string, string> { ["level-seed"] = seed });
            if (_seedStatusLabel is not null)
            {
                _seedStatusLabel.Text = string.IsNullOrEmpty(seed)
                    ? "Seed salvato: casuale (vuoto). Si applica alla generazione di un nuovo mondo."
                    : $"Seed salvato: {seed}. Si applica alla generazione di un nuovo mondo.";
                _seedStatusLabel.ForeColor = Good;
            }
            AppendLog(string.IsNullOrEmpty(seed)
                ? "[SEED] level-seed svuotato (casuale) in server.properties."
                : $"[SEED] level-seed impostato a '{seed}' in server.properties.");
        }
        catch (Exception ex)
        {
            ShowError(ex.Message);
        }
    }

    private void UpdateSidebarServerMetrics(bool busy, LiveServerMetrics liveMetrics, ServerResources server, HostSnapshot host, WorldgenIntegrationStatus? integration)
    {
        if (_sidebarMetrics is null || _sidebarMetrics.IsDisposed) return;

        var text = DrakeHardwareInfo.FormatSidebarMetricsText(busy, liveMetrics, server, host, integration);
        if (!busy)
        {
            SetLabel(_sidebarMetrics, text, MutedText);
            if (_sidebarMetricsCard is not null && _sidebarMetricsCard.AccentBarColor != MutedText)
            {
                _sidebarMetricsCard.AccentBarColor = MutedText;
                _sidebarMetricsCard.Invalidate();
            }
            return;
        }

        Color accent = Good;
        if (liveMetrics.Tps is { } tps && liveMetrics.Mspt is { } mspt)
            accent = (tps >= 19.0 && mspt < 35.0) ? Good : (tps >= 15.0 && mspt < 50.0) ? Warning : Danger;
        else if (integration?.ObservedTps is null)
            accent = Warning;

        SetLabel(_sidebarMetrics, text, PrimaryText);
        if (_sidebarMetricsCard is not null && _sidebarMetricsCard.AccentBarColor != accent)
        {
            _sidebarMetricsCard.AccentBarColor = accent;
            _sidebarMetricsCard.Invalidate();
        }
    }

    private void ApplyRecommendedServerProperties()
    {
        var serverDir = GetCurrentServerDirectory();
        var summary = string.Join("\n", ServerFilesService.RecommendedPerformanceProperties.Select(kv => $"  • {kv.Key} = {kv.Value}"));
        var answer = ShowModalDialog(() => MessageBox.Show(
            this,
            $"Applicare i default chunk/IO consigliati OalgoCraft a server.properties?\n\n{summary}\n\nTutte le altre proprietà (motd, seed, porte, whitelist) restano invariate.",
            "Applica default prestazioni",
            MessageBoxButtons.YesNo,
            MessageBoxIcon.Question));
        if (answer != DialogResult.Yes) return;
        try
        {
            ServerFilesService.ApplyRecommendedPerformanceProperties(serverDir);
            ReloadServerPropertiesEditor();
            if (_propsStatusLabel is not null)
            {
                _propsStatusLabel.Text = "Default chunk/IO OalgoCraft applicati! Riavvia il server per attivare.";
                _propsStatusLabel.ForeColor = Good;
            }
            AppendLog("[server.properties] Applicati default chunk/IO consigliati (lz4, sync-chunk-writes=false, net-threshold=512, entity-range=75%).");
        }
        catch (Exception ex) { ShowError(ex.Message); }
    }

    private void SaveCurrentSettings(bool includeWatchdogs = true)
    {
        var dirty = false;
        if (_serverPathBox is not null)
        {
            var nextDir = _serverPathBox.Text.Trim();
            if (!string.Equals(_settings.ServerDirectory, nextDir, StringComparison.Ordinal)) { _settings.ServerDirectory = nextDir; dirty = true; }
        }
        if (_javaPathBox is not null && !string.IsNullOrWhiteSpace(_javaPathBox.Text))
        {
            var nextJava = _javaPathBox.Text.Trim();
            if (!string.Equals(_settings.JavaPath, nextJava, StringComparison.Ordinal)) { _settings.JavaPath = nextJava; dirty = true; }
        }
        if (_heapBox is not null)
        {
            var nextHeap = (int)_heapBox.Value;
            if (_settings.HeapGigabytes != nextHeap) { _settings.HeapGigabytes = nextHeap; dirty = true; }
        }
        if (_webEnabledCheck is not null && _settings.WebPanelEnabled != _webEnabledCheck.Checked)
        {
            _settings.WebPanelEnabled = _webEnabledCheck.Checked;
            dirty = true;
        }
        if (_webRequirePwCheck is not null && _settings.WebPanelRequirePassword != _webRequirePwCheck.Checked)
        {
            _settings.WebPanelRequirePassword = _webRequirePwCheck.Checked;
            dirty = true;
        }
        if (_webReadOnlyCheck is not null && _settings.WebPanelReadOnly != _webReadOnlyCheck.Checked)
        {
            _settings.WebPanelReadOnly = _webReadOnlyCheck.Checked;
            dirty = true;
        }
        if (_webBindCombo is not null)
        {
            var nextBind = _webBindCombo.SelectedIndex switch
            {
                1 => AppSettings.WebPanelBindLan,
                2 => AppSettings.WebPanelBindTailscale,
                _ => AppSettings.DefaultWebPanelBindAddress
            };
            if (!string.Equals(_settings.WebPanelBindAddress, nextBind, StringComparison.Ordinal)) { _settings.WebPanelBindAddress = nextBind; dirty = true; }
        }
        if (_webPortBox is not null)
        {
            var nextPort = (int)_webPortBox.Value;
            if (_settings.WebPanelPort != nextPort) { _settings.WebPanelPort = nextPort; dirty = true; }
        }
        if (_webTokenBox is not null)
        {
            var nextToken = _webTokenBox.Text.Trim();
            if (!string.Equals(_settings.WebPanelAccessToken, nextToken, StringComparison.Ordinal)) { _settings.WebPanelAccessToken = nextToken; dirty = true; }
        }
        if (includeWatchdogs)
        {
            if (_wdEnabledCheck is not null && _settings.WatchdogEnabled != _wdEnabledCheck.Checked) { _settings.WatchdogEnabled = _wdEnabledCheck.Checked; dirty = true; }
            if (_wdAutoRestartCheck is not null && _settings.WatchdogAutoRestartOnCrash != _wdAutoRestartCheck.Checked) { _settings.WatchdogAutoRestartOnCrash = _wdAutoRestartCheck.Checked; dirty = true; }
            if (_wdFreezeTimeoutBox is not null && _settings.WatchdogFreezeTimeoutSeconds != (int)_wdFreezeTimeoutBox.Value) { _settings.WatchdogFreezeTimeoutSeconds = (int)_wdFreezeTimeoutBox.Value; dirty = true; }
            if (_wdRestartMinutesBox is not null && _settings.WatchdogScheduledRestartMinutes != (int)_wdRestartMinutesBox.Value)
            {
                _settings.WatchdogScheduledRestartMinutes = (int)_wdRestartMinutesBox.Value;
                _watchdog.UpdateScheduledRestartMinutes(_settings.WatchdogScheduledRestartMinutes, _server.IsRunning);
                dirty = true;
            }
            if (_wdMsg300Box is not null && _settings.WatchdogMsg300s != _wdMsg300Box.Text) { _settings.WatchdogMsg300s = _wdMsg300Box.Text; dirty = true; }
            if (_wdMsg60Box is not null && _settings.WatchdogMsg60s != _wdMsg60Box.Text) { _settings.WatchdogMsg60s = _wdMsg60Box.Text; dirty = true; }
            if (_wdMsg30Box is not null && _settings.WatchdogMsg30s != _wdMsg30Box.Text) { _settings.WatchdogMsg30s = _wdMsg30Box.Text; dirty = true; }
            if (_wdMsg10Box is not null && _settings.WatchdogMsg10s != _wdMsg10Box.Text) { _settings.WatchdogMsg10s = _wdMsg10Box.Text; dirty = true; }
            if (_wdMsg0Box is not null && _settings.WatchdogMsg0s != _wdMsg0Box.Text) { _settings.WatchdogMsg0s = _wdMsg0Box.Text; dirty = true; }
            if (_wdDrakeEnabledCheck is not null && _settings.WatchdogDrakeEnabled != _wdDrakeEnabledCheck.Checked) { _settings.WatchdogDrakeEnabled = _wdDrakeEnabledCheck.Checked; dirty = true; }
            if (_wdDrakeWarningsCheck is not null && _settings.WatchdogDrakeRconWarnings != _wdDrakeWarningsCheck.Checked) { _settings.WatchdogDrakeRconWarnings = _wdDrakeWarningsCheck.Checked; dirty = true; }
            if (_wdDrakeAutostartCheck is not null && _settings.WatchdogDrakeWindowsAutostart != _wdDrakeAutostartCheck.Checked) { _settings.WatchdogDrakeWindowsAutostart = _wdDrakeAutostartCheck.Checked; dirty = true; }
            if (_wdDrakeRestartMinutesBox is not null && _settings.WatchdogDrakeRestartMinutes != (int)_wdDrakeRestartMinutesBox.Value)
            {
                _settings.WatchdogDrakeRestartMinutes = (int)_wdDrakeRestartMinutesBox.Value;
                _drakeWatchdog.UpdateSchedule(_settings.WatchdogDrakeEnabled, _settings.WatchdogDrakeRestartMinutes);
                dirty = true;
            }
            if (_wdDrakeMsg300Box is not null && _settings.WatchdogDrakeMsg300s != _wdDrakeMsg300Box.Text) { _settings.WatchdogDrakeMsg300s = _wdDrakeMsg300Box.Text; dirty = true; }
            if (_wdDrakeMsg60Box is not null && _settings.WatchdogDrakeMsg60s != _wdDrakeMsg60Box.Text) { _settings.WatchdogDrakeMsg60s = _wdDrakeMsg60Box.Text; dirty = true; }
            if (_wdDrakeMsg30Box is not null && _settings.WatchdogDrakeMsg30s != _wdDrakeMsg30Box.Text) { _settings.WatchdogDrakeMsg30s = _wdDrakeMsg30Box.Text; dirty = true; }
            if (_wdDrakeMsg10Box is not null && _settings.WatchdogDrakeMsg10s != _wdDrakeMsg10Box.Text) { _settings.WatchdogDrakeMsg10s = _wdDrakeMsg10Box.Text; dirty = true; }
            if (_wdDrakeMsg0Box is not null && _settings.WatchdogDrakeMsg0s != _wdDrakeMsg0Box.Text) { _settings.WatchdogDrakeMsg0s = _wdDrakeMsg0Box.Text; dirty = true; }
        }
        if (dirty) SettingsStore.Save(_settings);
    }

    private void MainForm_FormClosing(object? sender, FormClosingEventArgs e)
    {
        if (_packOperationInProgress)
        {
            var packAnswer = ShowModalDialog(() => MessageBox.Show(this, "An OalgoCraft install/update is still in progress. Closing now may interrupt it.\n\nClose anyway?", "Install in progress", MessageBoxButtons.YesNo, MessageBoxIcon.Warning));
            if (packAnswer != DialogResult.Yes) { e.Cancel = true; return; }
        }
        if (_server.IsRunning)
        {
            var answer = ShowModalDialog(() => MessageBox.Show(this, "The Minecraft server is still running.\n\nYes: send a graceful stop and keep this window open until it exits.\nNo: close the manager and leave the server running.\nCancel: keep the manager open.", "Server is running", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Warning));
            if (answer == DialogResult.Cancel) { e.Cancel = true; return; }
            if (answer == DialogResult.Yes)
            {
                e.Cancel = true;
                _closeAfterStop = true;
                _restartAfterExit = false;
                _watchdogAutoRestart = false;
                CancelPendingRestartDelay();
                StopServer();
                return;
            }
            _leavingServerRunning = true;
        }
        _timer.Stop();
        _watchdogTimer.Stop();
        _logTimer.Stop();
        CancelPendingRestartDelay();
        try { _closingCts.Cancel(); } catch { }
        SaveCurrentSettings(includeWatchdogs: false);
        _hostMonitor.Dispose();
        _toolTip.Dispose();
        _pageToolTip.Dispose();
        if (_leavingServerRunning) _server.Detach();
        else _server.Dispose();
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        try { _timer.Dispose(); } catch { }
        try { _watchdogTimer.Dispose(); } catch { }
        try { _logTimer.Dispose(); } catch { }
        try { _closingCts.Dispose(); } catch { }
        try { _sparkWebView?.Dispose(); } catch { }
        _sparkWebView = null;
        try { _sparkCommandGate.Dispose(); } catch { }
        try { _webServer.Dispose(); } catch { }
        OalgoFonts.DisposeAll();
        base.OnFormClosed(e);
    }

    private void ConfigureWebControlServer()
    {
        SyncWebStatusCache();
        _webServer.StatusProvider = () =>
        {
            var metrics = _latestMetrics;
            var running = _server.IsRunning;
            var ext = _cachedExternalActive;
            var state = running ? "Online" : (ext ? "Attivo (esterno)" : "Offline");
            var players = metrics.Players?.Count > 0 ? metrics.Players.Select(p => p.Name).ToArray() : Array.Empty<string>();
            return new WebPanelStatusSnapshot(
                running,
                ext,
                state,
                _cachedWebServerDir,
                _cachedWebHeapGb,
                metrics.OnlinePlayers,
                metrics.MaxPlayers,
                metrics.Tps,
                metrics.Mspt,
                _latestCpuSummary,
                _latestRamSummary,
                _latestGpuSummary,
                _latestInfoPcSummary,
                players,
                CpuTemp: _latestCpuTemp,
                GpuTemp: _latestGpuTemp,
                GpuMemory: _latestGpuMemory,
                HardwareSummary: _latestHardwareSummary,
                WatchdogOalgoState: _latestWdOalgoState,
                WatchdogOalgoDetail: _latestWdOalgoDetail,
                ScheduledRestartMinutes: _cachedWebScheduledRestartMin,
                WatchdogDrakeState: _latestWdDrakeState,
                WatchdogDrakeDetail: _latestWdDrakeDetail,
                WatchdogDrakeMinutes: _cachedWebDrakeRestartMin,
                CudaSummary: _latestCudaSummary,
                JavaPath: _cachedWebJavaPath,
                EulaAccepted: _cachedEulaAccepted);
        };

        _webServer.DetailsProvider = () => GetCachedWebDetailsSnapshot(_cachedWebServerDir);

        _webServer.ActionHandler = action =>
        {
            var tcs = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
            SafeBeginInvoke(() =>
            {
                _ = HandleWebActionOnUiAsync(action, tcs);
            });
            return tcs.Task;
        };

        _webServer.CommandHandler = command =>
        {
            var tcs = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
            SafeBeginInvoke(() =>
            {
                _ = HandleWebCommandOnUiAsync(command, tcs);
            });
            return tcs.Task;
        };
    }

    private async Task HandleWebActionOnUiAsync(string action, TaskCompletionSource<string> tcs)
    {
        try
        {
            switch (action)
            {
                case "start":
                    await StartServerAsync();
                    tcs.TrySetResult("Avvio server richiesto.");
                    break;
                case "stop":
                    StopServer();
                    tcs.TrySetResult("Arresto server inviato.");
                    break;
                case "restart":
                    RestartServer();
                    tcs.TrySetResult("Riavvio server richiesto.");
                    break;
                case "save":
                    var reply = await SendServerCommandWithReplyAsync("save-all");
                    tcs.TrySetResult(reply);
                    break;
                case "kill":
                    _server.ForceStop();
                    tcs.TrySetResult("Arresto forzato inviato.");
                    break;
                case "spark_start":
                    tcs.TrySetResult(await SendServerCommandWithReplyAsync("spark profiler start --thread * --only-ticks-over 50"));
                    break;
                case "spark_stop":
                    tcs.TrySetResult(await SendServerCommandWithReplyAsync("spark profiler stop"));
                    break;
                case "spark_tps":
                    tcs.TrySetResult(await SendServerCommandWithReplyAsync("spark tps"));
                    break;
                case "spark_health":
                    tcs.TrySetResult(await SendServerCommandWithReplyAsync("spark health"));
                    break;
                case "spark_gc":
                    tcs.TrySetResult(await SendServerCommandWithReplyAsync("spark gc"));
                    break;
                case "spark_heap":
                    tcs.TrySetResult(await SendServerCommandWithReplyAsync("spark heapsummary"));
                    break;
                default:
                    tcs.TrySetException(new InvalidOperationException($"Azione non supportata: {action}"));
                    break;
            }
        }
        catch (Exception ex)
        {
            tcs.TrySetException(ex);
        }
    }

    private WebPanelDetailsSnapshot GetCachedWebDetailsSnapshot(string serverDir)
    {
        var now = DateTime.UtcNow;
        lock (_webDetailsCacheLock)
        {
            if (_cachedWebDetails is not null &&
                string.Equals(_cachedWebDetailsDir, serverDir, StringComparison.OrdinalIgnoreCase) &&
                now < _cachedWebDetailsExpiresUtc)
            {
                return _cachedWebDetails;
            }
        }
        var fresh = BuildWebDetailsSnapshot(serverDir);
        lock (_webDetailsCacheLock)
        {
            _cachedWebDetailsDir = serverDir;
            _cachedWebDetails = fresh;
            _cachedWebDetailsExpiresUtc = DateTime.UtcNow.AddSeconds(3);
        }
        return fresh;
    }

    private static WebPanelDetailsSnapshot BuildWebDetailsSnapshot(string serverDir)
    {
        var props = ServerFilesService.ReadProperties(serverDir);
        props.TryGetValue("level-name", out var activeWorld);
        props.TryGetValue("level-seed", out var levelSeed);
        IReadOnlyList<string> worlds = Array.Empty<string>();
        IReadOnlyList<string> mods = Array.Empty<string>();
        try { worlds = ServerFilesService.ListWorlds(serverDir); } catch { }
        try { mods = ServerFilesService.ListMods(serverDir); } catch { }

        static IReadOnlyList<string> ReadJsonNames(string path)
        {
            try
            {
                if (!File.Exists(path)) return Array.Empty<string>();
                using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
                using var doc = System.Text.Json.JsonDocument.Parse(fs);
                if (doc.RootElement.ValueKind != System.Text.Json.JsonValueKind.Array) return Array.Empty<string>();
                var list = new List<string>();
                foreach (var el in doc.RootElement.EnumerateArray())
                {
                    if (el.TryGetProperty("name", out var n) && n.ValueKind == System.Text.Json.JsonValueKind.String)
                    {
                        var val = n.GetString();
                        if (!string.IsNullOrWhiteSpace(val)) list.Add(val);
                    }
                }
                return list;
            }
            catch { return Array.Empty<string>(); }
        }

        return new WebPanelDetailsSnapshot(
            activeWorld,
            levelSeed,
            worlds,
            mods,
            ReadJsonNames(Path.Combine(serverDir, "ops.json")),
            ReadJsonNames(Path.Combine(serverDir, "whitelist.json")),
            ReadJsonNames(Path.Combine(serverDir, "banned-players.json")));
    }

    private async Task HandleWebCommandOnUiAsync(string command, TaskCompletionSource<string> tcs)
    {
        try
        {
            var reply = await SendServerCommandWithReplyAsync(command);
            tcs.TrySetResult(reply);
        }
        catch (Exception ex)
        {
            tcs.TrySetException(ex);
        }
    }

    private void ApplyWebPanelSettings(bool showErrors, bool fromUiControls = false)
    {
        if (fromUiControls)
        {
            if (_webEnabledCheck is not null) _settings.WebPanelEnabled = _webEnabledCheck.Checked;
            if (_webRequirePwCheck is not null) _settings.WebPanelRequirePassword = _webRequirePwCheck.Checked;
            if (_webReadOnlyCheck is not null) _settings.WebPanelReadOnly = _webReadOnlyCheck.Checked;
            if (_webBindCombo is not null)
            {
                _settings.WebPanelBindAddress = _webBindCombo.SelectedIndex switch
                {
                    1 => AppSettings.WebPanelBindLan,
                    2 => AppSettings.WebPanelBindTailscale,
                    _ => AppSettings.DefaultWebPanelBindAddress
                };
            }
            if (_webPortBox is not null) _settings.WebPanelPort = (int)_webPortBox.Value;
            if (_webTokenBox is not null) _settings.WebPanelAccessToken = _webTokenBox.Text.Trim();

            if (_settings.WebPanelEnabled &&
                _settings.WebPanelRequirePassword &&
                (_settings.WebPanelBindAddress == AppSettings.WebPanelBindLan || _settings.WebPanelBindAddress == AppSettings.WebPanelBindTailscale) &&
                string.IsNullOrWhiteSpace(_settings.WebPanelAccessToken))
            {
                _settings.WebPanelAccessToken = WebControlServerService.GenerateSecureToken();
                if (_webTokenBox is not null) _webTokenBox.Text = _settings.WebPanelAccessToken;
            }

            SettingsStore.Save(_settings);
        }

        try
        {
            _webServer.ApplySettings(
                _settings.WebPanelEnabled,
                _settings.WebPanelBindAddress,
                _settings.WebPanelPort,
                _settings.WebPanelAccessToken,
                _settings.WebPanelRequirePassword,
                _settings.WebPanelReadOnly);

            UpdateWebStatusLabel();
            if (_webServer.IsRunning)
            {
                var urls = _webServer.GetCachedReachableUrls();
                AppendLog($"[Web Panel] Attivo su {_webServer.ActiveBoundIpDisplay}:{_webServer.ActivePort} ({string.Join(" · ", urls)})");
            }
            else if (fromUiControls)
            {
                AppendLog("[Web Panel] Server web disabilitato.");
            }
        }
        catch (Exception ex)
        {
            UpdateWebStatusLabel($"Errore avvio server web: {ex.Message}", isError: true);
            AppendLog($"[Web Panel] Errore: {ex.Message}");
            if (showErrors) ShowError($"Impossibile avviare il server web:\n{ex.Message}");
        }
    }

    private void UpdateWebStatusLabel(string? customMessage = null, bool isError = false)
    {
        if (_webStatusLabel is null || _webStatusLabel.IsDisposed) return;
        if (!string.IsNullOrWhiteSpace(customMessage))
        {
            _webStatusLabel.Text = customMessage;
            _webStatusLabel.ForeColor = isError ? Danger : Good;
            return;
        }
        if (_webServer.IsRunning)
        {
            var mode = _webServer.IsReadOnly ? "Sola lettura" : "Controllo completo";
            var pw = _webServer.RequirePassword && !string.IsNullOrWhiteSpace(_settings.WebPanelAccessToken) ? "Password attiva" : "Senza password";
            var bindNote = _webServer.ActiveBindAddress == AppSettings.WebPanelBindTailscale ? " (Solo Tailscale)" : "";
            var ts = WebControlServerService.GetCachedTailscaleInfo();
            var tsNote = ts.IsConnected && !string.IsNullOrWhiteSpace(ts.Ipv4) && _webServer.ActiveBindAddress == AppSettings.WebPanelBindLan
                ? " · Tailscale attivo"
                : "";
            SetLabel(_webStatusLabel, $"ATTIVO su {_webServer.ActiveBoundIpDisplay}:{_webServer.ActivePort}{bindNote} · {mode} · {pw}{tsNote}", Good);
            if (_webUrlsLabel is not null && !_webUrlsLabel.IsDisposed)
            {
                var urls = _webServer.GetCachedReachableUrls();
                SetLabel(_webUrlsLabel, urls.Count > 0 ? "URL raggiungibili: " + string.Join("  ·  ", urls) : "", MutedText);
            }
            WebControlServerService.TryScheduleTailscaleRefresh(_ => SafeBeginInvoke(() => UpdateWebStatusLabel()));
        }
        else
        {
            var ts = WebControlServerService.GetCachedTailscaleInfo();
            SetLabel(_webStatusLabel, "SPENTO — spunta 'Abilita server web integrato' e clicca 'Salva & Applica'.", MutedText);
            SetLabel(_webUrlsLabel,
                ts.IsConnected && !string.IsNullOrWhiteSpace(ts.Ipv4)
                    ? $"Tailscale rilevato: {ts.Ipv4}" + (string.IsNullOrWhiteSpace(ts.MagicDnsName) ? "" : $" ({ts.MagicDnsName})")
                    : "Tailscale non rilevato o disconnesso.",
                MutedText);
            WebControlServerService.TryScheduleTailscaleRefresh(_ => SafeBeginInvoke(() => UpdateWebStatusLabel()));
        }
    }

    private static void OpenUrl(string url)
    {
        if (!IsAllowedHttpUrl(url)) return;
        try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); }
        catch { }
    }

    private void ShowError(string message) => ShowModalDialog(() => MessageBox.Show(this, message, "OalgoCraft Server", MessageBoxButtons.OK, MessageBoxIcon.Warning));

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
        var selected = (e.State & DrawItemState.Selected) != 0;
        var bg = selected ? OalgoTheme.FaceHi : (e.Index % 2 == 0 ? OalgoTheme.Tile : OalgoTheme.Slot);
        using var bgBrush = new SolidBrush(bg);
        e.Graphics.FillRectangle(bgBrush, e.Bounds);

        var text = list.Items[e.Index]?.ToString() ?? "";
        var textColor = selected ? OalgoTheme.Ink : OalgoTheme.Ink2;
        var textRect = new Rectangle(e.Bounds.X + 12, e.Bounds.Y, e.Bounds.Width - 24, e.Bounds.Height);
        TextRenderer.DrawText(e.Graphics, text, e.Font ?? list.Font, textRect, textColor, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
    }

    private static Label MakeLabel(string text, float size, FontStyle style, Color color) => new()
    {
        Text = text,
        AutoSize = true,
        UseMnemonic = false,
        BackColor = Color.Transparent,
        ForeColor = color,
        Font = OalgoFonts.Get("Segoe UI", size, style, GraphicsUnit.Point)
    };

    private static TextBox MakeTextBox(string text) => new()
    {
        Text = text,
        BorderStyle = BorderStyle.FixedSingle,
        BackColor = OalgoTheme.Slot,
        ForeColor = OalgoTheme.Ink,
        Font = OalgoFonts.Get("Segoe UI", 9.5f),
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
        Font = OalgoFonts.Get("Cascadia Mono", 8.75f),
        DetectUrls = true,
        WordWrap = false
    };

    private static void ApplyButtonTone(OalgoButton button, Color backColor)
    {
        var isAccent = backColor == Accent;
        var isGood = backColor == Good;
        var isDanger = backColor == Danger;
        var isWarning = backColor == Warning;
        button.FillColor = isGood ? Color.FromArgb(32, 62, 41)
            : isDanger ? Color.FromArgb(68, 30, 28)
            : isWarning ? Color.FromArgb(66, 52, 24)
            : isAccent ? Color.FromArgb(58, 41, 27)
            : OalgoTheme.Face;
        button.HoverFillColor = isGood ? Color.FromArgb(44, 86, 56)
            : isDanger ? Color.FromArgb(95, 42, 38)
            : isWarning ? Color.FromArgb(92, 72, 32)
            : OalgoTheme.FaceHi;
        button.BorderColor = isGood ? OalgoTheme.Good
            : isDanger ? OalgoTheme.Danger
            : isWarning ? OalgoTheme.Warning
            : isAccent ? OalgoTheme.EdgeHi
            : OalgoTheme.Edge;
        button.TopLineColor = isGood ? Color.FromArgb(182, 232, 156)
            : isDanger ? Color.FromArgb(245, 174, 158)
            : isWarning ? OalgoTheme.Warning
            : isAccent ? OalgoTheme.InsetLineHi
            : OalgoTheme.InsetLine;
        button.Invalidate();
    }

    private static OalgoButton MakeButton(string text, Color backColor)
    {
        var btn = new OalgoButton
        {
            Text = text,
            AutoSize = true,
            MinimumSize = new Size(112, 38),
            Height = 38,
            HoverBorderColor = OalgoTheme.EdgeHi,
            HoverTopLineColor = OalgoTheme.InsetLineHi,
            TextColor = OalgoTheme.Ink,
            Font = OalgoFonts.Get("Segoe UI", 9.5f, FontStyle.Bold),
            Padding = new Padding(16, 0, 16, 0),
            Margin = new Padding(0)
        };
        ApplyButtonTone(btn, backColor);
        return btn;
    }

    private static NavButton MakeNavButton(string text, string glyph) => new()
    {
        Text = text,
        Glyph = glyph,
        Size = new Size(220, 42),
        SidebarColor = OalgoTheme.Sidebar,
        Font = OalgoFonts.Get("Segoe UI", 9.5f, FontStyle.Bold)
    };

    private sealed record ModItem(string Name, string Path)
    {
        public override string ToString() => Name;
    }
}
