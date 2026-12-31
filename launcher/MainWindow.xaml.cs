using System.Diagnostics;
using System.IO;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Threading;
using OalgoCraft.Launcher.Models;
using OalgoCraft.Launcher.Services;

namespace OalgoCraft.Launcher;

public partial class MainWindow : Window
{
    private static readonly Regex UsernamePattern = new("^[A-Za-z0-9_]{3,16}$", RegexOptions.Compiled);

    private readonly MicrosoftAuthService _authService = new();
    private readonly AccessService _access = new();
    private bool _accessGranted;
    private bool _developer; // the server says this account is a developer: only then the channel menu is there
    private bool _showingChannel;
    private bool _registerMode;
    private bool _gateBusy;
    private readonly MinecraftLaunchService _launchService;
    private readonly GitHubReleaseClient _releaseClient = new();
    private readonly PackSyncService _packSync;
    private readonly ModUpdateService _modUpdates;
    private readonly CustomModsService _customMods;
    private readonly ClientSetupService _setup;
    private readonly LauncherUpdater _updater;
    private readonly LauncherUpdatePromptCoordinator _launcherUpdatePrompts = new();
    private bool _launcherCheckInFlight;
    private bool _modCheckStarted;
    private bool _launcherUpdatePromptOpen;
    private bool _modUpdateDialogOpen;
    private bool _customModsOpen;
    private bool _windowClosed;
    private readonly Stopwatch _clock = Stopwatch.StartNew();
    private readonly Storyboard _progressAnimation;
    private LauncherAccount? _account;
    private Process? _gameProcess;
    private DateTimeOffset _gameStartedUtc;
    private int _gameSessionId;
    private bool _busy;
    private string? _playClosed; // the admin's notice while Play is switched off on the server; null when Play is on
    private readonly DispatcherTimer _playRecheck = new() { Interval = TimeSpan.FromMinutes(1) };
    private readonly DispatcherTimer _gameWatch = new() { Interval = TimeSpan.FromSeconds(3) };
    private bool _panoramaRunning;
    private string _readyText = "";

    // Layer widths in source pixels and drift speeds, as the game's title screen (TitleScreenMixin) draws them.
    private readonly (Image Image, double Width, double Parallax)[] _layers;
    private double _scale = 1;

    public MainWindow()
    {
        InitializeComponent();
        _layers = [(SkyLayer, 1920, 0), (FarLayer, 2880, 0.18), (NearLayer, 3840, 0.32)];
        Tagline.Text = string.Join(" ", Tagline.Text.ToCharArray()); // letter-spaced, like the website
        _progressAnimation = BuildProgressAnimation();

        _access.Channel = LauncherSettings.PackChannel; // ApplyAccess puts it back to Main for a player
        _launchService = new MinecraftLaunchService();
        _packSync = new PackSyncService(_launchService.Paths, _releaseClient);
        _modUpdates = new ModUpdateService(_launchService.Paths, _access);
        _customMods = new CustomModsService(_launchService.Paths.GameDirectory,
            () => (_modUpdates.LatestDiff?.AllRemoteListing ?? _modUpdates.LatestDiff?.RemoteListing)?.Select(mod => mod.Name) ?? []);
        _setup = new ClientSetupService(_launchService.Paths);
        _updater = new LauncherUpdater(_releaseClient);
        try
        {
            var ages = Path.Combine(_launchService.Paths.ProjectRoot, "config", "oalgocraft", "ages.json");
            if (!File.Exists(ages)) // an installed launcher: the pack's config is in the game folder
                ages = Path.Combine(_launchService.Paths.GameDirectory, "config", "oalgocraft", "ages.json");
            AgeStrip.ItemsSource = AgeJourneyMap.Load(ages);
        }
        catch
        {
            AgeStrip.Visibility = Visibility.Collapsed;
        }

        MemorySlider.Minimum = LauncherSettings.MinMemoryGb;
        MemorySlider.Maximum = LauncherSettings.MaxMemoryGb;
        MemorySlider.Value = LauncherSettings.MemoryGb;
        PotatoModeCheckBox.IsChecked = LauncherSettings.PotatoMode;
        _potatoReady = true;
        ShowMemory();
        _memoryReady = true;
        ShowGarbageCollector();
        ShowGameFolder();

        _account = AccountStore.Load();
        UpdateAccountUi();
        CheckPack();

        Panorama.SizeChanged += (_, _) => LayoutPanorama();
        StateChanged += (_, _) => OnWindowStateChanged();
        Loaded += (_, _) => SetPanoramaRunning(true);
        Loaded += async (_, _) => await CheckAccessAsync();
        Loaded += async (_, _) => await CheckLauncherUpdateAsync();
        Activated += async (_, _) => await OnWindowActivatedAsync();
        LauncherUpdater.CleanUp();
        Closed += (_, _) => _windowClosed = true;
        Closed += (_, _) => SetPanoramaRunning(false);
        Closed += (_, _) => _access.Dispose();
        Closed += (_, _) => _packSync.Dispose();
        Closed += (_, _) => _modUpdates.Dispose();
        Closed += (_, _) => _setup.Dispose();
        Closed += (_, _) => _updater.Dispose();
        Closed += (_, _) => _releaseClient.Dispose();
        Closed += (_, _) => _playRecheck.Stop();
        _playRecheck.Tick += async (_, _) => await RecheckPlayAsync();
        _gameWatch.Tick += GameWatch_Tick;
        Closed += (_, _) => _gameWatch.Stop();
        PlayNotice.SizeChanged += (_, _) => PlaceMenu();
    }

    // ------------------------------------------------------------------ access gate
    // The launcher opens only for an OalgoCraft account on the server's whitelist. The server is asked at start
    // and again before Play and Repair, so a removed player is locked out at once. No answer means locked.

    private enum Gate { Checking, SignIn, Locked, Offline, Open }

    private void ShowGate(Gate gate)
    {
        _accessGranted = gate == Gate.Open;
        var open = _accessGranted ? Visibility.Visible : Visibility.Collapsed;
        MenuGrid.Visibility = open;
        AccountPanel.Visibility = open;
        LauncherAccountLine.Visibility = open;
        ChannelBox.Visibility = DeveloperText.Visibility =
            _accessGranted && _developer ? Visibility.Visible : Visibility.Collapsed;
        AccessGate.Visibility = _accessGranted ? Visibility.Collapsed : Visibility.Visible;
        GateChecking.Visibility = gate == Gate.Checking ? Visibility.Visible : Visibility.Collapsed;
        GateSignIn.Visibility = gate == Gate.SignIn ? Visibility.Visible : Visibility.Collapsed;
        GateLocked.Visibility = gate == Gate.Locked ? Visibility.Visible : Visibility.Collapsed;
        GateOffline.Visibility = gate == Gate.Offline ? Visibility.Visible : Visibility.Collapsed;

        PlayButton.IsDefault = _accessGranted;
        GateSubmitButton.IsDefault = gate == Gate.SignIn;
        GateRecheckButton.IsDefault = gate == Gate.Locked;
        GateRetryButton.IsDefault = gate == Gate.Offline;
        GateOfflineLogout.Visibility = _access.HasSavedLogin ? Visibility.Visible : Visibility.Collapsed;

        if (_accessGranted)
            LauncherAccountText.Text = $"OalgoCraft account: {_access.SavedUser}";
        if (!_accessGranted)
            ModStatusLine.Visibility = Visibility.Collapsed;
        else if (_modUpdates.LatestDiff is { } diff && CanCheckModUpdates())
            UpdateModStatusIndicator(diff);
        ShowPlayNotice();
        if (gate == Gate.SignIn)
            Dispatcher.BeginInvoke(() => (GateUserBox.Text.Length == 0 ? (Control)GateUserBox : GatePassBox).Focus(),
                DispatcherPriority.Input);
        UpdateButtons();
    }

    private async Task CheckAccessAsync()
    {
        if (!_access.HasSavedLogin)
        {
            ShowSignIn(register: false);
            return;
        }

        ShowGate(Gate.Checking);
        await AskServerAsync();
    }

    /// <summary>Asks the server now. True only when it answers that this account has access.</summary>
    private async Task<bool> AskServerAsync()
    {
        try
        {
            var state = await _access.CheckAsync();
            if (_windowClosed)
                return false;
            ApplyAccess(state);
            return state.HasAccess;
        }
        catch (AccessDeniedException exception) when (exception.LoginExpired)
        {
            if (!_windowClosed)
                ShowSignIn(register: false, exception.Message, error: true);
        }
        catch (Exception exception)
        {
            if (!_windowClosed)
            {
                GateOfflineText.Text = exception.Message;
                ShowGate(Gate.Offline);
            }
        }
        return false;
    }

    private void ApplyAccess(AccessState state)
    {
        _playClosed = state.HasAccess && !state.PlayEnabled ? state.PlayMessage : null;
        _developer = state.HasAccess && state.IsDeveloper;
        if (state.HasAccess) // before the gate opens and the first mod check runs
            UseChannel(LauncherSettings.EffectiveChannel(_developer, LauncherSettings.PackChannel));
        if (state.HasAccess)
        {
            ShowGate(Gate.Open);
            if (!_modCheckStarted && CanCheckModUpdates())
            {
                _modCheckStarted = true;
                _ = CheckModUpdatesAsync(forceFetch: false, promptIfChanged: true);
            }
            return;
        }

        GateLockedName.Text = state.User;
        ShowGate(Gate.Locked);
    }

    // ------------------------------------------------------------------ channel (developers only)

    /// <summary>Takes the pack from this channel from now on. The files change at the next Play, update or Repair.</summary>
    private void UseChannel(PackChannel channel)
    {
        _showingChannel = true;
        ChannelBox.SelectedIndex = (int)channel;
        _showingChannel = false;
        if (_access.Channel == channel)
            return;
        _access.Channel = channel;
        _modUpdates.ResetForChannelChange();
        ModStatusLine.Visibility = Visibility.Collapsed; // it described the other channel
    }

    private async void ChannelBox_SelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_showingChannel || !_developer || !_accessGranted || _windowClosed || _busy || _gameProcess is not null)
            return;
        var index = ChannelBox.SelectedIndex;
        if (index < 0 || index >= PackChannels.Length)
            return;
        var channel = PackChannels[index];
        LauncherSettings.PackChannel = channel;
        UseChannel(channel);
        SetStatus(_packSync.NeedsChannelSwitch(channel) ? $"{channel} selected. Press Play to download it." : "");
        try
        {
            await CheckModUpdatesAsync(forceFetch: true, promptIfChanged: false);
        }
        catch (Exception exception)
        {
            LauncherUpdater.Log($"ChannelBox_SelectionChanged: CheckModUpdatesAsync failed ({exception.GetType().Name}): {exception.Message}");
        }
    }

    private static readonly PackChannel[] PackChannels = Enum.GetValues<PackChannel>();

    private void ShowSignIn(bool register, string? message = null, bool error = false)
    {
        _registerMode = register;
        GateSignInEyebrow.Text = register ? "NEW PLAYER" : "OALGOCRAFT ACCOUNT";
        GateSignInTitle.Text = register ? "Create an account" : "Log in";
        GateSignInBody.Text = register
            ? "Pick a username and a password. Then ask the server owner to add your username to the player list."
            : "OalgoCraft is invite-only. Log in with your OalgoCraft account to open the launcher.";
        GateSubmitButton.Content = register ? "Create account" : "Log in";
        GateSwitchButton.Content = register ? "I have an account. Log in" : "New here? Create an account";
        GateConfirmPanel.Visibility = register ? Visibility.Visible : Visibility.Collapsed;
        GatePassBox.Clear();
        GateConfirmBox.Clear();
        ShowGateHint(message ?? (register ? "Username: 3 to 16 letters, numbers or underscores. Password: 8 characters or more." : ""),
            error);
        ShowGate(Gate.SignIn);
    }

    private void ShowGateHint(string text, bool error, Border? field = null)
    {
        GateHint.Text = text;
        GateHint.Foreground = (Brush)FindResource(error ? "Danger" : "Muted");
        foreach (var frame in new[] { GateUserFrame, GatePassFrame, GateConfirmFrame })
            frame.BorderBrush = (Brush)FindResource(frame == field ? "Danger" : "Edge");
    }

    private async void GateSubmitButton_Click(object sender, RoutedEventArgs e)
    {
        if (_gateBusy)
            return;

        var username = GateUserBox.Text.Trim();
        var password = GatePassBox.Password;
        if (!UsernamePattern.IsMatch(username))
        {
            ShowGateHint("Use 3 to 16 letters, numbers or underscores for the username, with no spaces.", true, GateUserFrame);
            GateUserBox.Focus();
            return;
        }
        if (password.Length == 0 || (_registerMode && password.Length < 8))
        {
            ShowGateHint(_registerMode ? "Use a password of 8 characters or more." : "Enter your password.", true, GatePassFrame);
            GatePassBox.Focus();
            return;
        }
        if (_registerMode && password != GateConfirmBox.Password)
        {
            ShowGateHint("The two passwords are different.", true, GateConfirmFrame);
            GateConfirmBox.Focus();
            return;
        }

        SetGateBusy(true);
        ShowGateHint(_registerMode ? "Creating your account…" : "Logging in…", false);
        try
        {
            var state = _registerMode
                ? await _access.RegisterAsync(username, password)
                : await _access.LoginAsync(username, password);
            GatePassBox.Clear();
            GateConfirmBox.Clear();
            ApplyAccess(state);
        }
        catch (Exception exception)
        {
            ShowGateHint(exception.Message, true);
        }
        finally
        {
            SetGateBusy(false);
        }
    }

    private void SetGateBusy(bool busy)
    {
        _gateBusy = busy;
        GateUserBox.IsEnabled = !busy;
        GatePassBox.IsEnabled = !busy;
        GateConfirmBox.IsEnabled = !busy;
        GateSubmitButton.IsEnabled = !busy;
        GateSwitchButton.IsEnabled = !busy;
        GateRecheckButton.IsEnabled = !busy;
        GateRetryButton.IsEnabled = !busy;
        ShowProgress(busy);
    }

    private void GateSwitchButton_Click(object sender, RoutedEventArgs e) => ShowSignIn(!_registerMode);

    private async void GateRecheckButton_Click(object sender, RoutedEventArgs e)
    {
        if (_gateBusy)
            return;
        SetGateBusy(true);
        ShowGate(Gate.Checking);
        try
        {
            await AskServerAsync();
        }
        finally
        {
            SetGateBusy(false);
        }
    }

    private async void GateLogoutButton_Click(object sender, RoutedEventArgs e)
    {
        if (_gateBusy || _busy || _gameProcess is not null)
            return;
        await _access.LogoutAsync();
        _modCheckStarted = false;
        GateUserBox.Clear();
        ShowSignIn(register: false);
    }

    // ------------------------------------------------------------------ Play switched off in the panel
    // The admin can turn Play off on the server. Play is then grayed out under the admin's notice; the launcher asks
    // again every minute (and before any Play), and lights Play up again as soon as the admin switches it back on.

    private void ShowPlayNotice()
    {
        var closed = _accessGranted && _playClosed is not null;
        PlayNotice.Visibility = closed ? Visibility.Visible : Visibility.Collapsed;
        PlayNoticeText.Text = _playClosed ?? "";
        PlayButton.ToolTip = closed ? "Play is switched off on the OalgoCraft server." : null;
        ToolTipService.SetShowOnDisabled(PlayButton, true);
        if (closed)
            _playRecheck.Start();
        else
            _playRecheck.Stop();
        PlaceMenu();
    }

    private void PlaceMenu()
    {
        // The notice sits above the logo: push the title and menu down by its height while it shows.
        var top = PlayNotice.Visibility == Visibility.Visible ? PlayNotice.Margin.Top + PlayNotice.ActualHeight + 10 : 34;
        MenuGrid.Margin = new Thickness(0, Math.Max(34, top), 0, 0);
    }

    private async Task RecheckPlayAsync()
    {
        if (_busy || _gameProcess is not null || !_accessGranted)
            return;
        try
        {
            ApplyAccess(await _access.CheckAsync());
        }
        catch (AccessDeniedException exception) when (exception.LoginExpired)
        {
            ShowSignIn(register: false, exception.Message, error: true);
        }
        catch (Exception)
        {
            // A missed check changes nothing; Play stays off until the server answers that it is on.
        }
    }

    /// <summary>Before anything that uses the pack: ask the server again. Locks the launcher if the answer is no.</summary>
    private async Task<bool> ConfirmAccessAsync()
    {
        if (!_accessGranted)
            return false;
        SetStatus("Checking your access…");
        return await AskServerAsync();
    }

    // ------------------------------------------------------------------ panorama

    private void LayoutPanorama()
    {
        var width = Panorama.ActualWidth;
        var height = Panorama.ActualHeight;
        if (width <= 0 || height <= 0)
            return;

        _scale = Math.Max(width / 1920, height / 1080);
        foreach (var (image, sourceWidth, _) in _layers)
        {
            image.Width = Math.Round(sourceWidth * _scale);
            image.Height = Math.Round(1080 * _scale);
            Canvas.SetTop(image, Math.Round(height - image.Height)); // keep the ground on the bottom edge
        }

        DrawPanorama();
    }

    private void DrawPanorama()
    {
        var width = Panorama.ActualWidth;
        var t = _clock.Elapsed.TotalMilliseconds;
        foreach (var (image, _, parallax) in _layers)
        {
            var overflow = Math.Max(0, image.Width - width);
            var offset = parallax > 0
                ? (0.5 - Math.Cos(t * 0.000035 * parallax % (Math.PI * 2)) * 0.5) * overflow
                : overflow / 2;
            Canvas.SetLeft(image, -Math.Round(offset));
        }
    }

    private void Panorama_Rendering(object? sender, EventArgs e) => DrawPanorama();

    // The drift stops while the game runs or the window is minimised, so it costs nothing next to Minecraft.
    private void SetPanoramaRunning(bool run)
    {
        run = run && WindowState != WindowState.Minimized && _gameProcess is null && IsLoaded;
        if (run == _panoramaRunning)
            return;
        _panoramaRunning = run;
        if (run)
            CompositionTarget.Rendering += Panorama_Rendering;
        else
            CompositionTarget.Rendering -= Panorama_Rendering;
    }

    private void OnWindowStateChanged()
    {
        // A borderless window maximises a few pixels past the screen edge; pull the content back in.
        Root.Margin = WindowState == WindowState.Maximized ? new Thickness(7) : new Thickness(0);
        SetPanoramaRunning(true);
    }

    private void MinimizeButton_Click(object sender, RoutedEventArgs e) => WindowState = WindowState.Minimized;

    private void CloseButton_Click(object sender, RoutedEventArgs e) => Close();

    // ------------------------------------------------------------------ account

    private void AccountActionButton_Click(object sender, RoutedEventArgs e)
    {
        if (_busy)
            return;

        if (_account is not null)
        {
            var answer = MessageBox.Show(this,
                $"Sign out {_account.Name}? You can sign in with another account afterwards.",
                "Sign out", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (answer != MessageBoxResult.Yes)
                return;

            AccountStore.SignOut();
            _account = null;
            UpdateAccountUi();
            SetStatus(_readyText);
            return;
        }

        ShowLogin();
    }

    private bool ShowLogin()
    {
        if (!LoginMethodWindow.Run(this))
            return false;

        _account = AccountStore.Load();
        UpdateAccountUi();
        SetStatus(_account is null ? _readyText : $"Welcome, {_account.Name}.");
        return _account is not null;
    }

    private void UpdateAccountUi()
    {
        SkinFaceImage.Source = null;
        SkinHatImage.Source = null;

        if (_account is null)
        {
            AccountNameText.Text = "Not signed in";
            AccountStatusText.Text = "Microsoft or offline";
            AccountAvatarText.Text = "?";
            AccountActionButton.Content = "Sign in";
            PlayButton.Content = "Sign in to play";
        }
        else
        {
            AccountNameText.Text = _account.Name;
            AccountStatusText.Text = _account.Mode == AccountMode.Microsoft ? "Microsoft account" : "Offline account";
            AccountAvatarText.Text = _account.Name[..1].ToUpperInvariant();
            AccountActionButton.Content = "Sign out";
            PlayButton.Content = "Play";
            if (_account.Mode == AccountMode.Microsoft)
                _ = LoadSkinAsync(_account);
        }

        UpdateButtons();
    }

    private async Task LoadSkinAsync(LauncherAccount account)
    {
        var face = await SkinService.LoadFaceAsync(account.Uuid);
        if (face is null || !ReferenceEquals(account, _account))
            return;
        SkinFaceImage.Source = face.Face;
        SkinHatImage.Source = face.Hat;
        AccountAvatarText.Text = "";
    }

    // ------------------------------------------------------------------ actions

    private async void PlayButton_Click(object sender, RoutedEventArgs e)
    {
        if (_busy || _gameProcess is not null || !_accessGranted)
            return;

        SetBusy(true);
        var allowed = await ConfirmAccessAsync();
        SetBusy(false);
        if (!allowed)
            return;
        if (_playClosed is not null)
        {
            SetStatus("");
            return; // switched off since the last check: the notice now says so
        }

        if (_account is null && !ShowLogin())
            return;
        var account = _account!;

        // Everything is downloaded here, after Play, never when the launcher opens (unless the player accepts a mod update prompt).
        var syncMods = true;
        if (CanCheckModUpdates() && _modUpdates.Prompts.DismissedFingerprint is not null &&
            !_packSync.NeedsChannelSwitch(_access.Channel)) // a new channel always brings its own mods
        {
            SetBusy(true);
            SetStatus("Checking for mod updates…");
            var latestDiff = await _modUpdates.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None);
            SetBusy(false);
            if (latestDiff is not null)
                UpdateModStatusIndicator(latestDiff);
            if (_modUpdates.Prompts.ShouldReaskOnPlay(latestDiff))
            {
                var wantUpdate = await PromptForModUpdateAsync(latestDiff!, isPlayRecheck: true);
                if (!wantUpdate)
                {
                    _modUpdates.Prompts.RecordPlayDeclined(latestDiff!.RemoteFingerprint);
                    syncMods = false;
                }
            }
            else if (_modUpdates.Prompts.ShouldSkipModSyncOnPlay(latestDiff))
            {
                syncMods = false;
            }
        }

        SetBusy(true);
        if (!await UpdatePackAsync(reinstall: false, syncMods: syncMods))
        {
            SetBusy(false);
            return;
        }
        try
        {
            GameSession session;
            if (account.Mode == AccountMode.Microsoft)
            {
                SetStatus("Checking your Microsoft sign-in…");
                AuthenticatedMinecraft refreshed;
                try
                {
                    refreshed = await _authService.RefreshAccountAsync(account, CancellationToken.None);
                }
                catch (Exception exception) when (exception is not OperationCanceledException)
                {
                    throw new InvalidOperationException(
                        $"Your Microsoft sign-in could not be renewed. Sign out, then sign in again.\n\n{exception.Message}");
                }

                _account = AccountStore.SaveMicrosoft(refreshed.Name, refreshed.Uuid, refreshed.RefreshToken);
                session = refreshed.Session;
                if (_account.Name != account.Name)
                    UpdateAccountUi();
            }
            else
            {
                session = new GameSession(account.Name, account.Uuid, "0", "legacy", "");
            }

            SetStatus("Starting OalgoCraft…");
            _gameStartedUtc = DateTimeOffset.UtcNow;
            _gameSessionId++;
            var startedProcess = await Task.Run(() => _launchService.StartGame(session));
            if (_windowClosed)
            {
                startedProcess.Dispose();
                return;
            }
            _gameProcess = startedProcess;
            _gameProcess.Exited += GameProcess_Exited;
            if (_gameProcess.HasExited)
            {
                var exitCode = _launchService.FinalizeGameExit(_gameProcess);
                HandleGameExit(exitCode);
                return;
            }

            SetPanoramaRunning(false);
            SetStatus("OalgoCraft is running. Have a good journey.");
            SetBusy(false); // the game runs on its own: the launcher stays usable (only Play, Repair and Change wait)
            _gameWatch.Start();
        }
        catch (Exception exception)
        {
            if (_windowClosed)
                return;
            SetStatus("The game could not start.", error: true);
            MessageBox.Show(this,
                $"{exception.Message}\n\nIf the game closed while starting, see _client\\game\\logs\\oalgocraft-launcher.log.",
                "OalgoCraft could not start", MessageBoxButton.OK, MessageBoxImage.Error);
            SetBusy(false);
        }
    }

    private async void RepairButton_Click(object sender, RoutedEventArgs e)
    {
        if (_busy || !_accessGranted)
            return;

        SetBusy(true);
        if (!await ConfirmAccessAsync())
        {
            SetBusy(false);
            return;
        }
        try
        {
            await UpdatePackAsync(reinstall: true);
        }
        finally
        {
            SetBusy(false);
            ShowDeferredPromptsIfReady();
        }
    }

    // ------------------------------------------------------------------ launcher self-update
    // An installed launcher compares itself with OalgoCraft-Setup.exe in the latest GitHub release (by SHA-256) and,
    // when they differ, offers to update; it downloads only after the player says yes.

    private async Task CheckLauncherUpdateAsync(bool forceRefresh = false)
    {
        if (_windowClosed || _launcherCheckInFlight)
            return;
        _launcherCheckInFlight = true;
        LauncherUpdater.LauncherUpdate? update;
        try
        {
            var (found, succeeded) = await _updater.CheckWithStatusAsync(forceRefresh, CancellationToken.None);
            _launcherUpdatePrompts.RecordAttempt(succeeded);
            update = found;
        }
        catch
        {
            _launcherUpdatePrompts.RecordAttempt(succeeded: false);
            return;
        }
        finally
        {
            _launcherCheckInFlight = false;
        }

        if (_windowClosed)
            return;
        if (_launcherUpdatePrompts.ShouldPromptNowOrDefer(update, _busy, _gameProcess is not null, DialogOpen))
            await PromptForLauncherUpdateAsync(update!);
    }

    private async Task PromptForLauncherUpdateAsync(LauncherUpdater.LauncherUpdate update)
    {
        if (_windowClosed || _busy || _gameProcess is not null || DialogOpen)
            return;
        MessageBoxResult answer;
        _launcherUpdatePromptOpen = true;
        try
        {
            answer = MessageBox.Show(this,
                "A new version of the OalgoCraft Launcher is available. Update now?\n\n" +
                "It takes about a minute; the launcher then restarts by itself.",
                "Launcher update", MessageBoxButton.YesNo, MessageBoxImage.Information);
        }
        finally
        {
            _launcherUpdatePromptOpen = false;
        }
        if (answer != MessageBoxResult.Yes)
        {
            _launcherUpdatePrompts.RecordDeclined(update.Sha256);
            ShowDeferredPromptsIfReady();
            return;
        }
        if (_busy || _gameProcess is not null)
            return;

        SetBusy(true);
        try
        {
            await _updater.ApplyAsync(update, new Progress<string>(text => SetStatus(text)), CancellationToken.None);
            SetStatus("Restarting the launcher…");
            App.ReleaseSingleInstance();
            // The helper waits for this process to end before it replaces the exe. Closing the window is not always
            // enough (a dialog or a pending task can keep the app alive), so shut down, and exit for sure soon after.
            _ = Task.Delay(TimeSpan.FromSeconds(3)).ContinueWith(_ => Environment.Exit(0), TaskScheduler.Default);
            Application.Current.Shutdown();
        }
        catch (Exception exception)
        {
            SetStatus("The launcher could not update itself.", error: true);
            MessageBox.Show(this, exception.Message, "Launcher update", MessageBoxButton.OK, MessageBoxImage.Error);
            SetBusy(false);
        }
    }

    // ------------------------------------------------------------------ background mod update check

    /// <summary>A dialog is open that a mod update prompt must wait for.</summary>
    private bool DialogOpen => _launcherUpdatePromptOpen || _modUpdateDialogOpen || _customModsOpen;

    private bool CanCheckModUpdates() =>
        !_launchService.Paths.IsDeveloperCopy
        && _launchService.Paths.IsGameInstalled
        && Directory.Exists(Path.Combine(_launchService.Paths.GameDirectory, "mods"));

    private async Task OnWindowActivatedAsync()
    {
        try
        {
            if (_windowClosed || _busy || DialogOpen)
                return;
            if (_launcherUpdatePrompts.HasDeferredPrompt)
            {
                ShowDeferredPromptsIfReady();
                return;
            }
            if (_launcherUpdatePrompts.ShouldRecheckOnFocus())
                _ = CheckLauncherUpdateAsync(forceRefresh: false);

            if (!_accessGranted || !CanCheckModUpdates())
                return;
            if (_modUpdates.Prompts.HasDeferredPrompt)
            {
                ShowDeferredPromptsIfReady();
                return;
            }
            if (_modUpdates.ShouldRecheckOnFocus())
                await CheckModUpdatesAsync(forceFetch: true, promptIfChanged: true);
        }
        catch (Exception exception)
        {
            LauncherUpdater.Log($"OnWindowActivatedAsync failed ({exception.GetType().Name}): {exception.Message}");
        }
    }

    private async Task CheckModUpdatesAsync(bool forceFetch, bool promptIfChanged)
    {
        if (_windowClosed || !_accessGranted || !CanCheckModUpdates())
            return;
        var diff = await _modUpdates.CheckForUpdatesAsync(forceFetch, CancellationToken.None);
        if (_windowClosed || !_accessGranted || diff is null)
            return;

        UpdateModStatusIndicator(diff);
        if (promptIfChanged && _modUpdates.Prompts.ShouldPromptNowOrDefer(
                diff, _busy, _gameProcess is not null, DialogOpen))
        {
            await PromptForModUpdateAsync(diff, isPlayRecheck: false);
        }
    }

    private void ShowDeferredPromptsIfReady()
    {
        if (_windowClosed)
            return;
        var deferredLauncher = _launcherUpdatePrompts.TryTakeDeferredPrompt(_busy, _gameProcess is not null, DialogOpen);
        if (deferredLauncher is not null)
        {
            _ = PromptForLauncherUpdateAsync(deferredLauncher);
            return;
        }
        if (!_accessGranted || !CanCheckModUpdates())
            return;
        var deferred = _modUpdates.Prompts.TryTakeDeferredPrompt(
            _busy, _gameProcess is not null, DialogOpen);
        if (deferred is not null)
            _ = PromptForModUpdateAsync(deferred, isPlayRecheck: false);
    }

    private async Task<bool> PromptForModUpdateAsync(ModUpdateDiff diff, bool isPlayRecheck)
    {
        if (_windowClosed || _busy || _gameProcess is not null || _modUpdateDialogOpen || _customModsOpen || !diff.HasChanges)
            return false;
        bool accepted;
        _modUpdateDialogOpen = true;
        try
        {
            var dialog = new ModUpdateWindow(diff, isPlayRecheck) { Owner = this };
            accepted = dialog.ShowDialog() == true && dialog.UpdateChosen;
        }
        finally
        {
            _modUpdateDialogOpen = false;
        }

        if (isPlayRecheck)
            return accepted;

        if (accepted)
        {
            await RunModUpdateNowAsync();
        }
        else
        {
            _modUpdates.Prompts.RecordDismissed(diff.RemoteFingerprint);
            UpdateModStatusIndicator(diff);
        }
        return accepted;
    }

    private async Task RunModUpdateNowAsync()
    {
        if (_busy || _gameProcess is not null || !_accessGranted)
            return;
        SetBusy(true);
        try
        {
            if (!await ConfirmAccessAsync())
                return;
            await UpdatePackAsync(reinstall: false, syncMods: true);
        }
        finally
        {
            SetBusy(false);
        }
    }

    private async void ModUpdateLinkButton_Click(object sender, RoutedEventArgs e)
    {
        if (_busy || _gameProcess is not null || !_accessGranted)
            return;
        if (_modUpdates.LatestDiff is { HasChanges: true } diff)
            await PromptForModUpdateAsync(diff, isPlayRecheck: false);
    }

    private void UpdateModStatusIndicator(ModUpdateDiff diff)
    {
        if (!_accessGranted || !CanCheckModUpdates())
        {
            ModStatusLine.Visibility = Visibility.Collapsed;
            return;
        }
        ModStatusLine.Visibility = Visibility.Visible;
        ModStatusText.Text = diff.IndicatorText;
        ModStatusText.Foreground = (Brush)FindResource(diff.HasChanges ? "Tag" : "Good");
        ModStatusText.ToolTip = diff.HasChanges ? diff.SummaryText : "All pack mods match the server.";
        ModUpdateLinkButton.Visibility = diff.HasChanges ? Visibility.Visible : Visibility.Collapsed;
        UpdateButtons();
    }

    // ------------------------------------------------------------------ downloads
    // Only after Play or Repair files (or when the player accepts a mod update prompt): on a new PC, Java,
    // Minecraft, NeoForge and the game assets first; then modpack.zip from the latest GitHub release and the
    // mod jars from R2 (links signed by the access server).

    /// <summary>Updates (or, for Repair, reinstalls) the game and the pack. False when it failed or access was taken away.</summary>
    private async Task<bool> UpdatePackAsync(bool reinstall, bool syncMods = true)
    {
        var progress = new Progress<string>(text => SetStatus(text));
        try
        {
            await _setup.EnsureAsync(verify: reinstall, progress, CancellationToken.None);
            var result = await _packSync.SyncAsync(_access, reinstall, progress, CancellationToken.None, syncMods: syncMods);
            CheckPack();
            if ((syncMods || reinstall) && result.SyncedMods is not null)
            {
                _modUpdates.MarkSynced(result.SyncedMods);
                if (_modUpdates.LatestDiff is { } refreshed)
                {
                    UpdateModStatusIndicator(refreshed);
                }
                else if (CanCheckModUpdates())
                {
                    ModStatusLine.Visibility = Visibility.Visible;
                    ModStatusText.Text = "Mods: up to date";
                    ModStatusText.Foreground = (Brush)FindResource("Good");
                    ModStatusText.ToolTip = "All pack mods match the server.";
                    ModUpdateLinkButton.Visibility = Visibility.Collapsed;
                }
            }
            if (result.Warning is null)
            {
                SetStatus(result.Summary);
            }
            else
            {
                SetStatus(result.Summary + " " + result.Warning, error: true);
                StatusText.ToolTip = result.Warning;
            }
            return true;
        }
        catch (AccessDeniedException exception) when (exception.LoginExpired)
        {
            ShowSignIn(register: false, exception.Message, error: true);
        }
        catch (AccessDeniedException)
        {
            GateLockedName.Text = _access.SavedUser ?? "";
            ShowGate(Gate.Locked);
        }
        catch (Exception exception)
        {
            CheckPack();
            SetStatus(reinstall ? "The pack could not be reinstalled." : "The pack could not be updated.", error: true);
            MessageBox.Show(this, exception.Message, reinstall ? "Could not repair the pack" : "Could not update the pack",
                MessageBoxButton.OK, MessageBoxImage.Error);
        }
        return false;
    }

    private async void CustomModsButton_Click(object sender, RoutedEventArgs e)
    {
        if (_busy || _gameProcess is not null || !_accessGranted || DialogOpen)
            return;
        _customModsOpen = true;
        try
        {
            new CustomModsWindow(_customMods) { Owner = this }.ShowDialog();
        }
        finally
        {
            _customModsOpen = false;
        }
        if (_windowClosed)
            return;
        CheckPack(); // the mod count
        ModUpdateDiff? refreshedDiff = null;
        try
        {
            refreshedDiff = await Task.Run(() => _modUpdates.RefreshLocalDiff());
        }
        catch (Exception exception)
        {
            LauncherUpdater.Log($"CustomModsButton_Click: RefreshLocalDiff failed ({exception.GetType().Name}): {exception.Message}");
        }
        if (_windowClosed)
            return;
        if (refreshedDiff is not null)
            UpdateModStatusIndicator(refreshedDiff);
        ShowDeferredPromptsIfReady();
    }

    private void FilesButton_Click(object sender, RoutedEventArgs e)
    {
        if (!_accessGranted)
            return;
        try
        {
            Directory.CreateDirectory(_launchService.Paths.GameDirectory); // before the first Play it does not exist yet
            Process.Start(new ProcessStartInfo("explorer.exe", $"\"{_launchService.Paths.GameDirectory}\"")
            {
                UseShellExecute = true
            });
        }
        catch (Exception exception)
        {
            MessageBox.Show(this, exception.Message, "Could not open the game folder",
                MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    /// <summary>
    /// A fallback for the Exited event: every few seconds while the game runs, checks whether it has closed, so the
    /// launcher never stays in "running" after the game is gone.
    /// </summary>
    private void GameWatch_Tick(object? sender, EventArgs e)
    {
        try
        {
            if (_gameProcess is null || _gameProcess.HasExited)
            {
                var exitCode = _gameProcess is null ? 0 : _launchService.FinalizeGameExit(_gameProcess);
                HandleGameExit(exitCode);
            }
        }
        catch (InvalidOperationException)
        {
            HandleGameExit(0);
        }
    }

    private void GameProcess_Exited(object? sender, EventArgs e)
    {
        var proc = sender as Process;
        var exitCode = proc is null ? 0 : _launchService.FinalizeGameExit(proc);
        Dispatcher.BeginInvoke(() => HandleGameExit(exitCode));
    }

    private void HandleGameExit(int exitCode)
    {
        _gameWatch.Stop();
        if (_gameProcess is null)
            return; // already handled (the Exited event and the watch timer can both see the exit)
        var process = _gameProcess;
        _gameProcess = null;
        exitCode = _launchService.FinalizeGameExit(process);
        process.Dispose();
        if (_windowClosed)
            return;
        SetBusy(false);
        SetPanoramaRunning(true);
        if (exitCode == 0)
        {
            SetStatus("Game closed. Ready when you are.");
        }
        else
        {
            var sessionId = _gameSessionId;
            var startedUtc = _gameStartedUtc;
            var gameDir = _launchService.Paths.GameDirectory;
            SetStatus($"The game closed with error {CrashDiagnostics.FormatExitCode(exitCode)}. Analyzing crash log…", error: true);
            _ = DiagnoseGameCrashAsync(gameDir, exitCode, startedUtc, sessionId);
        }
        ShowDeferredPromptsIfReady();
    }

    private async Task DiagnoseGameCrashAsync(string gameDirectory, int exitCode, DateTimeOffset startedUtc, int sessionId)
    {
        try
        {
            // Give RotatingLogWriter a brief moment to flush final stdout/stderr lines from the exiting JVM.
            await Task.Delay(150);
            var diagnosis = await Task.Run(() => CrashDiagnostics.Analyze(gameDirectory, exitCode, startedUtc));
            LauncherUpdater.Log(
                $"CrashDiagnostics [{diagnosis.Category}] code={diagnosis.FormattedExitCode}: {diagnosis.Headline} | {diagnosis.Detail}");
            if (_windowClosed || _busy || _gameProcess is not null || _gameSessionId != sessionId)
                return;
            SetStatus(diagnosis.Headline, error: true);
            StatusText.ToolTip = diagnosis.FormatTooltip();
        }
        catch
        {
            // Never fail UI cleanup over crash log inspection.
        }
    }

    // ------------------------------------------------------------------ memory

    private bool _memoryReady;

    private void MemorySlider_ValueChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (!_memoryReady)
            return;
        LauncherSettings.MemoryGb = (int)MemorySlider.Value;
        ShowMemory();
        ShowGarbageCollector();
    }

    private void ShowMemory()
    {
        if (LauncherSettings.PotatoMode)
        {
            var (_, xmxArg) = MinecraftLaunchService.ComputeMemoryArgs(
                LauncherSettings.MemoryGb, potatoMode: true, GC.GetGCMemoryInfo().TotalAvailableMemoryBytes);
            var maxLabel = xmxArg.StartsWith("-Xmx", StringComparison.Ordinal) ? xmxArg[4..] : xmxArg;
            MemorySlider.Tag = $"Memory: {maxLabel} (Potato Mode)";
            MemoryHintText.Text = "Potato Mode active: RAM, GC, mods & video auto-tuned for low-end PCs";
            MemoryHintText.Foreground = (Brush)FindResource("Muted");
        }
        else
        {
            var memGb = (int)MemorySlider.Value;
            MemorySlider.Tag = $"Memory: {memGb} GB";
            if (LauncherSettings.GarbageCollector == GarbageCollector.Zgc &&
                memGb < MinecraftLaunchService.MinZgcMemoryGb)
            {
                MemoryHintText.Text = $"ZGC needs >={MinecraftLaunchService.MinZgcMemoryGb} GB: using G1 at {memGb} GB to avoid GC stalls";
                MemoryHintText.Foreground = (Brush)FindResource("Tag");
            }
            else if (LauncherSettings.GarbageCollector == GarbageCollector.Zgc &&
                MinecraftLaunchService.ComputeZgcSoftMaxHeapGb(memGb) is { } softMax)
            {
                MemoryHintText.Text = $"ZGC SoftMax={softMax}G (up to {LauncherSettings.MaxCompressedOopsMemoryGb} GB keeps CompressedOops)";
                MemoryHintText.Foreground = (Brush)FindResource("Tag");
            }
            else
            {
                MemoryHintText.Text = "Recommended: 8–10 GB (10–12 GB SP)";
                MemoryHintText.Foreground = (Brush)FindResource("Muted");
            }
        }
    }

    // ------------------------------------------------------------------ potato mode

    private bool _potatoReady;

    private async void PotatoModeCheckBox_Changed(object sender, RoutedEventArgs e)
    {
        if (!_potatoReady || _windowClosed)
            return;
        var enabled = PotatoModeCheckBox.IsChecked == true;
        LauncherSettings.PotatoMode = enabled;
        ShowMemory();
        ShowGarbageCollector();
        UpdateButtons();

        if (_busy || _gameProcess is not null || !Directory.Exists(_launchService.Paths.GameDirectory))
            return;

        SetBusy(true);
        SetStatus(enabled ? "Applying Potato Mode…" : "Restoring normal settings…");
        try
        {
            var gameDir = _launchService.Paths.GameDirectory;
            var refreshedDiff = await Task.Run(() =>
            {
                PotatoModeService.ApplyAll(gameDir, enabled);
                return _modUpdates.RefreshLocalDiff();
            });
            if (_windowClosed)
                return;
            CheckPack();
            if (refreshedDiff is not null)
                UpdateModStatusIndicator(refreshedDiff);
        }
        catch (Exception exception)
        {
            if (!_windowClosed)
                SetStatus("Could not switch Potato Mode: " + exception.Message, error: true);
        }
        finally
        {
            if (!_windowClosed)
                SetBusy(false);
        }
    }

    // ------------------------------------------------------------------ garbage collector
    // Each click moves to the next collector, like a Minecraft options button; it applies from the next start.

    private void GcButton_Click(object sender, RoutedEventArgs e)
    {
        if (LauncherSettings.PotatoMode)
            return;
        var all = Enum.GetValues<GarbageCollector>();
        LauncherSettings.GarbageCollector = all[(Array.IndexOf(all, LauncherSettings.GarbageCollector) + 1) % all.Length];
        ShowGarbageCollector();
        ShowMemory();
    }

    private void ShowGarbageCollector() =>
        GcButton.Content = LauncherSettings.PotatoMode
            ? "Garbage collector: G1 (Potato Mode)"
            : LauncherSettings.GarbageCollector == GarbageCollector.Zgc &&
              LauncherSettings.MemoryGb < MinecraftLaunchService.MinZgcMemoryGb
                ? $"Garbage collector: ZGC (G1 below {MinecraftLaunchService.MinZgcMemoryGb} GB)"
                : $"Garbage collector: {MinecraftLaunchService.GcName(LauncherSettings.GarbageCollector)}";

    // ------------------------------------------------------------------ game folder
    // An installed launcher keeps the game in %LOCALAPPDATA%\OalgoCraft unless the player picks another folder here.
    // A developer's copy always uses the project's _client.

    private void ShowGameFolder()
    {
        var paths = _launchService.Paths;
        GameFolderLine.Visibility = paths.IsDeveloperCopy ? Visibility.Collapsed : Visibility.Visible;
        GameFolderText.Text = "Installed in " + paths.ProjectRoot;
        GameFolderText.ToolTip = paths.ProjectRoot;
    }

    private async void ChangeFolderButton_Click(object sender, RoutedEventArgs e)
    {
        if (_busy || _gameProcess is not null || _launchService.Paths.IsDeveloperCopy)
            return;
        var current = _launchService.Paths.ProjectRoot;
        var dialog = new Microsoft.Win32.OpenFolderDialog
        {
            Title = "Choose where to install OalgoCraft",
            InitialDirectory = Directory.Exists(current) ? Path.GetDirectoryName(current) : null
        };
        if (dialog.ShowDialog(this) != true)
            return;

        var target = GameFolderMover.Resolve(dialog.FolderName);
        if (GameFolderMover.Problem(current, target) is { } problem)
        {
            MessageBox.Show(this, problem, "Game folder", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        var installed = GameFolderMover.HasContent(current);
        var targetUsed = GameFolderMover.HasContent(target);
        if (installed && !targetUsed)
        {
            var answer = MessageBox.Show(this,
                $"Move the installed game, with your worlds and settings, to\n{target}?\n\n" +
                "Yes: move it there.\nNo: leave it where it is and download the game again into the new folder.",
                "Game folder", MessageBoxButton.YesNoCancel, MessageBoxImage.Question);
            if (answer == MessageBoxResult.Cancel)
                return;
            if (answer == MessageBoxResult.Yes)
            {
                SetBusy(true);
                try
                {
                    await GameFolderMover.MoveAsync(current, target, new Progress<string>(text => SetStatus(text)),
                        CancellationToken.None);
                }
                catch (Exception exception)
                {
                    SetBusy(false);
                    SetStatus("The game could not be moved. It is still in " + current + ".", error: true);
                    MessageBox.Show(this, exception.Message, "Could not move the game",
                        MessageBoxButton.OK, MessageBoxImage.Error);
                    return;
                }
            }
        }
        else if (targetUsed && !Directory.Exists(Path.Combine(target, "_client")))
        {
            if (MessageBox.Show(this, $"{target} already has files in it. Install OalgoCraft there anyway?",
                    "Game folder", MessageBoxButton.YesNo, MessageBoxImage.Warning) != MessageBoxResult.Yes)
                return;
        }

        LauncherSettings.GameFolder = string.Equals(target, LauncherPaths.DefaultDataRoot, StringComparison.OrdinalIgnoreCase)
            ? null
            : target;
        // Every service was built for the old folder: start the launcher again so all of them use the new one.
        App.ReleaseSingleInstance();
        if (Environment.ProcessPath is { } exe)
            Process.Start(new ProcessStartInfo(exe) { UseShellExecute = true, WorkingDirectory = AppContext.BaseDirectory });
        Application.Current.Shutdown();
    }

    // ------------------------------------------------------------------ state

    private void CheckPack()
    {
        VersionText.Text = $"Minecraft {_launchService.Paths.MinecraftVersion} · NeoForge {_launchService.Paths.Platform.NeoForge}";
        if (!_launchService.Paths.IsGameInstalled)
        {
            PackText.Text = "not installed yet";
            _readyText = "Press Play to download OalgoCraft (about 3 GB, the first time only).";
            SetStatus(_readyText);
            return;
        }
        try
        {
            _launchService.VerifyPack(out var mods);
            PackText.Text = LauncherSettings.PotatoMode ? $"{mods} mods · potato mode" : $"{mods} mods · local pack";
            _readyText = "";
            SetStatus(_readyText);
        }
        catch (Exception exception)
        {
            PackText.Text = "local pack";
            _readyText = "Pack files need attention. Try Repair files.";
            SetStatus(_readyText, error: true);
            StatusText.ToolTip = exception.Message;
        }
    }

    private void SetStatus(string text, bool error = false)
    {
        StatusText.Text = text;
        StatusText.Foreground = (Brush)FindResource(error ? "Danger" : "Ink2");
        StatusText.ToolTip = null;
    }

    private void SetBusy(bool busy)
    {
        _busy = busy;
        ShowProgress(busy);
        UpdateButtons();
    }

    private void UpdateButtons()
    {
        var idle = !_busy && _gameProcess is null;
        var open = idle && _accessGranted;
        var usable = !_busy && _accessGranted; // also while the game runs: these only affect the next start
        PlayButton.IsEnabled = open && _playClosed is null;
        PlayButton.Content = _gameProcess is not null ? "Running…" : _account is null ? "Sign in to play" : "Play";
        RepairButton.IsEnabled = open;   // the running game holds the files open
        CustomModsButton.IsEnabled = open;
        ModUpdateLinkButton.IsEnabled = open;
        FilesButton.IsEnabled = _accessGranted;
        MemorySlider.IsEnabled = usable && !LauncherSettings.PotatoMode;
        GcButton.IsEnabled = usable && !LauncherSettings.PotatoMode;
        PotatoModeCheckBox.IsEnabled = open;
        ChangeFolderButton.IsEnabled = open;
        AccountActionButton.IsEnabled = usable;
        LauncherLogoutButton.IsEnabled = idle;
        ChannelBox.IsEnabled = open;
    }

    private void ShowProgress(bool show)
    {
        ProgressTrack.Visibility = show ? Visibility.Visible : Visibility.Hidden;
        if (show)
            _progressAnimation.Begin(this, true);
        else
            _progressAnimation.Stop(this);
    }

    private Storyboard BuildProgressAnimation()
    {
        var slide = new DoubleAnimation(-72, 400, TimeSpan.FromSeconds(1.3)) { RepeatBehavior = RepeatBehavior.Forever };
        Storyboard.SetTargetName(slide, nameof(ProgressShift));
        Storyboard.SetTargetProperty(slide, new PropertyPath(TranslateTransform.XProperty));
        var storyboard = new Storyboard();
        storyboard.Children.Add(slide);
        return storyboard;
    }
}
