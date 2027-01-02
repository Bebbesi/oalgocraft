package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.AudioEvent;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Consumer;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.resources.sounds.SoundInstance;
import net.minecraft.client.sounds.SoundEventListener;
import net.minecraft.client.sounds.SoundManager;
import net.minecraft.client.sounds.WeighedSoundEvents;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundSource;
import net.neoforged.neoforge.client.event.sound.PlaySoundEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Spatialized real-time hearing engine for MC 26.4.
 *
 * <p>Primary hook registers as a 4-arg {@link SoundEventListener} on
 * {@link SoundManager#addListener(SoundEventListener)}, which receives resolved
 * {@link WeighedSoundEvents} subtitles, looping notifications, and muted/unloaded-engine events.
 * A lightweight {@link PlaySoundEvent} fallback ensures sounds are still captured and the
 * listener attaches lazily if {@link SoundManager} is not ready during early startup.
 */
public final class AudioSenseEngine implements SoundEventListener {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.audio");

    public static final int DEFAULT_CAPACITY = 1000;
    public static final long DEFAULT_DEDUP_WINDOW_MS = 50L;
    private static final long DEDUP_PRUNE_AGE_MS = 5000L;
    private static final int DEDUP_PRUNE_THRESHOLD = 512;
    private static final int MAX_LIMIT = DEFAULT_CAPACITY;
    private static final int TOP_SOUNDS_LIMIT = 15;
    private static final int MAX_TRACKED_SOUNDS = 512;
    private static final int MAX_CLASSIFY_SOURCES = 64;
    private static final int MAX_CLASSIFY_ENTRIES_PER_SOURCE = 1024;
    private static final int MAX_SUBTITLE_CLASSIFY_CACHE = 1024;

    private static final ConcurrentHashMap<String, ConcurrentHashMap<String, String>> CLASSIFY_NO_SUBTITLE_CACHE =
            new ConcurrentHashMap<>(16);
    private static final ConcurrentHashMap<SubtitleClassifyKey, String> CLASSIFY_WITH_SUBTITLE_CACHE =
            new ConcurrentHashMap<>(64);

    private record SubtitleClassifyKey(String soundId, String source, String subtitle) {
    }

    private static final class DedupKey {
        String soundId;
        String source;
        long rx;
        long ry;
        long rz;
        int hash;

        DedupKey() {
        }

        DedupKey(String soundId, String source, long rx, long ry, long rz, int hash) {
            this.soundId = soundId;
            this.source = source;
            this.rx = rx;
            this.ry = ry;
            this.rz = rz;
            this.hash = hash;
        }

        void set(String soundId, String source, long rx, long ry, long rz) {
            this.soundId = soundId;
            this.source = source;
            this.rx = rx;
            this.ry = ry;
            this.rz = rz;
            int h = soundId.hashCode();
            h = 31 * h + source.hashCode();
            h = 31 * h + Long.hashCode(rx);
            h = 31 * h + Long.hashCode(ry);
            h = 31 * h + Long.hashCode(rz);
            this.hash = h;
        }

        DedupKey copy() {
            return new DedupKey(soundId, source, rx, ry, rz, hash);
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object obj) {
            if (this == obj) {
                return true;
            }
            if (!(obj instanceof DedupKey other)) {
                return false;
            }
            return this.hash == other.hash
                    && this.rx == other.rx
                    && this.ry == other.ry
                    && this.rz == other.rz
                    && this.soundId.equals(other.soundId)
                    && this.source.equals(other.source);
        }
    }

    private static final class DedupSlot {
        long lastSeenMs;

        DedupSlot(long lastSeenMs) {
            this.lastSeenMs = lastSeenMs;
        }
    }

    private static final class LongCounter {
        long value;
    }

    private record StatsSnapshot(
            long version,
            long totalCaptured,
            long totalDeduplicated,
            long totalAlerts,
            boolean listenerAttached,
            long fallbackEventCount,
            JsonObject json
    ) {
    }

    private static final Comparator<Map.Entry<String, LongCounter>> COUNTER_DESC =
            (a, b) -> Long.compare(b.getValue().value, a.getValue().value);

    public static final String CAT_DANGER = "DANGER";
    public static final String CAT_GUNSHOT = "GUNSHOT";
    public static final String CAT_HOSTILE = "HOSTILE";
    public static final String CAT_MACHINE = "MACHINE";
    public static final String CAT_FOOTSTEP = "FOOTSTEP";
    public static final String CAT_BLOCK = "BLOCK";
    public static final String CAT_ITEM = "ITEM";
    public static final String CAT_UI = "UI";
    public static final String CAT_MUSIC = "MUSIC";
    public static final String CAT_VOICE = "VOICE";
    public static final String CAT_AMBIENT = "AMBIENT";

    private static final Set<String> GUNSHOT_NAMESPACES = Set.of("tacz", "pointblank", "jeg", "ntgl");
    private static final Set<String> MACHINE_NAMESPACES = Set.of(
            "create", "mekanism", "oritech", "immersiveengineering", "enderio",
            "pneumaticcraft", "powah", "industrialforegoing", "bigreactors",
            "extremereactors", "ae2", "appliedenergistics2", "refinedstorage"
    );

    private static final String[] GUNSHOT_TOKENS = {
            "tacz", "pointblank", "jeg", "ntgl", "gunshot", "reload", "gun_fire",
            "rifle", "pistol", "shotgun", "sniper", "submachine", "muzzle", "shell_eject"
    };

    private static final String[] VANILLA_NON_GUN_SHOOTERS = {
            "skeleton", "stray", "bogged", "blaze", "ghast", "shulker",
            "guardian", "witch", "drowned", "evoker", "llama", "snow_golem",
            "wither", "arrow", "egg", "snowball", "ender_pearl", "fireball",
            "dispenser", "dropper", "breeze", "potion"
    };

    private static final String[] DANGER_TOKENS = {
            "creeper", "hiss", "primed", "tnt", "lava", "hurt", "wither",
            "explosion", "explode", "ghast", "warden", "sonic_boom", "death",
            "drown", "suffocate"
    };

    private static final String[] HOSTILE_TOKENS = {
            "zombie", "skeleton", "spider", "enderman", "blaze", "piglin",
            "hoglin", "zoglin", "pillager", "vindicator", "evoker", "ravager",
            "vex", "witch", "slime", "magma_cube", "phantom", "drowned",
            "husk", "stray", "bogged", "breeze", "silverfish", "endermite",
            "shulker", "guardian", "creaking", "zombie_villager", "wither_skeleton"
    };

    private static final String[] MACHINE_TOKENS = {
            "piston", "steam", "hum", "pump", "drill", "press", "crusher",
            "grinder", "sawmill", "smelter", "furnace", "turbine", "generator",
            "motor", "conveyor", "cogwheel", "gearbox", "engine", "reactor",
            "compressor", "centrifuge", "assembler", "foundry", "mechanical"
    };

    private static final String[] FOOTSTEP_TOKENS = {
            "footstep", ".step", "_step", "/step", "walk", "gallop", "swim"
    };

    private static final String[] ITEM_TOKENS = {
            "item.", "entity.item", "pickup", "equip", "armor", "drink", "eat",
            "burp", "bottle", "bucket", "crossbow", "bow.shoot", "anvil.use",
            "grindstone", "enchant", "shield.block", "item_break"
    };

    private static final String[] UI_TOKENS = {
            "ui.", "gui.", "button.click", "menu.", "screen."
    };

    private static final String[] MUSIC_TOKENS = {
            "music.", "music_disc", "record."
    };

    private static final String[] VOICE_TOKENS = {
            "voice", "villager", "wandering_trader", "speak", "talk"
    };

    private final int capacity;
    private final long dedupWindowMs;
    private final Object lock = new Object();
    private final Deque<AudioEvent> ring;
    private final Map<DedupKey, DedupSlot> dedupLastSeen = new HashMap<>();
    private final DedupKey dedupProbe = new DedupKey();
    private final Map<String, LongCounter> categoryCounts = new HashMap<>();
    private final Map<String, LongCounter> sourceCounts = new HashMap<>();
    private final Map<String, LongCounter> soundCounts = new HashMap<>();

    private final AtomicLong totalCaptured = new AtomicLong();
    private final AtomicLong totalDeduplicated = new AtomicLong();
    private final AtomicLong totalAlerts = new AtomicLong();
    private final AtomicLong fallbackEventCount = new AtomicLong();
    private final AtomicLong statsVersion = new AtomicLong();
    private final AtomicLong statsCacheHits = new AtomicLong();
    private final AtomicBoolean listenerAttached = new AtomicBoolean(false);
    private final AtomicBoolean busRegistered = new AtomicBoolean(false);
    private final Consumer<PlaySoundEvent> playSoundConsumer = this::onPlaySoundEvent;
    private volatile StatsSnapshot cachedStats;

    public AudioSenseEngine() {
        this(DEFAULT_CAPACITY, DEFAULT_DEDUP_WINDOW_MS);
    }

    public AudioSenseEngine(int capacity) {
        this(capacity, DEFAULT_DEDUP_WINDOW_MS);
    }

    public AudioSenseEngine(int capacity, long dedupWindowMs) {
        this.capacity = Math.max(1, capacity);
        this.dedupWindowMs = Math.max(0L, dedupWindowMs);
        this.ring = new ArrayDeque<>(this.capacity);
    }

    /**
     * Installs or returns the singleton {@link AudioSenseEngine} registered in {@link MindContext}.
     */
    public static AudioSenseEngine install() {
        return install(DEFAULT_CAPACITY);
    }

    public static AudioSenseEngine install(int capacity) {
        MindContext ctx = MindContext.get();
        Optional<AudioSenseEngine> existing = ctx.findService(AudioSenseEngine.class);
        if (existing.isPresent()) {
            AudioSenseEngine engine = existing.get();
            engine.start();
            return engine;
        }
        AudioSenseEngine engine = new AudioSenseEngine(capacity > 0 ? capacity : DEFAULT_CAPACITY, DEFAULT_DEDUP_WINDOW_MS);
        ctx.registerService(AudioSenseEngine.class, engine);
        engine.registerRpcs(ctx);
        engine.start();
        return engine;
    }

    public static Optional<AudioSenseEngine> getInstance() {
        return MindContext.get().findService(AudioSenseEngine.class);
    }

    /**
     * Registers {@code audio.recent}, {@code audio.stats}, and {@code audio.clear} RPCs.
     */
    public void registerRpcs(MindContext ctx) {
        ctx.registerRpc("audio.recent", this::handleRecent);
        ctx.registerRpc("audio.stats", this::handleStats);
        ctx.registerRpc("audio.clear", this::handleClear);
    }

    /**
     * Hooks into NeoForge's {@link PlaySoundEvent} bus and attaches to MC's {@link SoundManager}.
     * Safe to invoke multiple times or outside an active Minecraft client.
     */
    public void start() {
        MindContext ctx = MindContext.get();
        ctx.registerService(AudioSenseEngine.class, this);
        registerRpcs(ctx);

        if (busRegistered.compareAndSet(false, true)) {
            try {
                NeoForge.EVENT_BUS.addListener(PlaySoundEvent.class, playSoundConsumer);
            } catch (Throwable t) {
                busRegistered.set(false);
                LOG.debug("[oalgomind.audio] Could not subscribe PlaySoundEvent: {}", t.toString());
            }
        }

        Minecraft mc = getMinecraftSafe();
        if (mc != null) {
            if (mc.isSameThread()) {
                tryAttachListener(mc);
            } else {
                mc.execute(() -> tryAttachListener(mc));
            }
        }
    }

    /**
     * Detaches listeners cleanly during client shutdown.
     */
    public void shutdown() {
        if (busRegistered.compareAndSet(true, false)) {
            try {
                NeoForge.EVENT_BUS.unregister(playSoundConsumer);
            } catch (Throwable t) {
                LOG.debug("[oalgomind.audio] Error unregistering PlaySoundEvent: {}", t.toString());
            }
        }

        if (listenerAttached.get()) {
            Minecraft mc = getMinecraftSafe();
            if (mc != null) {
                if (mc.isSameThread()) {
                    detachListener(mc);
                } else {
                    try {
                        mc.execute(() -> detachListener(mc));
                    } catch (Throwable ignored) {
                        listenerAttached.set(false);
                    }
                }
            } else {
                listenerAttached.set(false);
            }
        }
        clear();
    }

    public boolean isListenerAttached() {
        return listenerAttached.get();
    }

    private void tryAttachListener(Minecraft mc) {
        if (listenerAttached.get() || mc == null) {
            return;
        }
        try {
            SoundManager manager = mc.getSoundManager();
            if (manager != null && listenerAttached.compareAndSet(false, true)) {
                manager.addListener(this);
                LOG.info("[oalgomind.audio] Attached SoundEventListener to SoundManager");
            }
        } catch (Throwable t) {
            listenerAttached.set(false);
            LOG.debug("[oalgomind.audio] SoundManager listener attach deferred: {}", t.toString());
        }
    }

    private void detachListener(Minecraft mc) {
        if (!listenerAttached.compareAndSet(true, false) || mc == null) {
            return;
        }
        try {
            SoundManager manager = mc.getSoundManager();
            if (manager != null) {
                manager.removeListener(this);
            }
        } catch (Throwable t) {
            LOG.debug("[oalgomind.audio] Error removing SoundEventListener: {}", t.toString());
        }
    }

    /**
     * Verified MC 26.4 4-arg {@link SoundEventListener} callback.
     */
    @Override
    public void onPlaySound(SoundInstance sound, WeighedSoundEvents soundEvent, float range, boolean soundEngineLoaded) {
        if (sound == null) {
            return;
        }
        try {
            captureFromSoundInstance(sound, soundEvent);
        } catch (Throwable t) {
            LOG.debug("[oalgomind.audio] Failed to process SoundEventListener callback: {}", t.toString());
        }
    }

    /**
     * Fallback hook for {@link PlaySoundEvent}. Ensures listener attachment and only records
     * directly when {@link SoundEventListener} could not yet be attached, preventing empty-subtitle
     * entries from winning the 50ms dedup window over the resolved listener callback.
     */
    private void onPlaySoundEvent(PlaySoundEvent event) {
        if (event == null || listenerAttached.get()) {
            return;
        }
        Minecraft mc = getMinecraftSafe();
        if (mc != null) {
            tryAttachListener(mc);
            if (listenerAttached.get()) {
                // SoundEngine.playWithoutEvent() fires SoundEventListener right after this event
                // with resolved WeighedSoundEvents subtitle data.
                return;
            }
        }
        try {
            SoundInstance sound = event.getSound();
            if (sound == null) {
                return;
            }
            WeighedSoundEvents weighed = sound.getSoundEvent();
            if (weighed == null && mc != null) {
                SoundManager manager = mc.getSoundManager();
                Identifier id = sound.getIdentifier();
                if (manager != null && id != null) {
                    weighed = manager.getSoundEvent(id);
                }
            }
            fallbackEventCount.incrementAndGet();
            captureFromSoundInstance(sound, weighed);
        } catch (Throwable t) {
            LOG.debug("[oalgomind.audio] Failed to process PlaySoundEvent fallback: {}", t.toString());
        }
    }

    private void captureFromSoundInstance(SoundInstance sound, WeighedSoundEvents soundEvent) {
        Identifier id = sound.getIdentifier();
        if (id == null) {
            return;
        }
        String soundId = id.toString();
        SoundSource soundSource = sound.getSource();
        String source = soundSource != null ? soundSource.getName() : "unknown";
        String subtitle = extractSubtitle(soundEvent);
        if (subtitle.isEmpty()) {
            subtitle = extractSubtitle(sound.getSoundEvent());
        }

        double sx = sanitizeDouble(sound.getX());
        double sy = sanitizeDouble(sound.getY());
        double sz = sanitizeDouble(sound.getZ());
        float volume = sanitizeFloat(sound.getVolume());
        float pitch = sanitizeFloat(sound.getPitch());
        boolean relative = sound.isRelative();
        boolean looping = sound.isLooping();

        Minecraft mc = getMinecraftSafe();
        LocalPlayer player = mc != null ? mc.player : null;
        double px = 0.0;
        double py = 0.0;
        double pz = 0.0;
        float yawDeg = 0.0f;
        boolean hasPlayer = false;
        if (player != null) {
            px = sanitizeDouble(player.getX());
            py = sanitizeDouble(player.getEyeY());
            pz = sanitizeDouble(player.getZ());
            yawDeg = sanitizeFloat(player.getYRot());
            hasPlayer = true;
        }

        if (!hasPlayer) {
            // Menu / title screen sound: zero out relative coordinates so distance/bearing stay 0.
            recordSound(soundId, source, subtitle, sx, sy, sz, volume, pitch, true, looping,
                    0.0, 0.0, 0.0, 0.0f, System.currentTimeMillis());
        } else if (relative) {
            // Relative sounds are positioned in listener-local space (typically 0,0,0).
            recordSound(soundId, source, subtitle, sx, sy, sz, volume, pitch, true, looping,
                    0.0, 0.0, 0.0, 0.0f, System.currentTimeMillis());
        } else {
            recordSound(soundId, source, subtitle, sx, sy, sz, volume, pitch, false, looping,
                    px, py, pz, yawDeg, System.currentTimeMillis());
        }
    }

    /**
     * Pure Minecraft-free recording entry point (used by live hooks and unit tests).
     * Returns the recorded {@link AudioEvent}, or {@code null} if dropped by 50ms spam dedup.
     */
    public AudioEvent recordSound(
            String soundId,
            String source,
            String subtitle,
            double sx,
            double sy,
            double sz,
            float volume,
            float pitch,
            boolean relative,
            boolean looping,
            double px,
            double py,
            double pz,
            float playerYawDeg,
            long nowMs
    ) {
        String safeId = soundId != null ? soundId : "";
        String safeSource = source != null ? source : "unknown";
        String safeSubtitle = subtitle != null ? subtitle : "";

        double safeSx = sanitizeDouble(sx);
        double safeSy = sanitizeDouble(sy);
        double safeSz = sanitizeDouble(sz);
        float safeVolume = sanitizeFloat(volume);
        float safePitch = sanitizeFloat(pitch);

        long rx = Math.round(safeSx);
        long ry = Math.round(safeSy);
        long rz = Math.round(safeSz);

        // Short-circuit before trig geometry, string classification, and AudioEvent allocation on duplicates.
        if (dedupWindowMs > 0L) {
            synchronized (lock) {
                dedupProbe.set(safeId, safeSource, rx, ry, rz);
                DedupSlot prev = dedupLastSeen.get(dedupProbe);
                if (prev != null && nowMs - prev.lastSeenMs >= 0L && nowMs - prev.lastSeenMs < dedupWindowMs) {
                    totalDeduplicated.incrementAndGet();
                    return null;
                }
            }
        }

        double distance;
        double bearing;
        double elevation;
        if (relative && safeSx == 0.0 && safeSy == 0.0 && safeSz == 0.0) {
            distance = 0.0;
            bearing = 0.0;
            elevation = 0.0;
        } else {
            distance = computeDistance(px, py, pz, safeSx, safeSy, safeSz);
            bearing = computeBearingDeg(px, pz, playerYawDeg, safeSx, safeSz);
            elevation = computeElevationDeg(px, py, pz, safeSx, safeSy, safeSz);
        }

        String category = classifySound(safeId, safeSource, safeSubtitle);
        AudioEvent event = new AudioEvent(
                nowMs,
                safeId,
                safeSource,
                safeSubtitle,
                safeSx,
                safeSy,
                safeSz,
                round2(distance),
                round2(bearing),
                round2(elevation),
                safeVolume,
                safePitch,
                relative,
                looping,
                category
        );

        synchronized (lock) {
            if (dedupWindowMs > 0L) {
                dedupProbe.set(safeId, safeSource, rx, ry, rz);
                DedupSlot prev = dedupLastSeen.get(dedupProbe);
                if (prev != null) {
                    if (nowMs - prev.lastSeenMs >= 0L && nowMs - prev.lastSeenMs < dedupWindowMs) {
                        totalDeduplicated.incrementAndGet();
                        return null;
                    }
                    prev.lastSeenMs = nowMs;
                } else {
                    dedupLastSeen.put(dedupProbe.copy(), new DedupSlot(nowMs));
                    if (dedupLastSeen.size() > DEDUP_PRUNE_THRESHOLD) {
                        pruneDedupLocked(nowMs);
                    }
                }
            }

            if (ring.size() >= capacity) {
                ring.removeFirst();
            }
            ring.addLast(event);
            totalCaptured.incrementAndGet();
            incrementCounter(categoryCounts, category);
            incrementCounter(sourceCounts, safeSource);
            LongCounter soundCounter = soundCounts.get(safeId);
            if (soundCounter != null) {
                soundCounter.value++;
            } else if (soundCounts.size() < MAX_TRACKED_SOUNDS) {
                LongCounter created = new LongCounter();
                created.value = 1L;
                soundCounts.put(safeId, created);
            } else {
                incrementCounter(soundCounts, "_other");
            }
            statsVersion.incrementAndGet();
        }

        // Publish outside the ring lock so downstream subscribers can never deadlock.
        MindContext ctx = MindContext.get();
        if (!ctx.hasEventSink()) {
            if (CAT_DANGER.equals(category) || CAT_GUNSHOT.equals(category)) {
                totalAlerts.incrementAndGet();
            }
            return event;
        }
        boolean isAlert = CAT_DANGER.equals(category) || CAT_GUNSHOT.equals(category);
        String severity = isAlert ? "WARN" : "INFO";
        JsonObject payload = event.toJson();
        if (ctx.events() instanceof com.oalgocraft.mind.bridge.EventBusStream bus) {
            bus.publishOwned("audio", severity, payload);
        } else {
            ctx.publish("audio", severity, payload);
        }
        if (isAlert) {
            totalAlerts.incrementAndGet();
            JsonObject alert = payload.deepCopy();
            alert.addProperty("alertType", "audio_" + category.toLowerCase(Locale.ROOT));
            alert.addProperty("priority", CAT_DANGER.equals(category) ? "HIGH" : "MEDIUM");
            alert.addProperty("message", formatAlertMessage(event));
            if (ctx.events() instanceof com.oalgocraft.mind.bridge.EventBusStream bus) {
                bus.publishOwned("alert", "WARN", alert);
            } else {
                ctx.publish("alert", "WARN", alert);
            }
        }

        return event;
    }

    private static void incrementCounter(Map<String, LongCounter> map, String key) {
        LongCounter c = map.get(key);
        if (c == null) {
            c = new LongCounter();
            map.put(key, c);
        }
        c.value++;
    }

    private void pruneDedupLocked(long nowMs) {
        Iterator<Map.Entry<DedupKey, DedupSlot>> it = dedupLastSeen.entrySet().iterator();
        while (it.hasNext()) {
            Map.Entry<DedupKey, DedupSlot> e = it.next();
            long age = nowMs - e.getValue().lastSeenMs;
            if (age > DEDUP_PRUNE_AGE_MS || age < 0L) {
                it.remove();
            }
        }
    }

    /**
     * Returns matching buffered events in chronological order (oldest first among the newest {@code limit}).
     */
    public List<AudioEvent> recentEvents(long sinceMs, int limit, String categoryFilter, double minVolume) {
        int clampedLimit = Math.max(1, Math.min(limit, MAX_LIMIT));
        String normCategory = (categoryFilter != null && !categoryFilter.isBlank())
                ? categoryFilter.trim().toUpperCase(Locale.ROOT)
                : null;
        double safeMinVol = Double.isFinite(minVolume) ? minVolume : 0.0;

        List<AudioEvent> matches = new ArrayList<>(Math.min(clampedLimit, 64));
        synchronized (lock) {
            Iterator<AudioEvent> it = ring.descendingIterator();
            while (it.hasNext()) {
                AudioEvent ev = it.next();
                if (sinceMs > 0L && ev.timestampMs() <= sinceMs) {
                    continue;
                }
                if (normCategory != null && !ev.category().equalsIgnoreCase(normCategory)) {
                    continue;
                }
                if (ev.volume() < safeMinVol) {
                    continue;
                }
                matches.add(ev);
                if (matches.size() >= clampedLimit) {
                    break;
                }
            }
        }
        Collections.reverse(matches);
        return matches;
    }

    public int clear() {
        int cleared;
        synchronized (lock) {
            cleared = ring.size();
            ring.clear();
            dedupLastSeen.clear();
            categoryCounts.clear();
            sourceCounts.clear();
            soundCounts.clear();
            statsVersion.incrementAndGet();
        }
        totalCaptured.set(0L);
        totalDeduplicated.set(0L);
        totalAlerts.set(0L);
        cachedStats = null;
        return cleared;
    }

    public long statsCacheHitsForTests() {
        return statsCacheHits.get();
    }

    public JsonObject statsJson() {
        long ver = statsVersion.get();
        long captured = totalCaptured.get();
        long deduped = totalDeduplicated.get();
        long alerts = totalAlerts.get();
        boolean attached = listenerAttached.get();
        long fallback = fallbackEventCount.get();

        StatsSnapshot cached = cachedStats;
        if (cached != null
                && cached.version == ver
                && cached.totalCaptured == captured
                && cached.totalDeduplicated == deduped
                && cached.totalAlerts == alerts
                && cached.listenerAttached == attached
                && cached.fallbackEventCount == fallback) {
            statsCacheHits.incrementAndGet();
            return cached.json.deepCopy();
        }

        JsonObject o = JsonUtil.ok();
        JsonObject byCategory = new JsonObject();
        JsonObject bySource = new JsonObject();
        JsonArray topSounds = new JsonArray();
        int buffered;
        long snapVer;
        long snapCaptured;
        long snapDeduped;
        long snapAlerts;
        boolean snapAttached;
        long snapFallback;

        synchronized (lock) {
            snapVer = statsVersion.get();
            buffered = ring.size();
            snapCaptured = totalCaptured.get();
            snapDeduped = totalDeduplicated.get();
            snapAlerts = totalAlerts.get();
            snapAttached = listenerAttached.get();
            snapFallback = fallbackEventCount.get();

            if (!categoryCounts.isEmpty()) {
                List<Map.Entry<String, LongCounter>> catEntries = new ArrayList<>(categoryCounts.entrySet());
                catEntries.sort(COUNTER_DESC);
                for (int i = 0; i < catEntries.size(); i++) {
                    Map.Entry<String, LongCounter> e = catEntries.get(i);
                    byCategory.addProperty(e.getKey(), e.getValue().value);
                }
            }
            if (!sourceCounts.isEmpty()) {
                List<Map.Entry<String, LongCounter>> srcEntries = new ArrayList<>(sourceCounts.entrySet());
                srcEntries.sort(COUNTER_DESC);
                for (int i = 0; i < srcEntries.size(); i++) {
                    Map.Entry<String, LongCounter> e = srcEntries.get(i);
                    bySource.addProperty(e.getKey(), e.getValue().value);
                }
            }
            if (!soundCounts.isEmpty()) {
                List<Map.Entry<String, LongCounter>> sndEntries = new ArrayList<>(soundCounts.entrySet());
                sndEntries.sort(COUNTER_DESC);
                int topLimit = Math.min(TOP_SOUNDS_LIMIT, sndEntries.size());
                for (int i = 0; i < topLimit; i++) {
                    Map.Entry<String, LongCounter> e = sndEntries.get(i);
                    JsonObject row = new JsonObject();
                    row.addProperty("soundId", e.getKey());
                    row.addProperty("count", e.getValue().value);
                    topSounds.add(row);
                }
            }
        }

        o.addProperty("buffered", buffered);
        o.addProperty("capacity", capacity);
        o.addProperty("dedupWindowMs", dedupWindowMs);
        o.addProperty("totalCaptured", snapCaptured);
        o.addProperty("totalDeduplicated", snapDeduped);
        o.addProperty("totalAlerts", snapAlerts);
        o.addProperty("listenerAttached", snapAttached);
        o.addProperty("playSoundEventFallbackCount", snapFallback);
        o.add("byCategory", byCategory);
        o.add("bySource", bySource);
        o.add("topSounds", topSounds);
        cachedStats = new StatsSnapshot(snapVer, snapCaptured, snapDeduped, snapAlerts, snapAttached, snapFallback, o);
        return o.deepCopy();
    }

    private JsonObject handleRecent(JsonObject params) {
        long since = JsonUtil.getLong(params, "since", 0L);
        int limit = JsonUtil.getInt(params, "limit", 100);
        String category = JsonUtil.getString(params, "category", null);
        double minVolume = JsonUtil.getDouble(params, "minVolume", 0.0);

        List<AudioEvent> events = recentEvents(since, limit, category, minVolume);
        JsonArray arr = new JsonArray();
        long latestTs = since;
        for (AudioEvent ev : events) {
            arr.add(ev.toJson());
            if (ev.timestampMs() > latestTs) {
                latestTs = ev.timestampMs();
            }
        }

        int buffered;
        synchronized (lock) {
            buffered = ring.size();
        }
        JsonObject out = JsonUtil.ok();
        out.add("events", arr);
        out.addProperty("count", events.size());
        out.addProperty("latestTs", latestTs);
        out.addProperty("buffered", buffered);
        out.addProperty("totalCaptured", totalCaptured.get());
        out.addProperty("totalDeduplicated", totalDeduplicated.get());
        out.addProperty("listenerAttached", listenerAttached.get());
        return out;
    }

    private JsonObject handleStats(JsonObject params) {
        return statsJson();
    }

    private JsonObject handleClear(JsonObject params) {
        int cleared = clear();
        JsonObject out = JsonUtil.ok();
        out.addProperty("cleared", cleared);
        return out;
    }

    // ---- Pure static spatial geometry & semantic classification (JUnit-testable) ----

    /**
     * Computes relative bearing in degrees in {@code [-180, +180]} using Minecraft yaw conventions:
     * {@code 0 = straight ahead}, {@code +90 = right}, {@code -90 = left}, {@code ±180 = behind}.
     *
     * <p>In Minecraft, yaw {@code 0°} faces South ({@code +Z}) and increasing yaw turns clockwise
     * (West {@code -X} at {@code 90°}, North {@code -Z} at {@code 180°}, East {@code +X} at {@code -90°}).
     */
    public static double computeBearingDeg(double px, double pz, double yawDeg, double sx, double sz) {
        if (!Double.isFinite(px) || !Double.isFinite(pz) || !Double.isFinite(yawDeg)
                || !Double.isFinite(sx) || !Double.isFinite(sz)) {
            return 0.0;
        }
        double dx = sx - px;
        double dz = sz - pz;
        if (dx == 0.0 && dz == 0.0) {
            return 0.0;
        }
        double targetYawDeg = Math.toDegrees(Math.atan2(-dx, dz));
        double rel = wrapDegrees(targetYawDeg - yawDeg);
        return rel == 0.0 ? 0.0 : rel;
    }

    /**
     * Computes vertical elevation angle in degrees in {@code [-90, +90]}:
     * positive is above the listener, negative is below, zero is level.
     */
    public static double computeElevationDeg(double px, double py, double pz, double sx, double sy, double sz) {
        if (!Double.isFinite(px) || !Double.isFinite(py) || !Double.isFinite(pz)
                || !Double.isFinite(sx) || !Double.isFinite(sy) || !Double.isFinite(sz)) {
            return 0.0;
        }
        double dx = sx - px;
        double dy = sy - py;
        double dz = sz - pz;
        double horiz = Math.hypot(dx, dz);
        if (horiz == 0.0 && dy == 0.0) {
            return 0.0;
        }
        double elev = Math.toDegrees(Math.atan2(dy, horiz));
        return elev == 0.0 ? 0.0 : elev;
    }

    /**
     * Computes 3D Euclidean distance between listener and sound source.
     */
    public static double computeDistance(double px, double py, double pz, double sx, double sy, double sz) {
        if (!Double.isFinite(px) || !Double.isFinite(py) || !Double.isFinite(pz)
                || !Double.isFinite(sx) || !Double.isFinite(sy) || !Double.isFinite(sz)) {
            return 0.0;
        }
        double dx = sx - px;
        double dy = sy - py;
        double dz = sz - pz;
        return Math.sqrt(dx * dx + dy * dy + dz * dz);
    }

    /**
     * Wraps an angle in degrees into {@code (-180, +180]}.
     */
    public static double wrapDegrees(double deg) {
        if (!Double.isFinite(deg)) {
            return 0.0;
        }
        double wrapped = deg % 360.0;
        if (wrapped <= -180.0) {
            wrapped += 360.0;
        } else if (wrapped > 180.0) {
            wrapped -= 360.0;
        }
        return wrapped == 0.0 ? 0.0 : wrapped;
    }

    /**
     * Classifies a sound into one of:
     * {@code DANGER}, {@code GUNSHOT}, {@code HOSTILE}, {@code MACHINE}, {@code FOOTSTEP},
     * {@code BLOCK}, {@code ITEM}, {@code UI}, {@code MUSIC}, {@code VOICE}, {@code AMBIENT}.
     */
    public static String classifySound(String soundId, String source) {
        return classifySound(soundId, source, null);
    }

    /**
     * Overload that also inspects optional subtitle text for modded sounds with opaque IDs.
     */
    public static String classifySound(String soundId, String source, String subtitle) {
        String rawId = soundId != null ? soundId : "";
        String rawSrc = source != null ? source : "";
        boolean hasSubtitle = subtitle != null && !subtitle.isEmpty();

        if (!hasSubtitle) {
            ConcurrentHashMap<String, String> byId = CLASSIFY_NO_SUBTITLE_CACHE.get(rawSrc);
            if (byId != null) {
                String cached = byId.get(rawId);
                if (cached != null) {
                    return cached;
                }
            }
            String computed = classifySoundUncached(rawId, rawSrc, "");
            if (byId == null) {
                if (CLASSIFY_NO_SUBTITLE_CACHE.size() < MAX_CLASSIFY_SOURCES) {
                    byId = CLASSIFY_NO_SUBTITLE_CACHE.computeIfAbsent(rawSrc, k -> new ConcurrentHashMap<>(64));
                }
            }
            if (byId != null && byId.size() < MAX_CLASSIFY_ENTRIES_PER_SOURCE) {
                byId.putIfAbsent(rawId, computed);
            }
            return computed;
        }

        SubtitleClassifyKey key = new SubtitleClassifyKey(rawId, rawSrc, subtitle);
        String cached = CLASSIFY_WITH_SUBTITLE_CACHE.get(key);
        if (cached != null) {
            return cached;
        }
        String computed = classifySoundUncached(rawId, rawSrc, subtitle);
        if (CLASSIFY_WITH_SUBTITLE_CACHE.size() < MAX_SUBTITLE_CLASSIFY_CACHE) {
            CLASSIFY_WITH_SUBTITLE_CACHE.putIfAbsent(key, computed);
        }
        return computed;
    }

    private static String classifySoundUncached(String soundId, String source, String subtitle) {
        String id = normalizeLowerTrimmed(soundId);
        String src = normalizeLowerTrimmed(source);
        String sub = normalizeLowerTrimmed(subtitle);
        String ns = "";
        int colon = id.indexOf(':');
        if (colon > 0) {
            ns = id.substring(0, colon);
        }

        // 1. Check modded firearms BEFORE generic "fire" token in DANGER so gun fire IDs (e.g.
        //    pointblank:m4a1_fire or tacz:rifle_fire) classify as GUNSHOT instead of DANGER.
        if (isGunshot(ns, id, sub)) {
            return CAT_GUNSHOT;
        }

        // 2. High-priority immediate dangers.
        if (isDanger(id, sub)) {
            return CAT_DANGER;
        }

        // 3. Hostile mobs / hostile source.
        if ("hostile".equals(src) || containsAny(id, HOSTILE_TOKENS) || containsAny(sub, HOSTILE_TOKENS)) {
            return CAT_HOSTILE;
        }

        // 4. Tech-mod & mechanical machine sounds.
        if (MACHINE_NAMESPACES.contains(ns) || containsAny(id, MACHINE_TOKENS) || containsAny(sub, MACHINE_TOKENS)) {
            return CAT_MACHINE;
        }

        // 5. UI / Menu clicks.
        if ("ui".equals(src) || containsAny(id, UI_TOKENS)) {
            return CAT_UI;
        }

        // 6. Music / Jukebox records.
        if ("music".equals(src) || "records".equals(src) || containsAny(id, MUSIC_TOKENS)) {
            return CAT_MUSIC;
        }

        // 7. Voice / NPC chatter.
        if ("voice".equals(src) || containsAny(id, VOICE_TOKENS)) {
            return CAT_VOICE;
        }

        // 8. Footsteps & locomotion.
        if (containsAny(id, FOOTSTEP_TOKENS) || containsAny(sub, FOOTSTEP_TOKENS) || id.startsWith("step.")) {
            return CAT_FOOTSTEP;
        }

        // 9. Items / equipment / consumables.
        if (containsAny(id, ITEM_TOKENS)) {
            return CAT_ITEM;
        }

        // 10. Blocks (doors, chests, breaking/placing). MC 26.4 SoundSource.BLOCKS.getName() is "block".
        if ("block".equals(src) || "blocks".equals(src) || id.contains("block.") || id.startsWith("dig.")) {
            return CAT_BLOCK;
        }

        return CAT_AMBIENT;
    }

    private static boolean isGunshot(String ns, String id, String sub) {
        if (GUNSHOT_NAMESPACES.contains(ns)) {
            return !id.contains("footstep") && !id.contains(".step");
        }
        if (containsAny(id, GUNSHOT_TOKENS) || containsAny(sub, GUNSHOT_TOKENS)) {
            return true;
        }
        if (id.contains("shoot") || sub.contains("gunshot")) {
            return !containsAny(id, VANILLA_NON_GUN_SHOOTERS);
        }
        return false;
    }

    private static boolean isDanger(String id, String sub) {
        if (containsAny(id, DANGER_TOKENS) || containsAny(sub, DANGER_TOKENS)) {
            return true;
        }
        if (id.contains("fire") && !id.contains("firework") && !id.contains("firefly") && !id.contains("campfire")) {
            return true;
        }
        return sub.contains("fire crackl") || sub.contains("burns") || sub.contains("ignites");
    }

    private static String normalizeLowerTrimmed(String s) {
        if (s == null || s.isEmpty()) {
            return "";
        }
        int len = s.length();
        if (s.charAt(0) <= ' ' || s.charAt(len - 1) <= ' ') {
            return s.trim().toLowerCase(Locale.ROOT);
        }
        for (int i = 0; i < len; i++) {
            char c = s.charAt(i);
            if ((c >= 'A' && c <= 'Z') || c >= 128) {
                return s.toLowerCase(Locale.ROOT);
            }
        }
        return s;
    }

    private static boolean containsAny(String haystack, String[] needles) {
        if (haystack.isEmpty()) {
            return false;
        }
        for (String needle : needles) {
            if (haystack.contains(needle)) {
                return true;
            }
        }
        return false;
    }

    private static String extractSubtitle(WeighedSoundEvents weighed) {
        if (weighed == null) {
            return "";
        }
        try {
            Component comp = weighed.getSubtitle();
            return comp != null ? comp.getString() : "";
        } catch (Throwable t) {
            return "";
        }
    }

    private static String formatAlertMessage(AudioEvent ev) {
        String label = ev.subtitle().isEmpty() ? ev.soundId() : ev.subtitle();
        if (ev.relative()) {
            return String.format(Locale.ROOT, "[%s] %s (vol=%.2f)", ev.category(), label, ev.volume());
        }
        return String.format(Locale.ROOT,
                "[%s] %s at %.1fm (bearing=%.0f deg, elev=%.0f deg)",
                ev.category(), label, ev.distance(), ev.relativeBearingDeg(), ev.elevationDeg());
    }

    private static Minecraft getMinecraftSafe() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable t) {
            return null;
        }
    }

    private static double sanitizeDouble(double v) {
        return Double.isFinite(v) ? v : 0.0;
    }

    private static float sanitizeFloat(float v) {
        return Float.isFinite(v) ? v : 0.0f;
    }

    private static double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }
}
