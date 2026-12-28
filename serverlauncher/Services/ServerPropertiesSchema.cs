namespace NeoForgeServerManager.Services;

public enum ServerPropertyKind
{
    String,
    Bool,
    Int,
    Enum,
    Secret
}

public sealed record ServerPropertyDef(
    string Key,
    string Category,
    ServerPropertyKind Kind,
    string DefaultValue = "",
    string[]? EnumOptions = null,
    int MinValue = int.MinValue,
    int MaxValue = int.MaxValue,
    string Description = "");

/// <summary>
/// Categorized schema covering all 72 MC 26.4 server.properties keys with Italian descriptions
/// plus dynamic extra-key fallback.
/// </summary>
public static class ServerPropertiesSchema
{
    public const string CatNetwork = "Rete & Accesso";
    public const string CatWorld = "Mondo & Gameplay";
    public const string CatPerformance = "Prestazioni & Chunk";
    public const string CatSecurity = "Permessi, Sicurezza & Chat";
    public const string CatRcon = "RCON, Query & Management Server";
    public const string CatResourcePack = "Resource Pack";
    public const string CatExtra = "Altre proprietà (Extra)";
    public const string ExtraPropertyDescription = "Proprietà personalizzata presente in server.properties.";

    public static readonly string[] CategoryOrder =
    {
        CatNetwork,
        CatWorld,
        CatPerformance,
        CatSecurity,
        CatRcon,
        CatResourcePack,
        CatExtra
    };

    public static readonly IReadOnlyList<ServerPropertyDef> KnownProperties = new ServerPropertyDef[]
    {
        // 1. Rete & Accesso (19)
        new("motd", CatNetwork, ServerPropertyKind.String, "A Minecraft Server", null, int.MinValue, int.MaxValue,
            "Messaggio descrittivo mostrato nella lista server dei client."),
        new("server-ip", CatNetwork, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Indirizzo IP su cui ascoltare (vuoto = tutte le interfacce di rete)."),
        new("server-port", CatNetwork, ServerPropertyKind.Int, "25565", null, 1, 65535,
            "Porta TCP di ascolto del server Minecraft (default 25565)."),
        new("max-players", CatNetwork, ServerPropertyKind.Int, "20", null, 0, 100000,
            "Numero massimo di giocatori connessi contemporaneamente."),
        new("online-mode", CatNetwork, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Verifica gli account sui server Mojang/Microsoft all'accesso."),
        new("white-list", CatNetwork, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Consente l'accesso solo ai giocatori presenti in whitelist.json."),
        new("enforce-whitelist", CatNetwork, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Espelle subito i giocatori online non presenti in whitelist al ricaricamento."),
        new("prevent-proxy-connections", CatNetwork, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Blocca le connessioni se l'IP differisce da quello autenticato da Mojang."),
        new("accepts-transfers", CatNetwork, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Consente il trasferimento di giocatori da altri server (transfer packet)."),
        new("allowed-connection-ids", CatNetwork, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Elenco opzionale di ID di connessione consentiti per il server."),
        new("log-ips", CatNetwork, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Registra gli indirizzi IP dei giocatori nei log del server."),
        new("network-compression-threshold", CatNetwork, ServerPropertyKind.Int, "256", null, -1, 65536,
            "Dimensione minima in byte per comprimere i pacchetti (-1 disabilita)."),
        new("rate-limit", CatNetwork, ServerPropertyKind.Int, "0", null, 0, 100000,
            "Limite pacchetti per giocatore prima del kick (0 = nessun limite)."),
        new("use-native-transport", CatNetwork, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Usa trasporto di rete nativo ottimizzato (epoll/kqueue su Linux/macOS)."),
        new("enable-status", CatNetwork, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Risponde ai ping di stato nella lista server multiplayer."),
        new("enable-legacy-status", CatNetwork, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Abilita il protocollo di ping legacy per vecchi client/monitor."),
        new("hide-online-players", CatNetwork, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Nasconde i nomi dei giocatori online nella risposta al ping server."),
        new("status-contact-details", CatNetwork, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Dettagli di contatto opzionali esposti nello stato del server."),
        new("status-heartbeat-interval", CatNetwork, ServerPropertyKind.Int, "0", null, 0, 86400,
            "Intervallo in secondi per l'heartbeat di stato del server (0 = disattivo)."),

        // 2. Mondo & Gameplay (16)
        new("level-name", CatWorld, ServerPropertyKind.String, "world", null, int.MinValue, int.MaxValue,
            "Nome della cartella del mondo attivo caricato all'avvio."),
        new("level-seed", CatWorld, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Seed di generazione del mondo (vuoto = casuale per nuovi mondi)."),
        new("level-type", CatWorld, ServerPropertyKind.String, @"minecraft\:normal", null, int.MinValue, int.MaxValue,
            "Preset del generatore mondo (es. minecraft\\:normal, flat, large_biomes)."),
        new("generator-settings", CatWorld, ServerPropertyKind.String, "{}", null, int.MinValue, int.MaxValue,
            "Configurazione JSON avanzata per generatori di mondo personalizzati."),
        new("generate-structures", CatWorld, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Abilita la generazione di strutture (villaggi, templi, dungeon)."),
        new("difficulty", CatWorld, ServerPropertyKind.Enum, "normal", new[] { "peaceful", "easy", "normal", "hard" }, int.MinValue, int.MaxValue,
            "Difficoltà di gioco del server (peaceful, easy, normal, hard)."),
        new("gamemode", CatWorld, ServerPropertyKind.Enum, "survival", new[] { "survival", "creative", "adventure", "spectator" }, int.MinValue, int.MaxValue,
            "Modalità di gioco predefinita per i nuovi giocatori."),
        new("force-gamemode", CatWorld, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Forza la modalità predefinita ogni volta che un giocatore entra."),
        new("hardcore", CatWorld, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Modalità Hardcore: difficoltà hard e spettatore dopo la morte."),
        new("allow-flight", CatWorld, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Consente il volo in Survival (consigliato true con mod con jetpack/ali)."),
        new("spawn-protection", CatWorld, ServerPropertyKind.Int, "16", null, 0, 10000,
            "Raggio in blocchi attorno allo spawn protetto dai non-OP (0 = disattivo)."),
        new("max-world-size", CatWorld, ServerPropertyKind.Int, "29999984", null, 1, 29999984,
            "Raggio massimo in blocchi del bordo mondo (default 29999984)."),
        new("player-idle-timeout", CatWorld, ServerPropertyKind.Int, "0", null, 0, 10080,
            "Minuti di inattività prima del kick automatico (0 = mai)."),
        new("pause-when-empty-seconds", CatWorld, ServerPropertyKind.Int, "60", null, -1, 86400,
            "Secondi senza giocatori prima di mettere in pausa i tick (<=0 disattiva)."),
        new("initial-enabled-packs", CatWorld, ServerPropertyKind.String, "vanilla", null, int.MinValue, int.MaxValue,
            "Datapack abilitati alla creazione di un nuovo mondo."),
        new("initial-disabled-packs", CatWorld, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Datapack disabilitati alla creazione di un nuovo mondo."),

        // 3. Prestazioni & Chunk (8)
        new("view-distance", CatPerformance, ServerPropertyKind.Int, "10", null, 2, 64,
            "Distanza di rendering in chunk inviata dal server ai client (2–64)."),
        new("simulation-distance", CatPerformance, ServerPropertyKind.Int, "10", null, 2, 64,
            "Distanza in chunk entro cui entità e blocchi vengono simulati (2–64)."),
        new("entity-broadcast-range-percentage", CatPerformance, ServerPropertyKind.Int, "100", null, 10, 1000,
            "Percentuale distanza di invio delle entità ai client (10–1000%)."),
        new("max-tick-time", CatPerformance, ServerPropertyKind.Int, "60000", null, -1, int.MaxValue,
            "Millisecondi max per singolo tick prima del watchdog interno (-1 disattiva)."),
        new("max-chained-neighbor-updates", CatPerformance, ServerPropertyKind.Int, "1000000", null, -1, int.MaxValue,
            "Limite aggiornamenti a catena tra blocchi adiacenti per tick."),
        new("region-file-compression", CatPerformance, ServerPropertyKind.Enum, "deflate", new[] { "deflate", "lz4", "none" }, int.MinValue, int.MaxValue,
            "Algoritmo di compressione dei file regione .mca (lz4 è più veloce)."),
        new("sync-chunk-writes", CatPerformance, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Scrive i chunk su disco in modo sincrono (più sicuro, leggermente più lento)."),
        new("enable-jmx-monitoring", CatPerformance, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Espone metriche TPS/tick tramite MBean JMX per profiler esterni."),

        // 4. Permessi, Sicurezza & Chat (12)
        new("op-permission-level", CatSecurity, ServerPropertyKind.Enum, "4", new[] { "1", "2", "3", "4" }, int.MinValue, int.MaxValue,
            "Livello permessi predefinito per gli operatori (1=spawn .. 4=stop)."),
        new("function-permission-level", CatSecurity, ServerPropertyKind.Enum, "2", new[] { "1", "2", "3", "4" }, int.MinValue, int.MaxValue,
            "Livello permessi usato per eseguire le funzioni dei datapack (1–4)."),
        new("broadcast-console-to-ops", CatSecurity, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Invia agli OP online l'output dei comandi eseguiti da console."),
        new("broadcast-rcon-to-ops", CatSecurity, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Invia agli OP online l'output dei comandi eseguiti tramite RCON."),
        new("enforce-secure-profile", CatSecurity, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Richiede firme crittografiche Mojang per i messaggi di chat."),
        new("enable-code-of-conduct", CatSecurity, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Mostra un codice di condotta da accettare all'ingresso sul server."),
        new("chat-spam-threshold-seconds", CatSecurity, ServerPropertyKind.Int, "0", null, 0, 3600,
            "Soglia anti-spam chat in secondi (0 = default di Minecraft)."),
        new("command-spam-threshold-seconds", CatSecurity, ServerPropertyKind.Int, "0", null, 0, 3600,
            "Soglia anti-spam comandi in secondi (0 = default di Minecraft)."),
        new("key-rotation-period-seconds", CatSecurity, ServerPropertyKind.Int, "0", null, 0, int.MaxValue,
            "Periodo in secondi di rotazione chiavi sicurezza (0 = default)."),
        new("text-filtering-config", CatSecurity, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Configurazione del servizio esterno di filtro testo/chat."),
        new("text-filtering-version", CatSecurity, ServerPropertyKind.Int, "0", null, 0, 10,
            "Versione del protocollo di filtro testo configurato (0–10)."),
        new("bug-report-link", CatSecurity, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "URL mostrato ai client nel menu per segnalare bug del server."),

        // 5. RCON, Query & Management Server (12)
        new("enable-rcon", CatRcon, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Abilita il protocollo RCON per comandi remoti e gestione automatica."),
        new("rcon.port", CatRcon, ServerPropertyKind.Int, "25575", null, 1, 65535,
            "Porta TCP di ascolto per le connessioni RCON (default 25575)."),
        new("rcon.password", CatRcon, ServerPropertyKind.Secret, "", null, int.MinValue, int.MaxValue,
            "Password richiesta per autenticarsi via RCON (tenere riservata)."),
        new("enable-query", CatRcon, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Abilita il protocollo GameSpy4 UDP Query per monitor esterni."),
        new("query.port", CatRcon, ServerPropertyKind.Int, "25565", null, 1, 65535,
            "Porta UDP usata dal protocollo Query (default 25565)."),
        new("management-server-enabled", CatRcon, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Abilita l'API JSON-RPC integrata di Minecraft Management Server."),
        new("management-server-host", CatRcon, ServerPropertyKind.String, "localhost", null, int.MinValue, int.MaxValue,
            "Host di ascolto del Management Server (default localhost)."),
        new("management-server-port", CatRcon, ServerPropertyKind.Int, "0", null, 0, 65535,
            "Porta TCP del Management Server (0 = porta automatica/disattiva)."),
        new("management-server-secret", CatRcon, ServerPropertyKind.Secret, "", null, int.MinValue, int.MaxValue,
            "Token segreto per autenticare le richieste al Management Server."),
        new("management-server-tls-enabled", CatRcon, ServerPropertyKind.Bool, "true", null, int.MinValue, int.MaxValue,
            "Abilita crittografia TLS/HTTPS sul Management Server."),
        new("management-server-tls-keystore", CatRcon, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Percorso del file keystore TLS per il Management Server."),
        new("management-server-tls-keystore-password", CatRcon, ServerPropertyKind.Secret, "", null, int.MinValue, int.MaxValue,
            "Password del keystore TLS del Management Server."),

        // 6. Resource Pack (5)
        new("require-resource-pack", CatResourcePack, ServerPropertyKind.Bool, "false", null, int.MinValue, int.MaxValue,
            "Disconnette i giocatori che rifiutano il resource pack del server."),
        new("resource-pack", CatResourcePack, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "URL diretto allo ZIP del resource pack proposto ai client."),
        new("resource-pack-id", CatResourcePack, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "UUID opzionale per identificare univocamente il resource pack."),
        new("resource-pack-sha1", CatResourcePack, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Checksum SHA-1 del resource pack per verificarne l'integrità."),
        new("resource-pack-prompt", CatResourcePack, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue,
            "Messaggio personalizzato mostrato nella richiesta del resource pack.")
    };

    public static IReadOnlyList<ServerPropertyDef> All => KnownProperties;

    private static readonly HashSet<string> KnownKeySet = new(
        KnownProperties.Select(p => p.Key),
        StringComparer.OrdinalIgnoreCase);

    public static bool IsKnownKey(string key) => KnownKeySet.Contains(key);

    /// <summary>
    /// Returns all known properties grouped by category, plus a dynamic "Altre proprietà (Extra)"
    /// group containing any extra keys found in the live server.properties dictionary.
    /// </summary>
    public static IReadOnlyList<(string Category, IReadOnlyList<ServerPropertyDef> Properties)> BuildGroups(
        IReadOnlyDictionary<string, string>? liveProperties)
    {
        var result = new List<(string, IReadOnlyList<ServerPropertyDef>)>();
        foreach (var cat in CategoryOrder)
        {
            if (cat == CatExtra)
            {
                if (liveProperties is null || liveProperties.Count == 0) continue;
                var extras = liveProperties.Keys
                    .Where(k => !KnownKeySet.Contains(k))
                    .OrderBy(k => k, StringComparer.OrdinalIgnoreCase)
                    .Select(k => new ServerPropertyDef(k, CatExtra, ServerPropertyKind.String, "", null, int.MinValue, int.MaxValue, ExtraPropertyDescription))
                    .ToArray();
                if (extras.Length > 0)
                    result.Add((CatExtra, extras));
            }
            else
            {
                var defs = KnownProperties.Where(p => p.Category == cat).ToArray();
                result.Add((cat, defs));
            }
        }
        return result;
    }
}
