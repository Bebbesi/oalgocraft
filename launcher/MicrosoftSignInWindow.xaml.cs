using System.Diagnostics;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;
using OalgoCraft.Launcher.Services;

namespace OalgoCraft.Launcher;

public partial class MicrosoftSignInWindow : Window
{
    private const string DefaultLink = "https://www.microsoft.com/link";

    private readonly MicrosoftAuthService _authService = new();
    private readonly DispatcherTimer _dots = new() { Interval = TimeSpan.FromMilliseconds(450) };
    private CancellationTokenSource? _attempt;
    private string _verificationUri = DefaultLink;
    private int _dotCount;
    private bool _closed;

    public MicrosoftSignInWindow()
    {
        InitializeComponent();
        _dots.Tick += (_, _) => WaitingText.Text = "Waiting for Microsoft" + new string('.', _dotCount = (_dotCount + 1) % 4);
        Closed += (_, _) =>
        {
            _closed = true;
            _dots.Stop();
            _attempt?.Cancel();
        };
    }

    private void Window_Loaded(object sender, RoutedEventArgs e) => _ = SignInAsync();

    private async Task SignInAsync()
    {
        _attempt?.Cancel();
        using var attempt = new CancellationTokenSource();
        _attempt = attempt;
        ShowStarting();

        try
        {
            var deviceCode = await _authService.BeginDeviceCodeAsync(attempt.Token);
            if (attempt.IsCancellationRequested)
                return;

            _verificationUri = deviceCode.VerificationUri;
            ShowCode(deviceCode.UserCode);

            var token = await _authService.WaitForMicrosoftTokenAsync(deviceCode, attempt.Token);
            if (attempt.IsCancellationRequested)
                return;

            StatusText.Text = "Microsoft approved the sign-in. Checking your Minecraft profile…";
            CodePanel.Visibility = Visibility.Collapsed;
            OpenBrowserButton.Visibility = Visibility.Collapsed;
            WaitingText.Text = "Checking";

            var authenticated = await _authService.FinishSignInAsync(token, attempt.Token);
            if (attempt.IsCancellationRequested || _closed)
                return;

            AccountStore.SaveMicrosoft(authenticated.Name, authenticated.Uuid, authenticated.RefreshToken);
            DialogResult = true;
        }
        catch (OperationCanceledException)
        {
            // Closed or restarted.
        }
        catch (Exception exception)
        {
            if (!_closed && !attempt.IsCancellationRequested)
                ShowError(exception.Message);
        }
        finally
        {
            if (ReferenceEquals(_attempt, attempt))
                _attempt = null;
        }
    }

    private void ShowStarting()
    {
        TitleText.Text = "Sign in with Microsoft";
        StatusText.Text = "Asking Microsoft for a sign-in code…";
        StatusText.Foreground = (Brush)FindResource("Ink2");
        CodePanel.Visibility = Visibility.Collapsed;
        RetryButton.Visibility = Visibility.Collapsed;
        OpenBrowserButton.Visibility = Visibility.Collapsed;
        WaitingText.Visibility = Visibility.Visible;
        _dots.Start();
    }

    private void ShowCode(string userCode)
    {
        UserCodeText.Text = userCode;
        LinkText.Inlines.Clear();
        LinkText.Inlines.Add(Uri.TryCreate(_verificationUri, UriKind.Absolute, out var uri)
            ? uri.Host.Replace("www.", "", StringComparison.Ordinal) + uri.AbsolutePath.TrimEnd('/')
            : "microsoft.com/link");
        StatusText.Text = "Three steps in your browser:";
        CodePanel.Visibility = Visibility.Visible;
        OpenBrowserButton.Visibility = Visibility.Visible;
    }

    private void ShowError(string message)
    {
        _dots.Stop();
        TitleText.Text = "Sign-in did not finish";
        StatusText.Text = message;
        StatusText.Foreground = (Brush)FindResource("Danger");
        CodePanel.Visibility = Visibility.Collapsed;
        OpenBrowserButton.Visibility = Visibility.Collapsed;
        WaitingText.Visibility = Visibility.Collapsed;
        RetryButton.Visibility = Visibility.Visible;
    }

    private void RetryButton_Click(object sender, RoutedEventArgs e) => _ = SignInAsync();

    private void OpenBrowserButton_Click(object sender, RoutedEventArgs e)
    {
        CopyCode(quiet: true);
        OpenMicrosoftPage();
    }

    private void OpenMicrosoftPage()
    {
        try
        {
            if (!Uri.TryCreate(_verificationUri, UriKind.Absolute, out var uri) || uri.Scheme != Uri.UriSchemeHttps)
                uri = new Uri(DefaultLink);
            Process.Start(new ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true });
        }
        catch
        {
            StatusText.Text = "Open microsoft.com/link in your browser and enter the code below.";
        }
    }

    private void CopyCodeButton_Click(object sender, RoutedEventArgs e) => CopyCode(quiet: false);

    private void CopyCode(bool quiet)
    {
        try
        {
            Clipboard.SetText(UserCodeText.Text);
            if (!quiet)
                CopyButton.Content = "Copied";
        }
        catch
        {
            // The clipboard can be locked by another program; the code is on screen anyway.
        }
    }

    private void CancelButton_Click(object sender, RoutedEventArgs e) => Close();

    private void Window_MouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.ButtonState == MouseButtonState.Pressed)
            DragMove();
    }
}
