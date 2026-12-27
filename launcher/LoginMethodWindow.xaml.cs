using System.Windows;
using System.Windows.Input;
using OalgoCraft.Launcher.Models;

namespace OalgoCraft.Launcher;

/// <summary>Asks how to sign in. The owner opens the chosen sign-in window, so only one dialog is on screen.</summary>
public partial class LoginMethodWindow : Window
{
    public AccountMode? Choice { get; private set; }

    public LoginMethodWindow()
    {
        InitializeComponent();
    }

    private void MicrosoftButton_Click(object sender, RoutedEventArgs e) => Choose(AccountMode.Microsoft);

    private void OfflineButton_Click(object sender, RoutedEventArgs e) => Choose(AccountMode.Offline);

    private void Choose(AccountMode mode)
    {
        Choice = mode;
        DialogResult = true;
    }

    private void CancelButton_Click(object sender, RoutedEventArgs e) => Close();

    private void Window_MouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.ButtonState == MouseButtonState.Pressed)
            DragMove();
    }

    /// <summary>Runs the whole sign-in: the choice, then the chosen window. True when an account was saved.</summary>
    public static bool Run(Window owner)
    {
        while (true)
        {
            var chooser = new LoginMethodWindow { Owner = owner };
            if (chooser.ShowDialog() != true || chooser.Choice is null)
                return false;

            Window signIn = chooser.Choice == AccountMode.Microsoft
                ? new MicrosoftSignInWindow { Owner = owner }
                : new OfflineLoginWindow { Owner = owner };
            if (signIn.ShowDialog() == true)
                return true;
            // Cancelled: go back to the choice.
        }
    }
}
