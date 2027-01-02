package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionAvatarBrainExecutor.ParsedAvatarAction;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BiConsumer;
import java.util.function.BiFunction;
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
 * <p>
 * Uses zero-regex, zero-allocation mention span scanning, prefix/keyword trie matching,
 * filler stripping, and earliest-deadline pending-fallback gating on hot server paths.
 */
public final class CompanionChatRouter {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind");
    public static final double PROXIMITY_CHAT_RADIUS = 16.0;
    private static final double PROXIMITY_CHAT_RADIUS_SQ = PROXIMITY_CHAT_RADIUS * PROXIMITY_CHAT_RADIUS;
    public static final long DEFAULT_EXTERNAL_REPLY_GRACE_MS = 4000L;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);
    private static final ConcurrentHashMap<UUID, PendingFallback> PENDING = new ConcurrentHashMap<>();
    private static final Object PENDING_DEADLINE_LOCK = new Object();
    private static volatile long earliestPendingDeadlineMs = Long.MAX_VALUE;

    private static volatile long externalReplyGraceMs = DEFAULT_EXTERNAL_REPLY_GRACE_MS;
    private static volatile BiConsumer<String, JsonObject> eventSink = CompanionManager::publishEvent;
    private static volatile BiFunction<OalgoCompanionEntity, String, String> debugCommandHandler;

    // Rule priority indices matching the exact evaluation precedence of parseIntent.
    private static final int RULE_STOP = 0;
    private static final int RULE_CHOP = 1;
    private static final int RULE_MUTE = 2;
    private static final int RULE_UNMUTE = 3;
    private static final int RULE_FOLLOW = 4;
    private static final int RULE_STAY = 5;
    private static final int RULE_STATUS = 6;
    private static final int RULE_AUDIT = 7;
    private static final int RULE_COME = 8;
    private static final int RULE_GUARD = 9;
    private static final int RULE_ATTACK = 10;
    private static final int RULE_MINE = 11;
    private static final int RULE_CHOP_FALLBACK = 12;
    private static final int RULE_CRAFT = 13;
    private static final int RULE_GIVE = 14;
    private static final int RULE_INSPECT = 15;
    private static final int RULE_TEST = 16;
    private static final int RULE_INVENTORY = 17;
    private static final int RULE_INFO_STATUS = 18;
    private static final int NO_RULE = 0x7F;
    private static final long SCAN_FLAG_ITALIAN = 1L << 8;

    private static final String[] KW_STOP = {"ferma tutto", "stop", "basta", "annulla", "cancel", "halt"};
    private static final String[] KW_CHOP = {
            "taglia legna", "taglia alberi", "boscaiolo", "cut wood", "chop", "lumber", "fell"
    };
    private static final String[] KW_MUTE = {
            "zitto", "silenzio", "mutati", "muta", "shut up", "unvoiced", "mute", "be quiet", "quiet"
    };
    private static final String[] KW_UNMUTE = {"riattiva voce", "smuta", "unmute", "parla", "speak", "talk"};
    private static final String[] KW_FOLLOW = {"seguimi", "vieni con me", "follow me", "follow"};
    private static final String[] KW_STAY = {
            "fermati", "sta fermo", "stai qui", "resta qui", "aspetta", "stay", "wait", "hold"
    };
    private static final String[] KW_STATUS = {"come stai", "come va", "stato", "vita", "status", "health", "vitals"};
    private static final String[] KW_AUDIT = {
            "audit", "lag", "tps", "mspt", "diagnostica", "prestazioni", "perf", "performance"
    };
    private static final String[] KW_COME = {"vieni qui", "vieni", "teletrasportati", "come here", "come", "tp"};
    private static final String[] KW_GUARD = {
            "difendimi", "proteggimi", "fai la guardia", "guardia", "guard", "defend", "protect"
    };
    private static final String[] KW_ATTACK = {
            "attacca", "colpisci", "uccidi", "combatti", "attack", "kill", "fight", "hit"
    };
    private static final String[] KW_MINE = {"scava", "mina", "estrai", "raccogli", "mine", "dig", "gather"};
    private static final String[] KW_CHOP_FALLBACK = {"taglia", "legna"};
    private static final String[] KW_CRAFT = {"crafta", "fabbrica", "crea", "craft", "make"};
    private static final String[] KW_GIVE = {"dammi", "passami", "give me", "pass me", "give", "drop"};
    private static final String[] KW_INSPECT = {"ispeziona", "controlla", "analizza", "inspect", "check", "scan"};
    private static final String[] KW_TEST = {"smoke test", "testa", "prova", "verifica", "test"};
    private static final String[] KW_INVENTORY = {"inventario", "zaino", "cosa hai", "inventory", "inv", "bag"};
    private static final String[] KW_INFO_STATUS = {"info"};

    private static final String[] ITALIAN_INDICATORS = {
            "seguimi", "fermati", "vieni", "scava", "taglia", "legna", "difendimi", "proteggimi",
            "attacca", "crafta", "dammi", "passami", "ispeziona", "testa", "verifica", "diagnostica",
            "prestazioni", "stato", "come stai", "inventario", "zaino", "basta", "zitto", "silenzio",
            "parla", "ferro", "diamante", "diamanti", "carbone", "oro", "pietra", "torce", "cassa",
            "metti", "togli", "cambia", "siediti", "sdraiati", "sorridi", "altezza", "posa", "blocca", "ali",
            "preferito", "preferiti", "salva"
    };

    private static final KeywordTrie KEYWORD_TRIE = buildKeywordTrie();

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
            if (PENDING.remove(companionId) != null && PENDING.isEmpty()) {
                recomputeEarliestDeadline();
            }
        }
    }

    public static int pendingFallbackCount() {
        return PENDING.size();
    }

    public static void clearPending() {
        synchronized (PENDING_DEADLINE_LOCK) {
            PENDING.clear();
            earliestPendingDeadlineMs = Long.MAX_VALUE;
        }
    }

    private static void putPendingFallback(UUID companionId, PendingFallback pf) {
        synchronized (PENDING_DEADLINE_LOCK) {
            if (pf.deadlineMs() < earliestPendingDeadlineMs) {
                earliestPendingDeadlineMs = pf.deadlineMs();
            }
            PENDING.put(companionId, pf);
        }
    }

    private static void recomputeEarliestDeadline() {
        synchronized (PENDING_DEADLINE_LOCK) {
            long min = Long.MAX_VALUE;
            for (PendingFallback pf : PENDING.values()) {
                long dl = pf.deadlineMs();
                if (dl < min) {
                    min = dl;
                }
            }
            earliestPendingDeadlineMs = min;
        }
    }

    /**
     * Checks pending hybrid fallbacks whose grace deadline elapsed and executes them locally.
     * Zero-allocation fast path on idle ticks or while all pending deadlines are in the future.
     */
    public static int tickPendingFallbacks(long nowMs) {
        if (PENDING.isEmpty() || nowMs < earliestPendingDeadlineMs) {
            return 0;
        }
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
        recomputeEarliestDeadline();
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
        String mention = extractMention(text);
        String cleanText = stripMentions(text);
        ParsedIntent parsed = parseIntentInternal(text, mention, cleanText);
        publishChatEvent(companion, sender, text, cleanText, parsed, "order");

        String mode = companion.getAiMode();
        if (CompanionProfile.AI_MODE_EXTERNAL.equals(mode)) {
            JsonObject o = new JsonObject();
            o.addProperty("ok", true);
            o.addProperty("mode", mode);
            o.addProperty("queuedExternal", true);
            return o;
        }
        long grace = externalReplyGraceMs;
        if (CompanionProfile.AI_MODE_HYBRID.equals(mode) && grace > 0L) {
            putPendingFallback(companion.getUUID(), new PendingFallback(
                    companion, sender, text, System.currentTimeMillis() + grace));
            JsonObject o = new JsonObject();
            o.addProperty("ok", true);
            o.addProperty("mode", mode);
            o.addProperty("pendingFallbackMs", grace);
            o.add("parsed", parsed.toJson());
            return o;
        }
        return executeLocalIntentInternal(companion, sender, text, parsed);
    }

    private static void onServerChat(ServerChatEvent event) {
        ServerPlayer sender = event.getPlayer();
        String raw = event.getRawText();
        if (sender == null || raw == null || raw.isBlank()) {
            return;
        }
        // STRICT OP-only listening enforcement checked before any routing work.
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

        // Zero-alloc mention span scan & recipient resolution (0 allocations when 0 companions match).
        long mentionSpan = findMentionSpan(raw);
        OalgoCompanionEntity firstRecipient = null;
        List<OalgoCompanionEntity> extraRecipients = null;

        List<OalgoCompanionEntity> active = mgr.allActive();
        if (mentionSpan >= 0L) {
            int mStart = spanStart(mentionSpan);
            int mEnd = spanEnd(mentionSpan);
            boolean genericAlias = isGenericMentionAlias(raw, mStart, mEnd);
            for (int i = 0, n = active.size(); i < n; i++) {
                OalgoCompanionEntity c = active.get(i);
                if (!CompanionManager.canControl(sender, c)) {
                    continue;
                }
                if (genericAlias
                        || matchesMentionTarget(c.getCompanionName(), raw, mStart, mEnd)
                        || matchesMentionTarget(c.getProfile().id(), raw, mStart, mEnd)) {
                    if (firstRecipient == null) {
                        firstRecipient = c;
                    } else {
                        if (extraRecipients == null) {
                            extraRecipients = new ArrayList<>(4);
                        }
                        extraRecipients.add(c);
                    }
                }
            }
        } else {
            for (int i = 0, n = active.size(); i < n; i++) {
                OalgoCompanionEntity c = active.get(i);
                if (!c.getProfile().autoChat()) {
                    continue;
                }
                if (c.level() != level && !c.level().dimension().equals(level.dimension())) {
                    continue;
                }
                if (c.distanceToSqr(sender) <= PROXIMITY_CHAT_RADIUS_SQ && CompanionManager.canControl(sender, c)) {
                    if (firstRecipient == null) {
                        firstRecipient = c;
                    } else {
                        if (extraRecipients == null) {
                            extraRecipients = new ArrayList<>(4);
                        }
                        extraRecipients.add(c);
                    }
                }
            }
        }

        if (firstRecipient == null) {
            return;
        }

        String mention = mentionSpan >= 0L ? raw.substring(spanStart(mentionSpan), spanEnd(mentionSpan)) : "";
        String addressedBy = mentionSpan >= 0L
                ? raw.substring(spanStart(mentionSpan) - 1, spanEnd(mentionSpan))
                : "proximity";
        String cleanText = stripMentions(raw);
        ParsedIntent parsed = parseIntentInternal(raw, mention, cleanText);
        long nowMs = System.currentTimeMillis();
        boolean praised = CompanionAutoEmoteController.isPraiseMessage(cleanText);

        dispatchChatToRecipient(firstRecipient, sender, raw, cleanText, parsed, addressedBy, praised, nowMs);
        if (extraRecipients != null) {
            for (int i = 0, n = extraRecipients.size(); i < n; i++) {
                dispatchChatToRecipient(
                        extraRecipients.get(i), sender, raw, cleanText, parsed, addressedBy, praised, nowMs);
            }
        }
    }

    private static void dispatchChatToRecipient(
            OalgoCompanionEntity companion,
            ServerPlayer sender,
            String raw,
            String cleanText,
            ParsedIntent parsed,
            String addressedBy,
            boolean praised,
            long nowMs
    ) {
        if (praised) {
            CompanionAutoEmoteController.notifyPraised(companion);
        }
        publishChatEvent(companion, sender, raw, cleanText, parsed, addressedBy);

        String mode = companion.getAiMode();
        if (CompanionProfile.AI_MODE_LOCAL.equals(mode)) {
            executeLocalIntentInternal(companion, sender, cleanText, parsed);
        } else if (CompanionProfile.AI_MODE_HYBRID.equals(mode)) {
            long grace = externalReplyGraceMs;
            if (grace == 0L) {
                executeLocalIntentInternal(companion, sender, cleanText, parsed);
            } else {
                putPendingFallback(companion.getUUID(), new PendingFallback(
                        companion, sender, cleanText, nowMs + grace));
            }
        }
        // In "external" mode, we only publish the event and wait for external AI action/reply.
    }

    private static void publishChatEvent(
            OalgoCompanionEntity companion,
            ServerPlayer sender,
            String rawText,
            String cleanText,
            ParsedIntent parsed,
            String addressedBy
    ) {
        JsonObject evt = new JsonObject();
        evt.addProperty("companionUuid", companion.getStringUUID());
        evt.addProperty("companionName", companion.getCompanionName());
        evt.addProperty("aiMode", companion.getAiMode());
        evt.addProperty("addressedBy", addressedBy);
        evt.addProperty("rawText", rawText);
        evt.addProperty("message", cleanText);
        evt.add("parsed", parsed.toJson());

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
        return executeLocalIntentInternal(companion, sender, text, parseIntent(text));
    }

    private static JsonObject executeLocalIntentInternal(
            OalgoCompanionEntity companion,
            ServerPlayer sender,
            String text,
            ParsedIntent parsed
    ) {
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

    // ---- Pure-Java Bilingual Italian + English Intent Parser (Zero-Regex / Prefix Trie) ----

    /**
     * Parses Italian or English player chat text into a structured {@link ParsedIntent}.
     * Pure Java — requires no running Minecraft server.
     */
    public static ParsedIntent parseIntent(String text) {
        if (text == null || text.isBlank()) {
            return new ParsedIntent(Intent.UNKNOWN, "", 0, "", "", "en");
        }
        String mention = extractMention(text);
        String stripped = stripMentions(text);
        return parseIntentInternal(text, mention, stripped);
    }

    private static ParsedIntent parseIntentInternal(String rawText, String mention, String stripped) {
        if (rawText == null || rawText.isBlank()) {
            return new ParsedIntent(Intent.UNKNOWN, "", 0, "", "", "en");
        }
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
            int count = extractCountFast(stripped);
            return new ParsedIntent(mapped, target, count, rawText, mention, avatarAction.language());
        }

        // Single-pass zero-alloc compiled ASCII prefix trie scan resolves highest-priority intent rule,
        // Italian vs English language flag, and numeric quantity in one sweep.
        long scan = KEYWORD_TRIE.scan(stripped);
        int bestRule = (int) (scan & 0x7FL);
        String lang = (scan & SCAN_FLAG_ITALIAN) != 0L ? "it" : "en";
        int count = (int) ((scan >>> 16) & 0xFFFFL);

        return switch (bestRule) {
            case RULE_STOP -> new ParsedIntent(Intent.STOP, "", 0, rawText, mention, lang);
            case RULE_CHOP, RULE_CHOP_FALLBACK -> new ParsedIntent(Intent.CHOP, "log", count, rawText, mention, lang);
            case RULE_MUTE -> new ParsedIntent(Intent.MUTE, "", 0, rawText, mention, lang);
            case RULE_UNMUTE -> new ParsedIntent(Intent.UNMUTE, "", 0, rawText, mention, lang);
            case RULE_FOLLOW -> new ParsedIntent(Intent.FOLLOW, "", 0, rawText, mention, lang);
            case RULE_STAY -> new ParsedIntent(Intent.STAY, "", 0, rawText, mention, lang);
            case RULE_STATUS, RULE_INFO_STATUS -> new ParsedIntent(Intent.STATUS, "", 0, rawText, mention, lang);
            case RULE_AUDIT -> new ParsedIntent(
                    Intent.AUDIT, extractAfterKeyword(stripped, KW_AUDIT), 0, rawText, mention, lang);
            case RULE_COME -> new ParsedIntent(Intent.COME, "", 0, rawText, mention, lang);
            case RULE_GUARD -> new ParsedIntent(Intent.GUARD, "", 0, rawText, mention, lang);
            case RULE_ATTACK -> new ParsedIntent(
                    Intent.ATTACK,
                    mapLocalizedEntityOrItem(extractAfterKeyword(stripped, KW_ATTACK)),
                    0, rawText, mention, lang);
            case RULE_MINE -> new ParsedIntent(
                    Intent.MINE,
                    mapLocalizedBlockOrItem(stripCountAndFillers(extractAfterKeyword(stripped, KW_MINE)), true),
                    count, rawText, mention, lang);
            case RULE_CRAFT -> new ParsedIntent(
                    Intent.CRAFT,
                    mapLocalizedBlockOrItem(stripCountAndFillers(extractAfterKeyword(stripped, KW_CRAFT)), false),
                    count > 0 ? count : 1, rawText, mention, lang);
            case RULE_GIVE -> new ParsedIntent(
                    Intent.GIVE,
                    mapLocalizedBlockOrItem(stripCountAndFillers(extractAfterKeyword(stripped, KW_GIVE)), false),
                    count > 0 ? count : 1, rawText, mention, lang);
            case RULE_INSPECT -> new ParsedIntent(
                    Intent.INSPECT, extractAfterKeyword(stripped, KW_INSPECT), 0, rawText, mention, lang);
            case RULE_TEST -> new ParsedIntent(
                    Intent.TEST, extractAfterKeyword(stripped, KW_TEST), 0, rawText, mention, lang);
            case RULE_INVENTORY -> new ParsedIntent(Intent.INVENTORY, "", 0, rawText, mention, lang);
            default -> new ParsedIntent(Intent.UNKNOWN, stripped, count, rawText, mention, lang);
        };
    }

    /**
     * Zero-allocation mention span scanner matching {@code @([A-Za-z0-9_]+)}.
     * Returns {@code -1L} when no valid mention is present, or packs the captured group
     * {@code [start, end)} as {@code ((long) start << 32) | (end & 0xFFFFFFFFL)}.
     */
    public static long findMentionSpan(String text) {
        if (text == null || text.isEmpty()) {
            return -1L;
        }
        int len = text.length();
        int from = 0;
        while (from < len) {
            int at = text.indexOf('@', from);
            if (at < 0 || at + 1 >= len) {
                return -1L;
            }
            int start = at + 1;
            if (isAsciiWordChar(text.charAt(start))) {
                int end = start + 1;
                while (end < len && isAsciiWordChar(text.charAt(end))) {
                    end++;
                }
                return (((long) start) << 32) | (end & 0xFFFFFFFFL);
            }
            from = start;
        }
        return -1L;
    }

    public static int spanStart(long span) {
        return (int) (span >>> 32);
    }

    public static int spanEnd(long span) {
        return (int) span;
    }

    /**
     * Zero-allocation case-insensitive check whether {@code text[start..end)} equals one of the
     * generic companion broadcast mention aliases ({@code ai}, {@code mind}, {@code companion}).
     */
    public static boolean isGenericMentionAlias(String text, int start, int end) {
        if (text == null || start < 0 || end > text.length()) {
            return false;
        }
        int len = end - start;
        return switch (len) {
            case 2 -> text.regionMatches(true, start, "ai", 0, 2);
            case 4 -> text.regionMatches(true, start, "mind", 0, 4);
            case 9 -> text.regionMatches(true, start, "companion", 0, 9);
            default -> false;
        };
    }

    /**
     * Zero-allocation case-insensitive equality check between a companion name/ID and a
     * mention slice {@code text[start..end)}.
     */
    public static boolean matchesMentionTarget(String candidate, String text, int start, int end) {
        if (candidate == null || text == null || start < 0 || end > text.length()) {
            return false;
        }
        int len = end - start;
        return candidate.length() == len && candidate.regionMatches(true, 0, text, start, len);
    }

    public static String extractMention(String text) {
        long span = findMentionSpan(text);
        return span < 0L ? "" : text.substring(spanStart(span), spanEnd(span));
    }

    /**
     * Removes all {@code @([A-Za-z0-9_]+)} mentions, collapses whitespace runs to a single space,
     * and trims leading/trailing control/space chars — returning {@code text} directly with
     * zero allocations when already clean.
     */
    public static String stripMentions(String text) {
        if (text == null || text.isEmpty()) {
            return "";
        }
        int len = text.length();
        // Fast check: no valid @mention, no leading/trailing <= ' ', no non-space regex whitespace, no double space.
        boolean clean = text.charAt(0) > ' ' && text.charAt(len - 1) > ' ';
        if (clean) {
            boolean prevSpace = false;
            for (int i = 0; i < len; i++) {
                char c = text.charAt(i);
                if (c == '@' && i + 1 < len && isAsciiWordChar(text.charAt(i + 1))) {
                    clean = false;
                    break;
                }
                if (c == ' ') {
                    if (prevSpace) {
                        clean = false;
                        break;
                    }
                    prevSpace = true;
                } else if (isRegexWhitespace(c)) {
                    clean = false;
                    break;
                } else {
                    prevSpace = false;
                }
            }
        }
        if (clean) {
            return text;
        }

        StringBuilder sb = new StringBuilder(len);
        boolean pendingSpace = false;
        int i = 0;
        while (i < len) {
            char c = text.charAt(i);
            if (c == '@' && i + 1 < len && isAsciiWordChar(text.charAt(i + 1))) {
                i += 2;
                while (i < len && isAsciiWordChar(text.charAt(i))) {
                    i++;
                }
                continue;
            }
            if (isRegexWhitespace(c)) {
                pendingSpace = true;
                i++;
                continue;
            }
            if (pendingSpace && sb.length() > 0) {
                sb.append(' ');
            }
            pendingSpace = false;
            sb.append(c);
            i++;
        }

        int start = 0;
        int end = sb.length();
        while (start < end && sb.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && sb.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return "";
        }
        return (start == 0 && end == sb.length()) ? sb.toString() : sb.substring(start, end);
    }

    static int extractCountFast(String text) {
        if (text == null || text.isEmpty()) {
            return 0;
        }
        int len = text.length();
        for (int i = 0; i < len; i++) {
            char c = text.charAt(i);
            if (c >= '0' && c <= '9') {
                boolean leftOk = (i == 0) || !isAsciiWordChar(text.charAt(i - 1));
                int end = i + 1;
                while (end < len && text.charAt(end) >= '0' && text.charAt(end) <= '9') {
                    end++;
                }
                int digits = end - i;
                boolean rightOk = (end == len) || !isAsciiWordChar(text.charAt(end));
                if (leftOk && rightOk && digits >= 1 && digits <= 3) {
                    int val = 0;
                    for (int k = i; k < end; k++) {
                        val = val * 10 + (text.charAt(k) - '0');
                    }
                    return val;
                }
                i = end - 1;
            }
        }
        return 0;
    }

    private static String extractAfterKeyword(String text, String[] keywords) {
        int len = text.length();
        for (int i = 0; i < keywords.length; i++) {
            String kw = keywords[i];
            int idx = indexOfAsciiIgnoreCase(text, kw);
            if (idx >= 0) {
                int start = idx + kw.length();
                int end = len;
                while (start < end && text.charAt(start) <= ' ') {
                    start++;
                }
                while (end > start && text.charAt(end - 1) <= ' ') {
                    end--;
                }
                if (start >= end) {
                    return "";
                }
                return substringLowerFast(text, start, end);
            }
        }
        return "";
    }

    static String stripCountAndFillers(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        int len = raw.length();
        StringBuilder sb = null;
        boolean pendingSpace = false;
        boolean anyChanged = false;
        int i = 0;

        while (i < len) {
            char c = raw.charAt(i);
            if (isAsciiWordChar(c)) {
                int start = i;
                boolean allDigits = (c >= '0' && c <= '9');
                i++;
                while (i < len && isAsciiWordChar(raw.charAt(i))) {
                    char wc = raw.charAt(i);
                    if (allDigits && (wc < '0' || wc > '9')) {
                        allDigits = false;
                    }
                    i++;
                }
                int tokenLen = i - start;
                boolean skip = (allDigits && tokenLen <= 3) || isFillerWord(raw, start, tokenLen);
                if (skip) {
                    if (sb == null) {
                        sb = new StringBuilder(len);
                        appendPrefixClean(sb, raw, start);
                        anyChanged = true;
                    }
                    pendingSpace = true;
                } else {
                    if (sb != null) {
                        if (pendingSpace && sb.length() > 0) {
                            sb.append(' ');
                        }
                        pendingSpace = false;
                        sb.append(raw, start, i);
                    } else if (pendingSpace) {
                        if (start > 0 && raw.charAt(start - 1) == ' ' && (start < 2 || raw.charAt(start - 2) != ' ')) {
                            // Single clean space separator already present in raw.
                            pendingSpace = false;
                        } else {
                            sb = new StringBuilder(len);
                            appendPrefixClean(sb, raw, start);
                            anyChanged = true;
                            if (sb.length() > 0) {
                                sb.append(' ');
                            }
                            pendingSpace = false;
                            sb.append(raw, start, i);
                        }
                    }
                }
            } else if (isRegexWhitespace(c)) {
                if (sb == null && (i == 0 || c != ' ' || (i + 1 < len && isRegexWhitespace(raw.charAt(i + 1))) || i + 1 == len)) {
                    sb = new StringBuilder(len);
                    appendPrefixClean(sb, raw, i);
                    anyChanged = true;
                }
                pendingSpace = true;
                i++;
            } else {
                if (sb != null) {
                    if (pendingSpace && sb.length() > 0) {
                        sb.append(' ');
                    }
                    pendingSpace = false;
                    sb.append(c);
                } else if (pendingSpace) {
                    if (i > 0 && raw.charAt(i - 1) == ' ' && (i < 2 || raw.charAt(i - 2) != ' ')) {
                        pendingSpace = false;
                    } else {
                        sb = new StringBuilder(len);
                        appendPrefixClean(sb, raw, i);
                        anyChanged = true;
                        if (sb.length() > 0) {
                            sb.append(' ');
                        }
                        pendingSpace = false;
                        sb.append(c);
                    }
                }
                i++;
            }
        }

        if (!anyChanged) {
            int start = 0;
            int end = len;
            while (start < end && raw.charAt(start) <= ' ') {
                start++;
            }
            while (end > start && raw.charAt(end - 1) <= ' ') {
                end--;
            }
            if (start >= end) {
                return "";
            }
            return (start == 0 && end == len) ? raw : raw.substring(start, end);
        }

        int start = 0;
        int end = sb.length();
        while (start < end && sb.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && sb.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return "";
        }
        return (start == 0 && end == sb.length()) ? sb.toString() : sb.substring(start, end);
    }

    private static void appendPrefixClean(StringBuilder sb, String raw, int endExclusive) {
        int end = endExclusive;
        while (end > 0 && isRegexWhitespace(raw.charAt(end - 1))) {
            end--;
        }
        int start = 0;
        while (start < end && isRegexWhitespace(raw.charAt(start))) {
            start++;
        }
        if (start < end) {
            sb.append(raw, start, end);
        }
    }

    private static boolean isFillerWord(String s, int start, int len) {
        return switch (len) {
            case 1 -> {
                char c0 = s.charAt(start);
                yield c0 == 'a' || c0 == 'i';
            }
            case 2 -> {
                char c0 = s.charAt(start);
                char c1 = s.charAt(start + 1);
                yield (c0 == 'd' && c1 == 'i')
                        || (c0 == 'u' && c1 == 'n')
                        || (c0 == 'i' && c1 == 'l')
                        || (c0 == 'l' && (c1 == 'a' || c1 == 'e'))
                        || (c0 == 'a' && c1 == 'n')
                        || (c0 == 'm' && c1 == 'e')
                        || (c0 == 'o' && c1 == 'f');
            }
            case 3 -> s.regionMatches(start, "del", 0, 3)
                    || s.regionMatches(start, "dei", 0, 3)
                    || s.regionMatches(start, "uno", 0, 3)
                    || s.regionMatches(start, "una", 0, 3)
                    || s.regionMatches(start, "gli", 0, 3)
                    || s.regionMatches(start, "the", 0, 3)
                    || s.regionMatches(start, "per", 0, 3);
            case 4 -> s.regionMatches(start, "some", 0, 4);
            case 5 -> s.regionMatches(start, "della", 0, 5)
                    || s.regionMatches(start, "degli", 0, 5)
                    || s.regionMatches(start, "delle", 0, 5);
            case 6 -> s.regionMatches(start, "favore", 0, 6)
                    || s.regionMatches(start, "please", 0, 6);
            default -> false;
        };
    }

    private static String mapLocalizedBlockOrItem(String raw, boolean preferOre) {
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        String s = trimAndLowerFast(raw);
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
        if (raw == null || raw.isEmpty()) {
            return "";
        }
        String s = trimAndLowerFast(raw);
        if (s.isEmpty()) {
            return "";
        }
        return switch (s) {
            case "scheletro" -> "skeleton";
            case "ragno" -> "spider";
            case "mostro", "nemico", "mob" -> "hostile";
            default -> s.replace(' ', '_');
        };
    }

    private static boolean isAsciiWordChar(char c) {
        return (c >= 'a' && c <= 'z')
                || (c >= 'A' && c <= 'Z')
                || (c >= '0' && c <= '9')
                || c == '_';
    }

    private static boolean isRegexWhitespace(char c) {
        return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\u000B';
    }

    private static int indexOfAsciiIgnoreCase(String haystack, String lowerAsciiNeedle) {
        int hayLen = haystack.length();
        int needleLen = lowerAsciiNeedle.length();
        if (needleLen == 0) {
            return 0;
        }
        if (needleLen > hayLen) {
            return -1;
        }
        char firstLower = lowerAsciiNeedle.charAt(0);
        char firstUpper = (firstLower >= 'a' && firstLower <= 'z') ? (char) (firstLower - 32) : firstLower;
        int limit = hayLen - needleLen;
        for (int i = 0; i <= limit; i++) {
            char hc = haystack.charAt(i);
            if (hc == firstLower || hc == firstUpper) {
                boolean matched = true;
                for (int j = 1; j < needleLen; j++) {
                    char a = haystack.charAt(i + j);
                    if (a >= 'A' && a <= 'Z') {
                        a = (char) (a | 32);
                    }
                    if (a != lowerAsciiNeedle.charAt(j)) {
                        matched = false;
                        break;
                    }
                }
                if (matched) {
                    return i;
                }
            }
        }
        return -1;
    }

    private static String trimAndLowerFast(String s) {
        int len = s.length();
        int start = 0;
        int end = len;
        while (start < end && s.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && s.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start >= end) {
            return "";
        }
        return substringLowerFast(s, start, end);
    }

    private static String substringLowerFast(String s, int start, int end) {
        boolean hasUpper = false;
        boolean hasNonAscii = false;
        for (int i = start; i < end; i++) {
            char c = s.charAt(i);
            if (c >= 'A' && c <= 'Z') {
                hasUpper = true;
            } else if (c >= 128) {
                hasNonAscii = true;
                break;
            }
        }
        if (hasNonAscii) {
            String sub = (start == 0 && end == s.length()) ? s : s.substring(start, end);
            return sub.toLowerCase(Locale.ROOT);
        }
        if (!hasUpper) {
            return (start == 0 && end == s.length()) ? s : s.substring(start, end);
        }
        int outLen = end - start;
        char[] buf = new char[outLen];
        for (int i = 0; i < outLen; i++) {
            char c = s.charAt(start + i);
            buf[i] = (c >= 'A' && c <= 'Z') ? (char) (c | 32) : c;
        }
        return new String(buf);
    }

    private static KeywordTrie buildKeywordTrie() {
        TrieBuilder b = new TrieBuilder();
        b.addRule(RULE_STOP, KW_STOP);
        b.addRule(RULE_CHOP, KW_CHOP);
        b.addRule(RULE_MUTE, KW_MUTE);
        b.addRule(RULE_UNMUTE, KW_UNMUTE);
        b.addRule(RULE_FOLLOW, KW_FOLLOW);
        b.addRule(RULE_STAY, KW_STAY);
        b.addRule(RULE_STATUS, KW_STATUS);
        b.addRule(RULE_AUDIT, KW_AUDIT);
        b.addRule(RULE_COME, KW_COME);
        b.addRule(RULE_GUARD, KW_GUARD);
        b.addRule(RULE_ATTACK, KW_ATTACK);
        b.addRule(RULE_MINE, KW_MINE);
        b.addRule(RULE_CHOP_FALLBACK, KW_CHOP_FALLBACK);
        b.addRule(RULE_CRAFT, KW_CRAFT);
        b.addRule(RULE_GIVE, KW_GIVE);
        b.addRule(RULE_INSPECT, KW_INSPECT);
        b.addRule(RULE_TEST, KW_TEST);
        b.addRule(RULE_INVENTORY, KW_INVENTORY);
        b.addRule(RULE_INFO_STATUS, KW_INFO_STATUS);
        b.addItalianIndicators(ITALIAN_INDICATORS);
        return b.build();
    }

    /**
     * Compact, immutable, flat-array ASCII prefix trie resolving intent precedence,
     * Italian/English language detection, and bounded quantity extraction in one
     * zero-allocation scan over raw chat text.
     */
    private static final class KeywordTrie {
        private static final int ALPHABET = 27; // 'a'..'z' -> 0..25, ' ' -> 26
        private static final byte IT_WORD_BIT = 1;
        private static final byte IT_PHRASE_BIT = 2;

        private final int[] next;
        private final byte[] wordRule;
        private final byte[] phraseRule;
        private final byte[] italianFlags;
        private final int phraseStartMask;

        KeywordTrie(int[] next, byte[] wordRule, byte[] phraseRule, byte[] italianFlags, int phraseStartMask) {
            this.next = next;
            this.wordRule = wordRule;
            this.phraseRule = phraseRule;
            this.italianFlags = italianFlags;
            this.phraseStartMask = phraseStartMask;
        }

        private static int charToSlot(char c) {
            if (c >= 'a' && c <= 'z') {
                return c - 'a';
            }
            if (c >= 'A' && c <= 'Z') {
                return c - 'A';
            }
            if (c == ' ') {
                return 26;
            }
            return -1;
        }

        long scan(String text) {
            int len = text.length();
            int bestRule = NO_RULE;
            boolean isItalian = false;
            boolean foundCount = false;
            int count = 0;

            for (int i = 0; i < len; i++) {
                char c = text.charAt(i);
                boolean leftBoundary = (i == 0) || !isAsciiWordChar(text.charAt(i - 1));

                if (!foundCount && c >= '0' && c <= '9') {
                    int end = i + 1;
                    while (end < len && text.charAt(end) >= '0' && text.charAt(end) <= '9') {
                        end++;
                    }
                    int digits = end - i;
                    if (leftBoundary && digits >= 1 && digits <= 3
                            && (end == len || !isAsciiWordChar(text.charAt(end)))) {
                        int val = 0;
                        for (int k = i; k < end; k++) {
                            val = val * 10 + (text.charAt(k) - '0');
                        }
                        count = val;
                        foundCount = true;
                    }
                    i = end - 1;
                    continue;
                }

                int slot = charToSlot(c);
                if (slot < 0) {
                    continue;
                }
                if (!leftBoundary && (phraseStartMask & (1 << slot)) == 0) {
                    continue;
                }

                int node = next[slot];
                if (node == 0) {
                    continue;
                }

                int j = i;
                while (true) {
                    byte pr = phraseRule[node];
                    if (pr >= 0 && pr < bestRule) {
                        bestRule = pr;
                    }
                    byte itFlags = italianFlags[node];
                    if ((itFlags & IT_PHRASE_BIT) != 0) {
                        isItalian = true;
                    }
                    if (leftBoundary) {
                        boolean rightBoundary = (j + 1 == len) || !isAsciiWordChar(text.charAt(j + 1));
                        if (rightBoundary) {
                            byte wr = wordRule[node];
                            if (wr >= 0 && wr < bestRule) {
                                bestRule = wr;
                            }
                            if ((itFlags & IT_WORD_BIT) != 0) {
                                isItalian = true;
                            }
                        }
                    }

                    j++;
                    if (j >= len) {
                        break;
                    }
                    int nextSlot = charToSlot(text.charAt(j));
                    if (nextSlot < 0) {
                        break;
                    }
                    node = next[node * ALPHABET + nextSlot];
                    if (node == 0) {
                        break;
                    }
                }
            }

            long result = bestRule & 0x7FL;
            if (isItalian) {
                result |= SCAN_FLAG_ITALIAN;
            }
            result |= ((long) (count & 0xFFFF)) << 16;
            return result;
        }
    }

    private static final class TrieBuilder {
        private static final int ALPHABET = KeywordTrie.ALPHABET;
        private int[] next = new int[256 * ALPHABET];
        private byte[] wordRule = new byte[256];
        private byte[] phraseRule = new byte[256];
        private byte[] italianFlags = new byte[256];
        private int nodeCount = 1; // node 0 = root
        private int phraseStartMask = 0;

        TrieBuilder() {
            Arrays.fill(wordRule, (byte) -1);
            Arrays.fill(phraseRule, (byte) -1);
        }

        void addRule(int ruleId, String[] keywords) {
            for (String kw : keywords) {
                boolean isPhrase = kw.indexOf(' ') >= 0;
                int node = insert(kw, isPhrase);
                if (isPhrase) {
                    if (phraseRule[node] < 0 || ruleId < phraseRule[node]) {
                        phraseRule[node] = (byte) ruleId;
                    }
                } else {
                    if (wordRule[node] < 0 || ruleId < wordRule[node]) {
                        wordRule[node] = (byte) ruleId;
                    }
                }
            }
        }

        void addItalianIndicators(String[] words) {
            for (String w : words) {
                boolean isPhrase = w.indexOf(' ') >= 0;
                int node = insert(w, isPhrase);
                italianFlags[node] |= isPhrase ? KeywordTrie.IT_PHRASE_BIT : KeywordTrie.IT_WORD_BIT;
            }
        }

        private int insert(String kw, boolean isPhrase) {
            int node = 0;
            for (int i = 0; i < kw.length(); i++) {
                int slot = KeywordTrie.charToSlot(kw.charAt(i));
                if (slot < 0) {
                    throw new IllegalArgumentException("Unsupported trie keyword char in: " + kw);
                }
                if (i == 0 && isPhrase) {
                    phraseStartMask |= (1 << slot);
                }
                int edgeIdx = node * ALPHABET + slot;
                int child = next[edgeIdx];
                if (child == 0) {
                    child = allocateNode();
                    next[edgeIdx] = child;
                }
                node = child;
            }
            return node;
        }

        private int allocateNode() {
            int id = nodeCount++;
            if (id >= wordRule.length) {
                int newCap = wordRule.length * 2;
                next = Arrays.copyOf(next, newCap * ALPHABET);
                int oldLen = wordRule.length;
                wordRule = Arrays.copyOf(wordRule, newCap);
                phraseRule = Arrays.copyOf(phraseRule, newCap);
                italianFlags = Arrays.copyOf(italianFlags, newCap);
                Arrays.fill(wordRule, oldLen, newCap, (byte) -1);
                Arrays.fill(phraseRule, oldLen, newCap, (byte) -1);
            }
            return id;
        }

        KeywordTrie build() {
            return new KeywordTrie(
                    Arrays.copyOf(next, nodeCount * ALPHABET),
                    Arrays.copyOf(wordRule, nodeCount),
                    Arrays.copyOf(phraseRule, nodeCount),
                    Arrays.copyOf(italianFlags, nodeCount),
                    phraseStartMask);
        }
    }
}
