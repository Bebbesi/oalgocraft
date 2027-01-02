package com.oalgocraft.mind.companion.net;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.oalgocraft.mind.companion.client.CompanionClientBridge;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.net.CompanionNetworking.ClientRosterApplyResult;
import com.oalgocraft.mind.companion.net.CompanionNetworking.CompanionSyncState;
import com.oalgocraft.mind.companion.net.CompanionNetworking.RosterDeltaPacket;
import com.oalgocraft.mind.companion.net.CompanionPayloads.CompanionActionC2SPayload;
import com.oalgocraft.mind.companion.net.CompanionPayloads.CompanionEventS2CPayload;
import com.oalgocraft.mind.companion.net.CompanionPayloads.CompanionResponseS2CPayload;
import com.oalgocraft.mind.companion.net.CompanionPayloads.CompanionRosterS2CPayload;
import com.oalgocraft.mind.companion.net.CompanionPayloads.CompanionVoiceChunkC2SPayload;
import com.oalgocraft.mind.companion.net.CompanionPayloads.CompanionVoiceUtteranceS2CPayload;
import com.oalgocraft.mind.companion.net.CompanionPayloads.FbxCatalogSyncPayload;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.DecodedChunkHeader;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovCaptureRequestPayload;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovFrameChunkPayload;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovStreamConfigPayload;
import com.oalgocraft.mind.companion.voice.CompanionVoiceManager;
import com.oalgocraft.mind.companion.voice.VoiceUtteranceBuffer;
import io.netty.buffer.ByteBufUtil;
import io.netty.buffer.Unpooled;
import io.netty.handler.codec.DecoderException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import net.minecraft.core.RegistryAccess;
import net.minecraft.network.RegistryFriendlyByteBuf;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java verification suite for Wave 13 Track 2 network sync optimizations:
 * delta-only roster state sync (skipping unchanged mood/task/expression/gaze fields),
 * bounded POV/voice chunk buffer pooling, zero-redundant-copy wire codecs, and full
 * payload ID + wire compatibility.
 */
class CompanionNetSyncOptTest {

    private static final String VOICE_BASE_JSON =
            "{\"ok\":true,\"available\":true,\"hearingEnabled\":true,\"mutedByMe\":false,\"anyoneSpeaking\":false}";
    private static final String VOICE_CHANGED_JSON =
            "{\"ok\":true,\"available\":true,\"hearingEnabled\":true,\"mutedByMe\":true,\"anyoneSpeaking\":true}";

    private static RegistryFriendlyByteBuf newBuf() {
        return new RegistryFriendlyByteBuf(Unpooled.buffer(), RegistryAccess.EMPTY);
    }

    private static CompanionSyncState sampleCompanion(String uuid, String name) {
        return new CompanionSyncState(
                uuid,
                name,
                "assistant",
                "kaira",
                true,
                "hybrid",
                "Idle",
                "",
                "neutral",
                200.0f,
                200.0f,
                20,
                3.4,
                10.25,
                64.0,
                -22.5,
                45.0f,
                -5.0f,
                "minecraft:overworld",
                false,
                true,
                "Ciao! \"Pronta\" \\\nLinea 2",
                "OwnerOne",
                "AzyModel",
                "sit_floor",
                "{\"Outfit/Jacket\":1.0}",
                CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON,
                "{\"blend_smile\":0.4}",
                "{\"animId\":\"idle_breathe\",\"speed\":1.0}",
                12.5f,
                -3.0f,
                "PLAYER",
                CompanionProfile.DEFAULT_VOICE_PROFILE_JSON
        );
    }

    @BeforeEach
    void setUp() {
        CompanionNetworking.cleanupServer();
        CompanionNetworking.cleanupClient();
        CompanionClientBridge.reset();
        CompanionPovPayloads.resetBufferPoolStatsForTest();
        CompanionVoiceManager.getInstance().clearSessionState();
    }

    @AfterEach
    void tearDown() {
        CompanionNetworking.cleanupServer();
        CompanionNetworking.cleanupClient();
        CompanionClientBridge.reset();
        CompanionPovPayloads.resetBufferPoolStatsForTest();
        CompanionVoiceManager.getInstance().clearSessionState();
    }

    // -------------------------------------------------------------------------
    // 1. Delta-only state sync packets (mood / task / expression / gaze)
    // -------------------------------------------------------------------------

    @Test
    void deltaSyncSkipsUnchangedBroadcastsAndEmitsOnlyChangedMoodTaskExpressionGazeFields() {
        UUID player = UUID.randomUUID();
        String compUuid = "11111111-2222-3333-4444-555555555555";
        CompanionSyncState base = sampleCompanion(compUuid, "Azy");

        // 1. Initial sync -> full array baseline + voice status.
        RosterDeltaPacket first = CompanionNetworking.computePlayerSyncDelta(
                player, List.of(base), VOICE_BASE_JSON, false);
        Assertions.assertTrue(first.hasChanges());
        Assertions.assertTrue(first.fullSync());
        Assertions.assertTrue(first.rosterJson().startsWith("["));
        Assertions.assertEquals(VOICE_BASE_JSON, first.voiceStatusJson());

        ClientRosterApplyResult clientInit = CompanionNetworking.applyClientRosterSync(
                first.rosterJson(), first.voiceStatusJson());
        Assertions.assertFalse(clientInit.wasDelta());
        Assertions.assertFalse(clientInit.needsFullRefresh());
        CompanionClientBridge.updateFromJson(clientInit.mergedRosterJson(), clientInit.voiceStatusJson());
        Assertions.assertEquals(1, CompanionClientBridge.getRoster().size());
        CompanionRosterEntry initEntry = CompanionClientBridge.getRoster().getFirst();
        Assertions.assertEquals("Azy", initEntry.name());
        Assertions.assertEquals("Idle", initEntry.statusText());
        Assertions.assertEquals("", initEntry.activeTask());
        Assertions.assertEquals("Ciao! \"Pronta\" \\\nLinea 2", initEntry.lastMessage());
        Assertions.assertEquals("{\"Outfit/Jacket\":1.0}", initEntry.fbxMenuJson());

        // 2. Identical state (including sub-quantization noise & -0.0f sign) -> SKIPPED completely!
        CompanionSyncState noisySame = new CompanionSyncState(
                compUuid, "Azy", "assistant", "kaira", true, "hybrid",
                "Idle", "", "neutral",
                200.01f, 200.0f, 20, 3.41, 10.251, 64.001, -22.501, 45.01f, -5.01f,
                "minecraft:overworld", false, true, "Ciao! \"Pronta\" \\\nLinea 2", "OwnerOne",
                "AzyModel", "sit_floor", "{\"Outfit/Jacket\":1.0}",
                CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON,
                "{\"blend_smile\":0.4}", "{\"animId\":\"idle_breathe\",\"speed\":1.0}",
                12.51f, -3.01f, "PLAYER", CompanionProfile.DEFAULT_VOICE_PROFILE_JSON
        );
        RosterDeltaPacket unchanged = CompanionNetworking.computePlayerSyncDelta(
                player, List.of(noisySame), VOICE_BASE_JSON, false);
        Assertions.assertFalse(unchanged.hasChanges());
        Assertions.assertEquals("", unchanged.rosterJson());
        Assertions.assertEquals("", unchanged.voiceStatusJson());

        // 3. Mood & statusText change ONLY -> task, expression, gaze, avatar, voice MUST be omitted!
        CompanionSyncState moodChanged = new CompanionSyncState(
                base.uuid(), base.name(), base.role(), base.skinId(), base.slim(), base.aiMode(),
                "Defending owner", base.activeTask(), "combat",
                base.health(), base.maxHealth(), base.foodLevel(), base.distance(),
                base.x(), base.y(), base.z(), base.yaw(), base.pitch(), base.dimension(),
                base.speaking(), base.voiceHearing(), base.lastMessage(), base.ownerName(),
                base.fbxModel(), base.fbxPose(), base.fbxMenuJson(), base.fbxGoGoLocoJson(),
                base.expressionWeightsJson(), base.animationJson(),
                base.gazeYaw(), base.gazePitch(), base.gazePriority(), base.voiceProfileJson()
        );
        RosterDeltaPacket moodDelta = CompanionNetworking.computePlayerSyncDelta(
                player, List.of(moodChanged), VOICE_BASE_JSON, false);
        Assertions.assertTrue(moodDelta.hasChanges());
        Assertions.assertFalse(moodDelta.fullSync());
        Assertions.assertEquals("", moodDelta.voiceStatusJson(), "Unchanged voice JSON must be omitted");

        JsonObject moodEnv = JsonParser.parseString(moodDelta.rosterJson()).getAsJsonObject();
        Assertions.assertTrue(moodEnv.get("delta").getAsBoolean());
        JsonObject moodUpd = moodEnv.getAsJsonArray("updates").get(0).getAsJsonObject();
        Assertions.assertEquals(3, moodUpd.size(), "Delta should contain ONLY uuid + statusText + mood: " + moodUpd);
        Assertions.assertEquals("Defending owner", moodUpd.get("statusText").getAsString());
        Assertions.assertEquals("combat", moodUpd.get("mood").getAsString());
        Assertions.assertFalse(moodUpd.has("activeTask"));
        Assertions.assertFalse(moodUpd.has("expressionWeightsJson"));
        Assertions.assertFalse(moodUpd.has("gazeYaw"));
        Assertions.assertFalse(moodUpd.has("fbxMenuJson"));
        Assertions.assertTrue(moodDelta.rosterJson().length() < first.rosterJson().length() / 4,
                "Delta payload should be dramatically smaller than full snapshot");

        // Apply on client -> all unchanged fields remain 100% preserved!
        ClientRosterApplyResult moodApplied = CompanionNetworking.applyClientRosterSync(
                moodDelta.rosterJson(), moodDelta.voiceStatusJson());
        Assertions.assertTrue(moodApplied.wasDelta());
        Assertions.assertFalse(moodApplied.needsFullRefresh());
        CompanionClientBridge.updateFromJson(moodApplied.mergedRosterJson(), moodApplied.voiceStatusJson());
        CompanionRosterEntry afterMood = CompanionClientBridge.getRoster().getFirst();
        Assertions.assertEquals("Defending owner", afterMood.statusText());
        Assertions.assertEquals("Azy", afterMood.name());
        Assertions.assertEquals("sit_floor", afterMood.fbxPose());
        Assertions.assertEquals("{\"Outfit/Jacket\":1.0}", afterMood.fbxMenuJson());

        // 4. Task change ONLY -> mood, expression, gaze omitted!
        CompanionSyncState taskChanged = new CompanionSyncState(
                moodChanged.uuid(), moodChanged.name(), moodChanged.role(), moodChanged.skinId(),
                moodChanged.slim(), moodChanged.aiMode(), moodChanged.statusText(), "mining_iron",
                moodChanged.mood(), moodChanged.health(), moodChanged.maxHealth(), moodChanged.foodLevel(),
                moodChanged.distance(), moodChanged.x(), moodChanged.y(), moodChanged.z(),
                moodChanged.yaw(), moodChanged.pitch(), moodChanged.dimension(), moodChanged.speaking(),
                moodChanged.voiceHearing(), moodChanged.lastMessage(), moodChanged.ownerName(),
                moodChanged.fbxModel(), moodChanged.fbxPose(), moodChanged.fbxMenuJson(),
                moodChanged.fbxGoGoLocoJson(), moodChanged.expressionWeightsJson(),
                moodChanged.animationJson(), moodChanged.gazeYaw(), moodChanged.gazePitch(),
                moodChanged.gazePriority(), moodChanged.voiceProfileJson()
        );
        RosterDeltaPacket taskDelta = CompanionNetworking.computePlayerSyncDelta(
                player, List.of(taskChanged), VOICE_BASE_JSON, false);
        JsonObject taskUpd = JsonParser.parseString(taskDelta.rosterJson()).getAsJsonObject()
                .getAsJsonArray("updates").get(0).getAsJsonObject();
        Assertions.assertEquals(2, taskUpd.size(), "Delta should contain ONLY uuid + activeTask: " + taskUpd);
        Assertions.assertEquals("mining_iron", taskUpd.get("activeTask").getAsString());
        Assertions.assertFalse(taskUpd.has("mood"));
        Assertions.assertFalse(taskUpd.has("expressionWeightsJson"));
        Assertions.assertFalse(taskUpd.has("gazeYaw"));

        ClientRosterApplyResult taskApplied = CompanionNetworking.applyClientRosterSync(
                taskDelta.rosterJson(), taskDelta.voiceStatusJson());
        CompanionClientBridge.updateFromJson(taskApplied.mergedRosterJson(), taskApplied.voiceStatusJson());
        Assertions.assertEquals("mining_iron", CompanionClientBridge.getRoster().getFirst().activeTask());
        Assertions.assertEquals("Defending owner", CompanionClientBridge.getRoster().getFirst().statusText());

        // 5. Expression change ONLY -> mood, task, gaze omitted!
        CompanionSyncState exprChanged = new CompanionSyncState(
                taskChanged.uuid(), taskChanged.name(), taskChanged.role(), taskChanged.skinId(),
                taskChanged.slim(), taskChanged.aiMode(), taskChanged.statusText(), taskChanged.activeTask(),
                taskChanged.mood(), taskChanged.health(), taskChanged.maxHealth(), taskChanged.foodLevel(),
                taskChanged.distance(), taskChanged.x(), taskChanged.y(), taskChanged.z(),
                taskChanged.yaw(), taskChanged.pitch(), taskChanged.dimension(), taskChanged.speaking(),
                taskChanged.voiceHearing(), taskChanged.lastMessage(), taskChanged.ownerName(),
                taskChanged.fbxModel(), taskChanged.fbxPose(), taskChanged.fbxMenuJson(),
                taskChanged.fbxGoGoLocoJson(), "{\"blend_happy\":0.95}",
                taskChanged.animationJson(), taskChanged.gazeYaw(), taskChanged.gazePitch(),
                taskChanged.gazePriority(), taskChanged.voiceProfileJson()
        );
        RosterDeltaPacket exprDelta = CompanionNetworking.computePlayerSyncDelta(
                player, List.of(exprChanged), VOICE_BASE_JSON, false);
        JsonObject exprUpd = JsonParser.parseString(exprDelta.rosterJson()).getAsJsonObject()
                .getAsJsonArray("updates").get(0).getAsJsonObject();
        Assertions.assertEquals(2, exprUpd.size(), "Delta should contain ONLY uuid + expressionWeightsJson: " + exprUpd);
        Assertions.assertEquals("{\"blend_happy\":0.95}", exprUpd.get("expressionWeightsJson").getAsString());
        Assertions.assertFalse(exprUpd.has("mood"));
        Assertions.assertFalse(exprUpd.has("activeTask"));
        Assertions.assertFalse(exprUpd.has("gazeYaw"));

        // 6. Gaze change ONLY -> mood, task, expression omitted!
        CompanionSyncState gazeChanged = new CompanionSyncState(
                exprChanged.uuid(), exprChanged.name(), exprChanged.role(), exprChanged.skinId(),
                exprChanged.slim(), exprChanged.aiMode(), exprChanged.statusText(), exprChanged.activeTask(),
                exprChanged.mood(), exprChanged.health(), exprChanged.maxHealth(), exprChanged.foodLevel(),
                exprChanged.distance(), exprChanged.x(), exprChanged.y(), exprChanged.z(),
                exprChanged.yaw(), exprChanged.pitch(), exprChanged.dimension(), exprChanged.speaking(),
                exprChanged.voiceHearing(), exprChanged.lastMessage(), exprChanged.ownerName(),
                exprChanged.fbxModel(), exprChanged.fbxPose(), exprChanged.fbxMenuJson(),
                exprChanged.fbxGoGoLocoJson(), exprChanged.expressionWeightsJson(),
                exprChanged.animationJson(), -28.4f, 11.2f, "THREAT", exprChanged.voiceProfileJson()
        );
        RosterDeltaPacket gazeDelta = CompanionNetworking.computePlayerSyncDelta(
                player, List.of(gazeChanged), VOICE_BASE_JSON, false);
        JsonObject gazeUpd = JsonParser.parseString(gazeDelta.rosterJson()).getAsJsonObject()
                .getAsJsonArray("updates").get(0).getAsJsonObject();
        Assertions.assertEquals(4, gazeUpd.size(), "Delta should contain ONLY uuid + gaze fields: " + gazeUpd);
        Assertions.assertEquals(-28.4f, gazeUpd.get("gazeYaw").getAsFloat(), 1e-4f);
        Assertions.assertEquals(11.2f, gazeUpd.get("gazePitch").getAsFloat(), 1e-4f);
        Assertions.assertEquals("THREAT", gazeUpd.get("gazePriority").getAsString());
        Assertions.assertFalse(gazeUpd.has("mood"));
        Assertions.assertFalse(gazeUpd.has("activeTask"));
        Assertions.assertFalse(gazeUpd.has("expressionWeightsJson"));

        // 7. Voice-only change -> rosterJson MUST be empty!
        RosterDeltaPacket voiceOnly = CompanionNetworking.computePlayerSyncDelta(
                player, List.of(gazeChanged), VOICE_CHANGED_JSON, false);
        Assertions.assertTrue(voiceOnly.hasChanges());
        Assertions.assertEquals("", voiceOnly.rosterJson());
        Assertions.assertEquals(VOICE_CHANGED_JSON, voiceOnly.voiceStatusJson());
        ClientRosterApplyResult voiceApplied = CompanionNetworking.applyClientRosterSync(
                voiceOnly.rosterJson(), voiceOnly.voiceStatusJson());
        Assertions.assertEquals("", voiceApplied.mergedRosterJson());
        CompanionClientBridge.updateFromJson(voiceApplied.mergedRosterJson(), voiceApplied.voiceStatusJson());
        Assertions.assertTrue(CompanionClientBridge.getVoiceStatus().mutedByMe());
        Assertions.assertEquals(1, CompanionClientBridge.getRoster().size());
    }

    @Test
    void deltaSyncHandlesAddRemoveEmptyForceFullAndMissingClientBaseline() {
        UUID player = UUID.randomUUID();
        CompanionSyncState azy = sampleCompanion("11111111-1111-1111-1111-111111111111", "Azy");
        CompanionSyncState kaira = sampleCompanion("22222222-2222-2222-2222-222222222222", "Kaira");

        // Initial baseline with Azy
        RosterDeltaPacket init = CompanionNetworking.computePlayerSyncDelta(player, List.of(azy), VOICE_BASE_JSON, true);
        ClientRosterApplyResult c0 = CompanionNetworking.applyClientRosterSync(init.rosterJson(), init.voiceStatusJson());
        CompanionClientBridge.updateFromJson(c0.mergedRosterJson(), c0.voiceStatusJson());
        Assertions.assertEquals(1, CompanionClientBridge.getRoster().size());

        // Add Kaira while Azy is unchanged -> ONLY Kaira emitted with full=true!
        RosterDeltaPacket added = CompanionNetworking.computePlayerSyncDelta(player, List.of(azy, kaira), VOICE_BASE_JSON, false);
        JsonObject addEnv = JsonParser.parseString(added.rosterJson()).getAsJsonObject();
        JsonArray addUpds = addEnv.getAsJsonArray("updates");
        Assertions.assertEquals(1, addUpds.size());
        Assertions.assertEquals(kaira.uuid(), addUpds.get(0).getAsJsonObject().get("uuid").getAsString());
        Assertions.assertTrue(addUpds.get(0).getAsJsonObject().get("full").getAsBoolean());

        ClientRosterApplyResult c1 = CompanionNetworking.applyClientRosterSync(added.rosterJson(), added.voiceStatusJson());
        CompanionClientBridge.updateFromJson(c1.mergedRosterJson(), c1.voiceStatusJson());
        Assertions.assertEquals(2, CompanionClientBridge.getRoster().size());

        // Remove Azy while Kaira is unchanged -> ONLY removed=[azy.uuid] emitted!
        RosterDeltaPacket removed = CompanionNetworking.computePlayerSyncDelta(player, List.of(kaira), VOICE_BASE_JSON, false);
        JsonObject remEnv = JsonParser.parseString(removed.rosterJson()).getAsJsonObject();
        Assertions.assertEquals(1, remEnv.getAsJsonArray("removed").size());
        Assertions.assertEquals(azy.uuid(), remEnv.getAsJsonArray("removed").get(0).getAsString());
        Assertions.assertFalse(remEnv.has("updates"));

        ClientRosterApplyResult c2 = CompanionNetworking.applyClientRosterSync(removed.rosterJson(), removed.voiceStatusJson());
        CompanionClientBridge.updateFromJson(c2.mergedRosterJson(), c2.voiceStatusJson());
        Assertions.assertEquals(1, CompanionClientBridge.getRoster().size());
        Assertions.assertEquals("Kaira", CompanionClientBridge.getRoster().getFirst().name());

        // Remove last companion -> clean empty array "[]"
        RosterDeltaPacket cleared = CompanionNetworking.computePlayerSyncDelta(player, List.of(), VOICE_BASE_JSON, false);
        Assertions.assertEquals("[]", cleared.rosterJson());
        ClientRosterApplyResult c3 = CompanionNetworking.applyClientRosterSync(cleared.rosterJson(), cleared.voiceStatusJson());
        CompanionClientBridge.updateFromJson(c3.mergedRosterJson(), c3.voiceStatusJson());
        Assertions.assertTrue(CompanionClientBridge.getRoster().isEmpty());

        // Repeated empty list -> SKIPPED!
        RosterDeltaPacket stillEmpty = CompanionNetworking.computePlayerSyncDelta(player, List.of(), VOICE_BASE_JSON, false);
        Assertions.assertFalse(stillEmpty.hasChanges());

        // Client receiving an orphan delta without baseline requests self-healing full refresh
        CompanionNetworking.cleanupClient();
        ClientRosterApplyResult orphan = CompanionNetworking.applyClientRosterSync(
                "{\"delta\":true,\"updates\":[{\"uuid\":\"99999999-9999-9999-9999-999999999999\",\"statusText\":\"Hi\"}]}",
                ""
        );
        Assertions.assertTrue(orphan.wasDelta());
        Assertions.assertTrue(orphan.needsFullRefresh());
    }

    // -------------------------------------------------------------------------
    // 2. Pooled POV byte buffers & zero-redundant-copy wire parity
    // -------------------------------------------------------------------------

    @Test
    void povChunkAndFrameBufferPoolsReuseBoundedBuffersSafely() {
        Assertions.assertEquals(0, CompanionPovPayloads.pooledChunkBufferCount());
        Assertions.assertEquals(0, CompanionPovPayloads.chunkBufferPoolHits());

        byte[] first = CompanionPovPayloads.acquireChunkBuffer();
        Assertions.assertEquals(CompanionPovPayloads.MAX_CHUNK_BYTES, first.length);
        Assertions.assertEquals(1, CompanionPovPayloads.chunkBufferPoolMisses());

        CompanionPovPayloads.releaseChunkBuffer(first);
        Assertions.assertEquals(1, CompanionPovPayloads.pooledChunkBufferCount());

        byte[] reused = CompanionPovPayloads.acquireChunkBuffer();
        Assertions.assertSame(first, reused, "Pool must return exact recycled 32 KiB buffer instance");
        Assertions.assertEquals(1, CompanionPovPayloads.chunkBufferPoolHits());
        Assertions.assertEquals(0, CompanionPovPayloads.pooledChunkBufferCount());

        // Wrong-sized or null releases are safely ignored
        CompanionPovPayloads.releaseChunkBuffer(null);
        CompanionPovPayloads.releaseChunkBuffer(new byte[128]);
        Assertions.assertEquals(0, CompanionPovPayloads.pooledChunkBufferCount());

        // Cap enforcement: releasing more than MAX_POOLED_CHUNK_BUFFERS never overflows cap
        for (int i = 0; i < CompanionPovPayloads.MAX_POOLED_CHUNK_BUFFERS + 12; i++) {
            CompanionPovPayloads.releaseChunkBuffer(new byte[CompanionPovPayloads.MAX_CHUNK_BYTES]);
        }
        Assertions.assertEquals(CompanionPovPayloads.MAX_POOLED_CHUNK_BUFFERS,
                CompanionPovPayloads.pooledChunkBufferCount());

        // Frame scratch buffer bucket reuse & bounds
        byte[] f64 = CompanionPovPayloads.acquireFrameBuffer(50_000);
        Assertions.assertEquals(64 * 1024, f64.length);
        CompanionPovPayloads.releaseFrameBuffer(f64);
        byte[] f64Reused = CompanionPovPayloads.acquireFrameBuffer(40_000);
        Assertions.assertSame(f64, f64Reused);
        Assertions.assertEquals(1, CompanionPovPayloads.frameBufferPoolHits());

        Assertions.assertThrows(IllegalArgumentException.class, () -> CompanionPovPayloads.acquireFrameBuffer(0));
        Assertions.assertThrows(IllegalArgumentException.class,
                () -> CompanionPovPayloads.acquireFrameBuffer(CompanionPovPayloads.MAX_FRAME_BYTES + 1));

        CompanionPovPayloads.clearBufferPools();
        Assertions.assertEquals(0, CompanionPovPayloads.pooledChunkBufferCount());
        Assertions.assertEquals(0, CompanionPovPayloads.pooledFrameBufferCount());
    }

    @Test
    void povZeroCopySliceEncodeDecodeIntoPooledBufferAndReassembleMatchCodecBitForBit() {
        byte[] frame = new byte[CompanionPovPayloads.MAX_CHUNK_BYTES * 2 + 777];
        frame[0] = (byte) 0xFF;
        frame[1] = (byte) 0xD8;
        for (int i = 2; i < frame.length; i++) {
            frame[i] = (byte) ((i * 53 + 11) & 0xFF);
        }

        // Standard splitFrameToChunks + out-of-order reassembleChunks
        List<PovFrameChunkPayload> chunks = CompanionPovPayloads.splitFrameToChunks(
                "req-pool", "uuid-azy", 640, 360, "client_textured_dda", 17, -42.5f, 8.25f, frame);
        Assertions.assertEquals(3, chunks.size());

        List<PovFrameChunkPayload> shuffled = new ArrayList<>(chunks);
        Collections.reverse(shuffled);
        Assertions.assertArrayEquals(frame, CompanionPovPayloads.reassembleChunks(shuffled));

        // Pooled buffer split + direct slice encode MUST match PovFrameChunkPayload.CODEC bit-for-bit!
        byte[][] pooledBufs = new byte[CompanionPovPayloads.MAX_CHUNKS][];
        int[] pooledLens = new int[CompanionPovPayloads.MAX_CHUNKS];
        int count = CompanionPovPayloads.splitFrameIntoPooledBuffers(frame, pooledBufs, pooledLens);
        Assertions.assertEquals(3, count);

        byte[] decodeScratch = CompanionPovPayloads.acquireChunkBuffer();
        try {
            int reassembledOffset = 0;
            byte[] decodedFrame = new byte[frame.length];
            for (int i = 0; i < count; i++) {
                RegistryFriendlyByteBuf codecBuf = newBuf();
                RegistryFriendlyByteBuf directBuf = newBuf();
                try {
                    PovFrameChunkPayload.CODEC.encode(codecBuf, chunks.get(i));
                    CompanionPovPayloads.encodeFrameChunkSlice(
                            directBuf,
                            "req-pool", "uuid-azy", i, count, 640, 360,
                            "client_textured_dda", 17, -42.5f, 8.25f,
                            pooledBufs[i], 0, pooledLens[i]
                    );
                    Assertions.assertArrayEquals(
                            ByteBufUtil.getBytes(codecBuf),
                            ByteBufUtil.getBytes(directBuf),
                            "Direct slice wire layout must be byte-for-byte identical to CODEC.encode at chunk " + i
                    );

                    // Decode directly into pooled scratch buffer
                    DecodedChunkHeader header = CompanionPovPayloads.decodeChunkIntoBuffer(directBuf, decodeScratch);
                    Assertions.assertEquals("req-pool", header.requestId());
                    Assertions.assertEquals("uuid-azy", header.companionUuid());
                    Assertions.assertEquals(i, header.chunkIndex());
                    Assertions.assertEquals(count, header.totalChunks());
                    Assertions.assertEquals(pooledLens[i], header.dataLength());
                    Assertions.assertEquals(0, directBuf.readableBytes());

                    System.arraycopy(decodeScratch, 0, decodedFrame, reassembledOffset, header.dataLength());
                    reassembledOffset += header.dataLength();
                } finally {
                    codecBuf.release();
                    directBuf.release();
                }
            }
            Assertions.assertArrayEquals(frame, decodedFrame);
        } finally {
            CompanionPovPayloads.releaseChunkBuffer(decodeScratch);
            for (int i = 0; i < count; i++) {
                CompanionPovPayloads.releaseChunkBuffer(pooledBufs[i]);
            }
        }
        Assertions.assertEquals(4, CompanionPovPayloads.pooledChunkBufferCount());
    }

    @Test
    void clientUtteranceAssemblyReusesPooledBuffersWithoutLeaks() {
        byte[] wav = new byte[CompanionPayloads.MAX_VOICE_CHUNK_BYTES + 512];
        for (int i = 0; i < wav.length; i++) {
            wav[i] = (byte) ((i * 29 + 3) & 0xFF);
        }
        String meta = "{\"speaker_name\":\"Alice\",\"duration_ms\":1250,\"rms\":0.42}";
        byte[] c0 = new byte[CompanionPayloads.MAX_VOICE_CHUNK_BYTES];
        byte[] c1 = new byte[512];
        System.arraycopy(wav, 0, c0, 0, c0.length);
        System.arraycopy(wav, c0.length, c1, 0, c1.length);

        Assertions.assertNull(CompanionNetworking.assembleClientUtterance("utt-1", 0, 2, meta, c0));
        VoiceUtteranceBuffer.CompletedUtterance done1 =
                CompanionNetworking.assembleClientUtterance("utt-1", 1, 2, "{}", c1);
        Assertions.assertNotNull(done1);
        Assertions.assertEquals("Alice", done1.speakerName());
        Assertions.assertEquals(1250L, done1.durationMs());
        Assertions.assertArrayEquals(wav, done1.wav16k());
        Assertions.assertEquals(2, CompanionPovPayloads.pooledChunkBufferCount(),
                "Both chunk buffers must be returned to the pool after utterance completion");

        // Second utterance hits the pool with ZERO new 32 KiB chunk allocations!
        long missesBefore = CompanionPovPayloads.chunkBufferPoolMisses();
        Assertions.assertNull(CompanionNetworking.assembleClientUtterance("utt-2", 0, 2, meta, c0));
        VoiceUtteranceBuffer.CompletedUtterance done2 =
                CompanionNetworking.assembleClientUtterance("utt-2", 1, 2, "{}", c1);
        Assertions.assertNotNull(done2);
        Assertions.assertArrayEquals(wav, done2.wav16k());
        Assertions.assertEquals(missesBefore, CompanionPovPayloads.chunkBufferPoolMisses(),
                "Second utterance should reuse pooled buffers with zero pool misses");
        Assertions.assertTrue(CompanionPovPayloads.chunkBufferPoolHits() >= 2);
    }

    // -------------------------------------------------------------------------
    // 3. All 10 payload IDs, codecs, UTF-8 direct encoding & zero client leaks
    // -------------------------------------------------------------------------

    @Test
    void allTenPayloadIdsCodecsAndDirectUtf8EncodingPreserveWireCompatibility() {
        Assertions.assertEquals("1", CompanionPayloads.PROTOCOL_VERSION);
        Assertions.assertEquals("oalgomind:companion_action_c2s", CompanionActionC2SPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:companion_response_s2c", CompanionResponseS2CPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:companion_roster_s2c", CompanionRosterS2CPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:companion_event_s2c", CompanionEventS2CPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:companion_voice_chunk_c2s", CompanionVoiceChunkC2SPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:companion_voice_utterance_s2c", CompanionVoiceUtteranceS2CPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:fbx_catalog_sync_c2s", FbxCatalogSyncPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:pov_capture_req_s2c", PovCaptureRequestPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:pov_stream_cfg_s2c", PovStreamConfigPayload.TYPE.id().toString());
        Assertions.assertEquals("oalgomind:pov_frame_chunk_c2s", PovFrameChunkPayload.TYPE.id().toString());

        // Voice chunk C2S + S2C defensive copy & wire round-trip
        byte[] voiceBytes = new byte[]{10, 20, 30, 40, 50};
        byte[] expectedVoice = voiceBytes.clone();
        CompanionVoiceChunkC2SPayload vc = new CompanionVoiceChunkC2SPayload(
                "r1", "u1", 0, 1, "wav", "hello", true, voiceBytes);
        voiceBytes[0] = 99;
        Assertions.assertArrayEquals(expectedVoice, vc.data());

        RegistryFriendlyByteBuf buf = newBuf();
        try {
            CompanionVoiceChunkC2SPayload.CODEC.encode(buf, vc);
            CompanionVoiceChunkC2SPayload decodedVc = CompanionVoiceChunkC2SPayload.CODEC.decode(buf);
            Assertions.assertEquals(vc.requestId(), decodedVc.requestId());
            Assertions.assertEquals(vc.companionUuid(), decodedVc.companionUuid());
            Assertions.assertEquals(vc.interrupt(), decodedVc.interrupt());
            Assertions.assertArrayEquals(expectedVoice, decodedVc.data());
            Assertions.assertEquals(0, buf.readableBytes());

            CompanionVoiceUtteranceS2CPayload vu = new CompanionVoiceUtteranceS2CPayload(
                    "utt-9", 0, 1, "{\"speaker\":\"A\"}", expectedVoice);
            CompanionVoiceUtteranceS2CPayload.CODEC.encode(buf, vu);
            CompanionVoiceUtteranceS2CPayload decodedVu = CompanionVoiceUtteranceS2CPayload.CODEC.decode(buf);
            Assertions.assertEquals("utt-9", decodedVu.utteranceId());
            Assertions.assertEquals("{\"speaker\":\"A\"}", decodedVu.metaJson());
            Assertions.assertArrayEquals(expectedVoice, decodedVu.data());
            Assertions.assertEquals(0, buf.readableBytes());
        } finally {
            buf.release();
        }

        // Direct UTF-8 byte length & FbxCatalogSyncPayload wire bytes match StandardCharsets.UTF_8 bit-for-bit
        List<String> samples = List.of(
                "{\"v\":1,\"ascii\":\"plain\"}",
                "{\"it\":\"Caffè è più bello — ★☆\"}",
                "{\"emoji\":\"\uD83D\uDE00\uD83C\uDF1F\"}",
                "loneHigh:\uD800;loneLow:\uDC00;end"
        );
        for (String sample : samples) {
            byte[] jdkUtf8 = sample.getBytes(StandardCharsets.UTF_8);
            Assertions.assertEquals(jdkUtf8.length, CompanionPayloads.utf8ByteLength(sample),
                    "utf8ByteLength mismatch for: " + sample);

            FbxCatalogSyncPayload payload = new FbxCatalogSyncPayload("TestModel", sample);
            RegistryFriendlyByteBuf actualBuf = newBuf();
            RegistryFriendlyByteBuf expectedBuf = newBuf();
            try {
                FbxCatalogSyncPayload.CODEC.encode(actualBuf, payload);
                expectedBuf.writeUtf("TestModel", 64);
                expectedBuf.writeByteArray(jdkUtf8);

                Assertions.assertArrayEquals(
                        ByteBufUtil.getBytes(expectedBuf),
                        ByteBufUtil.getBytes(actualBuf),
                        "FbxCatalogSyncPayload wire bytes must match legacy writeByteArray(UTF-8) for: " + sample
                );

                FbxCatalogSyncPayload decoded = FbxCatalogSyncPayload.CODEC.decode(actualBuf);
                Assertions.assertEquals("TestModel", decoded.modelKey());
                Assertions.assertEquals(new String(jdkUtf8, StandardCharsets.UTF_8), decoded.catalogJson());
                Assertions.assertEquals(0, actualBuf.readableBytes());
            } finally {
                actualBuf.release();
                expectedBuf.release();
            }
        }

        // Oversized FbxCatalogSyncPayload wire packet must still throw DecoderException
        RegistryFriendlyByteBuf badCatBuf = newBuf();
        try {
            badCatBuf.writeUtf("TestModel", 64);
            badCatBuf.writeVarInt(CompanionPayloads.MAX_CATALOG_JSON_BYTES + 1);
            Assertions.assertThrows(DecoderException.class, () -> FbxCatalogSyncPayload.CODEC.decode(badCatBuf));
        } finally {
            badCatBuf.release();
        }
    }

    @Test
    void buildVoiceStatusForPlayerIncludesAllCamelAndSnakeCaseKeys() {
        UUID player = UUID.randomUUID();
        JsonObject status = CompanionNetworking.buildVoiceStatusForPlayer(player);
        Assertions.assertTrue(status.get("ok").getAsBoolean());
        Assertions.assertTrue(status.has("hearingEnabled"));
        Assertions.assertTrue(status.has("hearingRadius"));
        Assertions.assertTrue(status.has("voiceDistance"));
        Assertions.assertTrue(status.has("allowGroupChat"));
        Assertions.assertFalse(status.get("mutedByMe").getAsBoolean());
        Assertions.assertFalse(status.get("muted").getAsBoolean());
        Assertions.assertFalse(status.get("anyoneSpeaking").getAsBoolean());
        Assertions.assertEquals("", status.get("activeSpeaker").getAsString());
        Assertions.assertEquals(0, status.get("recentCount").getAsInt());
        Assertions.assertEquals("", status.get("lastHeardSnippet").getAsString());

        CompanionVoiceManager.getInstance().setMuted(player, true);
        JsonObject mutedStatus = CompanionNetworking.buildVoiceStatusForPlayer(player);
        Assertions.assertTrue(mutedStatus.get("mutedByMe").getAsBoolean());
        Assertions.assertTrue(mutedStatus.get("muted").getAsBoolean());
    }

    @Test
    void netClassesContainZeroClientFbxOrTaczBytecodeLeaks() throws Exception {
        for (Class<?> cls : List.of(
                CompanionNetworking.class,
                CompanionPayloads.class,
                CompanionPovPayloads.class
        )) {
            String resource = cls.getName().replace('.', '/') + ".class";
            try (InputStream in = cls.getClassLoader().getResourceAsStream(resource)) {
                Assertions.assertNotNull(in, "Missing compiled class: " + resource);
                String raw = new String(in.readAllBytes(), StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(raw.contains("net/minecraft/client"),
                        "Client bytecode ref leaked into " + cls.getName());
                Assertions.assertFalse(raw.contains("net/neoforged/neoforge/client"),
                        "Client NeoForge bytecode ref leaked into " + cls.getName());
                Assertions.assertFalse(raw.contains("dev/fbxskins"),
                        "fbxskins bytecode ref leaked into " + cls.getName());
                Assertions.assertFalse(raw.contains("com/tacz"),
                        "tacz bytecode ref leaked into " + cls.getName());
            }
        }
    }
}
