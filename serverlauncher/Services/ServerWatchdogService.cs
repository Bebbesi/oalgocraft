namespace NeoForgeServerManager.Services;

public sealed record WatchdogStatus(
    string StateText,
    bool IsHealthy,
    bool IsWarning,
    TimeSpan? Uptime,
    DateTimeOffset? LastHealthyCheckUtc,
    TimeSpan? NextScheduledRestartIn,
    int RecentCrashCount,
    string Detail);

/// <summary>
/// Monitors managed Minecraft server health, unexpected crashes (with crash-loop breaker),
/// freeze timeouts, and scheduled periodic graceful restarts with in-game /say warnings.
/// </summary>
public sealed class ServerWatchdogService
{
    private const int StartupGraceSeconds = 180;
    private const int CrashLoopLimit = 3;
    private static readonly TimeSpan CrashLoopWindow = TimeSpan.FromMinutes(10);
    private static readonly int[] WarningSeconds = { 300, 60, 30, 10 };

    private readonly Func<DateTimeOffset> _utcNow;
    private readonly Queue<DateTimeOffset> _recentCrashes = new();
    private readonly HashSet<int> _sentWarnings = new();
    private DateTimeOffset? _sessionStartedUtc;
    private DateTimeOffset? _lastHealthyUtc;
    private DateTimeOffset? _nextScheduledRestartUtc;
    private bool _restartTriggeredThisSession;
    private bool _gracefulStopRequested;
    private bool _crashLoopTripped;
    private bool _hasEverBeenHealthy;
    private int _configuredIntervalMinutes;
    private string _lastDetail = "Standing by.";

    public bool HasActiveSession => _sessionStartedUtc is not null;

    public ServerWatchdogService() : this(() => DateTimeOffset.UtcNow) { }

    internal ServerWatchdogService(Func<DateTimeOffset> utcNow)
    {
        _utcNow = utcNow;
    }

    public void OnServerStarted(int scheduledRestartMinutes)
    {
        var now = _utcNow();
        _sessionStartedUtc = now;
        _lastHealthyUtc = now;
        _hasEverBeenHealthy = false;
        _restartTriggeredThisSession = false;
        _gracefulStopRequested = false;
        _sentWarnings.Clear();
        _configuredIntervalMinutes = Math.Clamp(scheduledRestartMinutes, 0, 10080);
        _nextScheduledRestartUtc = _configuredIntervalMinutes > 0
            ? now.AddMinutes(_configuredIntervalMinutes)
            : null;
        _lastDetail = _configuredIntervalMinutes > 0
            ? $"Monitoring active · scheduled restart every {_configuredIntervalMinutes} min."
            : "Monitoring active · scheduled restart disabled.";
    }

    public void OnGracefulStopRequested()
    {
        _gracefulStopRequested = true;
        _lastDetail = "Graceful stop in progress — saving world…";
    }

    public void CancelGracefulStop()
    {
        _gracefulStopRequested = false;
        _lastDetail = "Graceful stop did not take effect — monitoring resumed.";
    }

    public void UpdateScheduledRestartMinutes(int minutes, bool serverRunning)
    {
        var clamped = Math.Clamp(minutes, 0, 10080);
        if (clamped == _configuredIntervalMinutes && (!serverRunning || _nextScheduledRestartUtc is not null == (clamped > 0)))
            return;

        _configuredIntervalMinutes = clamped;
        _sentWarnings.Clear();
        if (!serverRunning || clamped <= 0)
        {
            _nextScheduledRestartUtc = null;
            _lastDetail = clamped > 0
                ? $"Scheduled restart set to {clamped} min (starts on next launch)."
                : "Scheduled restart disabled.";
        }
        else if (!_restartTriggeredThisSession && !_gracefulStopRequested)
        {
            _nextScheduledRestartUtc = _utcNow().AddMinutes(clamped);
            _lastDetail = $"Scheduled restart updated: next restart in {clamped} min.";
        }
    }

    public void ResetCrashLoop()
    {
        _recentCrashes.Clear();
        _crashLoopTripped = false;
    }

    public void OnServerStopped(bool expectedStop)
    {
        _sessionStartedUtc = null;
        _nextScheduledRestartUtc = null;
        _hasEverBeenHealthy = false;
        _sentWarnings.Clear();
        _restartTriggeredThisSession = false;
        _gracefulStopRequested = false;
        if (expectedStop)
        {
            _lastDetail = "Server stopped cleanly.";
        }
    }

    /// <summary>Records an unexpected crash and returns true if Watchdog should auto-restart the server.</summary>
    public bool ShouldAutoRestartAfterUnexpectedExit(AppSettings settings)
    {
        var now = _utcNow();
        while (_recentCrashes.Count > 0 && now - _recentCrashes.Peek() > CrashLoopWindow)
            _recentCrashes.Dequeue();

        _recentCrashes.Enqueue(now);
        if (!settings.WatchdogEnabled || !settings.WatchdogAutoRestartOnCrash)
        {
            _lastDetail = "Unexpected exit detected (auto-restart disabled).";
            return false;
        }
        if (_recentCrashes.Count >= CrashLoopLimit)
        {
            _crashLoopTripped = true;
            _lastDetail = $"Crash loop protection tripped ({_recentCrashes.Count} crashes in 10 min) — manual intervention required.";
            return false;
        }
        _lastDetail = $"Unexpected exit detected — Watchdog auto-restarting (crash {_recentCrashes.Count}/{CrashLoopLimit} in 10m).";
        return true;
    }

    public WatchdogStatus Evaluate(
        AppSettings settings,
        bool isManagedRunning,
        bool isExternalActive,
        bool metricsOrStatusResponsive,
        Action<string> sendInGameSay,
        Action triggerGracefulRestart,
        Action triggerFreezeForceRestart) =>
        Evaluate(settings, isManagedRunning, isExternalActive, metricsOrStatusResponsive,
            sendInGameSay, triggerGracefulRestart, triggerFreezeForceRestart,
            isStoppingGracefully: false, lastConsoleActivityUtc: null);

    public WatchdogStatus Evaluate(
        AppSettings settings,
        bool isManagedRunning,
        bool isExternalActive,
        bool metricsOrStatusResponsive,
        Action<string> sendInGameSay,
        Action triggerGracefulRestart,
        Action triggerFreezeForceRestart,
        bool isStoppingGracefully,
        DateTimeOffset? lastConsoleActivityUtc = null)
    {
        var now = _utcNow();
        while (_recentCrashes.Count > 0 && now - _recentCrashes.Peek() > CrashLoopWindow)
            _recentCrashes.Dequeue();

        if (!isManagedRunning)
        {
            if (_crashLoopTripped)
            {
                return new WatchdogStatus("CRASH LOOP", false, true, null, _lastHealthyUtc, null, _recentCrashes.Count, _lastDetail);
            }
            if (isExternalActive)
            {
                return new WatchdogStatus("EXTERNAL", true, false, null, metricsOrStatusResponsive ? now : _lastHealthyUtc, null, _recentCrashes.Count,
                    "Monitoring external server (auto-restart requires starting inside manager).");
            }
            return new WatchdogStatus(settings.WatchdogEnabled ? "ARMED · IDLE" : "DISABLED", true, false, null, _lastHealthyUtc, null, _recentCrashes.Count,
                settings.WatchdogScheduledRestartMinutes > 0
                    ? $"Idle · scheduled restart armed for every {settings.WatchdogScheduledRestartMinutes} min once running."
                    : "Idle · ready to monitor on server start.");
        }

        if (_sessionStartedUtc is null)
            OnServerStarted(settings.WatchdogScheduledRestartMinutes);

        var uptime = now - _sessionStartedUtc!.Value;
        if (metricsOrStatusResponsive)
        {
            _hasEverBeenHealthy = true;
            _lastHealthyUtc = now;
        }

        if (_gracefulStopRequested || isStoppingGracefully)
        {
            _gracefulStopRequested = true;
            _lastDetail = "Graceful stop in progress — saving world…";
            return new WatchdogStatus("STOPPING", true, false, uptime, _lastHealthyUtc, TimeSpan.Zero, _recentCrashes.Count, _lastDetail);
        }

        if (!settings.WatchdogEnabled)
        {
            return new WatchdogStatus("PAUSED", true, false, uptime, _lastHealthyUtc, null, _recentCrashes.Count, "Watchdog monitoring disabled.");
        }

        // 1. Freeze / Unresponsive detection (after startup grace period; measure from end of grace if never healthy yet).
        // During initial boot (!hasEverBeenHealthy), active console output proves mod loading / chunkgen is progressing
        // rather than deadlocked, preventing false freeze kills on slower CPUs booting 349 mods.
        var freezeTimeout = Math.Max(30, settings.WatchdogFreezeTimeoutSeconds);
        var graceEnd = _sessionStartedUtc.Value.AddSeconds(StartupGraceSeconds);
        DateTimeOffset freezeBaseline;
        if (_hasEverBeenHealthy)
        {
            freezeBaseline = _lastHealthyUtc is { } lastOk && lastOk > graceEnd ? lastOk : graceEnd;
        }
        else
        {
            freezeBaseline = lastConsoleActivityUtc is { } lastLog && lastLog > graceEnd ? lastLog : graceEnd;
        }
        if (settings.WatchdogAutoRestartOnCrash &&
            now > graceEnd &&
            (now - freezeBaseline).TotalSeconds >= freezeTimeout &&
            !_restartTriggeredThisSession)
        {
            _restartTriggeredThisSession = true;
            _lastDetail = $"Server unresponsive for {(int)(now - freezeBaseline).TotalSeconds}s — Watchdog initiating restart.";
            triggerFreezeForceRestart();
            return new WatchdogStatus("FREEZE RECOVERY", false, true, uptime, _lastHealthyUtc, TimeSpan.Zero, _recentCrashes.Count, _lastDetail);
        }

        // 2. Scheduled restart timer + in-game /say warnings
        TimeSpan? remaining = null;
        if (_nextScheduledRestartUtc is { } nextRestart)
        {
            remaining = nextRestart - now;
            if (remaining.Value <= TimeSpan.Zero)
            {
                remaining = TimeSpan.Zero;
                if (!_restartTriggeredThisSession)
                {
                    _restartTriggeredThisSession = true;
                    _lastDetail = "Scheduled restart timer reached — saving world and restarting cleanly…";
                    var restartMsg = ResolveTimerMessage(settings.WatchdogMsg0s, settings.WatchdogRconMessageRestart, AppSettings.DefaultOalgoMsg0s);
                    if (restartMsg.Length > 0) sendInGameSay(restartMsg);
                    triggerGracefulRestart();
                }
                return new WatchdogStatus("RESTARTING", true, true, uptime, _lastHealthyUtc, TimeSpan.Zero, _recentCrashes.Count, _lastDetail);
            }

            int? mostUrgentWarnSec = null;
            foreach (var warnSec in WarningSeconds)
            {
                if (remaining.Value.TotalSeconds <= warnSec &&
                    _configuredIntervalMinutes * 60 > warnSec &&
                    _sentWarnings.Add(warnSec))
                {
                    mostUrgentWarnSec = warnSec;
                }
            }
            if (mostUrgentWarnSec is { } urgent)
            {
                var text = SanitizeChatMessage(GetWarningMessage(settings, urgent));
                if (text.Length > 0) sendInGameSay(text);
            }
        }

        var detail = remaining is { } rem
            ? $"Healthy · auto-restart {(settings.WatchdogAutoRestartOnCrash ? "ON" : "OFF")} · next restart in {FormatDuration(rem)}."
            : $"Healthy · auto-restart on crash/freeze {(settings.WatchdogAutoRestartOnCrash ? "ON" : "OFF")} · scheduled restart OFF.";
        _lastDetail = detail;

        return new WatchdogStatus("HEALTHY", true, false, uptime, _lastHealthyUtc, remaining, _recentCrashes.Count, detail);
    }

    public static string SanitizeChatMessage(string? message)
    {
        if (string.IsNullOrWhiteSpace(message)) return "";
        return message.Replace("\r", "").Replace("\n", "").Trim();
    }

    private static string GetWarningMessage(AppSettings settings, int warnSec) => warnSec switch
    {
        300 => ResolveTimerMessage(settings.WatchdogMsg300s, settings.WatchdogRconMessage5Min, AppSettings.DefaultOalgoMsg300s),
        60 => ResolveTimerMessage(settings.WatchdogMsg60s, settings.WatchdogRconMessage1Min, AppSettings.DefaultOalgoMsg60s),
        30 => ResolveTimerMessage(settings.WatchdogMsg30s, settings.WatchdogRconMessage30Sec, AppSettings.DefaultOalgoMsg30s),
        10 => ResolveTimerMessage(settings.WatchdogMsg10s, settings.WatchdogRconMessage10Sec, AppSettings.DefaultOalgoMsg10s),
        _ => ""
    };

    private static string ResolveTimerMessage(string? modern, string legacy, string fallback)
    {
        if (modern is null) return SanitizeChatMessage(legacy);
        if (!string.Equals(modern, fallback, StringComparison.Ordinal)) return SanitizeChatMessage(modern);
        if (!string.IsNullOrWhiteSpace(legacy) && !string.Equals(legacy, fallback, StringComparison.Ordinal))
            return SanitizeChatMessage(legacy);
        return SanitizeChatMessage(modern);
    }

    public static string FormatDuration(TimeSpan span)
    {
        if (span.TotalSeconds < 0) span = TimeSpan.Zero;
        if (span.TotalHours >= 1) return $"{(int)span.TotalHours}h {span.Minutes:D2}m {span.Seconds:D2}s";
        return $"{span.Minutes:D2}m {span.Seconds:D2}s";
    }
}
