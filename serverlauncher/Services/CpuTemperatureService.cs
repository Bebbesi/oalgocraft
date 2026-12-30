using System.Globalization;
using System.IO.MemoryMappedFiles;
using System.Management;
using System.Runtime.InteropServices;
using System.Text;
using LibreHardwareMonitor.Hardware;

namespace NeoForgeServerManager.Services;

public sealed record CpuTemperatureReading(
    double? Celsius,
    string DisplayText,
    string Source,
    string Detail);

/// <summary>
/// Multi-tier CPU temperature reader supporting AMD Zen 5 (Ryzen 9000) and Intel CPUs:
/// 1. LibreHardwareMonitorLib 0.9.6 (exact Tctl/Tdie / Package when PawnIO or Admin is present)
/// 2. HWiNFO64 shared memory (Global\HWiNFO_SENS_SM2, zero-admin)
/// 3. LibreHardwareMonitor / OpenHardwareMonitor WMI (zero-admin)
/// 4. AMD ADL2 user-mode SoC/APU die temperature via atiadlxx.dll (works on Ryzen 7000/9000 with iGPU without Admin/PawnIO)
/// 5. Windows ACPI / PerfCounter WMI thermal zones
/// </summary>
public sealed class CpuTemperatureService : IDisposable
{
    private static readonly TimeSpan WmiNegativeBackoff = TimeSpan.FromSeconds(60);
    private static readonly TimeSpan HwInfoNegativeBackoff = TimeSpan.FromSeconds(30);
    private static readonly int AdlOutputStructSize = Marshal.SizeOf<AdlPmLogDataOutput>();

    private readonly object _gate = new();
    private readonly byte[] _hwInfoLabelBuffer = new byte[128];
    private Computer? _lhmComputer;
    private bool _lhmAttempted;
    private bool _lhmHasTempSensor;
    private DateTime _hwInfoRetryAfterUtc = DateTime.MinValue;
    private DateTime _lhmWmiRetryAfterUtc = DateTime.MinValue;
    private DateTime _acpiWmiRetryAfterUtc = DateTime.MinValue;

    private nint _adlModule;
    private nint _adlContext;
    private int _adlAdapterIndex = -1;
    private bool _adlAttempted;
    private AdlMallocDelegate? _adlMallocCallback;
    private readonly List<nint> _adlAllocations = new();
    private Adl2QueryPmLogDataGet? _adlQueryPmLog;
    private Adl2MainControlDestroy? _adlDestroy;
    private AdlPmLogDataOutput _adlOutput = new()
    {
        Size = AdlOutputStructSize,
        Sensors = new AdlSingleSensorData[256]
    };

    private bool _disposed;

    public CpuTemperatureReading Read()
    {
        lock (_gate)
        {
            if (_disposed)
                return new CpuTemperatureReading(null, "Unavailable", "Disposed", "Temperature service disposed.");

            // Tier 1: LibreHardwareMonitorLib 0.9.6 (PawnIO / Admin -> exact Tctl/Tdie or Package)
            var lhm = TryReadLibreHardwareMonitor();
            if (lhm is not null) return lhm;

            // Tier 2: HWiNFO64 Shared Memory (zero-admin)
            var hwinfo = TryReadHwInfoSharedMemory();
            if (hwinfo is not null) return hwinfo;

            // Tier 3: LibreHardwareMonitor / OpenHardwareMonitor WMI
            var lhmWmi = TryReadLhmWmi();
            if (lhmWmi is not null) return lhmWmi;

            // Tier 4: AMD ADL2 user-mode Ryzen SoC / die temperature (atiadlxx.dll, zero-admin)
            var adl = TryReadAmdAdl2();
            if (adl is not null) return adl;

            // Tier 5: Windows ACPI / PerfCounter WMI thermal zones
            var acpi = TryReadWindowsAcpi();
            if (acpi is not null) return acpi;

            return new CpuTemperatureReading(
                null,
                "Unavailable",
                "None",
                "No readable CPU thermal sensor found. Install WHQL-signed PawnIO (https://pawnio.eu) or run elevated to read Ryzen/Intel MSR sensors.");
        }
    }

    private CpuTemperatureReading? TryReadLibreHardwareMonitor()
    {
        try
        {
            if (!_lhmAttempted)
            {
                _lhmAttempted = true;
                var comp = new Computer { IsCpuEnabled = true };
                comp.Open();
                _lhmComputer = comp;
                var probe = ExtractLhmCpuTemp(comp);
                _lhmHasTempSensor = probe is not null;
                if (probe is not null) return probe;
                // Close immediately if no sensors available (e.g. non-admin without PawnIO)
                try { comp.Close(); } catch { }
                _lhmComputer = null;
                return null;
            }
            if (_lhmComputer is not null && _lhmHasTempSensor)
            {
                return ExtractLhmCpuTemp(_lhmComputer);
            }
        }
        catch
        {
            try { _lhmComputer?.Close(); } catch { }
            _lhmComputer = null;
            _lhmHasTempSensor = false;
        }
        return null;
    }

    private static CpuTemperatureReading? ExtractLhmCpuTemp(Computer comp)
    {
        double? bestPreferred = null;
        string? bestName = null;
        int bestRank = int.MaxValue;
        double? maxCore = null;

        foreach (var hw in comp.Hardware)
        {
            if (hw.HardwareType != HardwareType.Cpu) continue;
            hw.Update();
            foreach (var sensor in hw.Sensors)
            {
                if (sensor.SensorType != SensorType.Temperature || sensor.Value is not { } raw) continue;
                double val = raw;
                if (val is < 5.0 or > 130.0) continue;
                var name = sensor.Name ?? "";
                int rank = GetSensorRank(name);
                if (rank < bestRank)
                {
                    bestRank = rank;
                    bestPreferred = val;
                    bestName = name;
                }
                if (maxCore is null || val > maxCore.Value) maxCore = val;
            }
        }

        var chosen = bestPreferred ?? maxCore;
        if (chosen is null) return null;
        var label = string.IsNullOrWhiteSpace(bestName) ? "CPU" : bestName;
        return new CpuTemperatureReading(chosen.Value, $"{chosen.Value:F0}°C", "LibreHardwareMonitor", $"LibreHardwareMonitor ({label}): {chosen.Value:F1}°C");
    }

    private static int GetSensorRank(string name)
    {
        if (name.Contains("Tctl/Tdie", StringComparison.OrdinalIgnoreCase)) return 0;
        if (name.Contains("Package", StringComparison.OrdinalIgnoreCase)) return 1;
        if (name.Contains("Tdie", StringComparison.OrdinalIgnoreCase)) return 2;
        if (name.Contains("CCD1", StringComparison.OrdinalIgnoreCase)) return 3;
        if (name.Contains("Core Average", StringComparison.OrdinalIgnoreCase)) return 4;
        if (name.Contains("Core Max", StringComparison.OrdinalIgnoreCase)) return 5;
        return 10;
    }

    private CpuTemperatureReading? TryReadHwInfoSharedMemory()
    {
        if (DateTime.UtcNow < _hwInfoRetryAfterUtc) return null;
        try
        {
            using var mmf = MemoryMappedFile.OpenExisting(@"Global\HWiNFO_SENS_SM2", MemoryMappedFileRights.Read);
            using var accessor = mmf.CreateViewAccessor(0, 0, MemoryMappedFileAccess.Read);
            var sig = accessor.ReadUInt32(0);
            if (sig != 0x53695748) return null; // "HWiS"
            // HWiNFO_SENSORS_SHARED_MEM2 (#pragma pack(1)):
            // 0:dwSignature(4) 4:dwVersion(4) 8:dwRevision(4) 12:poll_time(8)
            // 20:dwOffsetOfSensorSection(4) 24:dwSizeOfSensorElement(4) 28:dwNumSensorElements(4)
            // 32:dwOffsetOfReadingSection(4) 36:dwSizeOfReadingElement(4) 40:dwNumReadingElements(4)
            var offsetReading = accessor.ReadUInt32(32);
            var sizeReading = accessor.ReadUInt32(36);
            var numReading = accessor.ReadUInt32(40);
            if (sizeReading < 292 || numReading == 0 || numReading > 4096) return null;

            double? best = null;
            int bestRank = int.MaxValue;
            var labelBytes = _hwInfoLabelBuffer;

            for (uint i = 0; i < numReading; i++)
            {
                long pos = offsetReading + (long)i * sizeReading;
                if (pos < 0 || pos + 292 > accessor.Capacity) break;
                var type = accessor.ReadUInt32(pos);
                if (type != 1) continue; // SENSOR_TYPE_TEMP = 1
                accessor.ReadArray(pos + 12, labelBytes, 0, 128);
                var label = ReadNullTerminatedAscii(labelBytes);
                if (!label.Contains("CPU", StringComparison.OrdinalIgnoreCase) &&
                    !label.Contains("Tctl", StringComparison.OrdinalIgnoreCase) &&
                    !label.Contains("Tdie", StringComparison.OrdinalIgnoreCase))
                    continue;
                var val = accessor.ReadDouble(pos + 284);
                if (val is < 5.0 or > 130.0) continue;
                int rank = GetSensorRank(label);
                if (rank < bestRank)
                {
                    bestRank = rank;
                    best = val;
                }
            }
            if (best is not null)
                return new CpuTemperatureReading(best.Value, $"{best.Value:F0}°C", "HWiNFO64", $"HWiNFO64 Shared Memory: {best.Value:F1}°C");
        }
        catch { }
        _hwInfoRetryAfterUtc = DateTime.UtcNow.Add(HwInfoNegativeBackoff);
        return null;
    }

    private CpuTemperatureReading? TryReadLhmWmi()
    {
        if (DateTime.UtcNow < _lhmWmiRetryAfterUtc) return null;
        foreach (var ns in new[] { @"root\LibreHardwareMonitor", @"root\OpenHardwareMonitor" })
        {
            try
            {
                using var searcher = new ManagementObjectSearcher(ns, "SELECT Name, Value FROM Sensor WHERE SensorType='Temperature'");
                using var results = searcher.Get();
                double? best = null;
                int bestRank = int.MaxValue;
                foreach (ManagementObject obj in results)
                using (obj)
                {
                    var name = obj["Name"]?.ToString() ?? "";
                    if (!name.Contains("CPU", StringComparison.OrdinalIgnoreCase) &&
                        !name.Contains("Core", StringComparison.OrdinalIgnoreCase) &&
                        !name.Contains("Tctl", StringComparison.OrdinalIgnoreCase) &&
                        !name.Contains("Tdie", StringComparison.OrdinalIgnoreCase))
                        continue;
                    if (TryConvertDouble(obj["Value"], out var val) && val is >= 5.0 and <= 130.0)
                    {
                        var rank = GetSensorRank(name);
                        if (rank < bestRank)
                        {
                            bestRank = rank;
                            best = val;
                        }
                    }
                }
                if (best is not null)
                    return new CpuTemperatureReading(best.Value, $"{best.Value:F0}°C", ns, $"WMI ({ns}): {best.Value:F1}°C");
            }
            catch { }
        }
        _lhmWmiRetryAfterUtc = DateTime.UtcNow.Add(WmiNegativeBackoff);
        return null;
    }

    private CpuTemperatureReading? TryReadAmdAdl2()
    {
        try
        {
            if (!_adlAttempted)
            {
                _adlAttempted = true;
                InitAmdAdl2();
            }
            if (_adlContext == nint.Zero || _adlAdapterIndex < 0 || _adlQueryPmLog is null)
                return null;

            _adlOutput.Size = AdlOutputStructSize;
            Array.Clear(_adlOutput.Sensors);
            if (_adlQueryPmLog(_adlContext, _adlAdapterIndex, ref _adlOutput) != 0)
                return null;
            var output = _adlOutput;

            // ADL_PMLOG_TEMPERATURE_SOC = 29 (Ryzen I/O die / SoC sensor), ADL_PMLOG_TEMPERATURE_GFX = 28
            if (output.Sensors[29].Supported != 0 && output.Sensors[29].Value is >= 5 and <= 130)
            {
                double val = output.Sensors[29].Value;
                return new CpuTemperatureReading(
                    val,
                    $"{val:F0}°C (SoC)",
                    "AMD ADL2",
                    $"AMD Ryzen SoC die temperature via user-mode ADL2: {val:F0}°C (install PawnIO for Core Tctl/Tdie).");
            }
            if (output.Sensors[28].Supported != 0 && output.Sensors[28].Value is >= 5 and <= 130)
            {
                double val = output.Sensors[28].Value;
                return new CpuTemperatureReading(
                    val,
                    $"{val:F0}°C (Die)",
                    "AMD ADL2",
                    $"AMD Ryzen APU die temperature via user-mode ADL2: {val:F0}°C.");
            }
        }
        catch { }
        return null;
    }

    private void InitAmdAdl2()
    {
        if (!NativeLibrary.TryLoad("atiadlxx.dll", out _adlModule))
            return;

        if (!NativeLibrary.TryGetExport(_adlModule, "ADL2_Main_Control_Create", out var pCreate) ||
            !NativeLibrary.TryGetExport(_adlModule, "ADL2_Main_Control_Destroy", out var pDestroy) ||
            !NativeLibrary.TryGetExport(_adlModule, "ADL2_Adapter_NumberOfAdapters_Get", out var pNum) ||
            !NativeLibrary.TryGetExport(_adlModule, "ADL2_New_QueryPMLogData_Get", out var pPmLog))
        {
            ReleaseAdlResources();
            return;
        }

        var create = Marshal.GetDelegateForFunctionPointer<Adl2MainControlCreate>(pCreate);
        _adlDestroy = Marshal.GetDelegateForFunctionPointer<Adl2MainControlDestroy>(pDestroy);
        var getNum = Marshal.GetDelegateForFunctionPointer<Adl2AdapterNumberOfAdaptersGet>(pNum);
        _adlQueryPmLog = Marshal.GetDelegateForFunctionPointer<Adl2QueryPmLogDataGet>(pPmLog);

        _adlMallocCallback = size =>
        {
            var ptr = Marshal.AllocHGlobal(Math.Max(1, size));
            _adlAllocations.Add(ptr);
            return ptr;
        };

        if (create(_adlMallocCallback, 1, out _adlContext) != 0 || _adlContext == nint.Zero)
        {
            _adlContext = nint.Zero;
            ReleaseAdlResources();
            return;
        }

        if (getNum(_adlContext, out var numAdapters) != 0 || numAdapters <= 0)
        {
            ReleaseAdlResources();
            return;
        }

        for (var i = 0; i < numAdapters; i++)
        {
            var probe = new AdlPmLogDataOutput
            {
                Size = AdlOutputStructSize,
                Sensors = new AdlSingleSensorData[256]
            };
            if (_adlQueryPmLog(_adlContext, i, ref probe) == 0 &&
                ((probe.Sensors[29].Supported != 0 && probe.Sensors[29].Value is >= 5 and <= 130) ||
                 (probe.Sensors[28].Supported != 0 && probe.Sensors[28].Value is >= 5 and <= 130)))
            {
                _adlAdapterIndex = i;
                break;
            }
        }
        if (_adlAdapterIndex < 0)
            ReleaseAdlResources();
    }

    private void ReleaseAdlResources()
    {
        if (_adlContext != nint.Zero && _adlDestroy is not null)
        {
            try { _adlDestroy(_adlContext); } catch { }
            _adlContext = nint.Zero;
        }
        foreach (var ptr in _adlAllocations)
        {
            try { Marshal.FreeHGlobal(ptr); } catch { }
        }
        _adlAllocations.Clear();
        if (_adlModule != nint.Zero)
        {
            try { NativeLibrary.Free(_adlModule); } catch { }
            _adlModule = nint.Zero;
        }
        _adlQueryPmLog = null;
        _adlDestroy = null;
        _adlMallocCallback = null;
    }

    private CpuTemperatureReading? TryReadWindowsAcpi()
    {
        if (DateTime.UtcNow < _acpiWmiRetryAfterUtc) return null;
        try
        {
            using var searcher = new ManagementObjectSearcher(@"root\WMI", "SELECT CurrentTemperature FROM MSAcpi_ThermalZoneTemperature");
            using var results = searcher.Get();
            foreach (ManagementObject obj in results)
            using (obj)
            {
                if (TryConvertDouble(obj["CurrentTemperature"], out var raw))
                {
                    var celsius = (raw / 10.0) - 273.15;
                    if (celsius is >= 5.0 and <= 130.0)
                        return new CpuTemperatureReading(celsius, $"{celsius:F0}°C", "ACPI WMI", $"Windows ACPI Thermal Zone: {celsius:F1}°C");
                }
            }
        }
        catch { }

        try
        {
            using var searcher = new ManagementObjectSearcher(@"root\CIMV2", "SELECT HighPrecisionTemperature, Temperature FROM Win32_PerfFormattedData_Counters_ThermalZoneInformation");
            using var results = searcher.Get();
            foreach (ManagementObject obj in results)
            using (obj)
            {
                if (TryConvertDouble(obj["HighPrecisionTemperature"], out var hp) && hp > 0)
                {
                    var celsius = (hp / 10.0) - 273.15;
                    if (celsius is >= 5.0 and <= 130.0)
                        return new CpuTemperatureReading(celsius, $"{celsius:F0}°C", "ThermalZone", $"Windows ThermalZoneInformation: {celsius:F1}°C");
                }
                if (TryConvertDouble(obj["Temperature"], out var t) && t > 273)
                {
                    var celsius = t - 273.15;
                    if (celsius is >= 5.0 and <= 130.0)
                        return new CpuTemperatureReading(celsius, $"{celsius:F0}°C", "ThermalZone", $"Windows ThermalZoneInformation: {celsius:F1}°C");
                }
            }
        }
        catch { }

        _acpiWmiRetryAfterUtc = DateTime.UtcNow.Add(WmiNegativeBackoff);
        return null;
    }

    private static bool TryConvertDouble(object? raw, out double value)
    {
        if (raw is null) { value = 0; return false; }
        if (raw is string text)
            return double.TryParse(text, NumberStyles.Float, CultureInfo.InvariantCulture, out value);
        try
        {
            value = Convert.ToDouble(raw, CultureInfo.InvariantCulture);
            return true;
        }
        catch (Exception ex) when (ex is FormatException or InvalidCastException or OverflowException)
        {
            value = 0;
            return false;
        }
    }

    private static string ReadNullTerminatedAscii(byte[] bytes)
    {
        var len = Array.IndexOf(bytes, (byte)0);
        if (len < 0) len = bytes.Length;
        return Encoding.ASCII.GetString(bytes, 0, len);
    }

    public void Dispose()
    {
        lock (_gate)
        {
            if (_disposed) return;
            _disposed = true;
            try { _lhmComputer?.Close(); } catch { }
            _lhmComputer = null;
            ReleaseAdlResources();
        }
    }

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate nint AdlMallocDelegate(int size);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int Adl2MainControlCreate(AdlMallocDelegate callback, int enumConnectedAdapters, out nint context);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int Adl2MainControlDestroy(nint context);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int Adl2AdapterNumberOfAdaptersGet(nint context, out int numAdapters);

    [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
    private delegate int Adl2QueryPmLogDataGet(nint context, int adapterIndex, ref AdlPmLogDataOutput output);

    [StructLayout(LayoutKind.Sequential)]
    private struct AdlSingleSensorData
    {
        public int Supported;
        public int Value;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct AdlPmLogDataOutput
    {
        public int Size;
        [MarshalAs(UnmanagedType.ByValArray, SizeConst = 256)]
        public AdlSingleSensorData[] Sensors;
    }
}
