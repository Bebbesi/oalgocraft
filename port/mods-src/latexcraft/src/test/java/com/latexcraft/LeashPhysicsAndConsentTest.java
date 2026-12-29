package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.latexcraft.block.BlockTrapMath;
import com.latexcraft.leash.LeashAttachment;
import com.latexcraft.leash.LeashClientCache;
import com.latexcraft.leash.LeashConsentData;
import com.latexcraft.leash.LeashNetwork;
import com.latexcraft.leash.LeashPhysics;
import com.mojang.serialization.JsonOps;
import io.netty.buffer.ByteBuf;
import io.netty.buffer.Unpooled;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for LatexCraft Collar &amp; Leash:
 * opt-in consent rules (allow/deny/trust/untrust/release), LeashAttachment safety &amp; codec,
 * Hooke's-law elastic spring damping, hard snap at &gt;24 blocks, tether post distance clamping,
 * Netty ByteBuf packet payload roundtrip codec, and LeashClientCache lifecycle.
 */
class LeashPhysicsAndConsentTest {

    @AfterEach
    void clearClientCache() {
        LeashClientCache.clear();
    }

    @Test
    void consentDefaultsToSafeDenyAndEnforcesAllowDenyTrustUntrust() {
        UUID alice = UUID.fromString("11111111-1111-4111-8111-111111111111");
        UUID bob = UUID.fromString("22222222-2222-4222-8222-222222222222");

        // Safe by default: nobody can leash until explicit opt-in
        LeashConsentData data = LeashConsentData.EMPTY;
        assertFalse(data.allowAll());
        assertFalse(data.hasAnyConsent());
        assertTrue(data.trustedUuids().isEmpty());
        assertFalse(data.canBeLeashedBy(alice));
        assertFalse(data.canBeLeashedBy(null));

        // trust <player>: only trusted UUID allowed
        LeashConsentData trustedAlice = data.trust(alice);
        assertFalse(trustedAlice.allowAll());
        assertTrue(trustedAlice.hasAnyConsent());
        assertTrue(trustedAlice.isTrusted(alice));
        assertTrue(trustedAlice.canBeLeashedBy(alice));
        assertFalse(trustedAlice.canBeLeashedBy(bob));

        // untrust <player>: revokes that UUID
        LeashConsentData untrusted = trustedAlice.untrust(alice);
        assertFalse(untrusted.hasAnyConsent());
        assertFalse(untrusted.isTrusted(alice));
        assertFalse(untrusted.canBeLeashedBy(alice));

        // allow: permits everyone while preserving trusted set
        LeashConsentData allowed = trustedAlice.allow();
        assertTrue(allowed.allowAll());
        assertTrue(allowed.hasAnyConsent());
        assertTrue(allowed.canBeLeashedBy(alice));
        assertTrue(allowed.canBeLeashedBy(bob));
        assertTrue(allowed.isTrusted(alice));

        // deny: full opt-out disables allowAll AND clears trusted UUIDs
        LeashConsentData denied = allowed.deny();
        assertFalse(denied.allowAll());
        assertFalse(denied.hasAnyConsent());
        assertTrue(denied.trustedUuids().isEmpty());
        assertFalse(denied.canBeLeashedBy(alice));
        assertFalse(denied.canBeLeashedBy(bob));
    }

    @Test
    void attachmentRevocationAutoReleasesAndSelfReleasePreservesConsent() {
        UUID holder = UUID.fromString("33333333-3333-4333-8333-333333333333");
        BlockPos postPos = new BlockPos(15, 72, -30);

        LeashConsentData trusted = LeashConsentData.EMPTY.trust(holder);
        LeashAttachment held = LeashAttachment.EMPTY
                .withConsent(trusted)
                .attachToHolder(holder, 8.0, 0xFFCC1144);

        assertTrue(held.isLeashed());
        assertTrue(held.isHeldByEntity());
        assertTrue(held.isHeldBy(holder));
        assertFalse(held.isTetheredToBlock());
        assertEquals(8.0, held.maxLength(), 1.0e-6);
        assertEquals(0xFFCC1144, held.colorArgb());

        // Instant self-release (/latexcraft leash release or Shift+K) breaks leash but keeps consent
        LeashAttachment released = held.release();
        assertFalse(released.isLeashed());
        assertTrue(released.canBeLeashedBy(holder));

        // Revoking consent (untrust/deny) while actively held auto-releases the leash immediately
        LeashAttachment revoked = held.withConsent(trusted.untrust(holder));
        assertFalse(revoked.isLeashed());
        assertFalse(revoked.canBeLeashedBy(holder));

        // Anchoring to a tether post clears holder and tracks BlockPos
        LeashAttachment tethered = held.anchorToTether(postPos, 6.0, 0xFF14161A);
        assertTrue(tethered.isLeashed());
        assertFalse(tethered.isHeldByEntity());
        assertTrue(tethered.isTetheredToBlock());
        assertTrue(tethered.isTetheredAt(postPos));

        // Death preservation keeps consent but clears active tether/holder
        LeashAttachment afterDeath = tethered.copyPreservingConsentOnly();
        assertFalse(afterDeath.isLeashed());
        assertTrue(afterDeath.canBeLeashedBy(holder));

        // Codec JSON roundtrip for both held and tethered attachments
        JsonElement heldJson = LeashAttachment.CODEC.encodeStart(JsonOps.INSTANCE, held).getOrThrow();
        LeashAttachment heldDecoded = LeashAttachment.CODEC.parse(JsonOps.INSTANCE, heldJson).getOrThrow();
        assertEquals(held, heldDecoded);

        JsonElement tetheredJson = LeashAttachment.CODEC.encodeStart(JsonOps.INSTANCE, tethered).getOrThrow();
        LeashAttachment tetheredDecoded = LeashAttachment.CODEC.parse(JsonOps.INSTANCE, tetheredJson).getOrThrow();
        assertEquals(tethered, tetheredDecoded);
    }

    @Test
    void hookesLawElasticSpringPullAndOutwardRadialDamping() {
        assertEquals(6.0, LeashPhysics.DEFAULT_MAX_LENGTH, 1.0e-6);
        assertEquals(8.0, LeashPhysics.REINFORCED_MAX_LENGTH, 1.0e-6);
        assertEquals(8.0, LeashPhysics.effectiveMaxLength(6.0, true), 1.0e-6);
        assertEquals(6.0, LeashPhysics.effectiveMaxLength(6.0, false), 1.0e-6);

        // Within slack distance (dist=4 <= 6): zero pull, velocity unchanged
        LeashPhysics.PullResult slack = LeashPhysics.computeElasticPull(
                4.0, 64.0, 0.0,
                0.0, 64.0, 0.0,
                0.2, 0.0, -0.1,
                6.0
        );
        assertFalse(slack.pullApplied());
        assertFalse(slack.shouldSnap());
        assertEquals(0.0, slack.stretch(), 1.0e-6);
        assertEquals(0.2, slack.vx(), 1.0e-6);
        assertEquals(-0.1, slack.vz(), 1.0e-6);

        // Stretched beyond slack (dist=10, slack=6 -> stretch=4): pulls toward anchor (-X)
        LeashPhysics.PullResult stretchedStationary = LeashPhysics.computeElasticPull(
                10.0, 64.0, 0.0,
                0.0, 64.0, 0.0,
                0.0, 0.0, 0.0,
                6.0
        );
        assertTrue(stretchedStationary.pullApplied());
        assertFalse(stretchedStationary.shouldSnap());
        assertEquals(10.0, stretchedStationary.distance(), 1.0e-6);
        assertEquals(4.0, stretchedStationary.stretch(), 1.0e-6);
        assertEquals(-4.0 * LeashPhysics.DEFAULT_SPRING_STIFFNESS, stretchedStationary.vx(), 1.0e-6);
        assertEquals(0.0, stretchedStationary.vy(), 1.0e-6);
        assertEquals(0.0, stretchedStationary.vz(), 1.0e-6);

        // Moving away from anchor (+X while anchor is at 0) adds outward radial damping impulse
        LeashPhysics.PullResult movingAway = LeashPhysics.computeElasticPull(
                10.0, 64.0, 0.0,
                0.0, 64.0, 0.0,
                0.5, 0.0, 0.0,
                6.0
        );
        assertTrue(movingAway.pullApplied());
        double expectedImpulse = 4.0 * LeashPhysics.DEFAULT_SPRING_STIFFNESS
                + 0.5 * LeashPhysics.DEFAULT_RADIAL_DAMPING;
        assertEquals(0.5 - expectedImpulse, movingAway.vx(), 1.0e-6);

        // Result velocity is capped at MAX_RESULT_SPEED and stays strictly finite
        LeashPhysics.PullResult capped = LeashPhysics.computeElasticPull(
                20.0, 64.0, 0.0,
                0.0, 64.0, 0.0,
                -5.0, 0.0, 0.0,
                6.0
        );
        assertTrue(capped.velocity().length() <= LeashPhysics.MAX_RESULT_SPEED + 1.0e-6);
    }

    @Test
    void hardSnapTriggersStrictlyAboveTwentyFourBlocksOrNonFinite() {
        assertEquals(24.0, LeashPhysics.HARD_SNAP_DISTANCE, 1.0e-6);
        assertFalse(LeashPhysics.shouldSnap(24.0));
        assertTrue(LeashPhysics.shouldSnap(24.0001));
        assertTrue(LeashPhysics.shouldSnap(Double.NaN));
        assertTrue(LeashPhysics.shouldSnap(Double.POSITIVE_INFINITY));

        // At exactly 24.0 blocks -> still pulls, does not snap
        LeashPhysics.PullResult atBoundary = LeashPhysics.computeElasticPull(
                24.0, 64.0, 0.0,
                0.0, 64.0, 0.0,
                0.0, 0.0, 0.0,
                6.0
        );
        assertFalse(atBoundary.shouldSnap());
        assertTrue(atBoundary.pullApplied());

        // Above 24.0 blocks -> hard snap guard activates without pulling
        LeashPhysics.PullResult snapped = LeashPhysics.computeElasticPull(
                25.0, 64.0, 0.0,
                0.0, 64.0, 0.0,
                0.1, 0.0, 0.0,
                6.0
        );
        assertTrue(snapped.shouldSnap());
        assertFalse(snapped.pullApplied());

        // Non-finite inputs safely trigger snap and zero velocity
        LeashPhysics.PullResult nonFinite = LeashPhysics.computeElasticPull(
                Double.NaN, 64.0, 0.0,
                0.0, 64.0, 0.0,
                0.0, 0.0, 0.0,
                6.0
        );
        assertTrue(nonFinite.shouldSnap());
        assertEquals(0.0, nonFinite.vx());
    }

    @Test
    void tetherPostAnchorAndDistanceClamping() {
        BlockPos pos = new BlockPos(5, 70, -12);
        Vec3 anchor = LeashPhysics.computeTetherAnchor(pos);
        assertEquals(BlockTrapMath.TETHER_ANCHOR_OFFSET_Y, LeashPhysics.TETHER_ANCHOR_Y_OFFSET, 1.0e-6);
        assertEquals(5.5, anchor.x, 1.0e-6);
        assertEquals(70.90625, anchor.y, 1.0e-6);
        assertEquals(-11.5, anchor.z, 1.0e-6);

        assertEquals(0.0, LeashPhysics.clampTetherDistance(-3.0, 6.0), 1.0e-6);
        assertEquals(4.5, LeashPhysics.clampTetherDistance(4.5, 6.0), 1.0e-6);
        assertEquals(6.0, LeashPhysics.clampTetherDistance(15.0, 6.0), 1.0e-6);
        assertEquals(0.0, LeashPhysics.clampTetherDistance(Double.NaN, 6.0), 1.0e-6);

        // Inside sphere -> unchanged
        Vec3 inside = new Vec3(anchor.x + 3.0, anchor.y, anchor.z);
        assertEquals(inside, LeashPhysics.clampPositionToTether(inside, anchor, 6.0));

        // Outside sphere -> projected cleanly onto radius=6.0 sphere
        Vec3 outside = new Vec3(anchor.x + 12.0, anchor.y, anchor.z);
        Vec3 clamped = LeashPhysics.clampPositionToTether(outside, anchor, 6.0);
        assertEquals(anchor.x + 6.0, clamped.x, 1.0e-6);
        assertEquals(anchor.y, clamped.y, 1.0e-6);
        assertEquals(anchor.z, clamped.z, 1.0e-6);
        assertEquals(6.0, clamped.distanceTo(anchor), 1.0e-6);
    }

    @Test
    void leashPacketPayloadsRoundtripCleanlyOverNettyByteBuf() {
        // 1) Held-by-entity sync payload
        LeashNetwork.LeashSyncPayload toHolder =
                LeashNetwork.LeashSyncPayload.toHolder(101, 42, 0xFFFF2288);
        assertTrue(toHolder.isActive());
        LeashNetwork.LeashSyncPayload decodedHolder = roundtripSync(toHolder);
        assertEquals(toHolder, decodedHolder);
        assertEquals(101, decodedHolder.entityId());
        assertEquals(42, decodedHolder.holderEntityId());
        assertTrue(decodedHolder.tetherPos().isEmpty());
        assertEquals(0xFFFF2288, decodedHolder.colorArgb());

        // 2) Tethered-to-block sync payload
        BlockPos tether = new BlockPos(-128, 65, 4096);
        LeashNetwork.LeashSyncPayload toTether =
                LeashNetwork.LeashSyncPayload.toTether(202, tether, 0xFF14161A);
        assertTrue(toTether.isActive());
        LeashNetwork.LeashSyncPayload decodedTether = roundtripSync(toTether);
        assertEquals(toTether, decodedTether);
        assertEquals(-1, decodedTether.holderEntityId());
        assertEquals(Optional.of(tether), decodedTether.tetherPos());

        // 3) Detached sync payload
        LeashNetwork.LeashSyncPayload detached = LeashNetwork.LeashSyncPayload.detached(202);
        assertFalse(detached.isActive());
        assertEquals(detached, roundtripSync(detached));

        // 4) C2S Shift+K release payload
        ByteBuf buf = Unpooled.buffer();
        try {
            LeashNetwork.LeashReleasePayload.STREAM_CODEC.encode(buf, LeashNetwork.LeashReleasePayload.INSTANCE);
            LeashNetwork.LeashReleasePayload decodedRelease =
                    LeashNetwork.LeashReleasePayload.STREAM_CODEC.decode(buf);
            assertNotNull(decodedRelease);
            assertEquals(LeashNetwork.LeashReleasePayload.INSTANCE, decodedRelease);
            assertEquals(0, buf.readableBytes());
        } finally {
            buf.release();
        }
    }

    @Test
    void clientCacheTracksHolderTetherAndDetachLifecycle() {
        BlockPos post = new BlockPos(1, 64, 2);
        LeashClientCache.applySync(LeashNetwork.LeashSyncPayload.toHolder(10, 99, 0xFFAA00BB));
        LeashClientCache.applySync(LeashNetwork.LeashSyncPayload.toTether(20, post, 0xFF14161A));

        assertEquals(2, LeashClientCache.size());
        assertTrue(LeashClientCache.isLeashed(10));
        assertTrue(LeashClientCache.isLeashed(20));
        assertEquals(1, LeashClientCache.getEdgesForHolder(99).size());
        assertEquals(1, LeashClientCache.getEdgesForTether(post).size());

        // Detached sync removes edge cleanly
        LeashClientCache.applySync(LeashNetwork.LeashSyncPayload.detached(10));
        assertFalse(LeashClientCache.isLeashed(10));
        assertNull(LeashClientCache.getOrNull(10));
        assertEquals(1, LeashClientCache.size());

        // Self-edge (holder == entityId) and out-of-bounds tether Y (>4096) sanitize to inactive/detached
        LeashNetwork.LeashSyncPayload selfEdge = LeashNetwork.LeashSyncPayload.toHolder(55, 55, 0xFF14161A);
        assertFalse(selfEdge.isActive());
        LeashNetwork.LeashSyncPayload oobTether =
                LeashNetwork.LeashSyncPayload.toTether(56, new BlockPos(0, 9999, 0), 0xFF14161A);
        assertFalse(oobTether.isActive());
    }

    private static LeashNetwork.LeashSyncPayload roundtripSync(LeashNetwork.LeashSyncPayload payload) {
        ByteBuf buf = Unpooled.buffer();
        try {
            LeashNetwork.LeashSyncPayload.STREAM_CODEC.encode(buf, payload);
            LeashNetwork.LeashSyncPayload decoded = LeashNetwork.LeashSyncPayload.STREAM_CODEC.decode(buf);
            assertEquals(0, buf.readableBytes(), "StreamCodec should consume all encoded bytes");
            return decoded;
        } finally {
            buf.release();
        }
    }
}
