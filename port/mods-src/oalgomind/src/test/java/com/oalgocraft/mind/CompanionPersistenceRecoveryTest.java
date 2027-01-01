package com.oalgocraft.mind;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.mojang.serialization.JsonOps;
import com.oalgocraft.mind.companion.bridge.CompanionRpcHandler;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import com.oalgocraft.mind.companion.entity.CompanionSavedData;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.UUIDUtil;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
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

    @Test
    void nonDestructivePollNeverRespawnsOnlyExplicitRecoverMayRespawn() {
        Assertions.assertTrue(CompanionRpcHandler.allowsDestructiveRespawn("companion.recover"));
        Assertions.assertTrue(CompanionRpcHandler.allowsDestructiveRespawn("COMPANION.RECOVER"));
        Assertions.assertFalse(CompanionRpcHandler.allowsDestructiveRespawn("companion.status"));
        Assertions.assertFalse(CompanionRpcHandler.allowsDestructiveRespawn("companion.list"));
        Assertions.assertFalse(CompanionRpcHandler.allowsDestructiveRespawn("companion.teleport"));
        Assertions.assertFalse(CompanionRpcHandler.allowsDestructiveRespawn("companion.follow"));
        Assertions.assertFalse(CompanionRpcHandler.allowsDestructiveRespawn("companion.speak_audio"));
        Assertions.assertFalse(CompanionRpcHandler.allowsDestructiveRespawn(null));

        // Background poll (allowRespawn=false) reclaims from loaded chunk, but NEVER respawns if missing.
        Assertions.assertEquals(CompanionManager.RecoveryAction.RECLAIMED_FROM_CHUNK,
                CompanionManager.decideRecoveryAction(false, true, true, true, false, false));
        Assertions.assertEquals(CompanionManager.RecoveryAction.NOT_FOUND,
                CompanionManager.decideRecoveryAction(false, true, false, true, false, false));
    }

    @Test
    void recoveryGuardsBlockRespawnWhenEntitiesUnloadedOrCarriedByPlayer() {
        // Unloaded entity section -> defer respawn instead of duplicating.
        Assertions.assertEquals(CompanionManager.RecoveryAction.DEFERRED_ENTITIES_UNLOADED,
                CompanionManager.decideRecoveryAction(false, true, false, false, false, true));

        // Entity carried by an online player via CarryOn -> refuse respawn.
        Assertions.assertEquals(CompanionManager.RecoveryAction.BLOCKED_CARRIED_BY_PLAYER,
                CompanionManager.decideRecoveryAction(false, true, false, true, true, true));

        // Only when entities ARE loaded in the saved chunk, NOT carried, and explicit recover -> respawn.
        Assertions.assertEquals(CompanionManager.RecoveryAction.RESPAWNED_FROM_SAVED_DATA,
                CompanionManager.decideRecoveryAction(false, true, false, true, false, true));
    }

    @Test
    void carryOnNbtDetectionMatchesEntityIdAndUuidForms() {
        UUID targetId = UUID.randomUUID();
        UUID otherId = UUID.randomUUID();

        // CarryOn nested entity compound with id="oalgomind:ai_companion".
        CompoundTag carryTagById = new CompoundTag();
        CompoundTag entitySub = new CompoundTag();
        entitySub.putString("id", "oalgomind:ai_companion");
        carryTagById.put("entity", entitySub);
        Assertions.assertTrue(CompanionManager.nbtContainsCompanion(carryTagById, targetId));

        // CarryOn compound referencing companion UUID as IntArrayTag (standard MC 1.16+ UUID storage).
        CompoundTag carryTagByIntUuid = new CompoundTag();
        CompoundTag entitySub2 = new CompoundTag();
        entitySub2.putIntArray("UUID", UUIDUtil.uuidToIntArray(targetId));
        carryTagByIntUuid.put("CarryOnData", entitySub2);
        Assertions.assertTrue(CompanionManager.nbtContainsCompanion(carryTagByIntUuid, targetId));

        // Nested ListTag containing string UUID.
        CompoundTag carryTagByList = new CompoundTag();
        ListTag list = new ListTag();
        CompoundTag entry = new CompoundTag();
        entry.putString("CompanionUuid", targetId.toString());
        list.add(entry);
        carryTagByList.put("CarriedEntities", list);
        Assertions.assertTrue(CompanionManager.nbtContainsCompanion(carryTagByList, targetId));

        // Unrelated mob (pig with different UUID) must NOT block respawn.
        CompoundTag pigCarry = new CompoundTag();
        CompoundTag pigEntity = new CompoundTag();
        pigEntity.putString("id", "minecraft:pig");
        pigEntity.putIntArray("UUID", UUIDUtil.uuidToIntArray(otherId));
        pigCarry.put("entity", pigEntity);
        Assertions.assertFalse(CompanionManager.nbtContainsCompanion(pigCarry, targetId));
        Assertions.assertFalse(CompanionManager.nbtContainsCompanion(null, targetId));
    }

    @Test
    void antiDuplicationGuardPreservesRicherInventoryAndMatchesIdentity() {
        // Existing has 18 items, incoming duplicate has 0 -> keep existing, discard incoming.
        Assertions.assertEquals(CompanionManager.DuplicateResolution.KEEP_EXISTING_DISCARD_INCOMING,
                CompanionManager.resolveDuplicate(18, 0));
        // Existing duplicate has 0 items, incoming original has 18 -> keep incoming, discard existing.
        Assertions.assertEquals(CompanionManager.DuplicateResolution.KEEP_INCOMING_DISCARD_EXISTING,
                CompanionManager.resolveDuplicate(0, 18));
        // Tie -> preserve already-active entity.
        Assertions.assertEquals(CompanionManager.DuplicateResolution.KEEP_EXISTING_DISCARD_INCOMING,
                CompanionManager.resolveDuplicate(5, 5));

        UUID ownerA = UUID.randomUUID();
        UUID ownerB = UUID.randomUUID();
        Assertions.assertTrue(CompanionManager.isSameCompanionIdentity(
                ownerA.toString(), "CompanionOne", ownerA.toString(), "companionone"));
        Assertions.assertFalse(CompanionManager.isSameCompanionIdentity(
                ownerA.toString(), "CompanionOne", ownerB.toString(), "CompanionOne"));
        Assertions.assertFalse(CompanionManager.isSameCompanionIdentity(
                ownerA.toString(), "CompanionOne", ownerA.toString(), "CompanionTwo"));
        Assertions.assertFalse(CompanionManager.isSameCompanionIdentity(
                ownerA.toString(), "", ownerA.toString(), ""));
    }

    @Test
    void savedDataInventorySnapshotAndLegacyBackwardCompatAndItalianUtf8() {
        // SavedSnapshot hotbar clamping & empty checks.
        CompanionInventory.SavedSnapshot snap = new CompanionInventory.SavedSnapshot(42, List.of(), List.of(), List.of());
        Assertions.assertEquals(CompanionInventory.HOTBAR_SIZE - 1, snap.selectedHotbar());
        Assertions.assertTrue(snap.isEmpty());
        Assertions.assertEquals(0, snap.totalNonEmptySlots());

        // Legacy SavedCompanionRecord JSON (without "inventory" field) decodes cleanly with EMPTY snapshot.
        UUID compId = UUID.randomUUID();
        UUID ownerId = UUID.randomUUID();
        JsonObject legacyJson = new JsonObject();
        legacyJson.addProperty("uuid", compId.toString());
        legacyJson.addProperty("profile_id", "kaira");
        legacyJson.addProperty("name", "Compagna");
        legacyJson.addProperty("owner_uuid", ownerId.toString());
        legacyJson.addProperty("owner_name", "PlayerOne");
        legacyJson.addProperty("dimension_id", "minecraft:overworld");
        legacyJson.addProperty("x", 12.0);
        legacyJson.addProperty("y", 64.0);
        legacyJson.addProperty("z", -8.0);
        legacyJson.addProperty("last_seen_ms", 5000L);
        String italianText = "Perché così è più bello, sì!";
        JsonObject outfit = new JsonObject();
        outfit.addProperty("personality", italianText);
        legacyJson.addProperty("outfit_json", outfit.toString());

        CompanionSavedData.SavedCompanionRecord decoded = CompanionSavedData.SavedCompanionRecord.CODEC
                .parse(JsonOps.INSTANCE, legacyJson)
                .getOrThrow(IllegalStateException::new);
        Assertions.assertNotNull(decoded.inventory());
        Assertions.assertTrue(decoded.inventory().isEmpty());

        // Italian UTF-8 characters survive JSON + UTF-8 byte round-trip with zero replacement chars.
        String restoredPersonality = decoded.toRestoredProfile().personality();
        Assertions.assertEquals(italianText, restoredPersonality);
        byte[] utf8Bytes = restoredPersonality.getBytes(StandardCharsets.UTF_8);
        String redecoded = new String(utf8Bytes, StandardCharsets.UTF_8);
        Assertions.assertEquals(italianText, redecoded);
        Assertions.assertFalse(redecoded.contains("\uFFFD"));
    }
}
