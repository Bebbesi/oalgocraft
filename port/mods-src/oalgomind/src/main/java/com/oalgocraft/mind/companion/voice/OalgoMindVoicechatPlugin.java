package com.oalgocraft.mind.companion.voice;

import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import de.maxhenkel.voicechat.api.ForgeVoicechatPlugin;
import de.maxhenkel.voicechat.api.Group;
import de.maxhenkel.voicechat.api.Position;
import de.maxhenkel.voicechat.api.VoicechatConnection;
import de.maxhenkel.voicechat.api.VoicechatPlugin;
import de.maxhenkel.voicechat.api.VoicechatServerApi;
import de.maxhenkel.voicechat.api.VolumeCategory;
import de.maxhenkel.voicechat.api.audiochannel.AudioPlayer;
import de.maxhenkel.voicechat.api.audiochannel.EntityAudioChannel;
import de.maxhenkel.voicechat.api.events.EventRegistration;
import de.maxhenkel.voicechat.api.events.MicrophonePacketEvent;
import de.maxhenkel.voicechat.api.events.PlayerDisconnectedEvent;
import de.maxhenkel.voicechat.api.events.VoicechatServerStartedEvent;
import de.maxhenkel.voicechat.api.events.VoicechatServerStoppedEvent;
import de.maxhenkel.voicechat.api.opus.OpusDecoder;
import de.maxhenkel.voicechat.api.opus.OpusEncoder;
import de.maxhenkel.voicechat.api.packets.MicrophonePacket;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.phys.Vec3;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.BooleanSupplier;
import java.util.function.LongSupplier;
import java.util.function.Predicate;
import java.util.function.Supplier;

/**
 * Optional Simple Voice Chat (2.6.27+) integration plugin.
 *
 * <p>All {@code de.maxhenkel.voicechat.*} references in OalgoMind are strictly isolated
 * inside this outer class so the mod boots and passes tests cleanly when Simple Voice Chat
 * is not installed. Nested pure-Java helpers ({@link PreallocatedFrameSupplier},
 * {@link EchoSuppressionGuard}, {@link ListenerIdCache}) remain 100% free of Simple Voice Chat
 * and Minecraft imports for deterministic unit testing.</p>
 */
@ForgeVoicechatPlugin
public final class OalgoMindVoicechatPlugin implements VoicechatPlugin {
    private static final int HEARING_PULSE_TICKS = 15;
    private static final long HEARING_PULSE_THROTTLE_MS = 250L;
    private static final long FLUSH_INTERVAL_MS = 250L;
    private static final long SPEAKER_NAME_CACHE_TTL_MS = 5_000L;
    private static final String SAFE_VOLUME_CATEGORY =
            VoicePlaybackGuard.sanitizeVolumeCategory(CompanionVoiceManager.VOLUME_CATEGORY_ID);
    private static final LongSupplier WALL_CLOCK_MS = System::currentTimeMillis;

    private final Map<UUID, SpeakerVoiceContext> speakerContexts = new ConcurrentHashMap<>();
    private final Map<UUID, CompanionVoiceState> companionStates = new ConcurrentHashMap<>();
    private final Map<UUID, ActivePlayback> activePlaybacks = new ConcurrentHashMap<>();
    private final EchoSuppressionGuard echoGuard = new EchoSuppressionGuard();
    private final AtomicLong generationSeq = new AtomicLong(0L);

    private volatile VoicechatServerApi serverApi;
    private volatile Predicate<de.maxhenkel.voicechat.api.ServerPlayer> defaultListenerFilter;
    private volatile MinecraftServer cachedServer;
    private volatile CompanionManager cachedCompanionManager;
    private volatile ScheduledExecutorService flusher;

    public OalgoMindVoicechatPlugin() {
    }

    @Override
    public String getPluginId() {
        return CompanionVoiceManager.VOLUME_CATEGORY_ID;
    }

    @Override
    public void registerEvents(EventRegistration registration) {
        registration.registerEvent(VoicechatServerStartedEvent.class, this::onServerStarted);
        registration.registerEvent(VoicechatServerStoppedEvent.class, this::onServerStopped);
        registration.registerEvent(MicrophonePacketEvent.class, this::onMicrophonePacket);
        registration.registerEvent(PlayerDisconnectedEvent.class, this::onPlayerDisconnected);
    }

    private void onServerStarted(VoicechatServerStartedEvent event) {
        VoicechatServerApi api = event.getVoicechat();
        this.serverApi = api;
        this.defaultListenerFilter = api != null ? (vcPlayer -> isEligibleListener(api, vcPlayer, null)) : null;

        try {
            if (SAFE_VOLUME_CATEGORY != null && api != null) {
                VolumeCategory category = api.volumeCategoryBuilder()
                        .setId(SAFE_VOLUME_CATEGORY)
                        .setName("AI Companions")
                        .setDescription("Speech from OalgoMind AI companions")
                        .build();
                api.registerVolumeCategory(category);
            }
        } catch (Exception ignored) {
            // Keep running even if category registration fails or was already registered
        }

        CompanionVoiceManager manager = CompanionVoiceManager.getInstance();
        manager.setPlaybackSink(new SvcPlaybackSink());
        manager.setConfigChangedListener(this::refreshChannelDistances);
        manager.setBargeInPredicate(this::isCompanionBargeInEnabled);
        manager.setVolumeScaleProvider(this::resolveCompanionVolumeScale);
        manager.getUtteranceBuffer().setSpeechOnsetListener(manager::handleSpeechOnset);

        stopFlusher();
        ScheduledExecutorService exec = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "OalgoMind-Voice-Flusher");
            t.setDaemon(true);
            return t;
        });
        exec.scheduleAtFixedRate(() -> {
            try {
                CompanionVoiceManager.getInstance().flushExpiredUtterances(System.currentTimeMillis());
            } catch (Exception ignored) {
            }
        }, FLUSH_INTERVAL_MS, FLUSH_INTERVAL_MS, TimeUnit.MILLISECONDS);
        this.flusher = exec;
    }

    private void onServerStopped(VoicechatServerStoppedEvent event) {
        stopFlusher();

        CompanionVoiceManager manager = CompanionVoiceManager.getInstance();
        manager.setConfigChangedListener(null);
        manager.setBargeInPredicate(null);
        manager.setVolumeScaleProvider(null);
        stopAllActivePlaybacks();
        manager.clearPlaybackSink();
        manager.clearSessionState();

        for (SpeakerVoiceContext ctx : speakerContexts.values()) {
            ctx.closeDecoderSafely();
        }
        speakerContexts.clear();
        companionStates.clear();
        activePlaybacks.clear();
        echoGuard.clear();
        this.cachedServer = null;
        this.cachedCompanionManager = null;
        this.defaultListenerFilter = null;

        VoicechatServerApi api = this.serverApi;
        this.serverApi = null;
        if (api != null) {
            try {
                api.unregisterVolumeCategory(CompanionVoiceManager.VOLUME_CATEGORY_ID);
            } catch (Exception ignored) {
            }
        }
    }

    private void onMicrophonePacket(MicrophonePacketEvent event) {
        VoicechatServerApi api = this.serverApi;
        if (api == null) {
            return;
        }
        CompanionVoiceManager manager = CompanionVoiceManager.getInstance();
        if (!manager.isHearingEnabled()) {
            return;
        }

        try {
            VoicechatConnection sender = event.getSenderConnection();
            if (sender == null || sender.getPlayer() == null) {
                return;
            }
            de.maxhenkel.voicechat.api.ServerPlayer vcPlayer = sender.getPlayer();
            UUID speakerUuid = vcPlayer.getUuid();
            if (speakerUuid == null || manager.isMuted(speakerUuid)) {
                return;
            }
            // Self-speech identity guard: never route a companion UUID as an incoming speaker.
            if (companionStates.containsKey(speakerUuid) || echoGuard.isRegisteredCompanion(speakerUuid)) {
                return;
            }
            if (!(vcPlayer.getPlayer() instanceof ServerPlayer mcPlayer)) {
                return;
            }
            // STRICT OP-only listening enforcement checked on every incoming 20ms packet.
            if (!CompanionManager.isAuthorizedForAi(mcPlayer)) {
                return;
            }

            MicrophonePacket packet = event.getPacket();
            if (packet == null) {
                return;
            }
            byte[] opusData = packet.getOpusEncodedData();
            long nowMs = System.currentTimeMillis();

            // Empty Opus payload is SVC's end-of-transmission marker: flush immediately.
            if (opusData == null || opusData.length == 0) {
                Optional<VoiceUtteranceBuffer.CompletedUtterance> flushed =
                        manager.getUtteranceBuffer().flushPlayer(speakerUuid, nowMs);
                if (flushed.isPresent()) {
                    manager.recordUtterance(flushed.get());
                }
                SpeakerVoiceContext existing = speakerContexts.get(speakerUuid);
                if (existing != null) {
                    synchronized (existing) {
                        existing.doubleTalk.reset();
                        existing.resetDecoderLocked();
                    }
                }
                return;
            }

            ServerLevel level = mcPlayer.level();
            SpeakerVoiceContext ctx = speakerContexts.computeIfAbsent(speakerUuid, SpeakerVoiceContext::new);
            VoiceUtteranceBuffer buffer = manager.getUtteranceBuffer();

            short[] pcm48k;
            List<UUID> companionIds;
            String speakerName;
            OalgoCompanionEntity singlePulseTarget = null;
            List<OalgoCompanionEntity> multiPulseTargets = null;

            synchronized (ctx) {
                ArrayList<OalgoCompanionEntity> listeners = ctx.scratchListeners;
                listeners.clear();
                resolveListeningCompanionsInto(api, manager, sender, mcPlayer, level, listeners);
                if (listeners.isEmpty()) {
                    ctx.doubleTalk.reset();
                    return;
                }

                pcm48k = ctx.decodeLocked(api, opusData);
                if (pcm48k == null || pcm48k.length == 0) {
                    return;
                }

                double rms = PcmWavCodec.computeRms(pcm48k);
                double onsetThreshold = buffer.getOnsetThreshold(speakerUuid);

                ArrayList<OalgoCompanionEntity> effectiveListeners = listeners;
                if (echoGuard.hasAnyActiveOrTail(nowMs)) {
                    long frameSeq = ++ctx.frameSeq;
                    boolean globalBargeIn = manager.isBargeInEnabled();
                    long graceMs = manager.getBargeInGraceMs();
                    boolean crossComputed = false;
                    double maxCrossTtsRms = 0.0;
                    boolean crossInTailOnly = false;

                    ArrayList<OalgoCompanionEntity> filtered = ctx.scratchFiltered;
                    filtered.clear();
                    for (int i = 0, n = listeners.size(); i < n; i++) {
                        OalgoCompanionEntity companion = listeners.get(i);
                        UUID cid = companion.getUUID();
                        boolean allowBarge = globalBargeIn && companion.isBargeInEnabled();
                        EchoSuppressionGuard.Decision selfDecision = echoGuard.evaluateForCompanion(
                                speakerUuid, cid, rms, onsetThreshold, allowBarge, graceMs,
                                nowMs, frameSeq, ctx.doubleTalk);
                        if (selfDecision != EchoSuppressionGuard.Decision.ALLOW) {
                            continue;
                        }
                        if (!echoGuard.isTrackActiveOrInTail(cid, nowMs)) {
                            if (!crossComputed) {
                                double voiceDist = manager.getVoiceDistance();
                                maxCrossTtsRms = computeMaxNearbyActiveTtsRms(mcPlayer, level, voiceDist, nowMs);
                                crossInTailOnly = !hasNearbyActivelyPlayingCompanion(mcPlayer, level, voiceDist);
                                crossComputed = true;
                            }
                            if (maxCrossTtsRms >= EchoSuppressionGuard.ACTIVE_TTS_RMS_FLOOR
                                    && echoGuard.isSuppressedByCrossCompanionEcho(
                                            rms, onsetThreshold, maxCrossTtsRms, crossInTailOnly,
                                            nowMs, frameSeq, ctx.doubleTalk)) {
                                continue;
                            }
                        }
                        filtered.add(companion);
                    }
                    if (filtered.isEmpty()) {
                        // Suppressed as self-speech / speaker echo: drop BEFORE VoiceUtteranceBuffer
                        // so Azy never hears her own TTS and VAD noise-floor / pre-roll stay unpolluted.
                        return;
                    }
                    effectiveListeners = filtered;
                } else {
                    ctx.doubleTalk.reset();
                }

                ArrayList<UUID> scratchIds = ctx.scratchCompanionIds;
                scratchIds.clear();
                for (int i = 0, n = effectiveListeners.size(); i < n; i++) {
                    scratchIds.add(effectiveListeners.get(i).getUUID());
                }
                companionIds = ctx.listenerIdCache.resolve(scratchIds);

                if (rms >= onsetThreshold) {
                    int n = effectiveListeners.size();
                    for (int i = 0; i < n; i++) {
                        OalgoCompanionEntity companion = effectiveListeners.get(i);
                        CompanionVoiceState state = getOrCreateCompanionState(companion.getUUID());
                        if (state.tryAcquireHearingPulse(nowMs, HEARING_PULSE_THROTTLE_MS)) {
                            if (singlePulseTarget == null && multiPulseTargets == null) {
                                singlePulseTarget = companion;
                            } else {
                                if (multiPulseTargets == null) {
                                    multiPulseTargets = new ArrayList<>(n);
                                    multiPulseTargets.add(singlePulseTarget);
                                    singlePulseTarget = null;
                                }
                                multiPulseTargets.add(companion);
                            }
                        }
                    }
                }

                speakerName = ctx.resolveSpeakerNameLocked(mcPlayer, nowMs);
            }

            if (singlePulseTarget != null) {
                pulseSingleHearingCompanion(level.getServer(), singlePulseTarget);
            } else if (multiPulseTargets != null) {
                pulseMultipleHearingCompanions(level.getServer(), multiPulseTargets);
            }

            Optional<VoiceUtteranceBuffer.CompletedUtterance> completed =
                    buffer.pushFrame(speakerUuid, speakerName, pcm48k, packet.isWhispering(), companionIds, nowMs);
            if (completed.isPresent()) {
                manager.recordUtterance(completed.get());
            }
        } catch (Exception ignored) {
            // Protect voice thread from unexpected plugin/entity state races
        }
    }

    private void onPlayerDisconnected(PlayerDisconnectedEvent event) {
        UUID playerUuid = event.getPlayerUuid();
        if (playerUuid == null) {
            return;
        }
        CompanionVoiceManager manager = CompanionVoiceManager.getInstance();
        Optional<VoiceUtteranceBuffer.CompletedUtterance> flushed =
                manager.getUtteranceBuffer().flushPlayer(playerUuid, System.currentTimeMillis());
        if (flushed.isPresent()) {
            manager.recordUtterance(flushed.get());
        }
        manager.getUtteranceBuffer().removePlayer(playerUuid);
        SpeakerVoiceContext ctx = speakerContexts.remove(playerUuid);
        if (ctx != null) {
            ctx.closeDecoderSafely();
        }

        if (activePlaybacks.isEmpty()) {
            return;
        }
        VoicechatServerApi api = this.serverApi;
        double dist = manager.getVoiceDistance();
        for (Map.Entry<UUID, ActivePlayback> entry : activePlaybacks.entrySet()) {
            ActivePlayback active = entry.getValue();
            if (api == null || !hasConnectedListenerInRange(api, active.companion(), dist, playerUuid)) {
                active.abortSignal().set(true);
                stopCompanionPlayback(entry.getKey(), playerUuid);
            }
        }
    }

    private boolean isCompanionBargeInEnabled(UUID companionId) {
        if (companionId == null) {
            return false;
        }
        OalgoCompanionEntity companion = CompanionManager.findEntityAcrossServers(companionId).orElse(null);
        if (companion == null || !companion.isAlive() || companion.isRemoved()) {
            return false;
        }
        return companion.isBargeInEnabled();
    }

    private float resolveCompanionVolumeScale(UUID companionId) {
        if (companionId == null) {
            return 1.0f;
        }
        OalgoCompanionEntity companion = CompanionManager.findEntityAcrossServers(companionId).orElse(null);
        if (companion == null || !companion.isAlive() || companion.isRemoved()) {
            return 1.0f;
        }
        return companion.getVoiceVolume();
    }

    private CompanionManager resolveCompanionManager(MinecraftServer server) {
        if (server == null) {
            return null;
        }
        if (server == this.cachedServer) {
            CompanionManager cached = this.cachedCompanionManager;
            if (cached != null) {
                return cached;
            }
        }
        CompanionManager found = CompanionManager.findManager(server).orElse(null);
        if (found != null) {
            this.cachedServer = server;
            this.cachedCompanionManager = found;
        }
        return found;
    }

    private void resolveListeningCompanionsInto(
            VoicechatServerApi api,
            CompanionVoiceManager manager,
            VoicechatConnection sender,
            ServerPlayer speaker,
            ServerLevel level,
            ArrayList<OalgoCompanionEntity> out
    ) {
        if (!CompanionManager.isAuthorizedForAi(speaker)) {
            return;
        }
        CompanionManager companionManager = resolveCompanionManager(level.getServer());
        if (companionManager == null || companionManager.size() == 0) {
            return;
        }

        List<OalgoCompanionEntity> nearby = companionManager.findInVoiceRange(
                level, speaker.position(), manager.getHearingRadius());
        for (int i = 0, n = nearby.size(); i < n; i++) {
            OalgoCompanionEntity companion = nearby.get(i);
            if (isEligibleListener(companion)) {
                out.add(companion);
            }
        }

        if (manager.isAllowGroupChat() && sender.isInGroup()) {
            Group senderGroup = sender.getGroup();
            if (senderGroup != null) {
                UUID senderGroupId = senderGroup.getId();
                List<OalgoCompanionEntity> active = companionManager.allActive();
                for (int i = 0, n = active.size(); i < n; i++) {
                    OalgoCompanionEntity companion = active.get(i);
                    if (!isEligibleListener(companion) || containsCompanionUuid(out, companion.getUUID())) {
                        continue;
                    }
                    UUID ownerUuid = companion.getOwnerUuid();
                    if (ownerUuid == null) {
                        continue;
                    }
                    VoicechatConnection ownerConn = api.getConnectionOf(ownerUuid);
                    if (ownerConn != null && ownerConn.isInGroup()) {
                        Group ownerGroup = ownerConn.getGroup();
                        if (ownerGroup != null && senderGroupId.equals(ownerGroup.getId())) {
                            out.add(companion);
                        }
                    }
                }
            }
        }
    }

    private static boolean containsCompanionUuid(ArrayList<OalgoCompanionEntity> list, UUID target) {
        for (int i = 0, n = list.size(); i < n; i++) {
            if (target.equals(list.get(i).getUUID())) {
                return true;
            }
        }
        return false;
    }

    private double computeMaxNearbyActiveTtsRms(
            ServerPlayer speaker,
            ServerLevel level,
            double voiceDistance,
            long nowMs
    ) {
        double maxRms = 0.0;
        double rangeSq = (voiceDistance + 2.0) * (voiceDistance + 2.0);
        for (Map.Entry<UUID, CompanionVoiceState> entry : companionStates.entrySet()) {
            CompanionVoiceState st = entry.getValue();
            EchoSuppressionGuard.CompanionEchoTrack track = st.echoTrack;
            if (!track.isActiveOrInTail(nowMs, echoGuard.echoTailSuppressionMs())) {
                continue;
            }
            OalgoCompanionEntity comp = st.lastCompanion;
            if (!isCompanionWithinVoiceDistance(comp, speaker, level, rangeSq)) {
                continue;
            }
            double peak = track.recentPeakRms(nowMs, EchoSuppressionGuard.ECHO_WINDOW_MS);
            if (peak > maxRms) {
                maxRms = peak;
            }
        }
        return maxRms;
    }

    private boolean hasNearbyActivelyPlayingCompanion(
            ServerPlayer speaker,
            ServerLevel level,
            double voiceDistance
    ) {
        if (activePlaybacks.isEmpty()) {
            return false;
        }
        double rangeSq = (voiceDistance + 2.0) * (voiceDistance + 2.0);
        for (ActivePlayback active : activePlaybacks.values()) {
            if (isCompanionWithinVoiceDistance(active.companion(), speaker, level, rangeSq)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isCompanionWithinVoiceDistance(
            OalgoCompanionEntity companion,
            ServerPlayer speaker,
            ServerLevel speakerLevel,
            double rangeSq
    ) {
        if (!isCompanionAlive(companion)) {
            return false;
        }
        if (companion.level() != speakerLevel && !companion.level().dimension().equals(speakerLevel.dimension())) {
            return false;
        }
        return companion.distanceToSqr(speaker) <= rangeSq;
    }

    private CompanionVoiceState getOrCreateCompanionState(UUID companionId) {
        CompanionVoiceState state = companionStates.get(companionId);
        if (state != null) {
            return state;
        }
        return companionStates.computeIfAbsent(
                companionId, id -> new CompanionVoiceState(echoGuard.getOrCreateTrack(id)));
    }

    private static boolean isEligibleListener(OalgoCompanionEntity companion) {
        return companion != null
                && companion.isAlive()
                && !companion.isRemoved()
                && companion.getProfile().voiceEnabled();
    }

    private static void pulseSingleHearingCompanion(MinecraftServer server, OalgoCompanionEntity companion) {
        if (server == null) {
            return;
        }
        server.execute(() -> {
            if (companion.isAlive() && !companion.isRemoved()) {
                companion.pulseVoiceHearing(HEARING_PULSE_TICKS);
            }
        });
    }

    private static void pulseMultipleHearingCompanions(MinecraftServer server, List<OalgoCompanionEntity> pulseBatch) {
        if (server == null) {
            return;
        }
        server.execute(() -> {
            for (int i = 0, n = pulseBatch.size(); i < n; i++) {
                OalgoCompanionEntity companion = pulseBatch.get(i);
                if (companion.isAlive() && !companion.isRemoved()) {
                    companion.pulseVoiceHearing(HEARING_PULSE_TICKS);
                }
            }
        });
    }

    private void refreshChannelDistances() {
        float distance = (float) CompanionVoiceManager.getInstance().getVoiceDistance();
        for (CompanionVoiceState state : companionStates.values()) {
            EntityAudioChannel channel = state.channel;
            if (channel == null) {
                continue;
            }
            try {
                if (!channel.isClosed()) {
                    channel.setDistance(distance);
                    state.lastChannelDistance = distance;
                }
            } catch (Exception ignored) {
            }
        }
    }

    private void stopFlusher() {
        ScheduledExecutorService exec = this.flusher;
        this.flusher = null;
        if (exec != null) {
            exec.shutdownNow();
        }
    }

    private void stopAllActivePlaybacks() {
        if (!activePlaybacks.isEmpty()) {
            for (UUID companionId : new ArrayList<>(activePlaybacks.keySet())) {
                stopCompanionPlayback(companionId, null);
            }
        }
        VoicechatServerApi api = this.serverApi;
        if (api == null) {
            return;
        }
        double dist = CompanionVoiceManager.getInstance().getVoiceDistance();
        for (Map.Entry<UUID, CompanionVoiceState> entry : companionStates.entrySet()) {
            EntityAudioChannel channel = entry.getValue().channel;
            if (channel == null || channel.isClosed()) {
                continue;
            }
            OalgoCompanionEntity companion = CompanionManager.findEntityAcrossServers(entry.getKey()).orElse(null);
            if (!hasConnectedListenerInRange(api, companion, dist, null)) {
                continue;
            }
            try {
                channel.flush();
            } catch (Exception ignored) {
            }
        }
    }

    private void stopCompanionPlayback(UUID companionId) {
        stopCompanionPlayback(companionId, null);
    }

    private void stopCompanionPlayback(UUID companionId, UUID excludedPlayerUuid) {
        ActivePlayback removed = activePlaybacks.remove(companionId);
        long nextGen = generationSeq.incrementAndGet();
        CompanionVoiceState state = companionStates.get(companionId);
        if (state != null) {
            state.speakingGeneration = nextGen;
        }

        OalgoCompanionEntity companion;
        if (removed != null) {
            companion = removed.companion();
            removed.abortSignal().set(true);
            echoGuard.onPlaybackStop(companionId, removed.generation(), System.currentTimeMillis());
            try {
                removed.player().stopPlaying();
            } catch (Exception ignored) {
            }
            scheduleSpeakingState(companion, companionId, nextGen, false);
            // AudioPlayerImpl automatically flushes the filtered channel when its thread exits.
            return;
        }

        companion = CompanionManager.findEntityAcrossServers(companionId).orElse(null);
        if (companion != null) {
            scheduleSpeakingState(companion, companionId, nextGen, false);
        }

        VoicechatServerApi api = this.serverApi;
        EntityAudioChannel channel = state != null ? state.channel : null;
        if (api != null && channel != null && !channel.isClosed()
                && hasConnectedListenerInRange(
                        api,
                        companion,
                        CompanionVoiceManager.getInstance().getVoiceDistance(),
                        excludedPlayerUuid)) {
            try {
                channel.flush();
            } catch (Exception ignored) {
            }
        }
    }

    private static boolean isCompanionAlive(OalgoCompanionEntity companion) {
        return companion != null && companion.isAlive() && !companion.isRemoved();
    }

    private static boolean isEligibleListener(
            VoicechatServerApi api,
            de.maxhenkel.voicechat.api.ServerPlayer vcPlayer,
            UUID excludedPlayerUuid
    ) {
        if (api == null || vcPlayer == null) {
            return false;
        }
        UUID playerUuid = vcPlayer.getUuid();
        if (playerUuid == null || playerUuid.equals(excludedPlayerUuid)) {
            return false;
        }
        VoicechatConnection conn = api.getConnectionOf(playerUuid);
        return conn != null && VoicePlaybackGuard.isListenerReady(
                conn.isConnected(),
                conn.isInstalled(),
                conn.isDisabled());
    }

    private boolean hasConnectedListenerInRange(
            VoicechatServerApi api,
            OalgoCompanionEntity companion,
            double channelDistance,
            UUID excludedPlayerUuid
    ) {
        if (api == null || !isCompanionAlive(companion)) {
            return false;
        }
        if (!(companion.level() instanceof ServerLevel serverLevel)) {
            return false;
        }
        try {
            double effectiveRange = VoicePlaybackGuard.effectiveBroadcastRange(
                    api.getBroadcastRange(),
                    api.getVoiceChatDistance(),
                    channelDistance);
            if (effectiveRange <= 0.0) {
                return false;
            }
            Vec3 eyePos = companion.getEyePosition();
            Position vcPos = api.createPosition(eyePos.x, eyePos.y, eyePos.z);
            Predicate<de.maxhenkel.voicechat.api.ServerPlayer> filter;
            if (excludedPlayerUuid == null) {
                Predicate<de.maxhenkel.voicechat.api.ServerPlayer> cached = this.defaultListenerFilter;
                filter = cached != null ? cached : (vcPlayer -> isEligibleListener(api, vcPlayer, null));
            } else {
                filter = vcPlayer -> isEligibleListener(api, vcPlayer, excludedPlayerUuid);
            }
            Collection<de.maxhenkel.voicechat.api.ServerPlayer> listeners = api.getPlayersInRange(
                    api.fromServerLevel(serverLevel),
                    vcPos,
                    effectiveRange,
                    filter);
            return listeners != null && !listeners.isEmpty();
        } catch (Exception ignored) {
            return false;
        }
    }

    private void scheduleSpeakingState(OalgoCompanionEntity companion, UUID companionId, long gen, boolean speaking) {
        if (companion == null) {
            return;
        }
        try {
            if (companion.level() instanceof ServerLevel sl) {
                MinecraftServer server = sl.getServer();
                server.execute(() -> {
                    CompanionVoiceState st = companionStates.get(companionId);
                    if (st != null && st.speakingGeneration == gen) {
                        companion.setSpeaking(speaking);
                    }
                });
            }
        } catch (Exception ignored) {
        }
    }

    private static void closeDecoderSafely(OpusDecoder decoder) {
        if (decoder == null) {
            return;
        }
        synchronized (decoder) {
            try {
                if (!decoder.isClosed()) {
                    decoder.close();
                }
            } catch (Exception ignored) {
            }
        }
    }

    private record ActivePlayback(
            AudioPlayer player,
            long generation,
            OalgoCompanionEntity companion,
            AtomicBoolean abortSignal
    ) {
    }

    /**
     * Consolidated per-speaker state eliminating per-20ms-packet {@code LinkedHashMap},
     * {@code ArrayList}, and speaker-name allocations.
     */
    private static final class SpeakerVoiceContext {
        final ArrayList<OalgoCompanionEntity> scratchListeners = new ArrayList<>(4);
        final ArrayList<OalgoCompanionEntity> scratchFiltered = new ArrayList<>(4);
        final ArrayList<UUID> scratchCompanionIds = new ArrayList<>(4);
        final ListenerIdCache listenerIdCache = new ListenerIdCache();
        final EchoSuppressionGuard.SpeakerDoubleTalkState doubleTalk =
                new EchoSuppressionGuard.SpeakerDoubleTalkState();
        long frameSeq;

        private OpusDecoder decoder;
        private ServerPlayer lastPlayerRef;
        private String cachedSpeakerName = "";
        private long speakerNameCachedAtMs;

        SpeakerVoiceContext(UUID ignoredSpeakerUuid) {
        }

        short[] decodeLocked(VoicechatServerApi api, byte[] opusData) {
            OpusDecoder dec = this.decoder;
            if (dec == null || dec.isClosed()) {
                dec = api.createDecoder();
                this.decoder = dec;
            }
            return dec.decode(opusData);
        }

        void resetDecoderLocked() {
            OpusDecoder dec = this.decoder;
            if (dec != null && !dec.isClosed()) {
                dec.resetState();
            }
        }

        void closeDecoderSafely() {
            OpusDecoder dec;
            synchronized (this) {
                dec = this.decoder;
                this.decoder = null;
            }
            OalgoMindVoicechatPlugin.closeDecoderSafely(dec);
        }

        String resolveSpeakerNameLocked(ServerPlayer player, long nowMs) {
            if (player == this.lastPlayerRef
                    && !this.cachedSpeakerName.isEmpty()
                    && (nowMs - this.speakerNameCachedAtMs) < SPEAKER_NAME_CACHE_TTL_MS) {
                return this.cachedSpeakerName;
            }
            String name = player.getName().getString();
            this.lastPlayerRef = player;
            this.cachedSpeakerName = name == null ? "" : name;
            this.speakerNameCachedAtMs = nowMs;
            return this.cachedSpeakerName;
        }
    }

    /**
     * Consolidated per-companion voice state holding primitive timestamps/generations
     * (zero {@code Long} autoboxing), reusable channel reference, pre-allocated double-buffered
     * 20 ms playback frame ring, and echo-suppression telemetry track.
     */
    private static final class CompanionVoiceState {
        final EchoSuppressionGuard.CompanionEchoTrack echoTrack;
        final short[][] playbackFrameRing = PreallocatedFrameSupplier.allocateFrameRing();
        volatile EntityAudioChannel channel;
        volatile VoicechatServerApi lastChannelApi;
        volatile float lastChannelDistance = -1.0f;
        volatile long speakingGeneration;
        volatile OalgoCompanionEntity lastCompanion;
        private long lastHearingPulseMs;

        CompanionVoiceState(EchoSuppressionGuard.CompanionEchoTrack echoTrack) {
            this.echoTrack = echoTrack;
        }

        synchronized boolean tryAcquireHearingPulse(long nowMs, long throttleMs) {
            if (lastHearingPulseMs == 0L || (nowMs - lastHearingPulseMs) >= throttleMs) {
                lastHearingPulseMs = nowMs;
                return true;
            }
            return false;
        }
    }

    private final class SvcPlaybackSink implements CompanionVoiceManager.VoicePlaybackSink {
        @Override
        public boolean isAvailable() {
            return serverApi != null;
        }

        @Override
        public boolean playPcm48k(UUID companionId, short[] pcm48k, String label, Runnable onStart, Runnable onFinish) {
            VoicechatServerApi api = serverApi;
            if (api == null || companionId == null || pcm48k == null || pcm48k.length == 0) {
                return false;
            }
            OalgoCompanionEntity companion = CompanionManager.findEntityAcrossServers(companionId).orElse(null);
            if (!isCompanionAlive(companion)) {
                return false;
            }
            double voiceDist = CompanionVoiceManager.getInstance().getVoiceDistance();
            if (!hasConnectedListenerInRange(api, companion, voiceDist, null)) {
                return false;
            }

            CompanionVoiceState state = getOrCreateCompanionState(companionId);
            state.lastCompanion = companion;

            EntityAudioChannel channel;
            synchronized (state) {
                EntityAudioChannel existing = state.channel;
                de.maxhenkel.voicechat.api.Entity vcEntity = api.fromEntity(companion);
                float dist = (float) voiceDist;
                boolean created = (existing == null || existing.isClosed());
                channel = created ? api.createEntityAudioChannel(UUID.randomUUID(), vcEntity) : existing;
                if (channel == null) {
                    return false;
                }
                if (!created) {
                    channel.updateEntity(vcEntity);
                }
                if (created || state.lastChannelApi != api) {
                    if (SAFE_VOLUME_CATEGORY != null) {
                        channel.setCategory(SAFE_VOLUME_CATEGORY);
                    }
                    Predicate<de.maxhenkel.voicechat.api.ServerPlayer> filter = defaultListenerFilter;
                    channel.setFilter(filter != null ? filter : (vcPlayer -> isEligibleListener(api, vcPlayer, null)));
                    state.lastChannelApi = api;
                }
                if (created || state.lastChannelDistance != dist) {
                    channel.setDistance(dist);
                    state.lastChannelDistance = dist;
                }
                state.channel = channel;
            }

            long gen = generationSeq.incrementAndGet();
            state.speakingGeneration = gen;
            AtomicBoolean abortSignal = new AtomicBoolean(false);

            PreallocatedFrameSupplier frameSupplier = PreallocatedFrameSupplier.createFrameSupplier(
                    pcm48k,
                    () -> {
                        VoicechatServerApi currentApi = serverApi;
                        return currentApi != null && hasConnectedListenerInRange(
                                currentApi,
                                companion,
                                CompanionVoiceManager.getInstance().getVoiceDistance(),
                                null);
                    },
                    abortSignal,
                    VoicePlaybackGuard.DEFAULT_LISTENER_CHECK_INTERVAL_FRAMES,
                    state.playbackFrameRing,
                    state.echoTrack,
                    gen,
                    WALL_CLOCK_MS);

            // AudioPlayerImpl automatically closes this encoder and flushes the channel on stop/completion.
            OpusEncoder encoder = api.createEncoder();
            AudioPlayer player;
            try {
                player = api.createAudioPlayer(channel, encoder, frameSupplier);
            } catch (Exception e) {
                try {
                    if (!encoder.isClosed()) {
                        encoder.close();
                    }
                } catch (Exception ignored) {
                }
                return false;
            }

            ActivePlayback entry = new ActivePlayback(player, gen, companion, abortSignal);
            ActivePlayback previous = activePlaybacks.put(companionId, entry);
            if (previous != null) {
                previous.abortSignal().set(true);
                try {
                    previous.player().stopPlaying();
                } catch (Exception ignored) {
                }
            }

            AtomicBoolean finishedOnce = new AtomicBoolean(false);
            player.setOnStopped(() -> {
                if (!finishedOnce.compareAndSet(false, true)) {
                    return;
                }
                echoGuard.onPlaybackStop(companionId, gen, System.currentTimeMillis());
                boolean isCurrent = activePlaybacks.remove(companionId, entry);
                if (isCurrent) {
                    scheduleSpeakingState(companion, companionId, gen, false);
                }
                if (onFinish != null) {
                    onFinish.run();
                }
            });

            try {
                // Arm self-speech echo suppression BEFORE audio starts so opening frames are immediately guarded.
                echoGuard.onPlaybackStart(companionId, gen, System.currentTimeMillis());
                if (onStart != null) {
                    onStart.run();
                }
                scheduleSpeakingState(companion, companionId, gen, true);
                player.startPlaying();
                return true;
            } catch (Exception e) {
                activePlaybacks.remove(companionId, entry);
                abortSignal.set(true);
                echoGuard.abortBeforeStart(companionId, gen);
                try {
                    if (!encoder.isClosed()) {
                        encoder.close();
                    }
                } catch (Exception ignored) {
                }
                scheduleSpeakingState(companion, companionId, gen, false);
                return false;
            }
        }

        @Override
        public void stopCompanion(UUID companionId) {
            stopCompanionPlayback(companionId);
        }

        @Override
        public void stopAll() {
            stopAllActivePlaybacks();
        }
    }

    // -------------------------------------------------------------------------
    // Pure-Java Nested Zero-GC Helpers (Zero SVC / Minecraft Dependencies)
    // -------------------------------------------------------------------------

    /**
     * Zero-GC 20 ms PCM frame supplier backed by a pre-allocated double-buffered
     * {@code short[2][960]} ring buffer. Computes exact per-frame RMS in the same
     * single copy pass and feeds live playback energy into {@link EchoSuppressionGuard}
     * without heap allocations on the 50 Hz audio loop.
     */
    public static final class PreallocatedFrameSupplier implements Supplier<short[]> {
        private static final short[] EMPTY_PCM = new short[0];

        private final short[] pcm48k;
        private final BooleanSupplier hasConnectedListeners;
        private final AtomicBoolean abortSignal;
        private final int checkIntervalFrames;
        private final short[][] frameRing;
        private final EchoSuppressionGuard.CompanionEchoTrack echoTrack;
        private final long playbackGeneration;
        private final LongSupplier clockMs;

        private int offset;
        private int framesEmitted;
        private int ringCursor;
        private boolean aborted;
        private double lastFrameRms;

        private PreallocatedFrameSupplier(
                short[] pcm48k,
                BooleanSupplier hasConnectedListeners,
                AtomicBoolean abortSignal,
                int checkIntervalFrames,
                short[][] frameRing,
                EchoSuppressionGuard.CompanionEchoTrack echoTrack,
                long playbackGeneration,
                LongSupplier clockMs
        ) {
            this.pcm48k = pcm48k == null ? EMPTY_PCM : pcm48k;
            this.hasConnectedListeners = hasConnectedListeners;
            this.abortSignal = abortSignal;
            this.checkIntervalFrames = Math.max(1, checkIntervalFrames);
            this.frameRing = isValidFrameRing(frameRing) ? frameRing : allocateFrameRing();
            this.echoTrack = echoTrack;
            this.playbackGeneration = playbackGeneration;
            this.clockMs = clockMs != null ? clockMs : System::currentTimeMillis;
        }

        /** Allocates a reusable 2-slot double-buffered 20 ms (960-sample) PCM frame ring. */
        public static short[][] allocateFrameRing() {
            return new short[][]{
                    new short[VoicePlaybackGuard.FRAME_SAMPLES],
                    new short[VoicePlaybackGuard.FRAME_SAMPLES]
            };
        }

        public static PreallocatedFrameSupplier createFrameSupplier(
                short[] pcm48k,
                BooleanSupplier hasConnectedListeners,
                AtomicBoolean abortSignal,
                int checkIntervalFrames,
                short[][] frameRing
        ) {
            return createFrameSupplier(
                    pcm48k, hasConnectedListeners, abortSignal, checkIntervalFrames,
                    frameRing, null, 0L, null);
        }

        public static PreallocatedFrameSupplier createFrameSupplier(
                short[] pcm48k,
                BooleanSupplier hasConnectedListeners,
                AtomicBoolean abortSignal,
                int checkIntervalFrames,
                short[][] frameRing,
                EchoSuppressionGuard.CompanionEchoTrack echoTrack,
                long playbackGeneration,
                LongSupplier clockMs
        ) {
            return new PreallocatedFrameSupplier(
                    pcm48k, hasConnectedListeners, abortSignal, checkIntervalFrames,
                    frameRing, echoTrack, playbackGeneration, clockMs);
        }

        @Override
        public short[] get() {
            if (aborted || offset >= pcm48k.length) {
                return null;
            }
            if (abortSignal != null && abortSignal.get()) {
                aborted = true;
                return null;
            }
            if (hasConnectedListeners != null && (framesEmitted % checkIntervalFrames) == 0) {
                boolean active;
                try {
                    active = hasConnectedListeners.getAsBoolean();
                } catch (Exception ignored) {
                    active = false;
                }
                if (!active) {
                    aborted = true;
                    return null;
                }
            }

            short[] frame = frameRing[ringCursor];
            ringCursor ^= 1;

            int remaining = pcm48k.length - offset;
            int copyLen = Math.min(remaining, VoicePlaybackGuard.FRAME_SAMPLES);
            double sumSq = 0.0;
            for (int i = 0; i < copyLen; i++) {
                short s = pcm48k[offset + i];
                frame[i] = s;
                double d = s;
                sumSq += d * d;
            }
            if (copyLen < VoicePlaybackGuard.FRAME_SAMPLES) {
                Arrays.fill(frame, copyLen, VoicePlaybackGuard.FRAME_SAMPLES, (short) 0);
            }
            offset += copyLen;
            framesEmitted++;

            double rms = Math.sqrt(sumSq / VoicePlaybackGuard.FRAME_SAMPLES);
            this.lastFrameRms = rms;
            if (echoTrack != null) {
                echoTrack.recordEmittedFrame(playbackGeneration, rms, clockMs.getAsLong());
            }
            return frame;
        }

        public int framesEmitted() {
            return framesEmitted;
        }

        public boolean wasAborted() {
            return aborted;
        }

        public double lastFrameRms() {
            return lastFrameRms;
        }

        private static boolean isValidFrameRing(short[][] ring) {
            return ring != null
                    && ring.length >= 2
                    && ring[0] != null && ring[0].length == VoicePlaybackGuard.FRAME_SAMPLES
                    && ring[1] != null && ring[1].length == VoicePlaybackGuard.FRAME_SAMPLES;
        }
    }

    /**
     * Zero-allocation steady-state cache for immutable listening companion UUID lists passed
     * to {@link VoiceUtteranceBuffer#pushFrame} on every 20 ms Opus packet.
     */
    public static final class ListenerIdCache {
        private List<UUID> cached = List.of();

        public List<UUID> resolve(List<UUID> scratchIds) {
            if (scratchIds == null || scratchIds.isEmpty()) {
                cached = List.of();
                return cached;
            }
            int size = scratchIds.size();
            List<UUID> current = cached;
            if (current.size() == size) {
                boolean same = true;
                for (int i = 0; i < size; i++) {
                    if (!current.get(i).equals(scratchIds.get(i))) {
                        same = false;
                        break;
                    }
                }
                if (same) {
                    return current;
                }
            }
            List<UUID> updated = size == 1 ? List.of(scratchIds.get(0)) : List.copyOf(scratchIds);
            cached = updated;
            return updated;
        }

        public void clear() {
            cached = List.of();
        }
    }

    /**
     * Pure-Java, zero-GC acoustic echo-cancellation &amp; self-speech suppression guard
     * preventing AI companions from hearing their own TTS playback or speaker-to-mic bleed.
     *
     * <p>Combines four layers:
     * <ol>
     *   <li>Identity guard rejecting any packet originating from a registered companion UUID.</li>
     *   <li>Unconditional suppression while barge-in is disabled or inside the opening
     *       barge-in grace window.</li>
     *   <li>Geigel-style Double-Talk Detection (DTD) comparing incoming mic RMS against the
     *       recent 600 ms far-end TTS playback RMS ring buffer with multi-frame confirmation
     *       (4 x 20 ms = 80 ms) and hangover so genuine loud human barge-in still succeeds while
     *       speaker echo spikes and steady bleed are blocked.</li>
     *   <li>Post-playback decaying acoustic tail guard ({@value #ECHO_TAIL_SUPPRESSION_MS} ms)
     *       absorbing in-flight UDP + room reverberation after TTS playback completes.</li>
     * </ol></p>
     */
    public static final class EchoSuppressionGuard {
        /** Power-of-two circular history capacity: 32 x 20 ms = 640 ms of outgoing TTS frames. */
        public static final int HISTORY_RING_SIZE = 32;
        static final int HISTORY_RING_MASK = HISTORY_RING_SIZE - 1;
        /** Lookback window (ms) covering UDP, jitter buffer, speaker output, room, and mic round-trip. */
        public static final long ECHO_WINDOW_MS = 600L;
        /** Post-playback echo tail suppression duration (ms) after audio stops. */
        public static final long ECHO_TAIL_SUPPRESSION_MS = 450L;
        /** Initial post-stop window (ms) with full acoustic echo coupling protection. */
        public static final long HARD_TAIL_MUTE_MS = 220L;
        /** Minimum emitted TTS RMS considered active speech rather than silence. */
        public static final double ACTIVE_TTS_RMS_FLOOR = 150.0;
        /** Geigel far-end TTS-to-mic echo ratio ceiling. */
        public static final double ECHO_COUPLING_RATIO = 0.65;
        /** Absolute minimum mic RMS required for double-talk breakthrough during active TTS. */
        public static final double DOUBLE_TALK_MIN_RMS = 1_400.0;
        /** Multiplier over speaker's adaptive onset threshold required during active TTS. */
        public static final double DOUBLE_TALK_ONSET_MULTIPLIER = 2.5;
        /** Minimum mic RMS required during silent mid-clip pauses while playback is active. */
        public static final double SILENT_PAUSE_MIN_RMS = 650.0;
        /** Consecutive 20 ms frames (80 ms) above echo ceiling required to confirm double-talk. */
        public static final int DOUBLE_TALK_CONFIRM_FRAMES = 4;
        /** Consecutive 20 ms frames (40 ms) above decaying tail ceiling required to break tail guard. */
        public static final int TAIL_BREAKTHROUGH_FRAMES = 2;
        /** Hold-open hangover (ms) after double-talk is confirmed so barge-in frames arrive cleanly. */
        public static final long DOUBLE_TALK_HANGOVER_MS = 260L;

        public enum Decision {
            ALLOW,
            SUPPRESS_SELF_SPEAKER,
            SUPPRESS_BARGE_IN_DISABLED,
            SUPPRESS_GRACE_WINDOW,
            SUPPRESS_ACTIVE_ECHO,
            SUPPRESS_POST_TAIL_ECHO,
            SUPPRESS_CROSS_COMPANION_ECHO
        }

        private final Map<UUID, CompanionEchoTrack> tracks = new ConcurrentHashMap<>();
        final AtomicInteger activePlayingCount = new AtomicInteger(0);
        private final long echoTailSuppressionMs;
        private volatile long latestPlaybackActivityMs;

        public EchoSuppressionGuard() {
            this(ECHO_TAIL_SUPPRESSION_MS);
        }

        public EchoSuppressionGuard(long echoTailSuppressionMs) {
            this.echoTailSuppressionMs = Math.max(0L, echoTailSuppressionMs);
        }

        public long echoTailSuppressionMs() {
            return echoTailSuppressionMs;
        }

        public CompanionEchoTrack getOrCreateTrack(UUID companionId) {
            CompanionEchoTrack existing = tracks.get(companionId);
            if (existing != null) {
                return existing;
            }
            return tracks.computeIfAbsent(companionId, id -> new CompanionEchoTrack(this));
        }

        public boolean isRegisteredCompanion(UUID id) {
            return id != null && tracks.containsKey(id);
        }

        public boolean isTrackActiveOrInTail(UUID companionId, long nowMs) {
            CompanionEchoTrack track = tracks.get(companionId);
            return track != null && track.isActiveOrInTail(nowMs, echoTailSuppressionMs);
        }

        /**
         * O(1), zero-allocation fast-path check returning {@code false} when no companion is
         * playing or within its post-playback acoustic echo tail.
         */
        public boolean hasAnyActiveOrTail(long nowMs) {
            if (activePlayingCount.get() > 0) {
                return true;
            }
            long latest = latestPlaybackActivityMs;
            return latest > 0L && (nowMs - latest) < echoTailSuppressionMs;
        }

        public int activePlayingCount() {
            return activePlayingCount.get();
        }

        public void onPlaybackStart(UUID companionId, long generation, long nowMs) {
            if (companionId == null) {
                return;
            }
            getOrCreateTrack(companionId).markStart(generation, nowMs);
        }

        public void recordPlaybackFrame(UUID companionId, long generation, double frameRms, long nowMs) {
            if (companionId == null) {
                return;
            }
            CompanionEchoTrack track = tracks.get(companionId);
            if (track != null) {
                track.recordEmittedFrame(generation, frameRms, nowMs);
            }
        }

        public void onPlaybackStop(UUID companionId, long generation, long nowMs) {
            if (companionId == null) {
                return;
            }
            CompanionEchoTrack track = tracks.get(companionId);
            if (track != null) {
                track.markStop(generation, nowMs);
            }
        }

        public void abortBeforeStart(UUID companionId, long generation) {
            if (companionId == null) {
                return;
            }
            CompanionEchoTrack track = tracks.get(companionId);
            if (track != null) {
                track.abortBeforeStart(generation);
            }
        }

        public void clear() {
            for (CompanionEchoTrack track : tracks.values()) {
                track.reset();
            }
            tracks.clear();
            activePlayingCount.set(0);
            latestPlaybackActivityMs = 0L;
        }

        public Decision evaluateForCompanion(
                UUID speakerUuid,
                UUID companionId,
                double micRms,
                double onsetThreshold,
                boolean bargeInAllowed,
                long bargeInGraceMs,
                long nowMs,
                SpeakerDoubleTalkState dtState
        ) {
            return evaluateForCompanion(
                    speakerUuid, companionId, micRms, onsetThreshold, bargeInAllowed,
                    bargeInGraceMs, nowMs, nowMs, dtState);
        }

        public Decision evaluateForCompanion(
                UUID speakerUuid,
                UUID companionId,
                double micRms,
                double onsetThreshold,
                boolean bargeInAllowed,
                long bargeInGraceMs,
                long nowMs,
                long frameKey,
                SpeakerDoubleTalkState dtState
        ) {
            if (speakerUuid == null || companionId == null) {
                return Decision.ALLOW;
            }
            if (speakerUuid.equals(companionId) || tracks.containsKey(speakerUuid)) {
                return Decision.SUPPRESS_SELF_SPEAKER;
            }
            CompanionEchoTrack track = tracks.get(companionId);
            if (track == null || !track.isActiveOrInTail(nowMs, echoTailSuppressionMs)) {
                return Decision.ALLOW;
            }

            double safeMicRms = Double.isFinite(micRms) && micRms > 0.0 ? micRms : 0.0;
            double safeOnset = Double.isFinite(onsetThreshold) && onsetThreshold > 0.0 ? onsetThreshold : 0.0;
            boolean isPlaying = track.isPlaying();
            long startedAt = track.startedAtMs();
            long endedAt = track.endedAtMs();
            double recentTtsPeak = track.recentPeakRms(nowMs, ECHO_WINDOW_MS);

            if (isPlaying) {
                if (!bargeInAllowed) {
                    return Decision.SUPPRESS_BARGE_IN_DISABLED;
                }
                if (bargeInGraceMs > 0L && startedAt > 0L && (nowMs - startedAt) < bargeInGraceMs) {
                    if (dtState != null) {
                        dtState.recordWeakFrame(frameKey);
                    }
                    return Decision.SUPPRESS_GRACE_WINDOW;
                }
                double echoCeiling = computeActiveEchoCeiling(recentTtsPeak, safeOnset);
                if (allowByDoubleTalk(safeMicRms, safeOnset, echoCeiling, DOUBLE_TALK_CONFIRM_FRAMES,
                        startedAt, nowMs, frameKey, dtState)) {
                    return Decision.ALLOW;
                }
                return Decision.SUPPRESS_ACTIVE_ECHO;
            }

            // Post-playback decaying acoustic echo tail window.
            if (recentTtsPeak < ACTIVE_TTS_RMS_FLOOR) {
                return Decision.ALLOW;
            }
            long elapsedTail = Math.max(0L, nowMs - endedAt);
            double tailCeiling = computeTailEchoCeiling(recentTtsPeak, safeOnset, elapsedTail, echoTailSuppressionMs);
            if (allowByDoubleTalk(safeMicRms, safeOnset, tailCeiling, TAIL_BREAKTHROUGH_FRAMES,
                    startedAt, nowMs, frameKey, dtState)) {
                return Decision.ALLOW;
            }
            return Decision.SUPPRESS_POST_TAIL_ECHO;
        }

        /**
         * Guards silent nearby companions against picking up speaker-to-mic bleed from another
         * companion currently playing TTS (or in its echo tail) within earshot of the player.
         */
        public boolean isSuppressedByCrossCompanionEcho(
                double micRms,
                double onsetThreshold,
                double otherCompanionPeakTtsRms,
                boolean tailOnly,
                long nowMs,
                long frameKey,
                SpeakerDoubleTalkState dtState
        ) {
            if (!Double.isFinite(otherCompanionPeakTtsRms) || otherCompanionPeakTtsRms < ACTIVE_TTS_RMS_FLOOR) {
                return false;
            }
            double safeMicRms = Double.isFinite(micRms) && micRms > 0.0 ? micRms : 0.0;
            double safeOnset = Double.isFinite(onsetThreshold) && onsetThreshold > 0.0 ? onsetThreshold : 0.0;
            double ceiling = tailOnly
                    ? Math.max(Math.max(safeOnset * 1.4, 550.0), otherCompanionPeakTtsRms * (ECHO_COUPLING_RATIO * 0.65))
                    : computeActiveEchoCeiling(otherCompanionPeakTtsRms, safeOnset);
            int confirmFrames = tailOnly ? TAIL_BREAKTHROUGH_FRAMES : DOUBLE_TALK_CONFIRM_FRAMES;
            return !allowByDoubleTalk(safeMicRms, safeOnset, ceiling, confirmFrames, 0L, nowMs, frameKey, dtState);
        }

        public static double computeActiveEchoCeiling(double recentTtsPeakRms, double onsetThreshold) {
            if (recentTtsPeakRms >= ACTIVE_TTS_RMS_FLOOR) {
                return Math.max(
                        DOUBLE_TALK_MIN_RMS,
                        Math.max(onsetThreshold * DOUBLE_TALK_ONSET_MULTIPLIER, recentTtsPeakRms * ECHO_COUPLING_RATIO));
            }
            return Math.max(SILENT_PAUSE_MIN_RMS, onsetThreshold * 1.5);
        }

        public static double computeTailEchoCeiling(
                double recentTtsPeakRms,
                double onsetThreshold,
                long elapsedTailMs,
                long tailDurationMs
        ) {
            if (elapsedTailMs < HARD_TAIL_MUTE_MS) {
                return computeActiveEchoCeiling(recentTtsPeakRms, onsetThreshold);
            }
            long decaySpan = Math.max(1L, tailDurationMs - HARD_TAIL_MUTE_MS);
            double progress = Math.min(1.0, (double) (elapsedTailMs - HARD_TAIL_MUTE_MS) / (double) decaySpan);
            double decayFactor = 1.0 - 0.65 * progress;
            double floor = Math.max(onsetThreshold * 1.4, 550.0);
            return Math.max(floor, recentTtsPeakRms * ECHO_COUPLING_RATIO * decayFactor);
        }

        private static boolean allowByDoubleTalk(
                double micRms,
                double onsetThreshold,
                double ceiling,
                int confirmFrames,
                long minConfirmedAtMs,
                long nowMs,
                long frameKey,
                SpeakerDoubleTalkState dtState
        ) {
            if (dtState == null) {
                return micRms >= ceiling;
            }
            if (nowMs <= dtState.confirmedUntilMs
                    && dtState.confirmedAtMs >= minConfirmedAtMs
                    && micRms >= Math.max(onsetThreshold, DOUBLE_TALK_MIN_RMS * 0.7)) {
                dtState.confirmedUntilMs = nowMs + DOUBLE_TALK_HANGOVER_MS;
                dtState.lastRecordedFrameKey = frameKey;
                return true;
            }
            if (micRms >= ceiling) {
                return dtState.recordStrongFrame(frameKey, nowMs, confirmFrames, DOUBLE_TALK_HANGOVER_MS);
            }
            dtState.recordWeakFrame(frameKey);
            return false;
        }

        void touchActivity(long nowMs) {
            long prev = this.latestPlaybackActivityMs;
            if (nowMs > prev) {
                this.latestPlaybackActivityMs = nowMs;
            }
        }

        /**
         * Per-speaker zero-GC double-talk confirmation state.
         */
        public static final class SpeakerDoubleTalkState {
            int consecutiveStrongFrames;
            long confirmedAtMs;
            long confirmedUntilMs;
            long lastRecordedFrameKey = Long.MIN_VALUE;

            boolean recordStrongFrame(long frameKey, long nowMs, int confirmFrames, long hangoverMs) {
                if (frameKey != lastRecordedFrameKey) {
                    lastRecordedFrameKey = frameKey;
                    consecutiveStrongFrames++;
                }
                if (consecutiveStrongFrames >= confirmFrames) {
                    if (confirmedAtMs == 0L || nowMs > confirmedUntilMs) {
                        confirmedAtMs = nowMs;
                    }
                    confirmedUntilMs = nowMs + hangoverMs;
                    return true;
                }
                return false;
            }

            void recordWeakFrame(long frameKey) {
                if (frameKey != lastRecordedFrameKey) {
                    lastRecordedFrameKey = frameKey;
                    consecutiveStrongFrames = 0;
                }
            }

            public void reset() {
                consecutiveStrongFrames = 0;
                confirmedAtMs = 0L;
                confirmedUntilMs = 0L;
                lastRecordedFrameKey = Long.MIN_VALUE;
            }

            public int consecutiveStrongFrames() {
                return consecutiveStrongFrames;
            }
        }

        /**
         * Per-companion pre-allocated 32-frame circular playback RMS telemetry ring.
         */
        public static final class CompanionEchoTrack {
            private final EchoSuppressionGuard owner;
            private final long[] frameTimesMs = new long[HISTORY_RING_SIZE];
            private final double[] frameRms = new double[HISTORY_RING_SIZE];
            private int writeCursor;
            private volatile boolean playing;
            private volatile long generation;
            private volatile long startedAtMs;
            private volatile long endedAtMs;

            CompanionEchoTrack(EchoSuppressionGuard owner) {
                this.owner = owner;
            }

            synchronized void markStart(long gen, long nowMs) {
                boolean wasPlaying = this.playing;
                this.generation = gen;
                this.playing = true;
                this.startedAtMs = nowMs;
                this.endedAtMs = 0L;
                this.writeCursor = 0;
                Arrays.fill(frameTimesMs, 0L);
                Arrays.fill(frameRms, 0.0);
                if (!wasPlaying) {
                    owner.activePlayingCount.incrementAndGet();
                }
                owner.touchActivity(nowMs);
            }

            public synchronized void recordEmittedFrame(long gen, double rms, long nowMs) {
                if (!this.playing || this.generation != gen) {
                    return;
                }
                double safeRms = Double.isFinite(rms) && rms > 0.0 ? rms : 0.0;
                frameTimesMs[writeCursor] = nowMs;
                frameRms[writeCursor] = safeRms;
                writeCursor = (writeCursor + 1) & HISTORY_RING_MASK;
                owner.touchActivity(nowMs);
            }

            synchronized void markStop(long gen, long nowMs) {
                if (this.generation != gen) {
                    return;
                }
                if (this.playing) {
                    this.playing = false;
                    this.endedAtMs = nowMs;
                    owner.activePlayingCount.decrementAndGet();
                    owner.touchActivity(nowMs);
                }
            }

            synchronized void abortBeforeStart(long gen) {
                if (this.generation != gen) {
                    return;
                }
                if (this.playing) {
                    this.playing = false;
                    owner.activePlayingCount.decrementAndGet();
                }
                this.startedAtMs = 0L;
                this.endedAtMs = 0L;
            }

            synchronized void reset() {
                if (this.playing) {
                    this.playing = false;
                    owner.activePlayingCount.decrementAndGet();
                }
                this.generation = 0L;
                this.startedAtMs = 0L;
                this.endedAtMs = 0L;
                this.writeCursor = 0;
                Arrays.fill(frameTimesMs, 0L);
                Arrays.fill(frameRms, 0.0);
            }

            public boolean isPlaying() {
                return playing;
            }

            public long startedAtMs() {
                return startedAtMs;
            }

            public long endedAtMs() {
                return endedAtMs;
            }

            public boolean isActiveOrInTail(long nowMs, long tailMs) {
                if (playing) {
                    return true;
                }
                long ended = endedAtMs;
                return ended > 0L && (nowMs - ended) < tailMs;
            }

            public synchronized double recentPeakRms(long nowMs, long windowMs) {
                double peak = 0.0;
                for (int i = 0; i < HISTORY_RING_SIZE; i++) {
                    long ts = frameTimesMs[i];
                    if (ts > 0L && (nowMs - ts) <= windowMs && ts <= nowMs + 100L) {
                        double r = frameRms[i];
                        if (r > peak) {
                            peak = r;
                        }
                    }
                }
                return peak;
            }
        }
    }
}
