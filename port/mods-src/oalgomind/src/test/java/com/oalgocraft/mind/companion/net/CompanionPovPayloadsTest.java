package com.oalgocraft.mind.companion.net;

import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovCaptureRequestPayload;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovFrameChunkPayload;
import com.oalgocraft.mind.companion.net.CompanionPovPayloads.PovStreamConfigPayload;
import io.netty.buffer.Unpooled;
import io.netty.handler.codec.DecoderException;
import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import net.minecraft.core.RegistryAccess;
import net.minecraft.network.RegistryFriendlyByteBuf;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java codec, bounds validation, chunking, authorization, and dedicated-server isolation
 * tests for {@link CompanionPovPayloads} and POV wiring in {@link CompanionNetworking}.
 */
class CompanionPovPayloadsTest {

    private static RegistryFriendlyByteBuf newBuf() {
        return new RegistryFriendlyByteBuf(Unpooled.buffer(), RegistryAccess.EMPTY);
    }

    @Test
    void povCaptureRequestPayloadRoundTripAndTypeId() {
        PovCaptureRequestPayload original = new PovCaptureRequestPayload(
                "req-42",
                "11111111-2222-3333-4444-555555555555",
                "Azy",
                640,
                360,
                0.76f,
                -135.5f,
                14.25f,
                true
        );

        Assertions.assertEquals("oalgomind:pov_capture_req_s2c", original.type().id().toString());
        Assertions.assertSame(PovCaptureRequestPayload.TYPE, original.type());

        RegistryFriendlyByteBuf buf = newBuf();
        try {
            PovCaptureRequestPayload.CODEC.encode(buf, original);
            PovCaptureRequestPayload decoded = PovCaptureRequestPayload.CODEC.decode(buf);
            Assertions.assertEquals(original, decoded);
            Assertions.assertEquals(0, buf.readableBytes());
        } finally {
            buf.release();
        }
    }

    @Test
    void povCaptureRequestPayloadClampsAndSanitizesOutOfBoundsFields() {
        String longStr = "x".repeat(400);
        PovCaptureRequestPayload clampedHigh = new PovCaptureRequestPayload(
                longStr,
                null,
                longStr,
                9999,
                9999,
                75.0f,
                Float.NaN,
                180.0f,
                false
        );
        Assertions.assertEquals(CompanionPovPayloads.MAX_SHORT_CHARS, clampedHigh.requestId().length());
        Assertions.assertEquals("", clampedHigh.companionUuid());
        Assertions.assertEquals(CompanionPovPayloads.MAX_SHORT_CHARS, clampedHigh.companionName().length());
        Assertions.assertEquals(CompanionPovPayloads.MAX_WIDTH, clampedHigh.width());
        Assertions.assertEquals(CompanionPovPayloads.MAX_HEIGHT, clampedHigh.height());
        Assertions.assertEquals(0.75f, clampedHigh.quality(), 1e-5f);
        Assertions.assertEquals(0.0f, clampedHigh.overrideYaw(), 1e-5f);
        Assertions.assertEquals(90.0f, clampedHigh.overridePitch(), 1e-5f);

        PovCaptureRequestPayload defaultsAndLow = new PovCaptureRequestPayload(
                "req-low",
                "uuid-1",
                "Azy",
                0,
                -5,
                Float.POSITIVE_INFINITY,
                45.0f,
                -140.0f,
                true
        );
        Assertions.assertEquals(CompanionPovPayloads.DEFAULT_WIDTH, defaultsAndLow.width());
        Assertions.assertEquals(CompanionPovPayloads.DEFAULT_HEIGHT, defaultsAndLow.height());
        Assertions.assertEquals(CompanionPovPayloads.DEFAULT_QUALITY, defaultsAndLow.quality(), 1e-5f);
        Assertions.assertEquals(-90.0f, defaultsAndLow.overridePitch(), 1e-5f);

        PovCaptureRequestPayload minClamped = new PovCaptureRequestPayload(
                "req-min",
                "uuid-1",
                "Azy",
                12,
                10,
                0.01f,
                10.0f,
                Float.NEGATIVE_INFINITY,
                false
        );
        Assertions.assertEquals(CompanionPovPayloads.MIN_WIDTH, minClamped.width());
        Assertions.assertEquals(CompanionPovPayloads.MIN_HEIGHT, minClamped.height());
        Assertions.assertEquals(CompanionPovPayloads.MIN_QUALITY, minClamped.quality(), 1e-5f);
        Assertions.assertEquals(0.0f, minClamped.overridePitch(), 1e-5f);
    }

    @Test
    void povStreamConfigPayloadRoundTripAndClamping() {
        PovStreamConfigPayload original = new PovStreamConfigPayload(
                "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                true,
                0.8f,
                512,
                288,
                0.72f
        );

        Assertions.assertEquals("oalgomind:pov_stream_cfg_s2c", original.type().id().toString());
        Assertions.assertSame(PovStreamConfigPayload.TYPE, original.type());

        RegistryFriendlyByteBuf buf = newBuf();
        try {
            PovStreamConfigPayload.CODEC.encode(buf, original);
            PovStreamConfigPayload decoded = PovStreamConfigPayload.CODEC.decode(buf);
            Assertions.assertEquals(original, decoded);
            Assertions.assertEquals(0, buf.readableBytes());
        } finally {
            buf.release();
        }

        PovStreamConfigPayload extreme = new PovStreamConfigPayload(
                null,
                false,
                120.0f,
                0,
                8000,
                95.0f
        );
        Assertions.assertEquals("", extreme.companionUuid());
        Assertions.assertFalse(extreme.enabled());
        Assertions.assertEquals(CompanionPovPayloads.MAX_STREAM_FPS, extreme.targetFps(), 1e-5f);
        Assertions.assertEquals(CompanionPovPayloads.DEFAULT_WIDTH, extreme.width());
        Assertions.assertEquals(CompanionPovPayloads.MAX_HEIGHT, extreme.height());
        Assertions.assertEquals(0.95f, extreme.quality(), 1e-5f);

        PovStreamConfigPayload nanFps = new PovStreamConfigPayload(
                "uuid",
                false,
                Float.NaN,
                320,
                180,
                -1.0f
        );
        Assertions.assertEquals(0.0f, nanFps.targetFps(), 1e-5f);
        Assertions.assertEquals(CompanionPovPayloads.DEFAULT_QUALITY, nanFps.quality(), 1e-5f);
    }

    @Test
    void povFrameChunkPayloadRoundTripAndDefensiveCopy() {
        byte[] source = new byte[1024];
        source[0] = (byte) 0xFF;
        source[1] = (byte) 0xD8;
        for (int i = 2; i < source.length; i++) {
            source[i] = (byte) (i * 31 + 7);
        }
        byte[] expectedCopy = source.clone();

        PovFrameChunkPayload original = new PovFrameChunkPayload(
                "req-99",
                "11111111-2222-3333-4444-555555555555",
                0,
                2,
                640,
                360,
                "client_textured_dda",
                14,
                92.5f,
                -11.25f,
                source
        );

        // Mutating caller array must not corrupt stored payload bytes.
        source[0] = 0x00;
        Assertions.assertArrayEquals(expectedCopy, original.data());
        Assertions.assertEquals("oalgomind:pov_frame_chunk_c2s", original.type().id().toString());
        Assertions.assertSame(PovFrameChunkPayload.TYPE, original.type());

        RegistryFriendlyByteBuf buf = newBuf();
        try {
            PovFrameChunkPayload.CODEC.encode(buf, original);
            PovFrameChunkPayload decoded = PovFrameChunkPayload.CODEC.decode(buf);
            Assertions.assertEquals(original.requestId(), decoded.requestId());
            Assertions.assertEquals(original.companionUuid(), decoded.companionUuid());
            Assertions.assertEquals(original.chunkIndex(), decoded.chunkIndex());
            Assertions.assertEquals(original.totalChunks(), decoded.totalChunks());
            Assertions.assertEquals(original.width(), decoded.width());
            Assertions.assertEquals(original.height(), decoded.height());
            Assertions.assertEquals(original.engine(), decoded.engine());
            Assertions.assertEquals(original.captureMs(), decoded.captureMs());
            Assertions.assertEquals(original.yaw(), decoded.yaw(), 1e-5f);
            Assertions.assertEquals(original.pitch(), decoded.pitch(), 1e-5f);
            Assertions.assertArrayEquals(expectedCopy, decoded.data());
            Assertions.assertEquals(0, buf.readableBytes());
        } finally {
            buf.release();
        }
    }

    @Test
    void povFrameChunkPayloadEnforces32KiBAnd16ChunkCaps() {
        Assertions.assertEquals(32 * 1024, CompanionPovPayloads.MAX_CHUNK_BYTES);
        Assertions.assertEquals(16, CompanionPovPayloads.MAX_CHUNKS);
        Assertions.assertEquals(512 * 1024, CompanionPovPayloads.MAX_FRAME_BYTES);

        // Exact cap passes
        byte[] exactMaxChunk = new byte[CompanionPovPayloads.MAX_CHUNK_BYTES];
        Assertions.assertDoesNotThrow(() -> new PovFrameChunkPayload(
                "r", "u", 15, 16, 640, 360, "client_textured_dda", 10, 0f, 0f, exactMaxChunk));

        // 1 byte over 32 KiB rejected
        byte[] overMaxChunk = new byte[CompanionPovPayloads.MAX_CHUNK_BYTES + 1];
        Assertions.assertThrows(IllegalArgumentException.class, () -> new PovFrameChunkPayload(
                "r", "u", 0, 1, 640, 360, "client_textured_dda", 10, 0f, 0f, overMaxChunk));

        // Invalid chunk index / totalChunks bounds rejected
        Assertions.assertThrows(IllegalArgumentException.class, () -> new PovFrameChunkPayload(
                "r", "u", -1, 1, 640, 360, "e", 0, 0f, 0f, new byte[4]));
        Assertions.assertThrows(IllegalArgumentException.class, () -> new PovFrameChunkPayload(
                "r", "u", 0, 0, 640, 360, "e", 0, 0f, 0f, new byte[4]));
        Assertions.assertThrows(IllegalArgumentException.class, () -> new PovFrameChunkPayload(
                "r", "u", 1, 1, 640, 360, "e", 0, 0f, 0f, new byte[4]));
        Assertions.assertThrows(IllegalArgumentException.class, () -> new PovFrameChunkPayload(
                "r", "u", 0, 17, 640, 360, "e", 0, 0f, 0f, new byte[4]));

        // Null byte array becomes empty array
        PovFrameChunkPayload empty = new PovFrameChunkPayload(
                "r", "u", 0, 1, 320, 180, "e".repeat(120), -50, Float.NaN, 120f, null);
        Assertions.assertEquals(0, empty.data().length);
        Assertions.assertEquals(CompanionPovPayloads.MAX_ENGINE_CHARS, empty.engine().length());
        Assertions.assertEquals(0, empty.captureMs());
        Assertions.assertEquals(0.0f, empty.yaw(), 1e-5f);
        Assertions.assertEquals(90.0f, empty.pitch(), 1e-5f);
    }

    @Test
    void povFrameChunkCodecRejectsMalformedWireChunkBoundsAndOversizedByteArray() {
        // Malformed wire packet claiming totalChunks = 17 must fail fast before reading payload bytes.
        RegistryFriendlyByteBuf badBoundsBuf = newBuf();
        try {
            badBoundsBuf.writeUtf("req-bad", CompanionPovPayloads.MAX_SHORT_CHARS);
            badBoundsBuf.writeUtf("uuid-bad", CompanionPovPayloads.MAX_SHORT_CHARS);
            badBoundsBuf.writeVarInt(0);
            badBoundsBuf.writeVarInt(CompanionPovPayloads.MAX_CHUNKS + 1);
            Assertions.assertThrows(IllegalArgumentException.class,
                    () -> PovFrameChunkPayload.CODEC.decode(badBoundsBuf));
        } finally {
            badBoundsBuf.release();
        }

        // Malformed wire packet declaring byte array > MAX_CHUNK_BYTES must throw DecoderException.
        RegistryFriendlyByteBuf oversizedDataBuf = newBuf();
        try {
            oversizedDataBuf.writeUtf("req-big", CompanionPovPayloads.MAX_SHORT_CHARS);
            oversizedDataBuf.writeUtf("uuid-big", CompanionPovPayloads.MAX_SHORT_CHARS);
            oversizedDataBuf.writeVarInt(0);
            oversizedDataBuf.writeVarInt(1);
            oversizedDataBuf.writeVarInt(640);
            oversizedDataBuf.writeVarInt(360);
            oversizedDataBuf.writeUtf("client_textured_dda", CompanionPovPayloads.MAX_ENGINE_CHARS);
            oversizedDataBuf.writeVarInt(12);
            oversizedDataBuf.writeFloat(0.0f);
            oversizedDataBuf.writeFloat(0.0f);
            oversizedDataBuf.writeVarInt(CompanionPovPayloads.MAX_CHUNK_BYTES + 1);
            Assertions.assertThrows(DecoderException.class,
                    () -> PovFrameChunkPayload.CODEC.decode(oversizedDataBuf));
        } finally {
            oversizedDataBuf.release();
        }
    }

    @Test
    void splitFrameToChunksSplitsAndReassemblesUpTo512KiB() {
        byte[] frame = new byte[CompanionPovPayloads.MAX_CHUNK_BYTES * 2 + 137];
        frame[0] = (byte) 0xFF;
        frame[1] = (byte) 0xD8;
        for (int i = 2; i < frame.length; i++) {
            frame[i] = (byte) ((i * 17) & 0xFF);
        }

        List<PovFrameChunkPayload> chunks = CompanionPovPayloads.splitFrameToChunks(
                "req-split",
                "uuid-azy",
                640,
                360,
                "client_textured_dda",
                19,
                12.5f,
                -4.0f,
                frame
        );
        Assertions.assertEquals(3, chunks.size());

        ByteArrayOutputStream reassembled = new ByteArrayOutputStream(frame.length);
        for (int i = 0; i < chunks.size(); i++) {
            PovFrameChunkPayload chunk = chunks.get(i);
            Assertions.assertEquals(i, chunk.chunkIndex());
            Assertions.assertEquals(3, chunk.totalChunks());
            Assertions.assertTrue(chunk.data().length <= CompanionPovPayloads.MAX_CHUNK_BYTES);
            reassembled.writeBytes(chunk.data());
        }
        Assertions.assertArrayEquals(frame, reassembled.toByteArray());

        // Exact 512 KiB passes (16 chunks), 512 KiB + 1 byte fails, empty fails.
        byte[] maxFrame = new byte[CompanionPovPayloads.MAX_FRAME_BYTES];
        Assertions.assertEquals(
                CompanionPovPayloads.MAX_CHUNKS,
                CompanionPovPayloads.splitFrameToChunks("r", "u", 640, 360, "e", 5, 0f, 0f, maxFrame).size()
        );
        Assertions.assertThrows(IllegalArgumentException.class, () ->
                CompanionPovPayloads.splitFrameToChunks(
                        "r", "u", 640, 360, "e", 5, 0f, 0f, new byte[CompanionPovPayloads.MAX_FRAME_BYTES + 1]));
        Assertions.assertThrows(IllegalArgumentException.class, () ->
                CompanionPovPayloads.splitFrameToChunks("r", "u", 640, 360, "e", 5, 0f, 0f, new byte[0]));
        Assertions.assertThrows(IllegalArgumentException.class, () ->
                CompanionPovPayloads.splitFrameToChunks("r", "u", 640, 360, "e", 5, 0f, 0f, null));
    }

    @Test
    void wireDecodeClampsOutOfRangeRequestAndStreamConfigFields() {
        RegistryFriendlyByteBuf reqBuf = newBuf();
        try {
            reqBuf.writeUtf("req-wire", CompanionPovPayloads.MAX_SHORT_CHARS);
            reqBuf.writeUtf("uuid-wire", CompanionPovPayloads.MAX_SHORT_CHARS);
            reqBuf.writeUtf("Azy", CompanionPovPayloads.MAX_SHORT_CHARS);
            reqBuf.writeVarInt(50_000);
            reqBuf.writeVarInt(0);
            reqBuf.writeFloat(Float.NaN);
            reqBuf.writeFloat(Float.POSITIVE_INFINITY);
            reqBuf.writeFloat(-500.0f);
            reqBuf.writeBoolean(true);

            PovCaptureRequestPayload decoded = PovCaptureRequestPayload.CODEC.decode(reqBuf);
            Assertions.assertEquals(CompanionPovPayloads.MAX_WIDTH, decoded.width());
            Assertions.assertEquals(CompanionPovPayloads.DEFAULT_HEIGHT, decoded.height());
            Assertions.assertEquals(CompanionPovPayloads.DEFAULT_QUALITY, decoded.quality(), 1e-5f);
            Assertions.assertEquals(0.0f, decoded.overrideYaw(), 1e-5f);
            Assertions.assertEquals(-90.0f, decoded.overridePitch(), 1e-5f);
            Assertions.assertTrue(decoded.useOverrideAngles());
        } finally {
            reqBuf.release();
        }

        RegistryFriendlyByteBuf cfgBuf = newBuf();
        try {
            cfgBuf.writeUtf("uuid-stream", CompanionPovPayloads.MAX_SHORT_CHARS);
            cfgBuf.writeBoolean(true);
            cfgBuf.writeFloat(99.0f);
            cfgBuf.writeVarInt(-10);
            cfgBuf.writeVarInt(9999);
            cfgBuf.writeFloat(0.01f);

            PovStreamConfigPayload decoded = PovStreamConfigPayload.CODEC.decode(cfgBuf);
            Assertions.assertTrue(decoded.enabled());
            Assertions.assertEquals(CompanionPovPayloads.MAX_STREAM_FPS, decoded.targetFps(), 1e-5f);
            Assertions.assertEquals(CompanionPovPayloads.DEFAULT_WIDTH, decoded.width());
            Assertions.assertEquals(CompanionPovPayloads.MAX_HEIGHT, decoded.height());
            Assertions.assertEquals(CompanionPovPayloads.MIN_QUALITY, decoded.quality(), 1e-5f);
        } finally {
            cfgBuf.release();
        }
    }

    @Test
    void nullHelperDispatchCallsAreSafeNoOps() {
        Assertions.assertDoesNotThrow(() -> CompanionNetworking.sendPovCaptureRequest(null, null));
        Assertions.assertDoesNotThrow(() -> CompanionNetworking.sendPovStreamConfig(null, null));
        Assertions.assertDoesNotThrow(() -> CompanionNetworking.sendPovFrameChunk(null));
    }

    @Test
    void povUploadAuthorizationRequiresOpOrSingleplayer() {
        Assertions.assertTrue(CompanionNetworking.isAuthorizedForPovUpload(true, false));
        Assertions.assertTrue(CompanionNetworking.isAuthorizedForPovUpload(true, true));
        Assertions.assertTrue(CompanionNetworking.isAuthorizedForPovUpload(false, true));
        Assertions.assertFalse(CompanionNetworking.isAuthorizedForPovUpload(false, false));
    }

    @Test
    void commonPovNetworkSourcesContainZeroClientImports() throws Exception {
        Path rel = Path.of("src", "main", "java", "com", "oalgocraft", "mind", "companion", "net");
        Path base = null;
        Path dir = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 6 && dir != null; i++) {
            Path candidate = dir.resolve(rel);
            if (Files.isDirectory(candidate)) {
                base = candidate;
                break;
            }
            dir = dir.getParent();
        }
        Assertions.assertNotNull(base, "Could not locate companion/net source directory from " + Path.of("").toAbsolutePath());

        for (String fileName : List.of("CompanionPovPayloads.java", "CompanionNetworking.java")) {
            Path srcPath = base.resolve(fileName);
            Assertions.assertTrue(Files.isRegularFile(srcPath), "Missing source file: " + srcPath.toAbsolutePath());
            String content = Files.readString(srcPath, StandardCharsets.UTF_8);
            for (String line : content.split("\\R")) {
                String trimmed = line.trim();
                if (trimmed.startsWith("import ")) {
                    Assertions.assertFalse(
                            trimmed.startsWith("import net.minecraft.client.")
                                    || trimmed.startsWith("import net.neoforged.neoforge.client."),
                            fileName + " must not import client classes: " + trimmed
                    );
                }
            }
        }
    }
}
