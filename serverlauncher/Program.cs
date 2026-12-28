using NeoForgeServerManager.Services;

namespace NeoForgeServerManager;

internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        var autostartServer = DrakeWatchdogService.HasAutostartArg(args);
        ApplicationConfiguration.Initialize();
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
        Application.ThreadException += (_, eventArgs) =>
        {
            var logPath = WriteCrashLog("Windows Forms thread", eventArgs.Exception);
            MessageBox.Show($"OalgoCraft Server encountered an error and must close.\n\n{eventArgs.Exception.Message}\n\nDetails saved to:\n{logPath}", "OalgoCraft Server error", MessageBoxButtons.OK, MessageBoxIcon.Error);
            Application.Exit();
        };
        AppDomain.CurrentDomain.UnhandledException += (_, eventArgs) =>
        {
            var exception = eventArgs.ExceptionObject as Exception ?? new Exception(eventArgs.ExceptionObject?.ToString() ?? "Unknown unhandled exception.");
            WriteCrashLog("AppDomain", exception);
        };

        try
        {
            Application.Run(new MainForm(autostartServer));
        }
        catch (Exception exception)
        {
            var logPath = WriteCrashLog("Application startup or message loop", exception);
            MessageBox.Show($"OalgoCraft Server encountered an error and must close.\n\n{exception.Message}\n\nDetails saved to:\n{logPath}", "OalgoCraft Server error", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private static string WriteCrashLog(string source, Exception exception)
    {
        var directory = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OalgoCraftServer");
        var path = Path.Combine(directory, "crash.log");
        try
        {
            Directory.CreateDirectory(directory);
            File.AppendAllText(path, $"[{DateTimeOffset.Now:O}] {source}{Environment.NewLine}{exception}{Environment.NewLine}{new string('-', 72)}{Environment.NewLine}");
        }
        catch { }
        return path;
    }
}
