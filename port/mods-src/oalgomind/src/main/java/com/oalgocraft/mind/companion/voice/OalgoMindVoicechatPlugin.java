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
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Optional Simple Voice Chat (2.6.27+) integration plugin.
 *
 * <p>All {@code de.maxhenkel.voicechat.*} references in OalgoMind are strictly isolated
 * inside this class so the mod boots and passes tests cleanly when Simple Voice Chat
 * is not installed.</p>
 */
@ForgeVoicechatPlugin
public final class OalgoMindVoicechatPlugin implements VoicechatPlugin {
    private static final int HEARING_PULSE_TICKS = 15;
    private static final long HEARING_PULSE_THROTTLE_MS = 250L;
    private static final long FLUSH_INTERVAL_MS = 250L;

    private final Map<UUID, OpusDecoder> decoders = new ConcurrentHashMap<>();
    private final Map<UUID, EntityAudioChannel> channels = new ConcurrentHashMap<>();
    private final Map<UUID, ActivePlayback> activePlaybacks = new ConcurrentHashMap<>();
    private final Map<UUID, Long> speakingGeneration = new ConcurrentHashMap<>();
    private final Map<UUID, Long> lastHearingPulseMs = new ConcurrentHashMap<>();
    private final AtomicLong generationSeq = new AtomicLong(0L);

    private volatile VoicechatServerApi serverApi;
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

        try {
            String safeCategory = VoicePlaybackGuard.sanitizeVolumeCategory(CompanionVoiceManager.VOLUME_CATEGORY_ID);
            if (safeCategory != null) {
                VolumeCategory category = api.volumeCategoryBuilder()
                        .setId(safeCategory)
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

        for (Map.Entry<UUID, OpusDecoder> entry : decoders.entrySet()) {
            closeDecoderSafely(entry.getValue());
        }
        decoders.clear();
        channels.clear();
        lastHearingPulseMs.clear();
        speakingGeneration.clear();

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
            if (!(vcPlayer.getPlayer() instanceof ServerPlayer mcPlayer)) {
                return;
            }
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
                manager.getUtteranceBuffer().flushPlayer(speakerUuid, nowMs).ifPresent(manager::recordUtterance);
                OpusDecoder existing = decoders.get(speakerUuid);
                if (existing != null) {
                    synchronized (existing) {
                        if (!existing.isClosed()) {
                            existing.resetState();
                        }
                    }
                }
                return;
            }

            ServerLevel level = mcPlayer.level();
            List<OalgoCompanionEntity> listeners = resolveListeningCompanions(api, manager, sender, mcPlayer, level);
            if (listeners.isEmpty()) {
                return;
            }

            OpusDecoder decoder = decoders.computeIfAbsent(speakerUuid, id -> api.createDecoder());
            short[] pcm48k;
            synchronized (decoder) {
                if (decoder.isClosed()) {
                    decoder = api.createDecoder();
                    decoders.put(speakerUuid, decoder);
                }
                pcm48k = decoder.decode(opusData);
            }
            if (pcm48k == null || pcm48k.length == 0) {
                return;
            }

            List<UUID> companionIds = new ArrayList<>(listeners.size());
            for (OalgoCompanionEntity companion : listeners) {
                companionIds.add(companion.getUUID());
            }

            VoiceUtteranceBuffer buffer = manager.getUtteranceBuffer();
            double rms = PcmWavCodec.computeRms(pcm48k);
            if (rms >= buffer.getOnsetThreshold(speakerUuid)) {
                pulseHearingCompanions(level.getServer(), listeners, nowMs);
            }

            String speakerName = mcPlayer.getName().getString();
            buffer.pushFrame(speakerUuid, speakerName, pcm48k, packet.isWhispering(), companionIds, nowMs)
                    .ifPresent(manager::recordUtterance);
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
        manager.getUtteranceBuffer()
                .flushPlayer(playerUuid, System.currentTimeMillis())
                .ifPresent(manager::recordUtterance);
        manager.getUtteranceBuffer().removePlayer(playerUuid);
        OpusDecoder decoder = decoders.remove(playerUuid);
        closeDecoderSafely(decoder);

        VoicechatServerApi api = this.serverApi;
        double dist = manager.getVoiceDistance();
        for (Map.Entry<UUID, ActivePlayback> entry : new ArrayList<>(activePlaybacks.entrySet())) {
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

    private List<OalgoCompanionEntity> resolveListeningCompanions(
            VoicechatServerApi api,
            CompanionVoiceManager manager,
            VoicechatConnection sender,
            ServerPlayer speaker,
            ServerLevel level
    ) {
        if (!CompanionManager.isAuthorizedForAi(speaker)) {
            return List.of();
        }
        CompanionManager companionManager = CompanionManager.findManager(level.getServer()).orElse(null);
        if (companionManager == null) {
            return List.of();
        }
        Map<UUID, OalgoCompanionEntity> targets = new LinkedHashMap<>();

        List<OalgoCompanionEntity> nearby = companionManager.findInVoiceRange(
                level, speaker.position(), manager.getHearingRadius());
        for (OalgoCompanionEntity companion : nearby) {
            if (isEligibleListener(companion)) {
                targets.put(companion.getUUID(), companion);
            }
        }

        if (manager.isAllowGroupChat() && sender.isInGroup()) {
            Group senderGroup = sender.getGroup();
            if (senderGroup != null) {
                UUID senderGroupId = senderGroup.getId();
                for (OalgoCompanionEntity companion : companionManager.allActive()) {
                    if (targets.containsKey(companion.getUUID()) || !isEligibleListener(companion)) {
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
                            targets.put(companion.getUUID(), companion);
                        }
                    }
                }
            }
        }
        return targets.isEmpty() ? List.of() : new ArrayList<>(targets.values());
    }

    private static boolean isEligibleListener(OalgoCompanionEntity companion) {
        return companion != null
                && companion.isAlive()
                && !companion.isRemoved()
                && companion.getProfile().voiceEnabled();
    }

    private void pulseHearingCompanions(MinecraftServer server, List<OalgoCompanionEntity> listeners, long nowMs) {
        List<OalgoCompanionEntity> toPulse = null;
        for (OalgoCompanionEntity companion : listeners) {
            UUID id = companion.getUUID();
            Long prev = lastHearingPulseMs.get(id);
            if (prev == null || nowMs - prev >= HEARING_PULSE_THROTTLE_MS) {
                lastHearingPulseMs.put(id, nowMs);
                if (toPulse == null) {
                    toPulse = new ArrayList<>(listeners.size());
                }
                toPulse.add(companion);
            }
        }
        if (toPulse == null || server == null) {
            return;
        }
        final List<OalgoCompanionEntity> pulseBatch = toPulse;
        server.execute(() -> {
            for (OalgoCompanionEntity companion : pulseBatch) {
                if (companion.isAlive() && !companion.isRemoved()) {
                    companion.pulseVoiceHearing(HEARING_PULSE_TICKS);
                }
            }
        });
    }

    private void refreshChannelDistances() {
        float distance = (float) CompanionVoiceManager.getInstance().getVoiceDistance();
        for (EntityAudioChannel channel : channels.values()) {
            try {
                if (!channel.isClosed()) {
                    channel.setDistance(distance);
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
        for (UUID companionId : new ArrayList<>(activePlaybacks.keySet())) {
            stopCompanionPlayback(companionId, null);
        }
        VoicechatServerApi api = this.serverApi;
        if (api == null) {
            return;
        }
        double dist = CompanionVoiceManager.getInstance().getVoiceDistance();
        for (Map.Entry<UUID, EntityAudioChannel> entry : channels.entrySet()) {
            EntityAudioChannel channel = entry.getValue();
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
        speakingGeneration.put(companionId, nextGen);

        OalgoCompanionEntity companion;
        if (removed != null) {
            companion = removed.companion();
            removed.abortSignal().set(true);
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
        EntityAudioChannel channel = channels.get(companionId);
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

    private static boolean hasConnectedListenerInRange(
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
            Collection<de.maxhenkel.voicechat.api.ServerPlayer> listeners = api.getPlayersInRange(
                    api.fromServerLevel(serverLevel),
                    vcPos,
                    effectiveRange,
                    vcPlayer -> isEligibleListener(api, vcPlayer, excludedPlayerUuid));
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
                    Long current = speakingGeneration.get(companionId);
                    if (current != null && current == gen) {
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

            String safeCategory = VoicePlaybackGuard.sanitizeVolumeCategory(CompanionVoiceManager.VOLUME_CATEGORY_ID);
            EntityAudioChannel channel = channels.compute(companionId, (id, existing) -> {
                de.maxhenkel.voicechat.api.Entity vcEntity = api.fromEntity(companion);
                float dist = (float) voiceDist;
                EntityAudioChannel resolved = (existing == null || existing.isClosed())
                        ? api.createEntityAudioChannel(UUID.randomUUID(), vcEntity)
                        : existing;
                if (resolved == null) {
                    return null;
                }
                if (resolved == existing) {
                    resolved.updateEntity(vcEntity);
                }
                if (safeCategory != null) {
                    resolved.setCategory(safeCategory);
                }
                resolved.setDistance(dist);
                resolved.setFilter(vcPlayer -> isEligibleListener(api, vcPlayer, null));
                return resolved;
            });
            if (channel == null) {
                return false;
            }

            AtomicBoolean abortSignal = new AtomicBoolean(false);
            VoicePlaybackGuard.GatedPcmFrameSupplier frameSupplier = VoicePlaybackGuard.createFrameSupplier(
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
                    VoicePlaybackGuard.DEFAULT_LISTENER_CHECK_INTERVAL_FRAMES);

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

            long gen = generationSeq.incrementAndGet();
            speakingGeneration.put(companionId, gen);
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
                boolean isCurrent = activePlaybacks.remove(companionId, entry);
                if (isCurrent) {
                    scheduleSpeakingState(companion, companionId, gen, false);
                }
                if (onFinish != null) {
                    onFinish.run();
                }
            });

            try {
                if (onStart != null) {
                    onStart.run();
                }
                scheduleSpeakingState(companion, companionId, gen, true);
                player.startPlaying();
                return true;
            } catch (Exception e) {
                activePlaybacks.remove(companionId, entry);
                abortSignal.set(true);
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
}
