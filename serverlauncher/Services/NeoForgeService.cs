using System.Diagnostics;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Xml.Linq;

namespace NeoForgeServerManager.Services;

public sealed class NeoForgeService
{
    private const string MetadataUrl = "https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml";
    private static readonly HttpClient Client = new() { Timeout = TimeSpan.FromMinutes(3) };

    /// <summary>NeoForge builds for the pack's Minecraft version, newest first. 26.x builds are all betas so far.</summary>
    public async Task<IReadOnlyList<string>> GetTargetVersionsAsync(CancellationToken cancellationToken = default)
    {
        using var response = await Client.GetAsync(MetadataUrl, cancellationToken);
        response.EnsureSuccessStatusCode();
        await using var stream = await response.Content.ReadAsStreamAsync(cancellationToken);
        var document = await XDocument.LoadAsync(stream, LoadOptions.None, cancellationToken);
        return document.Descendants().Where(node => node.Name.LocalName == "version")
            .Select(node => node.Value.Trim())
            .Where(version => PackPlatform.IsTargetNeoForge(version) && Regex.IsMatch(version, @"^\d+(?:\.\d+){2,3}(?:-[A-Za-z0-9.-]+)?$"))
            .Distinct(StringComparer.Ordinal)
            .Order(Comparer<string>.Create(PackPlatform.CompareVersions))
            .Reverse()
            .ToArray();
    }

    public async Task InstallServerAsync(string version, string directory, string javaPath, IProgress<string> progress, CancellationToken cancellationToken = default)
    {
        if (!PackPlatform.IsTargetNeoForge(version) || !Regex.IsMatch(version, @"^\d+(?:\.\d+){2,3}(?:-[A-Za-z0-9.-]+)?$"))
            throw new InvalidOperationException($"Enter a NeoForge build for Minecraft {PackPlatform.Minecraft} (for example, {PackPlatform.NeoForge}).");
        if (string.IsNullOrWhiteSpace(directory)) throw new InvalidOperationException("Choose a server folder first.");
        var java = await JavaDiscovery.InspectAsync(javaPath, cancellationToken);
        if (!java.IsCompatible) throw new InvalidOperationException($"Minecraft {PackPlatform.Minecraft} requires Java {PackPlatform.JavaMajor} or newer. Found Java {java.VersionText}.");

        Directory.CreateDirectory(directory);
        var installerName = $"neoforge-{version}-installer.jar";
        var installerPath = Path.Combine(directory, installerName);
        var installerUrl = $"https://maven.neoforged.net/releases/net/neoforged/neoforge/{version}/{installerName}";
        var expectedSha256 = (await Client.GetStringAsync(installerUrl + ".sha256", cancellationToken)).Trim();
        if (!Regex.IsMatch(expectedSha256, "^[0-9a-fA-F]{64}$"))
            throw new InvalidDataException("NeoForge's checksum for its installer could not be read. Try again later.");

        var needsDownload = !File.Exists(installerPath) ||
            !ComputeSha256(installerPath).Equals(expectedSha256, StringComparison.OrdinalIgnoreCase);
        if (needsDownload)
        {
            progress.Report($"Downloading NeoForge {version} installer…");
            using var response = await Client.GetAsync(installerUrl, HttpCompletionOption.ResponseHeadersRead, cancellationToken);
            response.EnsureSuccessStatusCode();
            var temporary = installerPath + ".download";
            try
            {
                await using (var remote = await response.Content.ReadAsStreamAsync(cancellationToken))
                await using (var local = new FileStream(temporary, FileMode.Create, FileAccess.Write, FileShare.None, 81920, useAsync: true))
                {
                    await remote.CopyToAsync(local, cancellationToken);
                    await local.FlushAsync(cancellationToken);
                }
                if (!ComputeSha256(temporary).Equals(expectedSha256, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException($"Downloaded NeoForge {version} installer failed SHA-256 verification.");
                File.Move(temporary, installerPath, true);
            }
            finally
            {
                try
                {
                    if (File.Exists(temporary)) File.Delete(temporary);
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
            }
        }

        progress.Report("Running the NeoForge server installer…");
        var start = new ProcessStartInfo
        {
            FileName = java.Executable,
            WorkingDirectory = directory,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true
        };
        start.ArgumentList.Add("-jar");
        start.ArgumentList.Add(installerPath);
        start.ArgumentList.Add("--installServer");
        using var process = Process.Start(start) ?? throw new InvalidOperationException("Could not start the NeoForge installer.");
        var output = new Queue<string>(12);
        var outputLock = new object();
        void RecordLine(string? line)
        {
            if (line is null) return;
            lock (outputLock)
            {
                if (output.Count >= 12) output.Dequeue();
                output.Enqueue(line);
            }
            progress.Report(line);
        }
        process.OutputDataReceived += (_, e) => RecordLine(e.Data);
        process.ErrorDataReceived += (_, e) => RecordLine(e.Data);
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        try
        {
            await process.WaitForExitAsync(cancellationToken);
            try { process.WaitForExit(1500); } catch { }
        }
        catch (OperationCanceledException) { try { process.Kill(entireProcessTree: true); } catch { } throw; }
        if (process.ExitCode != 0)
        {
            string tail;
            lock (outputLock) tail = string.Join(Environment.NewLine, output);
            throw new InvalidOperationException($"NeoForge installer exited with code {process.ExitCode}. {tail}");
        }
        if (!File.Exists(Path.Combine(directory, "run.bat")))
            throw new InvalidOperationException("Installer completed but run.bat was not created. Check the installer output and selected folder.");
        progress.Report("NeoForge server installation completed. Review the EULA before starting the server.");
    }

    private static string ComputeSha256(string path)
    {
        using var stream = File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(stream));
    }
}
