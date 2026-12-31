package com.oalgocraft.mind.companion.debug;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.Locale;
import net.minecraft.core.BlockPos;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Unified server-side diagnostics, inspection, and live mod smoke-testing facade.
 *
 * <p>Returns structured {@link JsonObject} reports for RPC/MCP callers and concise
 * Italian/English chat summaries for {@code /mind debug} and {@code CompanionChatRouter}.
 * Zero client-only imports; safe on both integrated and dedicated servers.
 */
public final class CompanionDebugEngine {
    private static volatile CompanionDebugEngine instance;

    private final ServerPerfWatchdog watchdog;

    public CompanionDebugEngine() {
        this(ServerPerfWatchdog.getInstance());
    }

    public CompanionDebugEngine(ServerPerfWatchdog watchdog) {
        this.watchdog = watchdog != null ? watchdog : ServerPerfWatchdog.getInstance();
    }

    public static CompanionDebugEngine getInstance() {
        CompanionDebugEngine current = instance;
        if (current == null) {
            synchronized (CompanionDebugEngine.class) {
                current = instance;
                if (current == null) {
                    current = new CompanionDebugEngine();
                    instance = current;
                }
            }
        }
        return current;
    }

    public ServerPerfWatchdog getWatchdog() {
        return watchdog;
    }

    public OalgoServerLogAppender getLogAppender() {
        return OalgoServerLogAppender.getInstance();
    }

    /**
     * Installs the server-side WARN/ERROR Log4j2 ring buffer safely.
     */
    public OalgoServerLogAppender installDiagnostics() {
        return OalgoServerLogAppender.install();
    }

    /**
     * Cleanly uninstalls and clears the server-side WARN/ERROR Log4j2 ring buffer.
     */
    public void uninstallDiagnostics() {
        OalgoServerLogAppender.uninstall();
    }

    /**
     * Convenience forwarding method for NeoForge {@code ServerTickEvent.Post}.
     */
    public void onServerTick(ServerTickEvent.Post event) {
        watchdog.onServerTick(event);
    }

    // -------------------------------------------------------------------------
    // Structured JSON API (for RPC / MCP)
    // -------------------------------------------------------------------------

    public JsonObject inspectBlock(ServerLevel level, BlockPos pos) {
        return WorldInspector.inspectBlock(level, pos);
    }

    public JsonObject inspectEntity(Entity entity) {
        return WorldInspector.inspectEntity(entity);
    }

    public JsonObject inspectArea(ServerLevel level, BlockPos center, int radius) {
        return WorldInspector.inspectArea(level, center, radius);
    }

    public JsonObject testBlock(
            OalgoCompanionEntity companion,
            String blockId,
            BlockPos pos,
            boolean interact,
            boolean cleanup
    ) {
        return ModSmokeTester.testBlock(companion, blockId, pos, interact, cleanup);
    }

    public JsonObject testBlock(
            OalgoCompanionEntity companion,
            String blockId,
            BlockPos pos,
            boolean interact,
            boolean cleanup,
            ServerPlayer requester
    ) {
        return ModSmokeTester.testBlock(companion, blockId, pos, interact, cleanup, requester);
    }

    public JsonObject testItem(OalgoCompanionEntity companion, String itemId, String action) {
        return ModSmokeTester.testItem(companion, itemId, action);
    }

    public JsonObject testItem(OalgoCompanionEntity companion, String itemId, String action, ServerPlayer requester) {
        return ModSmokeTester.testItem(companion, itemId, action, requester);
    }

    public JsonObject testRecipe(ServerLevel level, String outputOrId) {
        return ModSmokeTester.testRecipe(level, outputOrId);
    }

    public JsonObject testEntity(OalgoCompanionEntity companion, String entityTypeId, boolean cleanup) {
        return ModSmokeTester.testEntity(companion, entityTypeId, cleanup);
    }

    public JsonObject testEntity(
            OalgoCompanionEntity companion,
            String entityTypeId,
            boolean cleanup,
            ServerPlayer requester
    ) {
        return ModSmokeTester.testEntity(companion, entityTypeId, cleanup, requester);
    }

    public JsonObject auditMod(ServerLevel level, String modId) {
        return ModSmokeTester.auditMod(level, modId);
    }

    public JsonObject auditMod(ServerLevel level, String modId, BlockPos center, int radius) {
        return ModSmokeTester.auditMod(level, modId, center, radius);
    }

    public JsonObject serverPerf(MinecraftServer server) {
        return watchdog.captureSnapshot(server);
    }

    public JsonObject serverLogs(long sinceSeq, int limit, String levelFilter, String search) {
        OalgoServerLogAppender appender = OalgoServerLogAppender.getInstance();
        if (appender == null) {
            return JsonUtil.err("NOT_INSTALLED", "OalgoServerLogAppender is not installed");
        }
        return appender.queryRecent(sinceSeq, limit, levelFilter, search);
    }

    // -------------------------------------------------------------------------
    // Formatted chat API (for /mind debug & CompanionChatRouter)
    // -------------------------------------------------------------------------

    public String format(JsonObject report, String lang) {
        return DebugReportFormatter.formatReport(report, lang);
    }

    public String inspectBlockChat(ServerLevel level, BlockPos pos, String lang) {
        return DebugReportFormatter.formatBlockInspection(inspectBlock(level, pos), lang);
    }

    public String inspectEntityChat(Entity entity, String lang) {
        return DebugReportFormatter.formatEntityInspection(inspectEntity(entity), lang);
    }

    public String inspectAreaChat(ServerLevel level, BlockPos center, int radius, String lang) {
        return DebugReportFormatter.formatAreaInspection(inspectArea(level, center, radius), lang);
    }

    public String testBlockChat(
            OalgoCompanionEntity companion,
            String blockId,
            BlockPos pos,
            boolean interact,
            boolean cleanup,
            ServerPlayer requester,
            String lang
    ) {
        return DebugReportFormatter.formatSmokeTest(testBlock(companion, blockId, pos, interact, cleanup, requester), lang);
    }

    public String testItemChat(
            OalgoCompanionEntity companion,
            String itemId,
            String action,
            ServerPlayer requester,
            String lang
    ) {
        return DebugReportFormatter.formatSmokeTest(testItem(companion, itemId, action, requester), lang);
    }

    public String testRecipeChat(ServerLevel level, String outputOrId, String lang) {
        return DebugReportFormatter.formatSmokeTest(testRecipe(level, outputOrId), lang);
    }

    public String testEntityChat(
            OalgoCompanionEntity companion,
            String entityTypeId,
            boolean cleanup,
            ServerPlayer requester,
            String lang
    ) {
        return DebugReportFormatter.formatSmokeTest(testEntity(companion, entityTypeId, cleanup, requester), lang);
    }

    public String auditModChat(ServerLevel level, String modId, String lang) {
        return DebugReportFormatter.formatModAudit(auditMod(level, modId), lang);
    }

    public String serverPerfChat(MinecraftServer server, String lang) {
        return DebugReportFormatter.formatServerPerf(serverPerf(server), lang);
    }

    public String serverLogsChat(long sinceSeq, int limit, String levelFilter, String search, String lang) {
        return DebugReportFormatter.formatServerLogs(serverLogs(sinceSeq, limit, levelFilter, search), lang);
    }

    /**
     * Direct adapter matching {@code BiFunction<OalgoCompanionEntity, String, String>} for
     * {@code CompanionChatRouter.setDebugCommandHandler(...)}. Auto-detects Italian vs English.
     */
    public String handleChatDebugCommand(OalgoCompanionEntity companion, String rawCommand) {
        String lang = detectItalianHint(rawCommand) ? "it" : "en";
        return handleChatDebugCommand(companion, rawCommand, lang);
    }

    /**
     * Handles lightweight in-game debug intents routed from chat:
     * {@code inspect}, {@code area [r]}, {@code perf|lag}, {@code logs}, {@code audit <modId>},
     * {@code test_block <id>}, {@code test_item <id>}, {@code test_recipe <id>}, {@code test_entity <id>}.
     */
    public String handleChatDebugCommand(OalgoCompanionEntity companion, String rawCommand, String lang) {
        boolean it = DebugReportFormatter.isItalian(lang);
        if (companion == null || !(companion.level() instanceof ServerLevel level)) {
            return it ? "[Debug] Companion non attivo sul server." : "[Debug] Companion is not in a server level.";
        }
        String text = rawCommand == null ? "" : rawCommand.trim();
        String lower = text.toLowerCase(Locale.ROOT);
        String[] parts = text.isEmpty() ? new String[0] : text.split("\\s+");
        String cmd = parts.length > 0 ? parts[0].toLowerCase(Locale.ROOT) : "perf";
        String arg = parts.length > 1 ? parts[1] : "";

        if (cmd.equals("perf") || cmd.equals("lag") || lower.contains("tps") || lower.contains("mspt")) {
            return serverPerfChat(level.getServer(), lang);
        }
        if (cmd.equals("logs") || cmd.equals("log") || cmd.equals("errori") || cmd.equals("errors")) {
            return serverLogsChat(0L, 10, "WARN", null, lang);
        }
        if (cmd.equals("area") || cmd.equals("scan")) {
            int radius = parseIntSafe(arg, WorldInspector.DEFAULT_AREA_RADIUS);
            return inspectAreaChat(level, companion.blockPosition(), radius, lang);
        }
        if (cmd.equals("inspect") || cmd.equals("ispeziona")) {
            BlockPos below = companion.blockPosition().below();
            return inspectBlockChat(level, below, lang);
        }
        if (cmd.equals("audit") && !arg.isEmpty()) {
            return auditModChat(level, arg, lang);
        }
        if ((cmd.equals("test_block") || cmd.equals("testblock")) && !arg.isEmpty()) {
            return testBlockChat(companion, arg, companion.blockPosition().offset(2, 0, 0), true, true, null, lang);
        }
        if ((cmd.equals("test_item") || cmd.equals("testitem")) && !arg.isEmpty()) {
            String action = parts.length > 2 ? parts[2] : "inspect";
            return testItemChat(companion, arg, action, null, lang);
        }
        if ((cmd.equals("test_recipe") || cmd.equals("testrecipe")) && !arg.isEmpty()) {
            return testRecipeChat(level, arg, lang);
        }
        if ((cmd.equals("test_entity") || cmd.equals("testentity")) && !arg.isEmpty()) {
            return testEntityChat(companion, arg, true, null, lang);
        }
        if (cmd.equals("test") || cmd.equals("testa")) {
            if (arg.isEmpty()) {
                return inspectAreaChat(level, companion.blockPosition(), WorldInspector.DEFAULT_AREA_RADIUS, lang);
            }
            if (arg.contains(":")) {
                return testRecipeChat(level, arg, lang);
            }
            return auditModChat(level, arg, lang);
        }
        return it
                ? "[Debug] Comandi: inspect, area [r], perf, logs, audit <mod>, test_block/item/recipe/entity <id>"
                : "[Debug] Commands: inspect, area [r], perf, logs, audit <mod>, test_block/item/recipe/entity <id>";
    }

    private static boolean detectItalianHint(String raw) {
        if (raw == null || raw.isBlank()) {
            return false;
        }
        String l = raw.toLowerCase(Locale.ROOT);
        return l.contains("ispeziona") || l.contains("testa") || l.contains("errori") || l.contains("controlla");
    }

    private static int parseIntSafe(String raw, int fallback) {
        if (raw == null || raw.isBlank()) {
            return fallback;
        }
        try {
            return Integer.parseInt(raw.trim());
        } catch (NumberFormatException ignored) {
            return fallback;
        }
    }
}
