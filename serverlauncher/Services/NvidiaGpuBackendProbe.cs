namespace NeoForgeServerManager.Services;

public sealed record GpuBackendProbeResult(bool Passed, string Backend, string DeviceName, TimeSpan Elapsed, string Message);

/// <summary>Verifies NVIDIA CUDA driver and GPU kernel execution for GPUCraft.</summary>
public static class NvidiaGpuBackendProbe
{
    public static (GpuBackendProbeResult Result, NvrtcInfo? Runtime) TestPreferredBackend()
    {
        var runtime = NvidiaToolkitDetector.Detect(refresh: true);
        var device = CudaDriverProbe.Inspect(refresh: true);
        if (!device.Available)
        {
            return (new GpuBackendProbeResult(false, "CPU", "No NVIDIA CUDA device", TimeSpan.Zero,
                $"CUDA driver check failed: {device.Error}"), runtime);
        }

        var cuda = CudaDriverProbe.RunVectorAddSmokeTest();
        if (cuda.Passed)
        {
            var toolkitNote = runtime.SupportedForGpuCraft
                ? $"CUDA Toolkit {runtime.Version} detected."
                : "CUDA Toolkit 12.x not installed yet (needed to compile gpucraft_cuda.dll).";
            return (new GpuBackendProbeResult(true, "CUDA", device.Name, cuda.Elapsed,
                $"CUDA driver smoke kernel passed on {device.Name} ({cuda.Elapsed.TotalMilliseconds:F1} ms). {toolkitNote}"), runtime);
        }

        return (new GpuBackendProbeResult(false, "CPU", device.Name, cuda.Elapsed,
            $"CUDA kernel smoke test failed on {device.Name}: {cuda.Message}"), runtime);
    }
}
