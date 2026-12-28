using System.ComponentModel;
using System.IO;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using OalgoCraft.Launcher.Services;

namespace OalgoCraft.Launcher;

/// <summary>The player's own mods: lists them, adds jars and removes them.</summary>
public partial class CustomModsWindow : Window
{
    private readonly CustomModsService _mods;
    private bool _adding;

    public CustomModsWindow(CustomModsService mods)
    {
        _mods = mods;
        InitializeComponent();
        ShowMods();
    }

    private void ShowMods()
    {
        try
        {
            var ready = _mods.IsReady;
            var mods = _mods.List();
            ModList.ItemsSource = mods;
            EmptyText.Text = ready
                ? "No custom mods yet."
                : "The pack is not installed yet. Press Play or Repair files first, then add your mods.";
            EmptyText.Visibility = mods.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            AddButton.IsEnabled = ready && !_adding;
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            ShowMessage("The mods folder could not be read: " + exception.Message, error: true);
        }
    }

    private void ShowMessage(string text, bool error)
    {
        MessageText.Text = text;
        MessageText.Foreground = (Brush)FindResource(error ? "Danger" : "Good");
        MessageText.Visibility = Visibility.Visible;
    }

    private async void AddButton_Click(object sender, RoutedEventArgs e)
    {
        var dialog = new Microsoft.Win32.OpenFileDialog
        {
            Title = "Choose mods to add",
            Filter = "Minecraft mods (*.jar)|*.jar",
            Multiselect = true
        };
        if (dialog.ShowDialog(this) != true)
            return;

        SetAdding(true);
        try
        {
            var files = dialog.FileNames;
            var result = await Task.Run(() => _mods.Add(files));
            var lines = new List<string>();
            if (result.Added.Count > 0)
                lines.Add($"{result.Added.Count} mod{(result.Added.Count == 1 ? "" : "s")} added.");
            lines.AddRange(result.Problems.Take(4));
            if (result.Problems.Count > 4)
                lines.Add($"{result.Problems.Count - 4} more files could not be added.");
            ShowMessage(string.Join("\n", lines), error: result.Problems.Count > 0);
        }
        catch (Exception exception)
        {
            ShowMessage(exception.Message, error: true);
        }
        finally
        {
            SetAdding(false);
            ShowMods();
        }
    }

    private void SetAdding(bool adding)
    {
        _adding = adding;
        AddButton.IsEnabled = !adding;
        AddButton.Content = adding ? "Adding…" : "Add mods…";
        ModList.IsEnabled = !adding;
        CloseButton.IsEnabled = !adding;
    }

    private void RemoveButton_Click(object sender, RoutedEventArgs e)
    {
        if (_adding)
            return;
        if ((sender as FrameworkElement)?.DataContext is not CustomMod mod)
            return;
        if (MessageBox.Show(this, $"Remove {mod.Name}?\n\nThe file is deleted from the game's mods folder.",
                "Remove custom mod", MessageBoxButton.YesNo, MessageBoxImage.Question) != MessageBoxResult.Yes)
            return;
        try
        {
            _mods.Remove(mod.Name);
            ShowMessage($"{mod.Name} removed.", error: false);
        }
        catch (InvalidOperationException exception)
        {
            ShowMessage(exception.Message, error: true);
        }
        ShowMods();
    }

    // The files are still being copied: Play must wait until they are all there.
    protected override void OnClosing(CancelEventArgs e)
    {
        e.Cancel = _adding;
        base.OnClosing(e);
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
