namespace NeoForgeServerManager.Services;

public sealed record DrakeWatchdogStatus(
    string StateText,
    bool IsHealthy,
    bool IsWarning,
    bool IsRebootActive,
    TimeSpan SystemUptime,
    DateTimeOffset LastCheckUtc,
    TimeSpan? NextScheduledRestartIn,
    string Detail);

/// <summary>
/// Watchdog Drake: monitors Windows host uptime and schedules clean system reboots.
/// Before rebooting, sends RCON pre-shutdown warnings, gracefully saves and stops
/// OalgoCraft Server (save-all -&gt; flush -&gt; stop -&gt; wait for exit), ensures Windows
/// HKCU Run autostart with --autostart-server is registered, and schedules shutdown /r.
/// </summary>
public sealed class DrakeWatchdogService
{
    public const string AutostartArg = "--autostart-server";
    public const int DefaultRebootDelaySeconds = 15;
    public const int MaxRestartMinutes = 43200; // 30 days
    public const string DefaultRebootComment =
        "Watchdog Drake: riavvio programmato sistema dopo salvataggio OalgoCraft Server";

    private static readonly int[] WarningSeconds = { 300, 60, 30, 10 };

    private readonly ISystemPowerController _power;
    private readonly Func<DateTimeOffset> _clock;
    private readonly HashSet<int> _sentWarnings = new();
    private readonly object _rebootLock = new();
    private CancellationTokenSource? _rebootCts;

    private DateTimeOffset? _nextScheduledRebootUtc;
    private DateTimeOffset _lastCheckUtc;
    private int _configuredIntervalMinutes;
    private bool _configuredEnabled;
    private volatile bool _rebootInProgress;
    private string _lastDetail = "Watchdog Drake in standby (disabilitato).";

    public DrakeWatchdogService(ISystemPowerController? powerController = null, Func<DateTimeOffset>? clock = null)
    {
        _power = powerController ?? new WindowsSystemPowerController();
        _clock = clock ?? (() => DateTimeOffset.UtcNow);
        _lastCheckUtc = _clock();
    }

    public ISystemPowerController PowerController => _power;
    public bool IsRebootInProgress => _rebootInProgress;

    public static bool HasAutostartArg(string[]? args)
    {
        if (args is null || args.Length == 0) return false;
        foreach (var arg in args)
        {
            if (string.Equals(arg?.Trim(), AutostartArg, StringComparison.OrdinalIgnoreCase))
                return true;
        }
        return false;
    }

    public void UpdateSchedule(bool enabled, int restartMinutes)
    {
        var clamped = Math.Clamp(restartMinutes, 0, MaxRestartMinutes);
        var changed = enabled != _configuredEnabled || clamped != _configuredIntervalMinutes;
        _configuredEnabled = enabled;
        _configuredIntervalMinutes = clamped;

        if (!enabled || clamped <= 0)
        {
            _nextScheduledRebootUtc = null;
            _sentWarnings.Clear();
            _lastDetail = enabled
                ? "Watchdog Drake attivo · riavvio programmato disabilitato (0 min)."
                : "Watchdog Drake disabilitato.";
            return;
        }

        if (changed || _nextScheduledRebootUtc is null)
        {
            _sentWarnings.Clear();
            _nextScheduledRebootUtc = _clock().AddMinutes(clamped);
            _lastDetail = $"Watchdog Drake attivo · prossimo riavvio sistema tra {clamped} min.";
        }
    }

    public DrakeWatchdogStatus Evaluate(
        AppSettings settings,
        Action<string> sendInGameSay,
        Func<Task> triggerGracefulStopAndReboot)
    {
        var now = _clock();
        _lastCheckUtc = now;
        var uptime = _power.GetSystemUptime();

        if (_rebootInProgress)
        {
            return new DrakeWatchdogStatus(
                "REBOOTING",
                true,
                true,
                true,
                uptime,
                _lastCheckUtc,
                TimeSpan.Zero,
                _lastDetail);
        }

        if (!settings.WatchdogDrakeEnabled)
        {
            _configuredEnabled = false;
            _nextScheduledRebootUtc = null;
            _sentWarnings.Clear();
            _lastDetail = "Watchdog Drake disabilitato.";
            return new DrakeWatchdogStatus(
                "DISABLED",
                true,
                false,
                false,
                uptime,
                _lastCheckUtc,
                null,
                _lastDetail);
        }

        var intervalMin = Math.Clamp(settings.WatchdogDrakeRestartMinutes, 0, MaxRestartMinutes);
        if (intervalMin <= 0)
        {
            _configuredEnabled = true;
            _configuredIntervalMinutes = 0;
            _nextScheduledRebootUtc = null;
            _sentWarnings.Clear();
            _lastDetail = "Watchdog Drake attivo · timer riavvio sistema disabilitato (0 min).";
            return new DrakeWatchdogStatus(
                "ARMED · IDLE",
                true,
                false,
                false,
                uptime,
                _lastCheckUtc,
                null,
                _lastDetail);
        }

        if (!_configuredEnabled || intervalMin != _configuredIntervalMinutes || _nextScheduledRebootUtc is null)
        {
            UpdateSchedule(true, intervalMin);
        }

        var remaining = _nextScheduledRebootUtc!.Value - now;
        if (remaining <= TimeSpan.Zero)
        {
            _rebootInProgress = true;
            _lastDetail = "Timer Watchdog Drake scaduto — salvataggio mondo, stop server e riavvio Windows…";
            if (settings.WatchdogDrakeRconWarnings)
            {
                var nowMsg = settings.ResolveDrakeMessage(0);
                if (nowMsg is not null)
                    sendInGameSay(nowMsg);
            }
            try
            {
                var task = triggerGracefulStopAndReboot();
                _ = ObserveRebootTriggerAsync(task);
            }
            catch (Exception ex)
            {
                _rebootInProgress = false;
                _lastDetail = $"Errore avvio riavvio: {ex.Message}";
            }
            return new DrakeWatchdogStatus(
                _rebootInProgress ? "REBOOTING" : "ERROR",
                _rebootInProgress,
                true,
                _rebootInProgress,
                uptime,
                _lastCheckUtc,
                TimeSpan.Zero,
                _lastDetail);
        }

        if (settings.WatchdogDrakeRconWarnings)
        {
            foreach (var warnSec in WarningSeconds)
            {
                if (remaining.TotalSeconds <= warnSec &&
                    intervalMin * 60 > warnSec &&
                    _sentWarnings.Add(warnSec))
                {
                    var text = settings.ResolveDrakeMessage(warnSec);
                    if (text is not null)
                        sendInGameSay(text);
                }
            }
        }

        _lastDetail = $"Attivo · riavvio sistema programmato tra {ServerWatchdogService.FormatDuration(remaining)}.";
        return new DrakeWatchdogStatus(
            "HEALTHY",
            true,
            false,
            false,
            uptime,
            _lastCheckUtc,
            remaining,
            _lastDetail);
    }

    private async Task ObserveRebootTriggerAsync(Task rebootTask)
    {
        try
        {
            await rebootTask.ConfigureAwait(false);
        }
        catch (Exception ex)
        {
            _rebootInProgress = false;
            _lastDetail = $"Errore riavvio: {ex.Message}";
        }
    }

    /// <summary>
    /// Executes the full safe shutdown-and-reboot pipeline:
    /// 1. If server is running: send save-all -&gt; wait flush -&gt; send stop -&gt; wait for Java process exit (with timeout).
    /// 2. Ensure HKCU Run Windows autostart is registered with --autostart-server.
    /// 3. Schedule Windows reboot via ISystemPowerController (unless cancelled).
    /// </summary>
    public async Task<bool> ExecuteGracefulStopAndRebootAsync(
        Func<bool> isServerRunning,
        Func<string, Task> sendServerCommandAsync,
        string exePath,
        Action<string>? log = null,
        int flushDelayMs = 3000,
        int stopTimeoutMs = 45000,
        int pollIntervalMs = 250,
        int rebootDelaySeconds = DefaultRebootDelaySeconds)
    {
        var runCts = new CancellationTokenSource();
        CancellationTokenSource? previousCts;
        lock (_rebootLock)
        {
            previousCts = _rebootCts;
            _rebootCts = runCts;
            _rebootInProgress = true;
        }
        if (previousCts is not null)
        {
            try { previousCts.Cancel(); } catch { }
            previousCts.Dispose();
        }
        var ct = runCts.Token;

        try
        {
            if (isServerRunning())
            {
                ct.ThrowIfCancellationRequested();
                log?.Invoke("[Watchdog Drake] Invio comando save-all per salvare tutti i dati del mondo…");
                await sendServerCommandAsync("save-all");
                if (flushDelayMs > 0)
                    await Task.Delay(flushDelayMs, ct);

                ct.ThrowIfCancellationRequested();

                log?.Invoke("[Watchdog Drake] Invio comando stop per arresto pulito di OalgoCraft Server…");
                await sendServerCommandAsync("stop");

                var waitedMs = 0;
                while (isServerRunning() && waitedMs < stopTimeoutMs)
                {
                    ct.ThrowIfCancellationRequested();
                    var step = Math.Min(pollIntervalMs, Math.Max(1, stopTimeoutMs - waitedMs));
                    await Task.Delay(step, ct);
                    waitedMs += step;
                }

                log?.Invoke(isServerRunning()
                    ? $"[Watchdog Drake] Timeout attesa arresto server ({stopTimeoutMs / 1000}s) raggiunto — procedo con il riavvio di sicurezza."
                    : "[Watchdog Drake] OalgoCraft Server arrestato e salvato correttamente.");
            }

            ct.ThrowIfCancellationRequested();

            _power.SetAutostartRegistered(true, exePath);
            log?.Invoke($"[Watchdog Drake] Autostart Windows registrato ({_power.FormatAutostartCommand(exePath)}).");

            ct.ThrowIfCancellationRequested();

            _power.ScheduleWindowsReboot(rebootDelaySeconds, DefaultRebootComment);
            log?.Invoke($"[Watchdog Drake] Riavvio Windows programmato tra {rebootDelaySeconds}s.");
            _lastDetail = $"Riavvio Windows programmato ({rebootDelaySeconds}s) — usa 'Annulla riavvio' per interrompere.";
            return true;
        }
        catch (OperationCanceledException)
        {
            log?.Invoke("[Watchdog Drake] Riavvio annullato prima di shutdown.exe.");
            return false;
        }
        catch (Exception ex)
        {
            log?.Invoke($"[Watchdog Drake] Errore durante la procedura di riavvio: {ex.Message}");
            lock (_rebootLock)
            {
                if (ReferenceEquals(_rebootCts, runCts))
                    _rebootInProgress = false;
            }
            _lastDetail = $"Errore riavvio: {ex.Message}";
            return false;
        }
        finally
        {
            lock (_rebootLock)
            {
                if (ReferenceEquals(_rebootCts, runCts))
                    _rebootCts = null;
            }
            runCts.Dispose();
        }
    }

    public void CancelPendingReboot(AppSettings settings, Action<string>? log = null)
    {
        CancellationTokenSource? activeCts;
        lock (_rebootLock)
        {
            activeCts = _rebootCts;
            _rebootCts = null;
            _rebootInProgress = false;
        }
        if (activeCts is not null)
        {
            try { activeCts.Cancel(); } catch { }
        }
        try { _power.CancelWindowsReboot(); }
        catch { }

        _sentWarnings.Clear();
        if (settings.WatchdogDrakeEnabled && settings.WatchdogDrakeRestartMinutes > 0)
        {
            _nextScheduledRebootUtc = _clock().AddMinutes(Math.Clamp(settings.WatchdogDrakeRestartMinutes, 1, MaxRestartMinutes));
            _lastDetail = $"Riavvio annullato · nuovo timer impostato tra {settings.WatchdogDrakeRestartMinutes} min.";
        }
        else
        {
            _nextScheduledRebootUtc = null;
            _lastDetail = "Riavvio Windows annullato.";
        }
        log?.Invoke("[Watchdog Drake] Riavvio Windows annullato dall'utente (shutdown /a).");
    }
}
