using System.Globalization;
using System.IO.Compression;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace NeoForgeServerManager.Services;

public sealed class SimpleBackupsConfig
{
    // Root common.toml
    public bool Enabled { get; set; } = true;
    public string BackupType { get; set; } = "INCREMENTAL";
    public bool SaveAll { get; set; } = true;
    public bool CaptureLatestLog { get; set; } = true;
    public int FullBackupTimer { get; set; } = 525960;
    public int BackupChainsToKeep { get; set; } = 5;
    public int Timer { get; set; } = 120;
    public int CompressionLevel { get; set; } = 1;
    public bool SendMessages { get; set; } = true;
    public string MaxDiskSize { get; set; } = "5 GB";
    public string OutputPath { get; set; } = "simplebackups";
    public string BackupFormat { get; set; } = "ZIP";
    public bool PreCopy { get; set; } = true;
    public string SbkAlgorithm { get; set; } = "LZMA2";
    public bool NoPlayerBackups { get; set; } = false;
    public int NoPlayerBackupCount { get; set; } = 1;
    public int NoPlayerBackupTimer { get; set; } = 0;
    public bool CreateSubDirs { get; set; } = true;
    public bool UseTickCounter { get; set; } = false;

    // [error_handling]
    public bool CollectErrors { get; set; } = true;
    public bool DeleteUnfinishedBackup { get; set; } = true;

    // [to_ignore]
    public bool IgnoreTempFiles { get; set; } = true;
    public string IgnoredPaths { get; set; } = "";
    public string IgnoredFiles { get; set; } = "";
    public string IgnoredFilesRegex { get; set; } = "";

    // [mod_compat]
    public bool Mc2Discord { get; set; } = true;
    public bool OnlyFavorites { get; set; } = false;

    // server.toml
    public bool CommandsCheatsDisabled { get; set; } = false;
    public bool MessagesForEveryone { get; set; } = true;

    public bool CommonExists { get; set; }
    public bool ServerExists { get; set; }
}

public sealed record SimpleBackupsOptionDef(
    string Key,
    string Section,
    string Category,
    ServerPropertyKind Kind,
    string[]? EnumOptions,
    int MinValue,
    int MaxValue,
    string Description,
    Func<SimpleBackupsConfig, string> Getter,
    Action<SimpleBackupsConfig, string> Setter);

public sealed record BackupRestorePoint(
    string WorldName,
    string ChainName,
    string ChainDirectory,
    string SnapshotName,
    string ArchivePath,
    string BackupType,
    string Format,
    bool IsFull,
    long SizeBytes,
    DateTimeOffset TimestampUtc,
    IReadOnlyList<string> RestoreSequencePaths,
    string? LogFilePath);

public sealed record BackupChainInfo(
    string WorldName,
    string ChainName,
    string ChainDirectory,
    string BackupType,
    string Format,
    long TotalSizeBytes,
    DateTimeOffset LastUpdatedUtc,
    IReadOnlyList<BackupRestorePoint> RestorePoints);

public sealed record SimpleBackupsInventory(
    string OutputDirectory,
    IReadOnlyList<BackupChainInfo> Chains,
    IReadOnlyList<BackupRestorePoint> RestorePoints,
    long TotalDiskBytes,
    long MaxDiskBytes,
    DateTimeOffset? NewestBackupUtc);

public sealed record SimpleBackupsLogEvent(
    string StatusText,
    bool IsRunning,
    bool IsCompleted,
    bool IsError);

public static class SimpleBackupsService
{
    public const string CatGeneral = "Generali & Pianificazione";
    public const string CatFormat = "Formato & Prestazioni";
    public const string CatPlayers = "Giocatori & Messaggi";
    public const string CatErrors = "Errori & Esclusioni";

    public static readonly string[] CategoryOrder = { CatGeneral, CatFormat, CatPlayers, CatErrors };

    private static readonly Regex StorageSizeRegex = new(
        @"^\s*(\d+(?:\.\d+)?)\s+(B|KB|MB|GB|TB)\s*$",
        RegexOptions.Compiled | RegexOptions.IgnoreCase);

    public static readonly IReadOnlyList<SimpleBackupsOptionDef> Schema = new SimpleBackupsOptionDef[]
    {
        // 1. Generali & Pianificazione
        new("enabled", "", CatGeneral, ServerPropertyKind.Bool, null, 0, 0,
            "Abilita o disabilita i backup automatici di SimpleBackups.",
            c => BoolStr(c.Enabled), (c, v) => c.Enabled = ParseBool(v, true)),
        new("backupType", "", CatGeneral, ServerPropertyKind.Enum, new[] { "INCREMENTAL", "DIFFERENTIAL", "FULL_BACKUPS" }, 0, 0,
            "Tipo di catena: INCREMENTAL (solo differenze dall'ultimo), DIFFERENTIAL (dal full) o FULL_BACKUPS.",
            c => c.BackupType, (c, v) => c.BackupType = v),
        new("timer", "", CatGeneral, ServerPropertyKind.Int, null, 1, 32767,
            "Intervallo in minuti tra due backup consecutivi (es. 60 = ogni ora, 120 = ogni 2 ore).",
            c => c.Timer.ToString(CultureInfo.InvariantCulture), (c, v) => c.Timer = ParseInt(v, 120, 1, 32767)),
        new("fullBackupTimer", "", CatGeneral, ServerPropertyKind.Int, null, 1, 5259600,
            "Minuti dopo i quali creare una nuova catena FULL (default 525960 = 1 anno).",
            c => c.FullBackupTimer.ToString(CultureInfo.InvariantCulture), (c, v) => c.FullBackupTimer = ParseInt(v, 525960, 1, 5259600)),
        new("backupChainsToKeep", "", CatGeneral, ServerPropertyKind.Int, null, 1, 32767,
            "Numero massimo di catene di backup da conservare prima di eliminare le più vecchie.",
            c => c.BackupChainsToKeep.ToString(CultureInfo.InvariantCulture), (c, v) => c.BackupChainsToKeep = ParseInt(v, 5, 1, 32767)),
        new("maxDiskSize", "", CatGeneral, ServerPropertyKind.String, null, 0, 0,
            "Spazio massimo consentito su disco (formato: '<numero> <B|KB|MB|GB|TB>', es. '5 GB').",
            c => c.MaxDiskSize, (c, v) => c.MaxDiskSize = v.Trim()),
        new("outputPath", "", CatGeneral, ServerPropertyKind.String, null, 0, 0,
            "Cartella di destinazione relativa alla directory server (default 'simplebackups').",
            c => c.OutputPath, (c, v) => c.OutputPath = v.Trim()),
        new("createSubDirs", "", CatGeneral, ServerPropertyKind.Bool, null, 0, 0,
            "Crea una sottocartella separata per ciascun mondo.",
            c => BoolStr(c.CreateSubDirs), (c, v) => c.CreateSubDirs = ParseBool(v, true)),
        new("useTickCounter", "", CatGeneral, ServerPropertyKind.Bool, null, 0, 0,
            "Usa il contatore tick del server invece dell'orologio reale per il timer.",
            c => BoolStr(c.UseTickCounter), (c, v) => c.UseTickCounter = ParseBool(v, false)),

        // 2. Formato & Prestazioni
        new("backupFormat", "", CatFormat, ServerPropertyKind.Enum, new[] { "ZIP", "ZSTD", "SBK" }, 0, 0,
            "Formato archivio (ZIP consigliato per ripristino diretto integrato in questa UI).",
            c => c.BackupFormat, (c, v) => c.BackupFormat = v),
        new("compressionLevel", "", CatFormat, ServerPropertyKind.Int, null, -1, 9,
            "Livello compressione ZIP: -1 default bilanciato, 0 nessuna, 1 veloce, 9 massima.",
            c => c.CompressionLevel.ToString(CultureInfo.InvariantCulture), (c, v) => c.CompressionLevel = ParseInt(v, 1, -1, 9)),
        new("preCopy", "", CatFormat, ServerPropertyKind.Bool, null, 0, 0,
            "Copia il mondo in una cartella temporanea prima di comprimere per evitare file corrotti.",
            c => BoolStr(c.PreCopy), (c, v) => c.PreCopy = ParseBool(v, true)),
        new("saveAll", "", CatFormat, ServerPropertyKind.Bool, null, 0, 0,
            "Esegue /save-all automaticamente prima di avviare ogni backup.",
            c => BoolStr(c.SaveAll), (c, v) => c.SaveAll = ParseBool(v, true)),
        new("captureLatestLog", "", CatFormat, ServerPropertyKind.Bool, null, 0, 0,
            "Salva le righe di logs/latest.log prodotte durante il backup in un file .log accanto all'archivio.",
            c => BoolStr(c.CaptureLatestLog), (c, v) => c.CaptureLatestLog = ParseBool(v, true)),
        new("sbkAlgorithm", "", CatFormat, ServerPropertyKind.Enum, new[] { "LZMA2", "ZSTD" }, 0, 0,
            "Algoritmo di compressione per archivi in formato SBK (ignorato se formato = ZIP).",
            c => c.SbkAlgorithm, (c, v) => c.SbkAlgorithm = v),

        // 3. Giocatori & Messaggi
        new("noPlayerBackups", "", CatPlayers, ServerPropertyKind.Bool, null, 0, 0,
            "Continua a creare backup anche quando nessun giocatore è online.",
            c => BoolStr(c.NoPlayerBackups), (c, v) => c.NoPlayerBackups = ParseBool(v, false)),
        new("noPlayerBackupCount", "", CatPlayers, ServerPropertyKind.Int, null, 0, 1000,
            "Numero di backup da eseguire dopo l'uscita dell'ultimo giocatore (0 = disattivo).",
            c => c.NoPlayerBackupCount.ToString(CultureInfo.InvariantCulture), (c, v) => c.NoPlayerBackupCount = ParseInt(v, 1, 0, 1000)),
        new("noPlayerBackupTimer", "", CatPlayers, ServerPropertyKind.Int, null, 0, 32767,
            "Intervallo in minuti senza giocatori online (0 = usa lo stesso valore di 'timer').",
            c => c.NoPlayerBackupTimer.ToString(CultureInfo.InvariantCulture), (c, v) => c.NoPlayerBackupTimer = ParseInt(v, 0, 0, 32767)),
        new("sendMessages", "", CatPlayers, ServerPropertyKind.Bool, null, 0, 0,
            "Invia notifiche in chat quando un backup inizia e termina.",
            c => BoolStr(c.SendMessages), (c, v) => c.SendMessages = ParseBool(v, true)),
        new("messagesForEveryone", "server.toml", CatPlayers, ServerPropertyKind.Bool, null, 0, 0,
            "Mostra i messaggi di backup a tutti i giocatori (false = solo OP livello >= 2).",
            c => BoolStr(c.MessagesForEveryone), (c, v) => c.MessagesForEveryone = ParseBool(v, true)),
        new("commandsCheatsDisabled", "server.toml", CatPlayers, ServerPropertyKind.Bool, null, 0, 0,
            "Consente i comandi SimpleBackups senza permessi OP/cheat (sconsigliato su server pubblici).",
            c => BoolStr(c.CommandsCheatsDisabled), (c, v) => c.CommandsCheatsDisabled = ParseBool(v, false)),
        new("mc2discord", "mod_compat", CatPlayers, ServerPropertyKind.Bool, null, 0, 0,
            "Inoltra le notifiche di backup su Discord tramite mc2discord (se installato).",
            c => BoolStr(c.Mc2Discord), (c, v) => c.Mc2Discord = ParseBool(v, true)),
        new("onlyFavorites", "mod_compat", CatPlayers, ServerPropertyKind.Bool, null, 0, 0,
            "Esegue il backup solo dei mondi marcati come preferiti (Cherished Worlds).",
            c => BoolStr(c.OnlyFavorites), (c, v) => c.OnlyFavorites = ParseBool(v, false)),

        // 4. Errori & Esclusioni
        new("collectErrors", "error_handling", CatErrors, ServerPropertyKind.Bool, null, 0, 0,
            "Raccoglie gli errori I/O e completa comunque il backup con i file leggibili.",
            c => BoolStr(c.CollectErrors), (c, v) => c.CollectErrors = ParseBool(v, true)),
        new("deleteUnfinishedBackup", "error_handling", CatErrors, ServerPropertyKind.Bool, null, 0, 0,
            "Elimina automaticamente gli archivi incompleti se collectErrors è false.",
            c => BoolStr(c.DeleteUnfinishedBackup), (c, v) => c.DeleteUnfinishedBackup = ParseBool(v, true)),
        new("ignore_temp_files", "to_ignore", CatErrors, ServerPropertyKind.Bool, null, 0, 0,
            "Esclude automaticamente i file temporanei .neoforge-tmp.",
            c => BoolStr(c.IgnoreTempFiles), (c, v) => c.IgnoreTempFiles = ParseBool(v, true)),
        new("ignored_paths", "to_ignore", CatErrors, ServerPropertyKind.String, null, 0, 0,
            "Cartelle relative al mondo da escludere, separate da virgola (es. logs, data/cache).",
            c => c.IgnoredPaths, (c, v) => c.IgnoredPaths = v.Trim()),
        new("ignored_files", "to_ignore", CatErrors, ServerPropertyKind.String, null, 0, 0,
            "File specifici relativi al mondo da escludere, separati da virgola (es. level.dat_old).",
            c => c.IgnoredFiles, (c, v) => c.IgnoredFiles = v.Trim()),
        new("ignored_files_regex", "to_ignore", CatErrors, ServerPropertyKind.String, null, 0, 0,
            "Espressione regolare per escludere file dal backup (vuoto = disattivo).",
            c => c.IgnoredFilesRegex, (c, v) => c.IgnoredFilesRegex = v.Trim())
    };

    public static string GetCommonTomlPath(string serverDir)
        => Path.Combine(serverDir, "config", "simplebackups", "common.toml");

    public static string GetServerTomlPath(string serverDir)
        => Path.Combine(serverDir, "config", "simplebackups", "server.toml");

    public static bool TryParseStorageSize(string? input, out long bytes)
    {
        bytes = 0;
        if (string.IsNullOrWhiteSpace(input)) return false;
        var m = StorageSizeRegex.Match(input);
        if (!m.Success) return false;
        if (!double.TryParse(m.Groups[1].Value, NumberStyles.Float, CultureInfo.InvariantCulture, out var num) || num <= 0)
            return false;
        var unit = m.Groups[2].Value.ToUpperInvariant();
        double mult = unit switch
        {
            "B" => 1d,
            "KB" => 1024d,
            "MB" => 1024d * 1024d,
            "GB" => 1024d * 1024d * 1024d,
            "TB" => 1024d * 1024d * 1024d * 1024d,
            _ => 0d
        };
        if (mult <= 0) return false;
        bytes = (long)Math.Min(long.MaxValue, Math.Round(num * mult));
        return true;
    }

    public static string FormatBytes(long bytes)
    {
        if (bytes < 1024) return $"{bytes} B";
        double kb = bytes / 1024d;
        if (kb < 1024) return string.Create(CultureInfo.InvariantCulture, $"{kb:F1} KB");
        double mb = kb / 1024d;
        if (mb < 1024) return string.Create(CultureInfo.InvariantCulture, $"{mb:F1} MB");
        double gb = mb / 1024d;
        return string.Create(CultureInfo.InvariantCulture, $"{gb:F2} GB");
    }

    public static SimpleBackupsConfig ReadConfig(string serverDir)
    {
        var cfg = new SimpleBackupsConfig();
        var commonPath = GetCommonTomlPath(serverDir);
        var serverPath = GetServerTomlPath(serverDir);
        cfg.CommonExists = File.Exists(commonPath);
        cfg.ServerExists = File.Exists(serverPath);

        if (cfg.CommonExists)
        {
            var map = ReadTomlFlat(commonPath);
            if (map.TryGetValue("enabled", out var v)) cfg.Enabled = ParseBool(v, cfg.Enabled);
            if (map.TryGetValue("backupType", out v)) cfg.BackupType = UnquoteToml(v);
            if (map.TryGetValue("saveAll", out v)) cfg.SaveAll = ParseBool(v, cfg.SaveAll);
            if (map.TryGetValue("captureLatestLog", out v)) cfg.CaptureLatestLog = ParseBool(v, cfg.CaptureLatestLog);
            if (map.TryGetValue("fullBackupTimer", out v)) cfg.FullBackupTimer = ParseInt(v, cfg.FullBackupTimer, 1, 5259600);
            if (map.TryGetValue("backupChainsToKeep", out v)) cfg.BackupChainsToKeep = ParseInt(v, cfg.BackupChainsToKeep, 1, 32767);
            if (map.TryGetValue("timer", out v)) cfg.Timer = ParseInt(v, cfg.Timer, 1, 32767);
            if (map.TryGetValue("compressionLevel", out v)) cfg.CompressionLevel = ParseInt(v, cfg.CompressionLevel, -1, 9);
            if (map.TryGetValue("sendMessages", out v)) cfg.SendMessages = ParseBool(v, cfg.SendMessages);
            if (map.TryGetValue("maxDiskSize", out v)) cfg.MaxDiskSize = UnquoteToml(v);
            if (map.TryGetValue("outputPath", out v)) cfg.OutputPath = UnquoteToml(v);
            if (map.TryGetValue("backupFormat", out v)) cfg.BackupFormat = UnquoteToml(v);
            if (map.TryGetValue("preCopy", out v)) cfg.PreCopy = ParseBool(v, cfg.PreCopy);
            if (map.TryGetValue("sbkAlgorithm", out v)) cfg.SbkAlgorithm = UnquoteToml(v);
            if (map.TryGetValue("noPlayerBackups", out v)) cfg.NoPlayerBackups = ParseBool(v, cfg.NoPlayerBackups);
            if (map.TryGetValue("noPlayerBackupCount", out v)) cfg.NoPlayerBackupCount = ParseInt(v, cfg.NoPlayerBackupCount, 0, 1000);
            if (map.TryGetValue("noPlayerBackupTimer", out v)) cfg.NoPlayerBackupTimer = ParseInt(v, cfg.NoPlayerBackupTimer, 0, 32767);
            if (map.TryGetValue("createSubDirs", out v)) cfg.CreateSubDirs = ParseBool(v, cfg.CreateSubDirs);
            if (map.TryGetValue("useTickCounter", out v)) cfg.UseTickCounter = ParseBool(v, cfg.UseTickCounter);

            if (map.TryGetValue("error_handling.collectErrors", out v)) cfg.CollectErrors = ParseBool(v, cfg.CollectErrors);
            if (map.TryGetValue("error_handling.deleteUnfinishedBackup", out v)) cfg.DeleteUnfinishedBackup = ParseBool(v, cfg.DeleteUnfinishedBackup);

            if (map.TryGetValue("to_ignore.ignore_temp_files", out v)) cfg.IgnoreTempFiles = ParseBool(v, cfg.IgnoreTempFiles);
            if (map.TryGetValue("to_ignore.ignored_paths", out v)) cfg.IgnoredPaths = ParseTomlStringArrayToCsv(v);
            if (map.TryGetValue("to_ignore.ignored_files", out v)) cfg.IgnoredFiles = ParseTomlStringArrayToCsv(v);
            if (map.TryGetValue("to_ignore.ignored_files_regex", out v)) cfg.IgnoredFilesRegex = UnquoteToml(v);

            if (map.TryGetValue("mod_compat.mc2discord", out v)) cfg.Mc2Discord = ParseBool(v, cfg.Mc2Discord);
            if (map.TryGetValue("mod_compat.onlyFavorites", out v)) cfg.OnlyFavorites = ParseBool(v, cfg.OnlyFavorites);
        }

        if (cfg.ServerExists)
        {
            var map = ReadTomlFlat(serverPath);
            if (map.TryGetValue("commandsCheatsDisabled", out var v)) cfg.CommandsCheatsDisabled = ParseBool(v, cfg.CommandsCheatsDisabled);
            if (map.TryGetValue("messagesForEveryone", out v)) cfg.MessagesForEveryone = ParseBool(v, cfg.MessagesForEveryone);
        }

        return cfg;
    }

    public static void SaveConfig(string serverDir, SimpleBackupsConfig cfg)
    {
        if (!TryParseStorageSize(cfg.MaxDiskSize, out _))
            throw new InvalidOperationException($"Valore maxDiskSize non valido ('{cfg.MaxDiskSize}'). Usa il formato '<numero> <B|KB|MB|GB|TB>', es. '5 GB'.");

        var commonPath = GetCommonTomlPath(serverDir);
        var serverPath = GetServerTomlPath(serverDir);
        Directory.CreateDirectory(Path.GetDirectoryName(commonPath)!);

        var commonUpdates = new Dictionary<(string Section, string Key), string>
        {
            [("", "enabled")] = BoolStr(cfg.Enabled),
            [("", "backupType")] = QuoteToml(cfg.BackupType),
            [("", "saveAll")] = BoolStr(cfg.SaveAll),
            [("", "captureLatestLog")] = BoolStr(cfg.CaptureLatestLog),
            [("", "fullBackupTimer")] = cfg.FullBackupTimer.ToString(CultureInfo.InvariantCulture),
            [("", "backupChainsToKeep")] = cfg.BackupChainsToKeep.ToString(CultureInfo.InvariantCulture),
            [("", "timer")] = cfg.Timer.ToString(CultureInfo.InvariantCulture),
            [("", "compressionLevel")] = cfg.CompressionLevel.ToString(CultureInfo.InvariantCulture),
            [("", "sendMessages")] = BoolStr(cfg.SendMessages),
            [("", "maxDiskSize")] = QuoteToml(cfg.MaxDiskSize.Trim()),
            [("", "outputPath")] = QuoteToml(string.IsNullOrWhiteSpace(cfg.OutputPath) ? "simplebackups" : cfg.OutputPath.Trim()),
            [("", "backupFormat")] = QuoteToml(cfg.BackupFormat),
            [("", "preCopy")] = BoolStr(cfg.PreCopy),
            [("", "sbkAlgorithm")] = QuoteToml(cfg.SbkAlgorithm),
            [("", "noPlayerBackups")] = BoolStr(cfg.NoPlayerBackups),
            [("", "noPlayerBackupCount")] = cfg.NoPlayerBackupCount.ToString(CultureInfo.InvariantCulture),
            [("", "noPlayerBackupTimer")] = cfg.NoPlayerBackupTimer.ToString(CultureInfo.InvariantCulture),
            [("", "createSubDirs")] = BoolStr(cfg.CreateSubDirs),
            [("", "useTickCounter")] = BoolStr(cfg.UseTickCounter),
            [("error_handling", "collectErrors")] = BoolStr(cfg.CollectErrors),
            [("error_handling", "deleteUnfinishedBackup")] = BoolStr(cfg.DeleteUnfinishedBackup),
            [("to_ignore", "ignore_temp_files")] = BoolStr(cfg.IgnoreTempFiles),
            [("to_ignore", "ignored_paths")] = FormatCsvToTomlStringArray(cfg.IgnoredPaths),
            [("to_ignore", "ignored_files")] = FormatCsvToTomlStringArray(cfg.IgnoredFiles),
            [("to_ignore", "ignored_files_regex")] = QuoteToml(cfg.IgnoredFilesRegex),
            [("mod_compat", "mc2discord")] = BoolStr(cfg.Mc2Discord),
            [("mod_compat", "onlyFavorites")] = BoolStr(cfg.OnlyFavorites)
        };
        UpdateTomlInPlaceAtomic(commonPath, commonUpdates);

        var serverUpdates = new Dictionary<(string Section, string Key), string>
        {
            [("", "commandsCheatsDisabled")] = BoolStr(cfg.CommandsCheatsDisabled),
            [("", "messagesForEveryone")] = BoolStr(cfg.MessagesForEveryone)
        };
        UpdateTomlInPlaceAtomic(serverPath, serverUpdates);
        cfg.CommonExists = true;
        cfg.ServerExists = true;
    }

    public static SimpleBackupsInventory ScanChains(string serverDir, SimpleBackupsConfig cfg)
    {
        var relOutput = string.IsNullOrWhiteSpace(cfg.OutputPath) ? "simplebackups" : cfg.OutputPath.Trim();
        var outputDir = Path.IsPathRooted(relOutput) ? relOutput : Path.Combine(serverDir, relOutput);
        TryParseStorageSize(cfg.MaxDiskSize, out var maxBytes);

        if (!Directory.Exists(outputDir))
            return new SimpleBackupsInventory(outputDir, Array.Empty<BackupChainInfo>(), Array.Empty<BackupRestorePoint>(), 0, maxBytes, null);

        var chains = new List<BackupChainInfo>();
        var allPoints = new List<BackupRestorePoint>();
        long totalDisk = 0;

        // Discover chain directories containing metadata.json (either directly under outputDir or under outputDir/<worldName>/)
        var discovered = new List<(string WorldName, string ChainDir)>();
        string[] topDirs;
        try { topDirs = Directory.GetDirectories(outputDir); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { topDirs = Array.Empty<string>(); }

        foreach (var dir in topDirs)
        {
            if (File.Exists(Path.Combine(dir, "metadata.json")))
            {
                discovered.Add((Path.GetFileName(dir), dir));
            }
            else
            {
                var worldName = Path.GetFileName(dir);
                string[] subDirs;
                try { subDirs = Directory.GetDirectories(dir); }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { continue; }
                foreach (var sub in subDirs)
                {
                    if (File.Exists(Path.Combine(sub, "metadata.json")))
                        discovered.Add((worldName, sub));
                }
            }
        }

        foreach (var (worldName, chainDir) in discovered)
        {
            var chain = ParseChainDirectory(worldName, chainDir);
            if (chain is null) continue;
            chains.Add(chain);
            allPoints.AddRange(chain.RestorePoints);
            totalDisk += chain.TotalSizeBytes;
        }

        var orderedChains = chains.OrderByDescending(c => c.LastUpdatedUtc).ToArray();
        var orderedPoints = allPoints.OrderByDescending(p => p.TimestampUtc).ToArray();
        DateTimeOffset? newest = orderedPoints.Length > 0 ? orderedPoints[0].TimestampUtc : null;

        return new SimpleBackupsInventory(outputDir, orderedChains, orderedPoints, totalDisk, maxBytes, newest);
    }

    private static BackupChainInfo? ParseChainDirectory(string worldName, string chainDir)
    {
        var metaPath = Path.Combine(chainDir, "metadata.json");
        if (!File.Exists(metaPath)) return null;

        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(metaPath));
            var root = doc.RootElement;
            var backupType = GetJsonString(root, "backupType") ?? "INCREMENTAL";
            var fullFile = GetJsonString(root, "fullBackup") ?? "full.zip";
            var format = GetJsonString(root, "format") ?? "ZIP";
            var lastUpdatedMs = GetJsonLong(root, "lastUpdated");
            var children = new List<string>();
            if (root.TryGetProperty("children", out var chEl) && chEl.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in chEl.EnumerateArray())
                {
                    var s = item.GetString();
                    if (!string.IsNullOrWhiteSpace(s)) children.Add(s);
                }
            }

            var chainName = Path.GetFileName(chainDir);
            var fullPath = ResolveSafeChildPath(chainDir, fullFile);
            var fullExists = fullPath is not null && File.Exists(fullPath);
            var points = new List<BackupRestorePoint>();
            long chainBytes = 0;
            var newestUtc = lastUpdatedMs > 0
                ? DateTimeOffset.FromUnixTimeMilliseconds(lastUpdatedMs)
                : new DateTimeOffset(Directory.GetLastWriteTimeUtc(chainDir), TimeSpan.Zero);

            if (fullExists)
            {
                var fi = new FileInfo(fullPath!);
                chainBytes += fi.Length;
                var ts = new DateTimeOffset(fi.LastWriteTimeUtc, TimeSpan.Zero);
                if (ts > newestUtc) newestUtc = ts;
                points.Add(new BackupRestorePoint(
                    worldName,
                    chainName,
                    chainDir,
                    fullFile,
                    fullPath!,
                    backupType,
                    format,
                    IsFull: true,
                    fi.Length,
                    ts,
                    new[] { fullPath! },
                    FindAssociatedLog(chainDir, fullFile)));
            }

            var requiresFullBase = backupType.Equals("INCREMENTAL", StringComparison.OrdinalIgnoreCase) ||
                                   backupType.Equals("DIFFERENTIAL", StringComparison.OrdinalIgnoreCase);
            var isIncremental = backupType.Equals("INCREMENTAL", StringComparison.OrdinalIgnoreCase);

            var orderedChildren = new List<string>();
            if (!requiresFullBase || fullExists)
            {
                foreach (var childFile in children)
                {
                    var childPath = ResolveSafeChildPath(chainDir, childFile);
                    if (childPath is null || !File.Exists(childPath))
                    {
                        // Missing intermediate delta breaks all subsequent incremental snapshots.
                        if (isIncremental) break;
                        continue;
                    }
                    orderedChildren.Add(childPath);
                    var fi = new FileInfo(childPath);
                    chainBytes += fi.Length;
                    var ts = new DateTimeOffset(fi.LastWriteTimeUtc, TimeSpan.Zero);
                    if (ts > newestUtc) newestUtc = ts;

                    var seq = new List<string>();
                    if (fullExists) seq.Add(fullPath!);
                    if (isIncremental)
                        seq.AddRange(orderedChildren);
                    else if (backupType.Equals("DIFFERENTIAL", StringComparison.OrdinalIgnoreCase))
                        seq.Add(childPath);
                    else
                        seq = new List<string> { childPath };

                    points.Add(new BackupRestorePoint(
                        worldName,
                        chainName,
                        chainDir,
                        childFile,
                        childPath,
                        backupType,
                        format,
                        IsFull: false,
                        fi.Length,
                        ts,
                        seq,
                        FindAssociatedLog(chainDir, childFile)));
                }
            }

            return new BackupChainInfo(worldName, chainName, chainDir, backupType, format, chainBytes, newestUtc, points);
        }
        catch
        {
            return null;
        }
    }

    internal const long MaxRestoreExpandedBytes = 20L * 1024 * 1024 * 1024;

    public static Task<string?> RestorePointAsync(
        string serverDir,
        BackupRestorePoint point,
        Action<string>? log = null,
        CancellationToken cancellationToken = default) =>
        RestorePointAsync(serverDir, point, MaxRestoreExpandedBytes, log, cancellationToken);

    internal static async Task<string?> RestorePointAsync(
        string serverDir,
        BackupRestorePoint point,
        long maxExpandedBytes,
        Action<string>? log = null,
        CancellationToken cancellationToken = default)
    {
        if (!point.Format.Equals("ZIP", StringComparison.OrdinalIgnoreCase) ||
            point.RestoreSequencePaths.Any(p => !p.EndsWith(".zip", StringComparison.OrdinalIgnoreCase)))
        {
            throw new NotSupportedException(
                $"Il ripristino automatico integrato supporta solo archivi ZIP (trovato formato '{point.Format}'). " +
                "Per archivi ZSTD/SBK estrai manualmente o imposta backupFormat = ZIP.");
        }
        if (point.RestoreSequencePaths.Count == 0)
            throw new InvalidOperationException("La sequenza di ripristino è vuota.");

        var serverRoot = Path.GetFullPath(serverDir);
        var serverRootPrefix = serverRoot.EndsWith(Path.DirectorySeparatorChar)
            ? serverRoot
            : serverRoot + Path.DirectorySeparatorChar;

        if (!File.Exists(point.RestoreSequencePaths[0]))
            throw new FileNotFoundException($"Archivio mancante nella catena: {Path.GetFileName(point.RestoreSequencePaths[0])}", point.RestoreSequencePaths[0]);

        // Detect whether the archive wraps files in a single top-level world directory (e.g. world/level.dat)
        // or stores world files directly at the archive root (e.g. level.dat, region/...).
        var (targetWorldName, extractIntoWorldDir) = DetectArchiveLayout(point.RestoreSequencePaths[0], point.WorldName);
        if (string.IsNullOrWhiteSpace(targetWorldName) ||
            targetWorldName is "." or ".." ||
            targetWorldName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
            targetWorldName.Contains('/') || targetWorldName.Contains('\\'))
        {
            throw new InvalidDataException($"Nome cartella mondo non valido nell'archivio: '{targetWorldName}'.");
        }

        var liveWorldDir = Path.GetFullPath(Path.Combine(serverRoot, targetWorldName));
        if (!liveWorldDir.StartsWith(serverRootPrefix, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException($"Percorso mondo non sicuro: '{targetWorldName}'.");

        var extractRoot = extractIntoWorldDir ? liveWorldDir : serverRoot;
        var extractRootPrefix = extractRoot.EndsWith(Path.DirectorySeparatorChar)
            ? extractRoot
            : extractRoot + Path.DirectorySeparatorChar;

        // Pre-validate EVERY entry in EVERY archive against zip-slip and expansion limits BEFORE touching the live world!
        long declaredBytes = 0;
        foreach (var archivePath in point.RestoreSequencePaths)
        {
            if (!File.Exists(archivePath))
                throw new FileNotFoundException($"Archivio mancante nella catena: {Path.GetFileName(archivePath)}", archivePath);
            using var z = ZipFile.OpenRead(archivePath);
            foreach (var entry in z.Entries)
            {
                var normSlash = entry.FullName.Replace('\\', '/');
                if (string.IsNullOrEmpty(entry.Name) || normSlash.EndsWith('/')) continue;
                var normalized = normSlash.TrimStart('/').Replace('/', Path.DirectorySeparatorChar);
                var dest = Path.GetFullPath(Path.Combine(extractRoot, normalized));
                if (!dest.StartsWith(extractRootPrefix, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException($"Percorso non sicuro (zip-slip) rilevato in {Path.GetFileName(archivePath)}: '{entry.FullName}'.");
                declaredBytes = checked(declaredBytes + Math.Max(0, entry.Length));
                if (declaredBytes > maxExpandedBytes)
                    throw new InvalidDataException($"Gli archivi superano il limite di sicurezza di {FormatBytes(maxExpandedBytes)}.");
            }
        }

        string? safetyBackupDir = null;
        if (Directory.Exists(liveWorldDir))
        {
            var baseSafety = Path.Combine(serverRoot, $"_pre_restore_{targetWorldName}_{DateTime.Now:yyyyMMdd_HHmmss}");
            safetyBackupDir = Directory.Exists(baseSafety)
                ? $"{baseSafety}_{Guid.NewGuid().ToString("N")[..8]}"
                : baseSafety;
            log?.Invoke($"[SimpleBackups] Salvataggio di sicurezza del mondo attuale in {Path.GetFileName(safetyBackupDir)}…");
            Directory.Move(liveWorldDir, safetyBackupDir);
        }

        try
        {
            if (extractIntoWorldDir)
                Directory.CreateDirectory(liveWorldDir);

            long totalWritten = 0;
            for (var i = 0; i < point.RestoreSequencePaths.Count; i++)
            {
                cancellationToken.ThrowIfCancellationRequested();
                var archivePath = point.RestoreSequencePaths[i];
                log?.Invoke($"[SimpleBackups] Estrazione ({i + 1}/{point.RestoreSequencePaths.Count}): {Path.GetFileName(archivePath)}…");
                var currentWritten = totalWritten;
                totalWritten = await Task.Run(
                    () => ExtractArchiveSafely(archivePath, extractRoot, extractRootPrefix, currentWritten, maxExpandedBytes, cancellationToken),
                    cancellationToken);
            }
            log?.Invoke($"[SimpleBackups] Ripristino completato per '{targetWorldName}' ({point.ChainName} / {point.SnapshotName}).");
            return safetyBackupDir;
        }
        catch
        {
            // Rollback automatically if extraction failed mid-way!
            try
            {
                DeleteDirectorySafe(liveWorldDir);
                if (safetyBackupDir is not null && Directory.Exists(safetyBackupDir))
                {
                    Directory.Move(safetyBackupDir, liveWorldDir);
                    log?.Invoke("[SimpleBackups] Errore durante l'estrazione: rollback automatico al mondo precedente completato.");
                }
            }
            catch { }
            throw;
        }
    }

    private static long ExtractArchiveSafely(
        string archivePath,
        string extractRoot,
        string extractRootPrefix,
        long totalWritten,
        long maxExpandedBytes,
        CancellationToken cancellationToken)
    {
        var buffer = new byte[81920];
        using var z = ZipFile.OpenRead(archivePath);
        foreach (var entry in z.Entries)
        {
            cancellationToken.ThrowIfCancellationRequested();
            var normSlash = entry.FullName.Replace('\\', '/');
            if (string.IsNullOrEmpty(entry.Name) || normSlash.EndsWith('/')) continue;
            var normalized = normSlash.TrimStart('/').Replace('/', Path.DirectorySeparatorChar);
            var dest = Path.GetFullPath(Path.Combine(extractRoot, normalized));
            if (!dest.StartsWith(extractRootPrefix, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException($"Zip-slip bloccato: '{entry.FullName}'.");
            Directory.CreateDirectory(Path.GetDirectoryName(dest)!);
            ClearReadOnlyAttribute(dest);
            using var input = entry.Open();
            using var output = new FileStream(dest, FileMode.Create, FileAccess.Write, FileShare.None, 65536);
            int read;
            while ((read = input.Read(buffer, 0, buffer.Length)) > 0)
            {
                cancellationToken.ThrowIfCancellationRequested();
                totalWritten += read;
                if (totalWritten > maxExpandedBytes)
                    throw new InvalidDataException("Server-pack archive expands beyond the 20 GB safety limit.");
                output.Write(buffer, 0, read);
            }
        }
        return totalWritten;
    }

    private static (string WorldName, bool ExtractIntoWorldDir) DetectArchiveLayout(string zipPath, string fallbackWorldName)
    {
        using var z = ZipFile.OpenRead(zipPath);
        string? singleTopDir = null;
        var sawFile = false;
        foreach (var e in z.Entries)
        {
            var norm = e.FullName.Replace('\\', '/').TrimStart('/');
            if (string.IsNullOrEmpty(e.Name) || norm.EndsWith('/')) continue;
            sawFile = true;
            var slash = norm.IndexOf('/');
            if (slash <= 0)
            {
                // Root-level file (e.g. level.dat) -> archive does not include a wrapping world folder.
                return (fallbackWorldName, true);
            }
            var top = norm[..slash];
            if (singleTopDir is null)
            {
                singleTopDir = top;
            }
            else if (!singleTopDir.Equals(top, StringComparison.OrdinalIgnoreCase))
            {
                // Multiple top-level folders (e.g. region/, data/, DIM-1/) -> flat world archive.
                return (fallbackWorldName, true);
            }
        }
        if (!sawFile || string.IsNullOrWhiteSpace(singleTopDir))
            return (fallbackWorldName, false);
        return (singleTopDir, false);
    }

    private static string? ResolveSafeChildPath(string parentDir, string relativeFileName)
    {
        if (string.IsNullOrWhiteSpace(relativeFileName)) return null;
        try
        {
            var parentFull = Path.GetFullPath(parentDir);
            var parentPrefix = parentFull.EndsWith(Path.DirectorySeparatorChar)
                ? parentFull
                : parentFull + Path.DirectorySeparatorChar;
            var candidate = Path.GetFullPath(Path.Combine(parentFull, relativeFileName));
            return candidate.StartsWith(parentPrefix, StringComparison.OrdinalIgnoreCase) ? candidate : null;
        }
        catch { return null; }
    }

    private static void ClearReadOnlyAttribute(string path)
    {
        try
        {
            if (!File.Exists(path)) return;
            var attrs = File.GetAttributes(path);
            if (!attrs.HasFlag(FileAttributes.ReparsePoint) && attrs.HasFlag(FileAttributes.ReadOnly))
                File.SetAttributes(path, attrs & ~FileAttributes.ReadOnly);
        }
        catch { }
    }

    private static void DeleteDirectorySafe(string path)
    {
        if (!Directory.Exists(path)) return;
        foreach (var file in Directory.EnumerateFiles(path, "*", SearchOption.AllDirectories))
            ClearReadOnlyAttribute(file);
        Directory.Delete(path, recursive: true);
    }

    public static void DeleteChain(string serverDir, SimpleBackupsConfig cfg, BackupChainInfo chain)
    {
        var relOutput = string.IsNullOrWhiteSpace(cfg.OutputPath) ? "simplebackups" : cfg.OutputPath.Trim();
        var outputDir = Path.GetFullPath(Path.IsPathRooted(relOutput) ? relOutput : Path.Combine(serverDir, relOutput));
        var outputPrefix = outputDir.EndsWith(Path.DirectorySeparatorChar) ? outputDir : outputDir + Path.DirectorySeparatorChar;
        var target = Path.GetFullPath(chain.ChainDirectory);

        if (!target.StartsWith(outputPrefix, StringComparison.OrdinalIgnoreCase) || target.Equals(outputDir, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Percorso catena fuori dalla directory di SimpleBackups — eliminazione bloccata.");

        if (Directory.Exists(target))
            DeleteDirectorySafe(target);
    }

    public static bool TryParseSimpleBackupsLogLine(string? line, out SimpleBackupsLogEvent evt)
    {
        evt = new SimpleBackupsLogEvent("", false, false, false);
        if (string.IsNullOrWhiteSpace(line)) return false;
        var clean = SparkService.StripFormatting(line);
        if (!clean.Contains("simplebackups", StringComparison.OrdinalIgnoreCase) &&
            !clean.Contains("SimpleBackups", StringComparison.Ordinal))
        {
            return false;
        }

        var body = SparkService.StripLogPrefix(clean).Trim();
        if (body.Contains("Backup completed", StringComparison.OrdinalIgnoreCase))
        {
            evt = new SimpleBackupsLogEvent(body, IsRunning: false, IsCompleted: true, IsError: false);
            return true;
        }
        if (body.Contains("Backup started", StringComparison.OrdinalIgnoreCase) ||
            body.Contains("Pre-copying", StringComparison.OrdinalIgnoreCase))
        {
            evt = new SimpleBackupsLogEvent(body, IsRunning: true, IsCompleted: false, IsError: false);
            return true;
        }
        if (clean.Contains("/ERROR]", StringComparison.OrdinalIgnoreCase) ||
            body.Contains("failed", StringComparison.OrdinalIgnoreCase) ||
            body.Contains("error", StringComparison.OrdinalIgnoreCase))
        {
            evt = new SimpleBackupsLogEvent(body, IsRunning: false, IsCompleted: false, IsError: true);
            return true;
        }
        return false;
    }

    internal static string? FindAssociatedLog(string chainDir, string archiveName)
    {
        var stem = Path.GetFileNameWithoutExtension(archiveName);
        var exact = Path.Combine(chainDir, stem + ".log");
        return File.Exists(exact) ? exact : null;
    }

    private static string StripTomlComment(string line)
    {
        var inDouble = false;
        var inSingle = false;
        var escaped = false;
        for (var i = 0; i < line.Length; i++)
        {
            var ch = line[i];
            if (inDouble)
            {
                if (escaped) { escaped = false; continue; }
                if (ch == '\\') { escaped = true; continue; }
                if (ch == '"') inDouble = false;
            }
            else if (inSingle)
            {
                if (ch == '\'') inSingle = false;
            }
            else
            {
                if (ch == '"') inDouble = true;
                else if (ch == '\'') inSingle = true;
                else if (ch == '#') return line[..i].TrimEnd();
            }
        }
        return line.TrimEnd();
    }

    private static int CountArrayBracketDelta(string text)
    {
        var inDouble = false;
        var inSingle = false;
        var escaped = false;
        var delta = 0;
        for (var i = 0; i < text.Length; i++)
        {
            var ch = text[i];
            if (inDouble)
            {
                if (escaped) { escaped = false; continue; }
                if (ch == '\\') { escaped = true; continue; }
                if (ch == '"') inDouble = false;
            }
            else if (inSingle)
            {
                if (ch == '\'') inSingle = false;
            }
            else
            {
                if (ch == '"') inDouble = true;
                else if (ch == '\'') inSingle = true;
                else if (ch == '[') delta++;
                else if (ch == ']') delta--;
            }
        }
        return delta;
    }

    private static Dictionary<string, string> ReadTomlFlat(string path)
    {
        var result = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var section = "";
        var allLines = File.ReadAllLines(path);
        for (var i = 0; i < allLines.Length; i++)
        {
            var t = StripTomlComment(allLines[i]).Trim();
            if (t.Length == 0) continue;
            if (t.StartsWith('[') && t.EndsWith(']'))
            {
                section = t[1..^1].Trim();
                continue;
            }
            var eq = t.IndexOf('=');
            if (eq <= 0) continue;
            var key = t[..eq].Trim();
            var val = t[(eq + 1)..].Trim();
            if (val.StartsWith('['))
            {
                var depth = CountArrayBracketDelta(val);
                if (depth > 0)
                {
                    var sb = new StringBuilder(val);
                    while (depth > 0 && i + 1 < allLines.Length)
                    {
                        i++;
                        var nextPart = StripTomlComment(allLines[i]).Trim();
                        if (nextPart.Length == 0) continue;
                        sb.Append(' ').Append(nextPart);
                        depth += CountArrayBracketDelta(nextPart);
                    }
                    val = sb.ToString();
                }
            }
            var fullKey = string.IsNullOrEmpty(section) ? key : $"{section}.{key}";
            result[fullKey] = val;
        }
        return result;
    }

    private sealed class SectionKeyComparer : IEqualityComparer<(string Section, string Key)>
    {
        public static readonly SectionKeyComparer Instance = new();
        public bool Equals((string Section, string Key) x, (string Section, string Key) y)
            => string.Equals(x.Section, y.Section, StringComparison.OrdinalIgnoreCase) &&
               string.Equals(x.Key, y.Key, StringComparison.OrdinalIgnoreCase);
        public int GetHashCode((string Section, string Key) obj)
            => HashCode.Combine(
                StringComparer.OrdinalIgnoreCase.GetHashCode(obj.Section ?? ""),
                StringComparer.OrdinalIgnoreCase.GetHashCode(obj.Key ?? ""));
    }

    private static void UpdateTomlInPlaceAtomic(string path, Dictionary<(string Section, string Key), string> updates)
    {
        var ciUpdates = new Dictionary<(string Section, string Key), string>(updates, SectionKeyComparer.Instance);
        var lines = File.Exists(path) ? File.ReadAllLines(path).ToList() : new List<string>();
        var remaining = new HashSet<(string Section, string Key)>(ciUpdates.Keys, SectionKeyComparer.Instance);
        var currentSection = "";

        for (var i = 0; i < lines.Count; i++)
        {
            var raw = lines[i];
            var t = StripTomlComment(raw).Trim();
            if (t.Length == 0) continue;
            if (t.StartsWith('[') && t.EndsWith(']'))
            {
                currentSection = t[1..^1].Trim();
                continue;
            }
            var eq = t.IndexOf('=');
            if (eq <= 0) continue;
            var key = t[..eq].Trim();
            var valPart = t[(eq + 1)..].Trim();
            var endIdx = i;
            if (valPart.StartsWith('['))
            {
                var depth = CountArrayBracketDelta(valPart);
                while (depth > 0 && endIdx + 1 < lines.Count)
                {
                    endIdx++;
                    var nextPart = StripTomlComment(lines[endIdx]).Trim();
                    if (nextPart.Length == 0) continue;
                    depth += CountArrayBracketDelta(nextPart);
                }
            }

            var lookup = (currentSection, key);
            if (ciUpdates.TryGetValue(lookup, out var newVal))
            {
                var indentLen = raw.Length - raw.TrimStart().Length;
                var indent = indentLen > 0 ? raw[..indentLen] : "";
                lines[i] = $"{indent}{key} = {newVal}";
                if (endIdx > i)
                    lines.RemoveRange(i + 1, endIdx - i);
                remaining.Remove(lookup);
            }
            else if (endIdx > i)
            {
                i = endIdx;
            }
        }

        // Append any keys not yet present under their section
        foreach (var grp in remaining.GroupBy(k => k.Section, StringComparer.OrdinalIgnoreCase))
        {
            var sec = grp.Key;
            if (string.IsNullOrEmpty(sec))
            {
                // Insert before first [section] if any, else at end
                var firstSecIdx = lines.FindIndex(l => { var x = StripTomlComment(l).Trim(); return x.StartsWith('[') && x.EndsWith(']'); });
                var insertAt = firstSecIdx >= 0 ? firstSecIdx : lines.Count;
                foreach (var item in grp)
                {
                    lines.Insert(insertAt++, $"{item.Key} = {ciUpdates[item]}");
                }
            }
            else
            {
                var secIdx = lines.FindIndex(l => StripTomlComment(l).Trim().Equals($"[{sec}]", StringComparison.OrdinalIgnoreCase));
                if (secIdx >= 0)
                {
                    var insertAt = secIdx + 1;
                    while (insertAt < lines.Count)
                    {
                        var x = StripTomlComment(lines[insertAt]).Trim();
                        if (x.StartsWith('[') && x.EndsWith(']')) break;
                        insertAt++;
                    }
                    foreach (var item in grp)
                        lines.Insert(insertAt++, $"\t{item.Key} = {ciUpdates[item]}");
                }
                else
                {
                    if (lines.Count > 0 && !string.IsNullOrWhiteSpace(lines[^1])) lines.Add("");
                    lines.Add($"[{sec}]");
                    foreach (var item in grp)
                        lines.Add($"\t{item.Key} = {ciUpdates[item]}");
                }
            }
        }

        var tmp = $"{path}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            File.WriteAllLines(tmp, lines, new UTF8Encoding(false));
            ClearReadOnlyAttribute(path);
            File.Move(tmp, path, overwrite: true);
        }
        finally
        {
            try { if (File.Exists(tmp)) File.Delete(tmp); } catch { }
        }
    }

    private static string BoolStr(bool b) => b ? "true" : "false";
    private static bool ParseBool(string? v, bool fallback) => bool.TryParse(v?.Trim(), out var b) ? b : fallback;
    private static int ParseInt(string? v, int fallback, int min, int max) => int.TryParse(v?.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var n) ? Math.Clamp(n, min, max) : fallback;
    private static string UnquoteToml(string v)
    {
        var t = v.Trim();
        if (t.Length >= 2 && t[0] == '"' && t[^1] == '"')
            return t[1..^1].Replace("\\\"", "\"").Replace("\\\\", "\\");
        return t;
    }
    private static string QuoteToml(string v)
    {
        var escaped = (v ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", "").Replace("\n", "");
        return $"\"{escaped}\"";
    }
    private static string ParseTomlStringArrayToCsv(string v)
    {
        var t = v.Trim();
        if (t.StartsWith('[') && t.EndsWith(']')) t = t[1..^1].Trim();
        if (string.IsNullOrEmpty(t)) return "";
        var items = new List<string>();
        foreach (Match m in Regex.Matches(t, "\"((?:[^\"\\\\]|\\\\.)*)\""))
            items.Add(m.Groups[1].Value.Replace("\\\"", "\"").Replace("\\\\", "\\"));
        return string.Join(", ", items);
    }
    private static string FormatCsvToTomlStringArray(string csv)
    {
        var parts = (csv ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (parts.Length == 0) return "[]";
        return "[" + string.Join(", ", parts.Select(QuoteToml)) + "]";
    }
    private static string? GetJsonString(JsonElement el, string name)
        => el.TryGetProperty(name, out var prop) && prop.ValueKind == JsonValueKind.String ? prop.GetString() : null;
    private static long GetJsonLong(JsonElement el, string name)
        => el.TryGetProperty(name, out var prop) && prop.ValueKind == JsonValueKind.Number && prop.TryGetInt64(out var n) ? n : 0L;
}
