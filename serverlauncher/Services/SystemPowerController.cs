using System.Diagnostics;
using Microsoft.Win32;

namespace NeoForgeServerManager.Services;

public interface ISystemPowerController
{
    TimeSpan GetSystemUptime();
    bool IsAutostartRegistered();
    void SetAutostartRegistered(bool enabled, string exePath);
    string FormatAutostartCommand(string exePath);
    void ScheduleWindowsReboot(int delaySeconds, string comment);
    void CancelWindowsReboot();
}

/// <summary>
/// Windows host power &amp; HKCU Run autostart controller used by Watchdog Drake.
/// Abstracted behind <see cref="ISystemPowerController"/> so unit tests can verify
/// reboot/autostart workflows without rebooting the host machine.
/// </summary>
public sealed class WindowsSystemPowerController : ISystemPowerController
{
    public const string RunRegistrySubKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    public const string AutostartValueName = "OalgoCraftServer";

    public TimeSpan GetSystemUptime() => TimeSpan.FromMilliseconds(Math.Max(0, Environment.TickCount64));

    public string FormatAutostartCommand(string exePath)
    {
        var trimmed = (exePath ?? "").Trim().Trim('"');
        return $"\"{trimmed}\" {DrakeWatchdogService.AutostartArg}";
    }

    public bool IsAutostartRegistered()
    {
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(RunRegistrySubKey, writable: false);
            var val = key?.GetValue(AutostartValueName) as string;
            return !string.IsNullOrWhiteSpace(val);
        }
        catch
        {
            return false;
        }
    }

    public void SetAutostartRegistered(bool enabled, string exePath)
    {
        using var key = Registry.CurrentUser.OpenSubKey(RunRegistrySubKey, writable: true)
            ?? Registry.CurrentUser.CreateSubKey(RunRegistrySubKey, writable: true);
        if (key is null) return;

        if (enabled)
        {
            key.SetValue(AutostartValueName, FormatAutostartCommand(exePath), RegistryValueKind.String);
        }
        else if (key.GetValue(AutostartValueName) is not null)
        {
            key.DeleteValue(AutostartValueName, throwOnMissingValue: false);
        }
    }

    public void ScheduleWindowsReboot(int delaySeconds, string comment)
    {
        var clampedDelay = Math.Clamp(delaySeconds, 0, 3600);
        var safeComment = (comment ?? "").Replace('"', '\'');
        var psi = new ProcessStartInfo("shutdown.exe", $"/r /t {clampedDelay} /c \"{safeComment}\"")
        {
            CreateNoWindow = true,
            UseShellExecute = false
        };
        using var proc = Process.Start(psi);
        proc?.WaitForExit(5000);
    }

    public void CancelWindowsReboot()
    {
        var psi = new ProcessStartInfo("shutdown.exe", "/a")
        {
            CreateNoWindow = true,
            UseShellExecute = false
        };
        using var proc = Process.Start(psi);
        proc?.WaitForExit(5000);
    }
}
