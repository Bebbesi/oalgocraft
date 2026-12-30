package com.oalgocraft.core.rules;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.sync.ClientState;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.Item;
import net.neoforged.fml.loading.FMLPaths;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * Holds the server-side and client-side rule sets.
 * <ul>
 *   <li>server: loaded from {@code config/oalgocraft/ages.json} (or {@code -Doalgocraft.agesFile=...}) on server start
 *       and {@code /oalgocraft reload}.</li>
 *   <li>client: whatever the connected server sent (RulesSyncPayload); the local file until then.</li>
 * </ul>
 */
public final class RulesManager {
    private static volatile ItemAges server = new ItemAges(AgeRules.permissiveDefaults());
    private static volatile ItemAges client;
    private static volatile boolean serverLoadedOnce;

    private RulesManager() {
    }

    public static Path configFile() {
        String override = System.getProperty("oalgocraft.agesFile");
        if (override != null && !override.isBlank()) return Path.of(override);
        return FMLPaths.CONFIGDIR.get().resolve("oalgocraft").resolve("ages.json");
    }

    public static ItemAges server() {
        return server;
    }

    public static ItemAges forSide(boolean clientSide) {
        return clientSide ? client() : server;
    }

    public static ItemAges client() {
        ItemAges c = client;
        if (c == null) {
            synchronized (RulesManager.class) {
                c = client;
                if (c == null) {
                    c = new ItemAges(readLocalOrDefault(false));
                    client = c;
                }
            }
        }
        return c;
    }

    /** Loads the server rules. On failure keeps the previous rules (or permissive defaults on first load) and rethrows. */
    public static AgeRules loadServer() throws IOException, IllegalArgumentException {
        Path p = configFile();
        try {
            if (!Files.isRegularFile(p)) throw new IOException("ages.json not found at " + p.toAbsolutePath());
            AgeRules rules = AgeRules.parse(Files.readString(p, StandardCharsets.UTF_8));
            server = new ItemAges(rules);
            serverLoadedOnce = true;
            OalgoCraft.LOG.info("[oalgocraft] loaded {}: {}", p, rules.summary());
            for (String w : rules.warnings()) OalgoCraft.LOG.warn("[oalgocraft] ages.json: {}", w);
            return rules;
        } catch (IOException | IllegalArgumentException e) {
            if (!serverLoadedOnce) {
                OalgoCraft.LOG.error("[oalgocraft] could not load {} - NOTHING IS LOCKED until it is fixed and /oalgocraft reload is run: {}", p, e.getMessage());
            } else {
                OalgoCraft.LOG.error("[oalgocraft] could not reload {} - keeping the previous rules: {}", p, e.getMessage());
            }
            throw e;
        }
    }

    public static synchronized void setClientFromJson(String json) {
        try {
            client = new ItemAges(AgeRules.parse(json, false));
            OalgoCraft.LOG.info("[oalgocraft] received age rules from server: {}", client.rules().summary());
        } catch (IllegalArgumentException e) {
            OalgoCraft.LOG.error("[oalgocraft] server sent invalid age rules, using the local file: {}", e.getMessage());
            client = new ItemAges(readLocalOrDefault(false));
        }
        ClientState.fireChanged();
    }

    /**
     * Forget server-sent rules (on disconnect) so the next lookup re-reads the local file.
     * Intentionally does not invoke {@link ClientState#fireChanged()} (matching
     * {@link ClientState#reset()}): during {@code ClientPlayerNetworkEvent.LoggingOut}, JEI's
     * runtime may not have fired {@code onRuntimeUnavailable()} yet while server configs (e.g.
     * Mekanism's) are already unloading, and re-adding hidden stacks at runtime throws.
     */
    public static void resetClient() {
        client = null;
    }

    public static void clearCaches(boolean clientSide) {
        if (clientSide) {
            ItemAges c = client;
            if (c != null) c.clearCache();
        } else {
            server.clearCache();
        }
    }

    private static AgeRules readLocalOrDefault(boolean retainRawJson) {
        Path p = configFile();
        try {
            if (Files.isRegularFile(p)) return AgeRules.parse(Files.readString(p, StandardCharsets.UTF_8), retainRawJson);
        } catch (IOException | IllegalArgumentException e) {
            OalgoCraft.LOG.warn("[oalgocraft] could not read local {}: {}", p, e.getMessage());
        }
        return AgeRules.permissiveDefaults();
    }

    /** Logs one WARN line listing the namespaces whose items end up at fallback_age (i.e. are not mapped explicitly). */
    public static void logFallbackSummary() {
        ItemAges ia = server;
        Map<String, Integer> counts = new TreeMap<>();
        int total = 0;
        for (Item item : BuiltInRegistries.ITEM) {
            if (ia.resolve(item).source() == AgeRules.Source.FALLBACK) {
                Identifier id = BuiltInRegistries.ITEM.getKey(item);
                counts.merge(id.getNamespace(), 1, Integer::sum);
                total++;
            }
        }
        if (total == 0) {
            OalgoCraft.LOG.info("[oalgocraft] every item is mapped explicitly (no fallback_age items)");
            return;
        }
        List<Map.Entry<String, Integer>> entries = new ArrayList<>(counts.entrySet());
        entries.sort((a, b) -> Integer.compare(b.getValue(), a.getValue()));
        StringBuilder sb = new StringBuilder(entries.size() * 24);
        for (int i = 0, n = entries.size(); i < n; i++) {
            if (i > 0) sb.append(", ");
            Map.Entry<String, Integer> e = entries.get(i);
            sb.append(e.getKey()).append('=').append(e.getValue());
        }
        OalgoCraft.LOG.warn("[oalgocraft] {} items in {} namespaces fall back to fallback_age={}: {}",
                total, counts.size(), ia.rules().fallbackAge(), sb);
    }
}
