using System.Windows;
using System.Windows.Input;
using OalgoCraft.Launcher.Services;

namespace OalgoCraft.Launcher;

public partial class ModUpdateWindow : Window
{
    public bool UpdateChosen { get; private set; }

    public ModUpdateWindow(ModUpdateDiff diff, bool isPlayRecheck = false)
    {
        InitializeComponent();
        SummaryText.Text = diff.SummaryText + " — Update now?";
        DetailsExpander.Header = $"Show changed mods ({diff.TotalChanges})";
        ChangeList.ItemsSource = diff.ChangeLines;
        LaterButton.Content = isPlayRecheck ? "Play anyway" : "Later";
        if (isPlayRecheck)
            TitleText.Text = "Update mods before playing?";
    }

    private void UpdateNowButton_Click(object sender, RoutedEventArgs e)
    {
        UpdateChosen = true;
        DialogResult = true;
    }

    private void LaterButton_Click(object sender, RoutedEventArgs e)
    {
        UpdateChosen = false;
        DialogResult = false;
    }

    private void Window_MouseLeftButtonDown(object sender, MouseButtonEventArgs e)
    {
        if (e.ChangedButton == MouseButton.Left && e.ButtonState == MouseButtonState.Pressed)
        {
            try { DragMove(); }
            catch (InvalidOperationException) { }
        }
    }
}
