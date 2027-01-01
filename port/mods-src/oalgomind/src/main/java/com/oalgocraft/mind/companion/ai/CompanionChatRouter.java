package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionAvatarBrainExecutor.ParsedAvatarAction;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BiConsumer;
import java.util.function.BiFunction;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.AABB;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.ServerChatEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Server-side chat router and bilingual (Italian + English) intent parser for AI companions.
 * <p>
 * Detects mentions ({@code @<name>}, {@code @ai}, {@code @mind}, {@code @kaira}, {@code @antigravity})
 * or proximity chat ({@code < 16} blocks when {@code autoChat=true}), publishes structured
 * {@code companion.chat} events (including live 3D FBX avatar &amp; GoGoLoco state) to an injected
 * event sink, and runs a local bilingual intent parser immediately in {@code local} mode or after
 * {@code externalReplyGraceMs} (default 4000 ms) in {@code hybrid} mode unless cancelled via
 * {@link #notifyExternalReply(UUID)}.
 */
public final class CompanionChatRouter {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");
    public static final double PROXIMITY_CHAT_RADIUS = 16.0;
    public static final long DEFAULT_EXTERNAL_REPLY_GRACE_MS = 4000L;

    private static final Pattern MENTION_PATTERN = Pattern.compile("@([A-Za-z0-9_]+)");
    private static final Pattern NUMBER_PATTERN = Pattern.compile("\\b(\\d{1,3})\\b");
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);
    private static final ConcurrentHashMap<UUID, PendingFallback> PENDING = new ConcurrentHashMap<>();

    private static volatile long externalReplyGraceMs = DEFAULT_EXTERNAL_REPLY_GRACE_MS;
    private static volatile BiConsumer<String, JsonObject> eventSink = CompanionManager::publishEvent;
    private static volatile BiFunction<OalgoCompanionEntity, String, String> debugCommandHandler;

    public enum Intent {
        FOLLOW,
        STAY,
        COME,
        MINE,
        CHOP,
        GUARD,
        ATTACK,
        CRAFT,
        GIVE,
        INSPECT,
        TEST,
        AUDIT,
        STATUS,
        INVENTORY,
        STOP,
        MUTE,
        UNMUTE,
        APPLY_OUTFIT_SET,
        SET_OUTFIT,
        RESET_OUTFIT,
        SET_EXPRESSION,
        SET_GOGOLOCO,
        COMPOUND_APPEARANCE,
        SAVE_FAVORITE_OUTFIT,
        APPLY_FAVORITE_OUTFIT,
        LIST_FAVORITE_OUTFITS,
        LIST_AVATAR_OPTIONS,
        UNKNOWN
    }

    /**
     * Result of pure-Java bilingual Italian/English intent parsing.
     */
    public record ParsedIntent(
            Intent intent,
            String target,
            int count,
            String rawText,
            String mention,
            String language
    ) {
        public JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("intent", intent.name());
            o.addProperty("target", target);
            o.addProperty("count", count);
            o.addProperty("mention", mention);
            o.addProperty("language", language);
            o.addProperty("rawText", rawText);
            return o;
        }
    }

    private record PendingFallback(
            OalgoCompanionEntity companion,
            ServerPlayer sender,
            String cleanText,
            long deadlineMs
    ) {
    }

    private CompanionChatRouter() {
    }

    /**
     * Registers the {@link ServerChatEvent} listener on {@link NeoForge#EVENT_BUS} (idempotent).
     */
    public static void register() {
        if (REGISTERED.compareAndSet(false, true)) {
            NeoForge.EVENT_BUS.addListener(CompanionChatRouter::onServerChat);
            LOG.info("[oalgomind] CompanionChatRouter registered on ServerChatEvent");
        }
    }

    public static void setEventSink(BiConsumer<String, JsonObject> sink) {
        eventSink = sink != null ? sink : CompanionManager::publishEvent;
    }

    public static void setDebugCommandHandler(BiFunction<OalgoCompanionEntity, String, String> handler) {
        debugCommandHandler = handler;
    }

    public static BiFunction<OalgoCompanionEntity, String, String> getDebugCommandHandler() {
        return debugCommandHandler;
    }

    public static long getExternalReplyGraceMs() {
        return externalReplyGraceMs;
    }

    public static void setExternalReplyGraceMs(long graceMs) {
        externalReplyGraceMs = Math.max(0L, Math.min(30_000L, graceMs));
    }

    /**
     * Cancels any pending hybrid-mode local fallback because an external AI replied.
     */
    public static void notifyExternalReply(UUID companionId) {
        if (companionId != null) {
            PENDING.remove(companionId);
        }
    }

    public static int pendingFallbackCount() {
        return PENDING.size();
    }

    public static void clearPending() {
        PENDING.clear();
    }

    /**
     * Checks pending hybrid fallbacks whose grace deadline elapsed and executes them locally.
     */
    public static int tickPendingFallbacks(long nowMs) {
        int executed = 0;
        for (Map.Entry<UUID, PendingFallback> entry : PENDING.entrySet()) {
            PendingFallback pf = entry.getValue();
            if (nowMs < pf.deadlineMs()) {
                continue;
            }
            if (!PENDING.remove(entry.getKey(), pf)) {
                continue;
            }
            if (pf.companion().isRemoved() || !pf.companion().isAlive()) {
                continue;
            }
            if (pf.sender() != null && !CompanionManager.isAuthorizedForAi(pf.sender())) {
                continue;
            }
            executeLocalIntent(pf.companion(), pf.sender(), pf.cleanText());
            executed++;
        }
        return executed;
    }

    /**
     * Handles an explicit command/order (e.g. from {@code /mind order} or {@code companion.order} RPC).
     */
    public static JsonObject handleOrder(OalgoCompanionEntity companion, ServerPlayer sender, String text) {
        if (companion == null || text == null || text.isBlank()) {
            JsonObject err = new JsonObject();
            err.addProperty("ok", false);
            err.addProperty("error", "Missing companion or order text");
            return err;
        }
        if (sender != null && !CompanionManager.isAuthorizedForAi(sender)) {
            JsonObject err = new JsonObject();
            err.addProperty("ok", false);
            err.addProperty("code", "OP_REQUIRED");
            err.addProperty("error", "OP permission required to use OalgoMind");
            return err;
        }
        publishChatEvent(companion, sender, text, "order");
        String mode = companion.getAiMode();
        if (CompanionProfile.AI_MODE_EXTERNAL.equals(mode)) {
            JsonObject o = new JsonObject();
            o.addProperty("ok", true);
            o.addProperty("mode", mode);
            o.addProperty("queuedExternal", true);
            return o;
        }
        if (CompanionProfile.AI_MODE_HYBRID.equals(mode) && externalReplyGraceMs > 0L) {
            PENDING.put(companion.getUUID(), new PendingFallback(
                    companion, sender, text, System.currentTimeMillis() + externalReplyGraceMs));
            JsonObject o = new JsonObject();
            o.addProperty("ok", true);
            o.addProperty("mode", mode);
            o.addProperty("pendingFallbackMs", externalReplyGraceMs);
            o.add("parsed", parseIntent(text).toJson());
            return o;
        }
        return executeLocalIntent(companion, sender, text);
    }

    private static void onServerChat(ServerChatEvent event) {
        ServerPlayer sender = event.getPlayer();
        String raw = event.getRawText();
        if (sender == null || raw == null || raw.isBlank()) {
            return;
        }
        if (!CompanionManager.isAuthorizedForAi(sender)) {
            return;
        }
        if (!(sender.level() instanceof ServerLevel level)) {
            return;
        }
        CompanionManager mgr = CompanionManager.findManager(level.getServer()).orElse(null);
        if (mgr == null || mgr.size() == 0) {
            return;
        }

        String mention = extractMention(raw);
        List<OalgoCompanionEntity> recipients = resolveRecipients(mgr, sender, level, mention);
        if (recipients.isEmpty()) {
            return;
        }

        String cleanText = stripMentions(raw);
        long nowMs = System.currentTimeMillis();
        boolean praised = CompanionAutoEmoteController.isPraiseMessage(cleanText);
        for (OalgoCompanionEntity companion : recipients) {
            if (praised) {
                CompanionAutoEmoteController.notifyPraised(companion);
            }
            String addressedBy = mention.isEmpty() ? "proximity" : ("@" + mention);
            publishChatEvent(companion, sender, raw, addressedBy);

            String mode = companion.getAiMode();
            if (CompanionProfile.AI_MODE_LOCAL.equals(mode)) {
                executeLocalIntent(companion, sender, cleanText);
            } else if (CompanionProfile.AI_MODE_HYBRID.equals(mode)) {
                if (externalReplyGraceMs == 0L) {
                    executeLocalIntent(companion, sender, cleanText);
                } else {
                    PENDING.put(companion.getUUID(), new PendingFallback(
                            companion, sender, cleanText, nowMs + externalReplyGraceMs));
                }
            }
            // In "external" mode, we only publish the event and wait for external AI action/reply.
        }
    }

    private static List<OalgoCompanionEntity> resolveRecipients(
            CompanionManager mgr,
            ServerPlayer sender,
            ServerLevel level,
            String mention
    ) {
        if (sender != null && !CompanionManager.isAuthorizedForAi(sender)) {
            return List.of();
        }
        List<OalgoCompanionEntity> out = new ArrayList<>();
        double maxDistSq = PROXIMITY_CHAT_RADIUS * PROXIMITY_CHAT_RADIUS;
        if (!mention.isEmpty()) {
            String low = mention.toLowerCase(Locale.ROOT);
            boolean genericAlias = low.equals("ai") || low.equals("mind") || low.equals("companion");
            for (OalgoCompanionEntity c : mgr.allActive()) {
                if (!CompanionManager.canControl(sender, c)) {
                    continue;
                }
                if (genericAlias || c.getCompanionName().equalsIgnoreCase(low)
                        || c.getProfile().id().equalsIgnoreCase(low)) {
                    out.add(c);
                }
            }
            return out;
        }

        for (OalgoCompanionEntity c : mgr.allActive()) {
            if (!c.getProfile().autoChat()) {
                continue;
            }
            if (!c.level().dimension().equals(level.dimension())) {
                continue;
            }
            if (c.distanceToSqr(sender) <= maxDistSq && CompanionManager.canControl(sender, c)) {
                out.add(c);
            }
        }
        return out;
    }

    private static void publishChatEvent(
            OalgoCompanionEntity companion,
            ServerPlayer sender,
            String rawText,
            String addressedBy
    ) {
        JsonObject evt = new JsonObject();
        evt.addProperty("companionUuid", companion.getStringUUID());
        evt.addProperty("companionName", companion.getCompanionName());
        evt.addProperty("aiMode", companion.getAiMode());
        evt.addProperty("addressedBy", addressedBy);
        evt.addProperty("rawText", rawText);
        evt.addProperty("message", stripMentions(rawText));
        evt.add("parsed", parseIntent(rawText).toJson());

        if (sender != null) {
            evt.addProperty("playerUuid", sender.getStringUUID());
            evt.addProperty("playerName", sender.getName().getString());
            evt.addProperty("ownerDistance", Math.round(companion.distanceTo(sender) * 100.0) / 100.0);
        }

        JsonObject ctx = new JsonObject();
        ctx.addProperty("dimension", companion.level().dimension().identifier().toString());
        ctx.addProperty("x", Math.round(companion.getX() * 100.0) / 100.0);
        ctx.addProperty("y", Math.round(companion.getY() * 100.0) / 100.0);
        ctx.addProperty("z", Math.round(companion.getZ() * 100.0) / 100.0);
        ctx.addProperty("health", companion.getHealth());
        ctx.addProperty("food", companion.getFoodLevel());
        ctx.addProperty("activeTask", companion.getActiveTask());
        ctx.addProperty("statusText", companion.getStatusText());
        ctx.addProperty("fbxModel", CompanionAvatarBrainExecutor.resolveEffectiveModel(companion));
        ctx.addProperty("fbxPose", companion.getFbxPose());
        ctx.addProperty("fbxGoGoLocoJson", companion.getFbxGoGoLocoJson());
        if (companion.level() instanceof ServerLevel level) {
            JsonArray nearby = new JsonArray();
            AABB box = companion.getBoundingBox().inflate(12.0, 6.0, 12.0);
            int cap = 0;
            for (Entity e : level.getEntities(companion, box)) {
                if (cap++ >= 10) {
                    break;
                }
                nearby.add(e.getName().getString());
            }
            ctx.add("nearbyEntities", nearby);
        }
        evt.add("nearbyContext", ctx);
        evt.add("avatarContext", CompanionAvatarBrainExecutor.buildAvatarContextJson(companion));

        try {
            eventSink.accept("companion.chat", evt);
        } catch (Exception | LinkageError t) {
            LOG.warn("[oalgomind] companion.chat event sink failed: {}", t.toString());
        }
    }

    /**
     * Executes a parsed local bilingual command directly on {@code companion}.
     */
    public static JsonObject executeLocalIntent(OalgoCompanionEntity companion, ServerPlayer sender, String text) {
        ParsedIntent parsed = parseIntent(text);
        boolean it = "it".equals(parsed.language());
        ServerPlayer targetPlayer = sender != null ? sender : companion.findOnlineOwner().orElse(null);

        JsonObject res;
        String reply;
        switch (parsed.intent()) {
            case FOLLOW -> {
                res = CompanionActionExecutor.follow(companion, targetPlayer, 2.5, 5.0);
                reply = it ? "Ok, ti seguo!" : "Okay, following you!";
            }
            case STAY -> {
                res = CompanionActionExecutor.stay(companion);
                reply = it ? "Fermo qui!" : "Staying right here.";
            }
            case COME -> {
                res = CompanionActionExecutor.come(companion, targetPlayer);
                reply = it ? "Arrivo subito!" : "On my way!";
            }
            case MINE -> {
                String ore = parsed.target().isEmpty() ? "ore" : parsed.target();
                int qty = parsed.count() > 0 ? parsed.count() : 8;
                res = CompanionActionExecutor.mine(companion, ore, qty, 16);
                reply = it ? ("Scavo " + qty + " " + ore + "!") : ("Mining " + qty + " " + ore + "!");
            }
            case CHOP -> {
                int qty = parsed.count() > 0 ? parsed.count() : 12;
                res = CompanionActionExecutor.chop(companion, qty, 16, true);
                reply = it ? ("Taglio " + qty + " tronchi e ripianto!") : ("Chopping " + qty + " logs and replanting!");
            }
            case GUARD -> {
                res = CompanionActionExecutor.guard(companion, targetPlayer, 12.0);
                reply = it ? "Ti proteggo!" : "Guarding you!";
            }
            case ATTACK -> {
                String target = parsed.target().isEmpty() ? "hostile" : parsed.target();
                res = CompanionActionExecutor.attack(companion, target);
                reply = it ? ("Attacco " + target + "!") : ("Engaging " + target + "!");
            }
            case CRAFT -> {
                String item = parsed.target().isEmpty() ? "torch" : parsed.target();
                int qty = parsed.count() > 0 ? parsed.count() : 1;
                res = CompanionActionExecutor.craft(companion, item, qty);
                reply = res.has("message") ? res.get("message").getAsString()
                        : (it ? "Provo a craftare " + item : "Trying to craft " + item);
            }
            case GIVE -> {
                String item = parsed.target();
                int qty = parsed.count() > 0 ? parsed.count() : 1;
                res = CompanionActionExecutor.giveToOwner(companion, item, qty);
                reply = res.has("message") ? res.get("message").getAsString()
                        : (it ? "Controllo lo zaino!" : "Checking my inventory!");
            }
            case INSPECT, TEST, AUDIT -> {
                BiFunction<OalgoCompanionEntity, String, String> hook = debugCommandHandler;
                String verb = parsed.intent().name().toLowerCase(Locale.ROOT);
                String arg = parsed.target().isEmpty() ? verb : (verb + " " + parsed.target());
                if (hook != null) {
                    reply = hook.apply(companion, arg);
                    res = new JsonObject();
                    res.addProperty("ok", true);
                    res.addProperty("action", verb);
                    res.addProperty("message", reply);
                } else {
                    reply = it ? "Modulo diagnostica non collegato." : "Debug engine not attached.";
                    res = new JsonObject();
                    res.addProperty("ok", false);
                    res.addProperty("error", "debugCommandHandler not set");
                }
            }
            case STATUS -> {
                res = companion.toSnapshotJson();
                res.addProperty("ok", true);
                reply = String.format(Locale.ROOT, "HP %.1f/%.1f | Food %d/20 | Task: %s | Mode: %s",
                        companion.getHealth(), companion.getMaxHealth(), companion.getFoodLevel(),
                        companion.getActiveTask().isEmpty() ? "Idle" : companion.getActiveTask(),
                        companion.getAiMode());
            }
            case INVENTORY -> {
                res = companion.getInventory().toJson();
                res.addProperty("ok", true);
                int used = companion.getInventory().usedSlotCount();
                reply = it ? ("Zaino: " + used + "/36 slot occupati.") : ("Inventory: " + used + "/36 slots used.");
            }
            case STOP -> {
                res = CompanionActionExecutor.stop(companion);
                reply = it ? "Fermo tutto!" : "Stopping all tasks.";
            }
            case MUTE -> {
                companion.setMuted(true);
                res = new JsonObject();
                res.addProperty("ok", true);
                res.addProperty("muted", true);
                reply = it ? "Ok, resto in silenzio." : "Muted. Staying quiet.";
            }
            case UNMUTE -> {
                companion.setMuted(false);
                res = new JsonObject();
                res.addProperty("ok", true);
                res.addProperty("muted", false);
                reply = it ? "Voce riattivata! Eccomi." : "Voice unmuted! Ready to talk.";
            }
            case APPLY_OUTFIT_SET, SET_OUTFIT, RESET_OUTFIT, SET_EXPRESSION, SET_GOGOLOCO,
                    COMPOUND_APPEARANCE, SAVE_FAVORITE_OUTFIT, APPLY_FAVORITE_OUTFIT,
                    LIST_FAVORITE_OUTFITS, LIST_AVATAR_OPTIONS -> {
                res = CompanionAvatarBrainExecutor.executeNaturalRequest(companion, text);
                reply = res.has("reply") ? res.get("reply").getAsString()
                        : (it ? "Fatto!" : "Done!");
            }
            default -> {
                res = new JsonObject();
                res.addProperty("ok", true);
                res.addProperty("action", "unknown");
                reply = it
                        ? "Non ho capito il comando. Prova: seguimi, fermati, cambia outfit, siediti, sorridi, scava ferro, stato, basta."
                        : "Unknown command. Try: follow, stay, change outfit, sit down, smile, mine iron, status, stop.";
            }
        }
        if (reply != null && !reply.isBlank()) {
            companion.sayToNearby(reply);
        }
        return res;
    }

    // ---- Pure-Java Bilingual Italian + English Intent Parser ----

    /**
     * Parses Italian or English player chat text into a structured {@link ParsedIntent}.
     * Pure Java — requires no running Minecraft server.
     */
    public static ParsedIntent parseIntent(String text) {
        if (text == null || text.isBlank()) {
            return new ParsedIntent(Intent.UNKNOWN, "", 0, "", "", "en");
        }
        String mention = extractMention(text);
        String stripped = stripMentions(text).trim();
        String lower = stripped.toLowerCase(Locale.ROOT);
        int count = extractCount(lower);
        String lang = detectLanguage(lower);

        // Check avatar / outfit / expression / GoGoLoco / compound / favorite outfit commands first when unambiguous
        ParsedAvatarAction avatarAction = CompanionAvatarBrainExecutor.parseAvatarAction(stripped);
        if (avatarAction.isMatched()) {
            Intent mapped = switch (avatarAction.kind()) {
                case APPLY_OUTFIT_SET -> Intent.APPLY_OUTFIT_SET;
                case SET_TOGGLE, SET_SLIDER -> Intent.SET_OUTFIT;
                case RESET_OUTFIT -> Intent.RESET_OUTFIT;
                case SET_EXPRESSION -> Intent.SET_EXPRESSION;
                case SET_GOGOLOCO -> Intent.SET_GOGOLOCO;
                case COMPOUND_APPEARANCE -> Intent.COMPOUND_APPEARANCE;
                case SAVE_FAVORITE_OUTFIT -> Intent.SAVE_FAVORITE_OUTFIT;
                case APPLY_FAVORITE_OUTFIT -> Intent.APPLY_FAVORITE_OUTFIT;
                case LIST_FAVORITE_OUTFITS -> Intent.LIST_FAVORITE_OUTFITS;
                case LIST_OPTIONS -> Intent.LIST_AVATAR_OPTIONS;
                default -> Intent.UNKNOWN;
            };
            String target = avatarAction.target();
            if (target.isEmpty() && avatarAction.pose() != null) {
                target = avatarAction.pose();
            }
            return new ParsedIntent(mapped, target, count, text, mention, avatarAction.language());
        }

        // Order matters: more specific phrases before shorter keywords.
        if (containsAny(lower, "ferma tutto", "stop", "basta", "annulla", "cancel", "halt")) {
            return new ParsedIntent(Intent.STOP, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "taglia legna", "taglia alberi", "boscaiolo", "cut wood", "chop", "lumber", "fell")) {
            return new ParsedIntent(Intent.CHOP, "log", count, text, mention, lang);
        }
        if (containsAny(lower, "zitto", "silenzio", "mutati", "muta", "shut up", "unvoiced", "mute", "be quiet", "quiet")) {
            return new ParsedIntent(Intent.MUTE, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "riattiva voce", "smuta", "unmute", "parla", "speak", "talk")) {
            return new ParsedIntent(Intent.UNMUTE, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "seguimi", "vieni con me", "follow me", "follow")) {
            return new ParsedIntent(Intent.FOLLOW, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "fermati", "sta fermo", "stai qui", "resta qui", "aspetta", "stay", "wait", "hold")) {
            return new ParsedIntent(Intent.STAY, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "come stai", "come va", "stato", "vita", "status", "health", "vitals")) {
            return new ParsedIntent(Intent.STATUS, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "audit", "lag", "tps", "mspt", "diagnostica", "prestazioni", "perf", "performance")) {
            String target = extractAfterKeyword(lower, "audit", "lag", "tps", "mspt", "diagnostica", "prestazioni", "perf", "performance");
            return new ParsedIntent(Intent.AUDIT, target, 0, text, mention, lang);
        }
        if (containsAny(lower, "vieni qui", "vieni", "teletrasportati", "come here", "come", "tp")) {
            return new ParsedIntent(Intent.COME, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "difendimi", "proteggimi", "fai la guardia", "guardia", "guard", "defend", "protect")) {
            return new ParsedIntent(Intent.GUARD, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "attacca", "colpisci", "uccidi", "combatti", "attack", "kill", "fight", "hit")) {
            String target = mapLocalizedEntityOrItem(extractAfterKeyword(lower,
                    "attacca", "colpisci", "uccidi", "combatti", "attack", "kill", "fight", "hit"));
            return new ParsedIntent(Intent.ATTACK, target, 0, text, mention, lang);
        }
        if (containsAny(lower, "scava", "mina", "estrai", "raccogli", "mine", "dig", "gather")) {
            String target = mapLocalizedBlockOrItem(stripCountAndFillers(extractAfterKeyword(lower,
                    "scava", "mina", "estrai", "raccogli", "mine", "dig", "gather")), true);
            return new ParsedIntent(Intent.MINE, target, count, text, mention, lang);
        }
        if (containsAny(lower, "taglia", "legna")) {
            return new ParsedIntent(Intent.CHOP, "log", count, text, mention, lang);
        }
        if (containsAny(lower, "crafta", "fabbrica", "crea", "craft", "make")) {
            String target = mapLocalizedBlockOrItem(stripCountAndFillers(extractAfterKeyword(lower,
                    "crafta", "fabbrica", "crea", "craft", "make")), false);
            return new ParsedIntent(Intent.CRAFT, target, count > 0 ? count : 1, text, mention, lang);
        }
        if (containsAny(lower, "dammi", "passami", "give me", "pass me", "give", "drop")) {
            String target = mapLocalizedBlockOrItem(stripCountAndFillers(extractAfterKeyword(lower,
                    "dammi", "passami", "give me", "pass me", "give", "drop")), false);
            return new ParsedIntent(Intent.GIVE, target, count > 0 ? count : 1, text, mention, lang);
        }
        if (containsAny(lower, "ispeziona", "controlla", "analizza", "inspect", "check", "scan")) {
            String target = extractAfterKeyword(lower, "ispeziona", "controlla", "analizza", "inspect", "check", "scan");
            return new ParsedIntent(Intent.INSPECT, target, 0, text, mention, lang);
        }
        if (containsAny(lower, "smoke test", "testa", "prova", "verifica", "test")) {
            String target = extractAfterKeyword(lower, "smoke test", "testa", "prova", "verifica", "test");
            return new ParsedIntent(Intent.TEST, target, 0, text, mention, lang);
        }
        if (containsAny(lower, "inventario", "zaino", "cosa hai", "inventory", "inv", "bag")) {
            return new ParsedIntent(Intent.INVENTORY, "", 0, text, mention, lang);
        }
        if (containsAny(lower, "info")) {
            return new ParsedIntent(Intent.STATUS, "", 0, text, mention, lang);
        }
        return new ParsedIntent(Intent.UNKNOWN, stripped, count, text, mention, lang);
    }

    public static String extractMention(String text) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        Matcher m = MENTION_PATTERN.matcher(text);
        return m.find() ? m.group(1) : "";
    }

    public static String stripMentions(String text) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        return MENTION_PATTERN.matcher(text).replaceAll("").replaceAll("\\s+", " ").trim();
    }

    private static int extractCount(String lower) {
        Matcher m = NUMBER_PATTERN.matcher(lower);
        if (m.find()) {
            try {
                return Integer.parseInt(m.group(1));
            } catch (NumberFormatException ignored) {
            }
        }
        return 0;
    }

    private static String detectLanguage(String lower) {
        if (containsAny(lower, "seguimi", "fermati", "vieni", "scava", "taglia", "legna", "difendimi", "proteggimi",
                "attacca", "crafta", "dammi", "passami", "ispeziona", "testa", "verifica", "diagnostica",
                "prestazioni", "stato", "come stai", "inventario", "zaino", "basta", "zitto", "silenzio",
                "parla", "ferro", "diamante", "diamanti", "carbone", "oro", "pietra", "torce", "cassa",
                "metti", "togli", "cambia", "siediti", "sdraiati", "sorridi", "altezza", "posa", "blocca", "ali",
                "preferito", "preferiti", "salva")) {
            return "it";
        }
        return "en";
    }

    private static boolean containsAny(String haystack, String... needles) {
        for (String n : needles) {
            if (n.contains(" ")) {
                if (haystack.contains(n)) {
                    return true;
                }
            } else {
                Pattern p = Pattern.compile("\\b" + Pattern.quote(n) + "\\b");
                if (p.matcher(haystack).find()) {
                    return true;
                }
            }
        }
        return false;
    }

    private static String extractAfterKeyword(String lower, String... keywords) {
        for (String kw : keywords) {
            int idx = lower.indexOf(kw);
            if (idx >= 0) {
                return lower.substring(idx + kw.length()).trim();
            }
        }
        return "";
    }

    private static String stripCountAndFillers(String raw) {
        if (raw == null || raw.isBlank()) {
            return "";
        }
        String cleaned = NUMBER_PATTERN.matcher(raw).replaceAll(" ");
        cleaned = cleaned.replaceAll("\\b(di|del|della|dei|degli|un|uno|una|il|la|le|i|gli|some|a|an|the|me|of|delle|per|favore|please)\\b", " ");
        return cleaned.replaceAll("\\s+", " ").trim();
    }

    private static String mapLocalizedBlockOrItem(String raw, boolean preferOre) {
        String s = raw == null ? "" : raw.trim().toLowerCase(Locale.ROOT);
        if (s.isEmpty()) {
            return "";
        }
        return switch (s) {
            case "ferro", "iron" -> preferOre ? "iron_ore" : "iron_ingot";
            case "diamante", "diamanti", "diamond", "diamonds" -> preferOre ? "diamond_ore" : "diamond";
            case "carbone", "coal" -> preferOre ? "coal_ore" : "coal";
            case "oro", "gold" -> preferOre ? "gold_ore" : "gold_ingot";
            case "rame", "copper" -> preferOre ? "copper_ore" : "copper_ingot";
            case "smeraldo", "smeraldi", "emerald" -> preferOre ? "emerald_ore" : "emerald";
            case "pietra", "stone", "cobble" -> preferOre ? "stone" : "cobblestone";
            case "legno", "legna", "wood", "logs", "tronco", "tronchi" -> "log";
            case "assi", "planks" -> "oak_planks";
            case "bastone", "bastoni", "bastoncini", "stick", "sticks" -> "stick";
            case "torcia", "torce", "torch", "torches" -> "torch";
            case "banco", "banco da lavoro", "crafting table" -> "crafting_table";
            case "cassa", "baule", "chest" -> "chest";
            case "fornace", "furnace" -> "furnace";
            case "piccone", "pickaxe" -> "wooden_pickaxe";
            case "spada", "sword" -> "wooden_sword";
            case "ascia", "axe" -> "wooden_axe";
            case "pala", "shovel" -> "wooden_shovel";
            default -> s.replace(' ', '_');
        };
    }

    private static String mapLocalizedEntityOrItem(String raw) {
        String s = raw == null ? "" : raw.trim().toLowerCase(Locale.ROOT);
        return switch (s) {
            case "scheletro" -> "skeleton";
            case "ragno" -> "spider";
            case "mostro", "nemico", "mob" -> "hostile";
            default -> s.replace(' ', '_');
        };
    }
}
