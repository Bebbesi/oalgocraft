package com.oalgocraft.mind;

import com.google.gson.JsonElement;
import com.mojang.serialization.JsonOps;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.CompanionSavedData;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.world.entity.Entity;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for companion persistence ({@link CompanionSavedData}),
 * removal-reason semantics, auto-follow teleport triggers, and recovery fallback logic.
 */
class CompanionPersistenceRecoveryTest {

    @Test
    void removalSemanticsPreserveOnChunkUnloadAndDimensionChangeAndDeleteOnDestroy() {
        Assertions.assertTrue(CompanionSavedData.shouldPreserveOnRemoval(Entity.RemovalReason.UNLOADED_TO_CHUNK));
        Assertions.assertTrue(CompanionSavedData.shouldPreserveOnRemoval(Entity.RemovalReason.CHANGED_DIMENSION));
        Assertions.assertTrue(CompanionSavedData.shouldPreserveOnRemoval(Entity.RemovalReason.UNLOADED_WITH_PLAYER));
        Assertions.assertTrue(CompanionSavedData.shouldPreserveOnRemoval(null));

        Assertions.assertFalse(CompanionSavedData.shouldPreserveOnRemoval(Entity.RemovalReason.KILLED));
        Assertions.assertFalse(CompanionSavedData.shouldPreserveOnRemoval(Entity.RemovalReason.DISCARDED));

        CompanionSavedData data = new CompanionSavedData();
        UUID compId = UUID.randomUUID();
        UUID ownerId = UUID.randomUUID();
        CompanionSavedData.SavedCompanionRecord initial = new CompanionSavedData.SavedCompanionRecord(
                compId, "kaira", "Azy", ownerId.toString(), "OwnerOne",
                "minecraft:overworld", 10.5, 64.0, -20.25, 1000L, "{}");
        data.upsert(initial);
        Assertions.assertEquals(1, data.size());

        // UNLOADED_TO_CHUNK preserves and updates latest coordinates/dimension.
        CompanionSavedData.SavedCompanionRecord moved = initial.withLocation(
                "minecraft:the_nether", -48.2, 71.0, 112.9, 2000L);
        boolean preservedUnload = data.applyRemovalSemantics(compId, Entity.RemovalReason.UNLOADED_TO_CHUNK, moved);
        Assertions.assertTrue(preservedUnload);
        Assertions.assertEquals(1, data.size());
        CompanionSavedData.SavedCompanionRecord afterUnload = data.get(compId).orElseThrow();
        Assertions.assertEquals("minecraft:the_nether", afterUnload.dimensionId());
        Assertions.assertEquals(-48.2, afterUnload.x(), 1e-6);
        Assertions.assertEquals(-4, afterUnload.chunkX());
        Assertions.assertEquals(7, afterUnload.chunkZ());

        // CHANGED_DIMENSION also preserves the record.
        CompanionSavedData.SavedCompanionRecord dimMoved = afterUnload.withLocation(
                "minecraft:the_end", 0.5, 65.0, 0.5, 3000L);
        boolean preservedDim = data.applyRemovalSemantics(compId, Entity.RemovalReason.CHANGED_DIMENSION, dimMoved);
        Assertions.assertTrue(preservedDim);
        Assertions.assertEquals("minecraft:the_end", data.get(compId).orElseThrow().dimensionId());

        // KILLED deletes the saved record.
        boolean preservedKilled = data.applyRemovalSemantics(compId, Entity.RemovalReason.KILLED, dimMoved);
        Assertions.assertFalse(preservedKilled);
        Assertions.assertTrue(data.get(compId).isEmpty());
        Assertions.assertEquals(0, data.size());

        // DISCARDED also deletes the saved record.
        data.upsert(initial);
        Assertions.assertEquals(1, data.size());
        boolean preservedDiscarded = data.applyRemovalSemantics(compId, Entity.RemovalReason.DISCARDED, initial);
        Assertions.assertFalse(preservedDiscarded);
        Assertions.assertEquals(0, data.size());
    }

    @Test
    void savedDataCodecRoundTripAndProfileRestoration() {
        UUID compId = UUID.randomUUID();
        UUID ownerId = UUID.randomUUID();
        CompanionProfile profile = CompanionProfile.PRESET_KAIRA
                .withOwner(ownerId, "OwnerOne")
                .withName("Azy")
                .withFbxModel("sample_dragon_avatar")
                .withFbxPose("sit")
                .withFbxMenuJson("{\"Wings\":1.0,\"Tail\":1.0}")
                .withFavoriteOutfits(Map.of("default", "{\"fbxModel\":\"sample_dragon_avatar\"}"));

        String outfitJson = CompanionSavedData.SavedCompanionRecord.serializeOutfitJson(
                profile, OalgoCompanionEntity.COMBAT_STYLE_RANGED);
        CompanionSavedData.SavedCompanionRecord rec = new CompanionSavedData.SavedCompanionRecord(
                compId, profile.id(), profile.name(), ownerId.toString(), "OwnerOne",
                "minecraft:overworld", 123.5, 70.0, -456.25, 1735689600000L, outfitJson);

        CompanionSavedData original = new CompanionSavedData();
        original.upsert(rec);

        JsonElement encoded = CompanionSavedData.CODEC.encodeStart(JsonOps.INSTANCE, original)
                .getOrThrow(IllegalStateException::new);
        CompanionSavedData decoded = CompanionSavedData.CODEC.parse(JsonOps.INSTANCE, encoded)
                .getOrThrow(IllegalStateException::new);

        Assertions.assertEquals(1, decoded.size());
        CompanionSavedData.SavedCompanionRecord roundTripped = decoded.get(compId).orElseThrow();
        Assertions.assertEquals(rec, roundTripped);

        CompanionProfile restored = roundTripped.toRestoredProfile();
        Assertions.assertEquals("Azy", restored.name());
        Assertions.assertEquals(ownerId.toString(), restored.ownerUuid());
        Assertions.assertEquals("OwnerOne", restored.ownerName());
        Assertions.assertEquals("sample_dragon_avatar", restored.fbxModel());
        Assertions.assertEquals("sit", restored.fbxPose());
        Assertions.assertEquals(1.0f, CompanionProfile.parseFbxMenuOverrides(restored.fbxMenuJson()).get("Wings"));
        Assertions.assertEquals(OalgoCompanionEntity.COMBAT_STYLE_RANGED, roundTripped.restoredCombatStyle());
    }

    @Test
    void savedDataMatchingSupportsUuidNamePrefixAndOwnerRestriction() {
        UUID ownerA = UUID.randomUUID();
        UUID ownerB = UUID.randomUUID();
        UUID compA = UUID.randomUUID();
        UUID compB = UUID.randomUUID();

        CompanionSavedData data = new CompanionSavedData();
        data.upsert(new CompanionSavedData.SavedCompanionRecord(
                compA, "kaira", "Azy", ownerA.toString(), "PlayerA",
                "minecraft:overworld", 0, 64, 0, 1000L, "{}"));
        data.upsert(new CompanionSavedData.SavedCompanionRecord(
                compB, "scout", "Nova", ownerB.toString(), "PlayerB",
                "minecraft:overworld", 100, 64, 100, 2000L, "{}"));

        // Exact UUID match.
        Assertions.assertEquals(Optional.of(compA),
                data.findMatching(ownerA, compA.toString(), true).map(CompanionSavedData.SavedCompanionRecord::uuid));
        // Restricted owner cannot access another owner's companion.
        Assertions.assertTrue(data.findMatching(ownerA, compB.toString(), true).isEmpty());
        // Unrestricted OP/console can access any companion by name or prefix.
        Assertions.assertEquals(Optional.of(compB),
                data.findMatching(ownerA, "Nov", false).map(CompanionSavedData.SavedCompanionRecord::uuid));
        // Blank query prefers requester's own companion.
        Assertions.assertEquals(Optional.of(compA),
                data.findMatching(ownerA, "", false).map(CompanionSavedData.SavedCompanionRecord::uuid));
    }

    @Test
    void autoFollowTeleportTriggerLogic() {
        double maxDist = OalgoCompanionEntity.AUTO_FOLLOW_TELEPORT_DISTANCE;

        // FOLLOW mode, no active task, different dimension -> always teleport.
        Assertions.assertTrue(OalgoCompanionEntity.shouldAutoFollowTeleport(
                true, false, false, 0.0, maxDist));
        // FOLLOW mode, no active task, same dimension, > 48 blocks -> teleport.
        Assertions.assertTrue(OalgoCompanionEntity.shouldAutoFollowTeleport(
                true, false, true, 49.0 * 49.0, maxDist));
        // FOLLOW mode, no active task, same dimension, exactly 48 blocks -> do not teleport yet.
        Assertions.assertFalse(OalgoCompanionEntity.shouldAutoFollowTeleport(
                true, false, true, 48.0 * 48.0, maxDist));
        // FOLLOW mode, no active task, close -> do not teleport.
        Assertions.assertFalse(OalgoCompanionEntity.shouldAutoFollowTeleport(
                true, false, true, 10.0 * 10.0, maxDist));
        // Non-FOLLOW mode (e.g. STAY/IDLE) -> never auto-follow teleport.
        Assertions.assertFalse(OalgoCompanionEntity.shouldAutoFollowTeleport(
                false, false, false, Double.POSITIVE_INFINITY, maxDist));
        Assertions.assertFalse(OalgoCompanionEntity.shouldAutoFollowTeleport(
                false, false, true, 200.0 * 200.0, maxDist));
        // Active task in progress -> do not interrupt task with auto-follow teleport.
        Assertions.assertFalse(OalgoCompanionEntity.shouldAutoFollowTeleport(
                true, true, false, Double.POSITIVE_INFINITY, maxDist));
        Assertions.assertFalse(OalgoCompanionEntity.shouldAutoFollowTeleport(
                true, true, true, 200.0 * 200.0, maxDist));
    }

    @Test
    void recoveryFallbackDecisionAndRpcRegistration() {
        Assertions.assertEquals(CompanionManager.RecoveryAction.ALREADY_ACTIVE,
                CompanionManager.decideRecoveryAction(true, true, true));
        Assertions.assertEquals(CompanionManager.RecoveryAction.ALREADY_ACTIVE,
                CompanionManager.decideRecoveryAction(true, false, false));
        Assertions.assertEquals(CompanionManager.RecoveryAction.RECLAIMED_FROM_CHUNK,
                CompanionManager.decideRecoveryAction(false, true, true));
        Assertions.assertEquals(CompanionManager.RecoveryAction.RESPAWNED_FROM_SAVED_DATA,
                CompanionManager.decideRecoveryAction(false, true, false));
        Assertions.assertEquals(CompanionManager.RecoveryAction.NOT_FOUND,
                CompanionManager.decideRecoveryAction(false, false, false));

        Assertions.assertTrue(CompanionRpcHandler.ALL_METHODS.contains("companion.recover"));
    }
}
