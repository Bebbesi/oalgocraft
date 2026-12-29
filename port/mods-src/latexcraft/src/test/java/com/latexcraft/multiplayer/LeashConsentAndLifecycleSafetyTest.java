package com.latexcraft.multiplayer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.block.TetherPostBlock;
import com.latexcraft.leash.LeashAttachment;
import com.latexcraft.leash.LeashClientCache;
import com.latexcraft.leash.LeashConsentData;
import com.latexcraft.leash.LeashNetwork;
import com.latexcraft.leash.LeashPhysics;
import com.latexcraft.leash.LeashTickHandler;
import java.io.IOException;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.ParameterizedType;
import java.lang.reflect.Type;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.BlockPos;
import net.minecraft.core.GlobalPos;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.entity.EntityTravelToDimensionEvent;
import net.neoforged.neoforge.event.entity.living.LivingDeathEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

/**
 * Multiplayer consent enforcement, anti-griefing, cross-dimension / logout / kick / death cleanup,
 * and tether-post chunk unload/reload safety verification tests.
 */
class LeashConsentAndLifecycleSafetyTest {

    private static final Path PROJECT_ROOT = DedicatedServerSideSafetyTest.findProjectRoot();
    private static final Path LEASH_TICK_HANDLER_JAVA =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "leash", "LeashTickHandler.java"));
    private static final Path LEASH_REGISTRY_JAVA =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "leash", "LeashRegistry.java"));
    private static final Path LEASH_CLIENT_HANDLER_JAVA =
            PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft", "leash", "client", "LeashClientHandler.java"));

    @AfterEach
    void clearClientCache() {
        LeashClientCache.clear();
    }

    @Test
    void strictServerOptInConsentDeniesUnconsentedPlayersAndNulls() {
        UUID stranger = UUID.fromString("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa");
        UUID trustedFriend = UUID.fromString("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb");
        UUID secondFriend = UUID.fromString("cccccccc-cccc-4ccc-8ccc-cccccccccccc");

        // 1. Default state strictly denies everyone
        LeashConsentData consent = LeashConsentData.EMPTY;
        assertFalse(consent.allowAll());
        assertFalse(consent.hasAnyConsent());
        assertFalse(consent.canBeLeashedBy(stranger));
        assertFalse(consent.canBeLeashedBy(trustedFriend));
        assertFalse(consent.canBeLeashedBy(null));

        // 2. Null UUIDs inside collection constructors are safely stripped
        LeashConsentData sanitized = new LeashConsentData(false, Arrays.asList(null, trustedFriend, null));
        assertEquals(1, sanitized.trustedUuids().size());
        assertTrue(sanitized.isTrusted(trustedFriend));
        assertFalse(sanitized.isTrusted(null));

        // 3. Trust list grants access exclusively to trusted UUIDs
        LeashConsentData trustOnly = consent.trust(trustedFriend);
        assertTrue(trustOnly.hasAnyConsent());
        assertTrue(trustOnly.canBeLeashedBy(trustedFriend));
        assertFalse(trustOnly.canBeLeashedBy(stranger));
        assertFalse(trustOnly.canBeLeashedBy(secondFriend));

        // 4. allow() opens to all while retaining trusted list; withAllowAll(false) restores trust-only
        LeashConsentData open = trustOnly.allow();
        assertTrue(open.canBeLeashedBy(stranger));
        assertTrue(open.canBeLeashedBy(trustedFriend));
        LeashConsentData reverted = open.withAllowAll(false);
        assertFalse(reverted.canBeLeashedBy(stranger));
        assertTrue(reverted.canBeLeashedBy(trustedFriend));

        // 5. deny() clears BOTH allowAll and every trusted UUID
        LeashConsentData denied = open.trust(secondFriend).deny();
        assertFalse(denied.allowAll());
        assertFalse(denied.hasAnyConsent());
        assertTrue(denied.trustedUuids().isEmpty());
        assertFalse(denied.canBeLeashedBy(trustedFriend));
        assertFalse(denied.canBeLeashedBy(secondFriend));
        assertFalse(denied.canBeLeashedBy(stranger));
    }

    @Test
    void consentRevocationAndDeathImmediatelyClearActiveLeashLinks() {
        UUID holderA = UUID.fromString("12121212-1212-4121-8121-121212121212");
        UUID holderB = UUID.fromString("34343434-3434-4343-8343-343434343434");
        BlockPos tetherPost = new BlockPos(-128, 70, 256);

        LeashConsentData bothTrusted = LeashConsentData.EMPTY.trust(holderA).trust(holderB);
        LeashAttachment heldByA = LeashAttachment.EMPTY
                .withConsent(bothTrusted)
                .attachToHolder(holderA, 8.0, 0xFFE02060);

        // Untrusting an unrelated player does not break A's leash
        LeashAttachment stillHeldByA = heldByA.withConsent(bothTrusted.untrust(holderB));
        assertTrue(stillHeldByA.isHeldBy(holderA));
        assertFalse(stillHeldByA.canBeLeashedBy(holderB));

        // Untrusting active holder A immediately auto-releases the active leash
        LeashAttachment autoReleased = stillHeldByA.withConsent(stillHeldByA.consent().untrust(holderA));
        assertFalse(autoReleased.isLeashed());
        assertFalse(autoReleased.isHeldByEntity());
        assertFalse(autoReleased.consent().hasAnyConsent());

        // Anchoring to tether post -> death copyPreservingConsentOnly clears tether while preserving consent
        LeashAttachment tethered = heldByA.anchorToTether(tetherPost, 6.0, 0xFF14161A);
        assertTrue(tethered.isTetheredAt(tetherPost));
        assertFalse(tethered.isHeldByEntity());

        LeashAttachment respawned = tethered.copyPreservingConsentOnly();
        assertFalse(respawned.isLeashed());
        assertTrue(respawned.holderUuid().isEmpty());
        assertTrue(respawned.tetherPos().isEmpty());
        assertEquals(bothTrusted, respawned.consent());

        // Self-release always breaks tethered link immediately while preserving consent
        LeashAttachment selfFreed = tethered.release();
        assertFalse(selfFreed.isLeashed());
        assertEquals(bothTrusted, selfFreed.consent());
    }

    @Test
    void lifecycleCleanupHooksCoverDeathLogoutKickCrossDimAndChunkUnload() throws Exception {
        // 1. Verify TETHERED_AT_POS reverse index is dimension-scoped (GlobalPos), preventing
        //    Overworld/Nether BlockPos collisions across dimensions.
        Field tetheredField = LeashTickHandler.class.getDeclaredField("TETHERED_AT_POS");
        Type genericType = tetheredField.getGenericType();
        assertTrue(genericType instanceof ParameterizedType, "TETHERED_AT_POS must be parameterized Map");
        ParameterizedType mapType = (ParameterizedType) genericType;
        assertEquals(GlobalPos.class, mapType.getActualTypeArguments()[0],
                "TETHERED_AT_POS key must be dimension-scoped GlobalPos to prevent cross-dim BlockPos collisions");

        // 2. Verify all required server lifecycle handlers exist with exact NeoForge event signatures
        assertHasEventHandler("onLivingDeath", LivingDeathEvent.class);
        assertHasEventHandler("onPlayerLoggedOut", PlayerEvent.PlayerLoggedOutEvent.class);
        assertHasEventHandler("onPlayerChangedDimension", PlayerEvent.PlayerChangedDimensionEvent.class);
        assertHasEventHandler("onEntityTravelToDimension", EntityTravelToDimensionEvent.class);
        assertHasEventHandler("onEntityLeaveLevel", EntityLeaveLevelEvent.class);
        assertHasEventHandler("onStartTracking", PlayerEvent.StartTracking.class);
        assertHasEventHandler("onServerStopped", ServerStoppedEvent.class);

        // 3. Verify LeashRegistry.init() wires every lifecycle event listener + TetherPost hooks
        String registryCode = DedicatedServerSideSafetyTest.stripCommentsAndStrings(
                Files.readString(LEASH_REGISTRY_JAVA, StandardCharsets.UTF_8));
        for (String expectedHook : List.of(
                "LeashTickHandler::onEntityTick",
                "LeashTickHandler::onLivingDeath",
                "LeashTickHandler::onPlayerLoggedOut",
                "LeashTickHandler::onPlayerChangedDimension",
                "LeashTickHandler::onEntityTravelToDimension",
                "LeashTickHandler::onEntityLeaveLevel",
                "LeashTickHandler::onStartTracking",
                "LeashTickHandler::onServerStopped",
                "TetherPostBlock.setRemovedHandler",
                "TetherPostBlock.setInteractHandler"
        )) {
            assertTrue(registryCode.contains(expectedHook),
                    "LeashRegistry.init() must wire lifecycle hook: " + expectedHook);
        }

        // 4. Verify LeashTickHandler guards chunk unload (isLoaded, unconditional unindex, CHANGED_DIMENSION),
        //    defense-in-depth tether consent, and server-side anchor distance check
        String handlerCode = DedicatedServerSideSafetyTest.stripCommentsAndStrings(
                Files.readString(LEASH_TICK_HANDLER_JAVA, StandardCharsets.UTF_8));
        assertTrue(handlerCode.contains("serverLevel.isLoaded(tetherPos)"),
                "onEntityTick must check serverLevel.isLoaded(tetherPos) to avoid force-loading unloaded tether chunks");
        assertTrue(handlerCode.contains("RemovalReason.CHANGED_DIMENSION"),
                "onEntityLeaveLevel must detach entities transitioning across dimensions");
        assertTrue(handlerCode.contains("data.consent().hasAnyConsent()"),
                "onEntityTick must enforce defense-in-depth consent check for block-tethered players");
        assertTrue(handlerCode.contains("LeashPhysics.shouldSnap(dist, snapDist)"),
                "handleTetherBlockInteract must validate server-side distance bounds before anchoring");

        // 5. Verify client cache cleans up on disconnect, entity leave, and level unload (dim change)
        String clientHandlerCode = DedicatedServerSideSafetyTest.stripCommentsAndStrings(
                Files.readString(LEASH_CLIENT_HANDLER_JAVA, StandardCharsets.UTF_8));
        assertTrue(clientHandlerCode.contains("ClientPlayerNetworkEvent.LoggingOut"));
        assertTrue(clientHandlerCode.contains("EntityLeaveLevelEvent"));
        assertTrue(clientHandlerCode.contains("LevelEvent.Unload"));
    }

    @Test
    void tetherAnchorAlignmentDistanceSnapAndClientCacheMultiEntityCleanup() {
        // TetherPostBlock anchor coordinate must match LeashPhysics.computeTetherAnchor 1:1
        BlockPos pos = new BlockPos(-45, 80, 123);
        Vec3 blockAnchor = TetherPostBlock.getAnchorPosition(pos);
        Vec3 physicsAnchor = LeashPhysics.computeTetherAnchor(pos);
        assertEquals(blockAnchor.x, physicsAnchor.x, 1.0e-9);
        assertEquals(blockAnchor.y, physicsAnchor.y, 1.0e-9);
        assertEquals(blockAnchor.z, physicsAnchor.z, 1.0e-9);

        // Hard snap distance guard (e.g. sudden teleport > 24 blocks) immediately flags snap
        LeashPhysics.PullResult withinSnap = LeashPhysics.computeElasticPull(
                20.0, 64.0, 0.0, 0.0, 64.0, 0.0, 0.0, 0.0, 0.0, 6.0);
        assertFalse(withinSnap.shouldSnap());
        assertTrue(withinSnap.pullApplied());

        LeashPhysics.PullResult beyondSnap = LeashPhysics.computeElasticPull(
                24.1, 64.0, 0.0, 0.0, 64.0, 0.0, 0.0, 0.0, 0.0, 6.0);
        assertTrue(beyondSnap.shouldSnap());
        assertFalse(beyondSnap.pullApplied());

        // Multi-entity client cache tracking + selective remove + disconnect clear
        LeashClientCache.applySync(LeashNetwork.LeashSyncPayload.toHolder(101, 5, 0xFFCC1144));
        LeashClientCache.applySync(LeashNetwork.LeashSyncPayload.toHolder(102, 5, 0xFF14161A));
        LeashClientCache.applySync(LeashNetwork.LeashSyncPayload.toTether(103, pos, 0xFF22AACC));
        assertEquals(3, LeashClientCache.size());
        assertEquals(2, LeashClientCache.getEdgesForHolder(5).size());
        assertEquals(1, LeashClientCache.getEdgesForTether(pos).size());

        // Detaching one entity leaves other edges untouched
        LeashClientCache.applySync(LeashNetwork.LeashSyncPayload.detached(101));
        assertFalse(LeashClientCache.isLeashed(101));
        assertEquals(2, LeashClientCache.size());

        // Entity leave level removes stale entry
        LeashClientCache.remove(103);
        assertEquals(0, LeashClientCache.getEdgesForTether(pos).size());
        assertEquals(1, LeashClientCache.size());

        // Logout / level unload clears all remaining edges
        LeashClientCache.clear();
        assertEquals(0, LeashClientCache.size());
        assertEquals(Optional.empty(), LeashClientCache.get(102));
    }

    private static void assertHasEventHandler(String methodName, Class<?> eventType) throws NoSuchMethodException {
        Method m = LeashTickHandler.class.getDeclaredMethod(methodName, eventType);
        assertNotNull(m, "Missing LeashTickHandler." + methodName + "(" + eventType.getSimpleName() + ")");
    }
}
