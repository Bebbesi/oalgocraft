package com.latexcraft.multiplayer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.ModDataComponents;
import com.latexcraft.config.LatexClientConfig;
import com.latexcraft.fluid.FluidMath;
import com.latexcraft.leash.LeashClientCache;
import com.latexcraft.leash.LeashNetwork;
import com.latexcraft.leash.LeashNetwork.LeashReleasePayload;
import com.latexcraft.leash.LeashNetwork.LeashSyncPayload;
import com.latexcraft.leash.LeashPhysics;
import com.latexcraft.machine.VulcanizerLogic;
import com.latexcraft.v3.client.goo.GooCoatingSyncPayload;
import com.latexcraft.v3.client.goo.GooCoatingVariant;
import io.netty.buffer.ByteBuf;
import io.netty.buffer.Unpooled;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/**
 * Networking security, packet-bounds, ownership validation, and finite-number (anti-NaN/Inf)
 * regression tests for all LatexCraft {@code CustomPacketPayload}s and server-side math guards.
 */
class PacketBoundsAndSecurityTest {

    private static final Path PROJECT_ROOT = DedicatedServerSideSafetyTest.findProjectRoot();
    private static final Path MAIN_CLASSES_ROOT =
            PROJECT_ROOT.resolve(Path.of("build", "classes", "java", "main", "com", "latexcraft"));
    private static final Path LEASH_NETWORK_JAVA =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "leash", "LeashNetwork.java"));

    private static final Set<String> AUDITED_PAYLOAD_CLASSES = Set.of(
            "leash/LeashNetwork$LeashSyncPayload.class",
            "leash/LeashNetwork$LeashReleasePayload.class",
            "v3/client/goo/GooCoatingSyncPayload.class"
    );

    @AfterEach
    void resetClientCache() {
        LeashClientCache.clear();
    }

    @Test
    void allCustomPacketPayloadsAreAccountedForAndAudited() throws IOException {
        List<String> discovered = new ArrayList<>();
        try (Stream<Path> walk = Files.walk(MAIN_CLASSES_ROOT)) {
            for (Path classFile : walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".class"))
                    .sorted()
                    .toList()) {
                Set<String> cp = DedicatedServerSideSafetyTest.readConstantPoolUtf8(classFile);
                // Match concrete payload classes implementing CustomPacketPayload (exclude the registering class)
                String rel = DedicatedServerSideSafetyTest.normalizeRel(MAIN_CLASSES_ROOT.relativize(classFile));
                if (cp.contains("net/minecraft/network/protocol/common/custom/CustomPacketPayload")
                        && cp.contains("type")
                        && cp.contains("()Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload$Type;")) {
                    discovered.add(rel);
                }
            }
        }

        assertEquals(AUDITED_PAYLOAD_CLASSES, Set.copyOf(discovered),
                "Discovered unaudited CustomPacketPayload implementation(s): " + discovered);
    }

    @Test
    void gooCoatingSyncPayloadClampsBoundsSanitizesNanAndRoundTripsCleanly() {
        // Out-of-bounds wire values must clamp strictly inside valid ranges
        GooCoatingSyncPayload clamped = new GooCoatingSyncPayload(
                77,
                (byte) 99,
                9999,
                (byte) 127,
                (byte) 0x7F,
                GooCoatingSyncPayload.MAX_SYNCED_TICKS + 5000
        );
        assertEquals(GooCoatingVariant.NONE, clamped.variant());
        assertEquals(0, clamped.amplifier() < 0 ? -1 : 0);
        assertTrue(clamped.intensityByte() >= 0 && clamped.intensityByte() <= 255);
        assertTrue(clamped.amplifier() >= 0 && clamped.amplifier() <= 4);
        assertEquals(clamped.flags() & 0x0F, clamped.flags());
        assertTrue(clamped.remainingTicks() >= 0
                && clamped.remainingTicks() <= GooCoatingSyncPayload.MAX_SYNCED_TICKS);

        // NaN/Inf intensity must neutralize safely and Netty STREAM_CODEC must round-trip losslessly
        GooCoatingSyncPayload active = GooCoatingSyncPayload.active(
                108, GooCoatingVariant.BLACK_GOO, Float.NaN, 9, 0xFF, 999_999);
        assertEquals(GooCoatingVariant.BLACK_GOO, active.variant());
        assertEquals(1, active.intensityByte());
        assertEquals((byte) 4, active.amplifier());
        assertEquals((byte) 0x0F, active.flags());
        assertEquals(GooCoatingSyncPayload.MAX_SYNCED_TICKS, active.remainingTicks());

        ByteBuf buf = Unpooled.buffer();
        try {
            GooCoatingSyncPayload.STREAM_CODEC.encode(buf, active);
            GooCoatingSyncPayload decoded = GooCoatingSyncPayload.STREAM_CODEC.decode(buf);
            assertEquals(active, decoded);
            assertEquals(GooCoatingSyncPayload.TYPE, decoded.type());
        } finally {
            buf.release();
        }
    }

    @Test
    void c2sReleasePayloadHasZeroClientControlledFieldsAndStrictSelfOwnership() throws IOException {
        // C2S LeashReleasePayload carries zero fields so a malicious client cannot forge
        // another player's entityId/UUID or inject NaN/Inf floats.
        assertEquals(0, LeashReleasePayload.class.getRecordComponents().length,
                "LeashReleasePayload must remain zero-arg so clients cannot specify arbitrary targets");

        ByteBuf buf = Unpooled.buffer();
        try {
            LeashReleasePayload.STREAM_CODEC.encode(buf, LeashReleasePayload.INSTANCE);
            assertEquals(0, buf.readableBytes(), "Unit C2S release payload must serialize 0 bytes");
            LeashReleasePayload decoded = LeashReleasePayload.STREAM_CODEC.decode(buf);
            assertNotNull(decoded);
            assertEquals(LeashReleasePayload.INSTANCE, decoded);
            assertEquals(LeashReleasePayload.TYPE, decoded.type());
        } finally {
            buf.release();
        }

        // Verify server handler strictly releases context.player() (never trusts client-supplied IDs)
        String source = DedicatedServerSideSafetyTest.stripCommentsAndStrings(
                Files.readString(LEASH_NETWORK_JAVA, StandardCharsets.UTF_8));
        assertTrue(source.contains("context.player() instanceof ServerPlayer serverPlayer"),
                "handleReleaseServer must validate ServerPlayer from IPayloadContext");
        assertTrue(source.contains("LeashTickHandler.releaseEntityBySelf(serverPlayer)"),
                "handleReleaseServer must strictly release only context.player()");
    }

    @Test
    void syncPayloadSanitizesSelfEdgesMutualExclusionAndOutOfWorldCoordinates() {
        // 1. Self-leash edge (holderEntityId == entityId) must be rejected -> detached
        LeashSyncPayload selfEdge = new LeashSyncPayload(42, 42, Optional.empty(), 0xFFFF0000);
        assertEquals(-1, selfEdge.holderEntityId());
        assertFalse(selfEdge.isActive());

        // 2. Mutual exclusion: valid holder clears tetherPos
        LeashSyncPayload both = new LeashSyncPayload(
                42, 99, Optional.of(new BlockPos(10, 64, -5)), 0xFF112233);
        assertEquals(99, both.holderEntityId());
        assertTrue(both.tetherPos().isEmpty());
        assertTrue(both.isActive());

        // 3. Out-of-bounds tether coordinates must be neutralized to empty/detached
        BlockPos tooHighY = new BlockPos(0, LeashNetwork.MAX_VALID_TETHER_Y + 1, 0);
        BlockPos tooLowY = new BlockPos(0, -(LeashNetwork.MAX_VALID_TETHER_Y + 1), 0);
        BlockPos tooFarX = new BlockPos(LeashNetwork.MAX_VALID_TETHER_XZ + 1, 64, 0);
        BlockPos tooFarZ = new BlockPos(0, 64, -(LeashNetwork.MAX_VALID_TETHER_XZ + 1));

        assertFalse(LeashNetwork.isValidTetherPos(null));
        assertFalse(LeashNetwork.isValidTetherPos(tooHighY));
        assertFalse(LeashNetwork.isValidTetherPos(tooLowY));
        assertFalse(LeashNetwork.isValidTetherPos(tooFarX));
        assertFalse(LeashNetwork.isValidTetherPos(tooFarZ));

        for (BlockPos invalid : List.of(tooHighY, tooLowY, tooFarX, tooFarZ)) {
            LeashSyncPayload payload = new LeashSyncPayload(7, -1, Optional.of(invalid), 0xFF14161A);
            assertTrue(payload.tetherPos().isEmpty(), "Expected invalid tether pos rejected: " + invalid);
            assertFalse(payload.isActive());
        }

        // 4. Exact world boundary values remain valid; BlockPos.STREAM_CODEC packs Y in 12 signed bits [-2048, 2047]
        BlockPos maxValidGuard = new BlockPos(
                LeashNetwork.MAX_VALID_TETHER_XZ,
                LeashNetwork.MAX_VALID_TETHER_Y,
                -LeashNetwork.MAX_VALID_TETHER_XZ
        );
        BlockPos minValidGuardY = new BlockPos(0, -LeashNetwork.MAX_VALID_TETHER_Y, 0);
        assertTrue(LeashNetwork.isValidTetherPos(maxValidGuard));
        assertTrue(LeashNetwork.isValidTetherPos(minValidGuardY));

        // 5. Netty ByteBuf roundtrip preserves valid MC packed BlockPos extrema (Y in [-2048, 2047], XZ in [-30M, 30M])
        for (BlockPos wirePos : List.of(
                new BlockPos(LeashNetwork.MAX_VALID_TETHER_XZ, 2047, -LeashNetwork.MAX_VALID_TETHER_XZ),
                new BlockPos(-LeashNetwork.MAX_VALID_TETHER_XZ, -2048, LeashNetwork.MAX_VALID_TETHER_XZ),
                new BlockPos(-42, 64, 128)
        )) {
            LeashSyncPayload validTether = LeashSyncPayload.toTether(12, wirePos, 0xFFAA33CC);
            assertTrue(validTether.isActive());
            assertEquals(Optional.of(wirePos), validTether.tetherPos());

            ByteBuf buf = Unpooled.buffer();
            try {
                LeashSyncPayload.STREAM_CODEC.encode(buf, validTether);
                LeashSyncPayload decoded = LeashSyncPayload.STREAM_CODEC.decode(buf);
                assertEquals(validTether, decoded);
                assertEquals(0, buf.readableBytes());
            } finally {
                buf.release();
            }
        }

        // 6. Client cache rejects negative entityId and removes inactive/self edges cleanly
        LeashClientCache.applySync(LeashSyncPayload.toHolder(50, 77, 0xFF112233));
        assertTrue(LeashClientCache.isLeashed(50));
        LeashClientCache.applySync(new LeashSyncPayload(50, 50, Optional.empty(), 0xFF112233));
        assertFalse(LeashClientCache.isLeashed(50), "Self-edge sync must remove existing cache entry");

        LeashClientCache.put(-1, 77, Optional.empty(), 0xFF112233);
        assertEquals(0, LeashClientCache.size(), "Negative entityId must never be cached");
    }

    @Test
    void physicsAndMathGuardsRejectNaNAndInfinityWithoutInjectingCorruptVelocities() {
        double[] nonFiniteValues = {Double.NaN, Double.POSITIVE_INFINITY, Double.NEGATIVE_INFINITY};

        // LeashPhysics.computeElasticPull must snap cleanly with finite zero velocity on any NaN/Inf input
        for (double bad : nonFiniteValues) {
            List<LeashPhysics.PullResult> results = List.of(
                    LeashPhysics.computeElasticPull(bad, 64, 0, 0, 64, 0, 0, 0, 0, 6.0),
                    LeashPhysics.computeElasticPull(0, bad, 0, 0, 64, 0, 0, 0, 0, 6.0),
                    LeashPhysics.computeElasticPull(0, 64, bad, 0, 64, 0, 0, 0, 0, 6.0),
                    LeashPhysics.computeElasticPull(0, 64, 0, bad, 64, 0, 0, 0, 0, 6.0),
                    LeashPhysics.computeElasticPull(0, 64, 0, 0, 64, 0, bad, 0, 0, 6.0),
                    LeashPhysics.computeElasticPull(0, 64, 0, 0, 64, 0, 0, bad, 0, 6.0),
                    LeashPhysics.computeElasticPull(0, 64, 0, 0, 64, 0, 0, 0, bad, 6.0),
                    LeashPhysics.computeElasticPull(0, 64, 0, 0, 64, 0, 0, 0, 0, bad),
                    LeashPhysics.computeElasticPull(0, 64, 0, 10, 64, 0, 0, 0, 0, 6.0, bad, 0.085, 0.30),
                    LeashPhysics.computeElasticPull(0, 64, 0, 10, 64, 0, 0, 0, 0, 6.0, 24.0, bad, 0.30),
                    LeashPhysics.computeElasticPull(0, 64, 0, 10, 64, 0, 0, 0, 0, 6.0, 24.0, 0.085, bad)
            );
            for (LeashPhysics.PullResult r : results) {
                assertTrue(r.shouldSnap(), "Non-finite physics input must trigger immediate snap");
                assertFalse(r.pullApplied(), "Non-finite physics input must NEVER apply velocity");
                assertTrue(Double.isFinite(r.vx()) && Double.isFinite(r.vy()) && Double.isFinite(r.vz()),
                        "Fallback velocity must remain strictly finite");
            }

            assertEquals(LeashPhysics.DEFAULT_MAX_LENGTH, LeashPhysics.clampMaxLength(bad), 1.0e-6);
            assertTrue(LeashPhysics.shouldSnap(bad));
            assertTrue(LeashPhysics.shouldSnap(5.0, bad));
            assertEquals(0.0, LeashPhysics.clampTetherDistance(bad, 6.0), 1.0e-6);

            // Fluid viscous motion must always return strictly finite bounded velocities
            double[] motion = FluidMath.computeViscousMotion(bad, bad, bad, bad, false, false);
            for (double v : motion) {
                assertTrue(Double.isFinite(v), "Fluid viscous motion must remain finite for bad=" + bad);
            }

            // Client config mutator clamps must reject NaN/Inf cleanly
            assertEquals(0.0f, LatexClientConfig.clampOffset(bad), 1.0e-6f);
            assertEquals(1.0f, LatexClientConfig.clampScale(bad), 1.0e-6f);
            assertEquals(1.0f, LatexClientConfig.clampGlossSpecularBoost(bad), 1.0e-6f);
        }

        // Float NaN / Inf guards on recipe XP and gloss components
        for (float badFloat : new float[]{Float.NaN, Float.POSITIVE_INFINITY, Float.NEGATIVE_INFINITY}) {
            assertEquals(0.0f, VulcanizerLogic.sanitizeExperience(badFloat), 1.0e-6f);
            assertEquals(ModDataComponents.DEFAULT_LATEX_GLOSS, ModDataComponents.clampGloss(badFloat), 1.0e-6f);
        }
        assertEquals(0.0f, VulcanizerLogic.sanitizeExperience(-10.0f), 1.0e-6f);
        assertEquals(0.75f, VulcanizerLogic.sanitizeExperience(0.75f), 1.0e-6f);
    }
}
