package com.oalgocraft.mind.companion.entity;

import com.google.gson.JsonObject;
import com.mojang.serialization.JsonOps;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.core.UUIDUtil;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtOps;
import net.minecraft.nbt.Tag;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.Test;

/**
 * Unit tests for Wave 13 Track 1 entity-tick, dirty-flag NBT/profile serialization,
 * zero-allocation UUID/string matching, and strict server-side bytecode hygiene across
 * {@link OalgoCompanionEntity}, {@link CompanionManager}, {@link CompanionProfile},
 * and {@link CompanionSavedData}.
 */
class CompanionEntityTickOptTest {

    // -------------------------------------------------------------------------
    // 1. CompanionSavedData dirty-flag & NBT caching
    // -------------------------------------------------------------------------

    @Test
    void savedDataDirtyFlagSkipsUnchangedUpsertsAndCachesNbtEncoding() {
        UUID compId = UUID.randomUUID();
        UUID ownerId = UUID.randomUUID();
        CompanionProfile profile = CompanionProfile.PRESET_KAIRA
                .withOwner(ownerId, "OwnerOne")
                .withName("Azy")
                .withFbxModel("dragon_avatar")
                .withFbxPose("sit")
                .withFbxMenuJson("{\"Wings\":1.0,\"Tail\":1.0}")
                .withFavoriteOutfits(Map.of("casual", "{\"fbxModel\":\"dragon_avatar\"}"));

        String outfitJson = CompanionSavedData.SavedCompanionRecord.serializeOutfitJson(
                profile, OalgoCompanionEntity.COMBAT_STYLE_MELEE);
        CompanionSavedData.SavedCompanionRecord rec1 = new CompanionSavedData.SavedCompanionRecord(
                compId, profile.id(), profile.name(), ownerId.toString(), "OwnerOne",
                "minecraft:overworld", 12.5, 64.0, -30.25, 1000L, outfitJson);

        CompanionSavedData data = new CompanionSavedData();
        Assertions.assertFalse(data.isDirty());
        Assertions.assertFalse(data.isSerializationDirty());
        Assertions.assertEquals(0L, data.stateVersion());

        // First upsert marks dirty & bumps stateVersion.
        data.upsert(rec1);
        Assertions.assertTrue(data.isDirty());
        Assertions.assertTrue(data.isSerializationDirty());
        Assertions.assertEquals(1L, data.stateVersion());
        Assertions.assertTrue(data.contains(compId));

        // First NBT encode executes CODEC once.
        Tag nbt1 = data.encodeNbtIfDirty();
        Assertions.assertEquals(1, data.nbtEncodeCount());
        data.markClean();
        Assertions.assertFalse(data.isDirty());
        Assertions.assertFalse(data.isSerializationDirty());

        // Re-upserting the exact same record must be a complete no-op (stays clean).
        data.upsert(rec1);
        Assertions.assertFalse(data.isDirty());
        Assertions.assertEquals(1L, data.stateVersion());

        // Upserting with only a newer lastSeenMs via upsertIfChanged skips dirtying & re-encoding.
        CompanionSavedData.SavedCompanionRecord sameStateNewTime = rec1.withLocation(
                rec1.dimensionId(), rec1.x(), rec1.y(), rec1.z(), 999_999L);
        Assertions.assertTrue(rec1.hasSamePersistentState(sameStateNewTime));
        Assertions.assertFalse(data.upsertIfChanged(sameStateNewTime));
        Assertions.assertFalse(data.isDirty());
        Assertions.assertEquals(1L, data.stateVersion());

        // Repeated encodeNbtIfDirty while clean returns the exact cached Tag without re-encoding.
        for (int i = 0; i < 50; i++) {
            Assertions.assertSame(nbt1, data.encodeNbtIfDirty());
        }
        Assertions.assertEquals(1, data.nbtEncodeCount());

        // Cached allRecords() returns the same immutable list instance when unchanged.
        List<CompanionSavedData.SavedCompanionRecord> sorted1 = data.allRecords();
        List<CompanionSavedData.SavedCompanionRecord> sorted2 = data.allRecords();
        Assertions.assertSame(sorted1, sorted2);

        // Moving the companion marks dirty, invalidates caches, and triggers a fresh NBT encode.
        CompanionSavedData.SavedCompanionRecord moved = rec1.withLocation(
                "minecraft:the_nether", 42.0, 70.0, 88.5, 2000L);
        Assertions.assertFalse(rec1.hasSamePersistentState(moved));
        Assertions.assertTrue(data.upsertIfChanged(moved));
        Assertions.assertTrue(data.isDirty());
        Assertions.assertEquals(2L, data.stateVersion());

        Tag nbt2 = data.encodeNbtIfDirty();
        Assertions.assertEquals(2, data.nbtEncodeCount());
        Assertions.assertNotSame(nbt1, nbt2);

        // Decoded data from cached NBT matches moved state and starts clean.
        CompanionSavedData decoded = CompanionSavedData.CODEC.parse(NbtOps.INSTANCE, nbt2)
                .getOrThrow(IllegalStateException::new);
        Assertions.assertFalse(decoded.isDirty());
        Assertions.assertEquals(1, decoded.size());
        Assertions.assertEquals(moved, decoded.get(compId).orElseThrow());

        // Removing a non-existent UUID does not mark dirty.
        data.markClean();
        Assertions.assertFalse(data.remove(UUID.randomUUID()));
        Assertions.assertFalse(data.isDirty());

        // Removing an existing UUID marks dirty and clears record.
        Assertions.assertTrue(data.remove(compId));
        Assertions.assertTrue(data.isDirty());
        Assertions.assertFalse(data.contains(compId));
    }

    @Test
    void savedDataCaseInsensitiveLookupAndOwnerQueriesStayExact() {
        UUID ownerA = UUID.randomUUID();
        UUID ownerB = UUID.randomUUID();
        UUID comp1 = UUID.randomUUID();
        UUID comp2 = UUID.randomUUID();
        UUID comp3 = UUID.randomUUID();

        CompanionSavedData data = new CompanionSavedData();
        data.upsert(new CompanionSavedData.SavedCompanionRecord(
                comp1, "kaira", "AzyPrime", ownerA.toString().toUpperCase(Locale.ROOT), "PlayerA",
                "minecraft:overworld", 0, 64, 0, 1000L, "{}"));
        data.upsert(new CompanionSavedData.SavedCompanionRecord(
                comp2, "scout", "Azy", ownerA.toString(), "PlayerA",
                "minecraft:overworld", 10, 64, 10, 3000L, "{}"));
        data.upsert(new CompanionSavedData.SavedCompanionRecord(
                comp3, "guard", "Sentinel", ownerB.toString(), "PlayerB",
                "minecraft:overworld", 20, 64, 20, 5000L, "{}"));

        // Sorted descending by lastSeenMs.
        List<CompanionSavedData.SavedCompanionRecord> forA = data.findForOwner(ownerA);
        Assertions.assertEquals(2, forA.size());
        Assertions.assertEquals(comp2, forA.get(0).uuid());
        Assertions.assertEquals(comp1, forA.get(1).uuid());
        Assertions.assertTrue(data.findForOwner(UUID.randomUUID()).isEmpty());

        // Exact case-insensitive match beats prefix match.
        Assertions.assertEquals(Optional.of(comp2),
                data.findMatching(ownerA, "aZy", true).map(CompanionSavedData.SavedCompanionRecord::uuid));
        Assertions.assertEquals(Optional.of(comp1),
                data.findMatching(ownerA, "AZYPR", true).map(CompanionSavedData.SavedCompanionRecord::uuid));
        // Blank query returns most-recently-seen owned companion.
        Assertions.assertEquals(Optional.of(comp2),
                data.findMatching(ownerA, "", true).map(CompanionSavedData.SavedCompanionRecord::uuid));
        // Restricted owner cannot see ownerB's companion.
        Assertions.assertTrue(data.findMatching(ownerA, "Sentinel", true).isEmpty());
        // Unrestricted caller resolves ownerB's companion.
        Assertions.assertEquals(Optional.of(comp3),
                data.findMatching(ownerA, "sent", false).map(CompanionSavedData.SavedCompanionRecord::uuid));

        // JSON codec round-trip remains 100% compatible.
        var jsonEl = CompanionSavedData.CODEC.encodeStart(JsonOps.INSTANCE, data)
                .getOrThrow(IllegalStateException::new);
        CompanionSavedData fromJson = CompanionSavedData.CODEC.parse(JsonOps.INSTANCE, jsonEl)
                .getOrThrow(IllegalStateException::new);
        Assertions.assertEquals(3, fromJson.size());
    }

    // -------------------------------------------------------------------------
    // 2. CompanionProfile dirty-flag NBT/JSON serialization & zero-alloc paths
    // -------------------------------------------------------------------------

    @Test
    void profileNbtDirtyTrackerOnlyReSerializesWhenStateChanges() {
        UUID ownerId = UUID.randomUUID();
        CompanionProfile.VoiceProfile customVoice = new CompanionProfile.VoiceProfile(
                "it-IT-ElsaNeural", "it", 1.15f, -1.5f, 1.2f, "cheerful", false);
        CompanionProfile p1 = CompanionProfile.PRESET_KAIRA
                .withOwner(ownerId, "OwnerOne")
                .withName("Azy")
                .withPersonality("Perché così è più veloce e affidabile!")
                .withFbxModel("dragon_avatar")
                .withFbxPose("sit_cross")
                .withFbxMenuJson("{\"Wings\":1.0,\"Jacket\":0.0}")
                .withGoGoLoco(-0.25f, true, false)
                .withAutoEmotes(false)
                .withAutoIdlePose(false)
                .withIdleDelaySec(45)
                .withFavoriteOutfit("combat", "{\"fbxModel\":\"dragon_avatar\",\"fbxPose\":\"\"}")
                .withVoiceProfile(customVoice);

        // Full NBT round-trip preserves all 20 fields faithfully.
        CompoundTag directTag = p1.toNbt();
        CompanionProfile restored = CompanionProfile.fromNbt(directTag);
        Assertions.assertEquals(p1, restored);

        // Dirty tracker serializes once and reuses cached CompoundTag & outfit JSON while clean.
        CompanionProfile.NbtDirtyTracker tracker = new CompanionProfile.NbtDirtyTracker();
        Assertions.assertTrue(tracker.isNbtDirty(p1));
        Assertions.assertTrue(tracker.isOutfitDirty(p1, OalgoCompanionEntity.COMBAT_STYLE_AUTO));

        CompoundTag nbt1 = tracker.getOrSerializeNbt(p1);
        Assertions.assertFalse(tracker.isNbtDirty(p1));
        Assertions.assertEquals(1, tracker.nbtSerializationCount());
        Assertions.assertSame(nbt1, tracker.getOrSerializeNbt(p1));
        Assertions.assertSame(nbt1, tracker.getOrSerializeNbt(restored));
        Assertions.assertEquals(1, tracker.nbtSerializationCount());

        String outfit1 = tracker.getOrSerializeOutfitJson(p1, OalgoCompanionEntity.COMBAT_STYLE_MELEE);
        Assertions.assertFalse(tracker.isOutfitDirty(p1, OalgoCompanionEntity.COMBAT_STYLE_MELEE));
        Assertions.assertEquals(1, tracker.outfitSerializationCount());
        Assertions.assertSame(outfit1, tracker.getOrSerializeOutfitJson(p1, "MELEE"));
        Assertions.assertSame(outfit1, tracker.getOrSerializeOutfitJson(restored, "melee"));
        Assertions.assertEquals(1, tracker.outfitSerializationCount());

        // Changing combat style dirties outfit JSON only (not profile NBT).
        Assertions.assertTrue(tracker.isOutfitDirty(p1, OalgoCompanionEntity.COMBAT_STYLE_RANGED));
        String outfit2 = tracker.getOrSerializeOutfitJson(p1, OalgoCompanionEntity.COMBAT_STYLE_RANGED);
        Assertions.assertEquals(2, tracker.outfitSerializationCount());
        Assertions.assertNotEquals(outfit1, outfit2);
        Assertions.assertEquals(1, tracker.nbtSerializationCount());

        // Changing a profile field dirties both NBT and outfit JSON.
        CompanionProfile p2 = p1.withFbxPose("lay");
        Assertions.assertTrue(tracker.isNbtDirty(p2));
        CompoundTag nbt2 = tracker.getOrSerializeNbt(p2);
        Assertions.assertEquals(2, tracker.nbtSerializationCount());
        Assertions.assertEquals("lay", CompanionProfile.fromNbt(nbt2).fbxPose());

        String outfit3 = tracker.getOrSerializeOutfitJson(p2, OalgoCompanionEntity.COMBAT_STYLE_RANGED);
        Assertions.assertEquals(3, tracker.outfitSerializationCount());
        Assertions.assertTrue(outfit3.contains("\"fbxPose\":\"lay\""));

        // Explicit markDirty() forces re-serialization.
        tracker.markDirty();
        Assertions.assertTrue(tracker.isNbtDirty(p2));
        tracker.getOrSerializeNbt(p2);
        Assertions.assertEquals(3, tracker.nbtSerializationCount());
    }

    @Test
    void profileNoOpWithersFastSerializersAndZeroAllocUuidParsing() {
        UUID id = UUID.randomUUID();
        CompanionProfile p = CompanionProfile.PRESET_KAIRA
                .withOwner(id, "PlayerOne")
                .withFbxModel("dragon_avatar")
                .withFbxPose("sit")
                .withFbxMenuJson("{\"Wings\":1.0}")
                .withGoGoLoco(0.25f, true, false)
                .withFavoriteOutfit("default", "{\"fbxModel\":\"dragon_avatar\"}");

        // No-op withers return `this` with zero allocation.
        Assertions.assertSame(p, p.withName("Kaira"));
        Assertions.assertSame(p, p.withRole(p.role()));
        Assertions.assertSame(p, p.withSkin(p.skinId(), p.slim()));
        Assertions.assertSame(p, p.withPersonality(p.personality()));
        Assertions.assertSame(p, p.withAiMode(p.aiMode()));
        Assertions.assertSame(p, p.withAutoChat(p.autoChat()));
        Assertions.assertSame(p, p.withVoiceEnabled(p.voiceEnabled()));
        Assertions.assertSame(p, p.withOwner(id, "PlayerOne"));
        Assertions.assertSame(p, p.withFbxModel("dragon_avatar"));
        Assertions.assertSame(p, p.withFbxPose("sit"));
        Assertions.assertSame(p, p.withFbxMenuJson(p.fbxMenuJson()));
        Assertions.assertSame(p, p.withFbxGoGoLocoJson(p.fbxGoGoLocoJson()));
        Assertions.assertSame(p, p.withAutoEmotes(p.autoEmotes()));
        Assertions.assertSame(p, p.withAutoIdlePose(p.autoIdlePose()));
        Assertions.assertSame(p, p.withIdleDelaySec(p.idleDelaySec()));
        Assertions.assertSame(p, p.withFavoriteOutfits(p.favoriteOutfits()));
        Assertions.assertSame(p, p.withVoiceProfile(p.voiceProfile()));

        // Cached favoriteOutfitsJson returns identical String reference.
        Assertions.assertSame(p.favoriteOutfitsJson(), p.favoriteOutfitsJson());
        Assertions.assertSame(p.goGoLocoState(), p.goGoLocoState());
        Assertions.assertSame(p.fbxMenuOverrides(), p.fbxMenuOverrides());

        // Fast GoGoLocoState & VoiceProfile toJsonString() match Gson toJson().toString() byte-for-byte.
        CompanionProfile.GoGoLocoState gogo = new CompanionProfile.GoGoLocoState(-0.375f, true, false);
        Assertions.assertEquals(gogo.toJson().toString(), gogo.toJsonString());
        Assertions.assertSame(CompanionProfile.DEFAULT_FBX_GOGOLOCO_JSON,
                CompanionProfile.GoGoLocoState.DEFAULT.toJsonString());

        CompanionProfile.VoiceProfile vpAscii = new CompanionProfile.VoiceProfile(
                "it-IT-ElsaNeural", "it", 1.25f, -2.0f, 1.5f, "cheerful", false);
        Assertions.assertEquals(vpAscii.toJson().toString(), vpAscii.toJsonString());
        CompanionProfile.VoiceProfile vpSpecial = new CompanionProfile.VoiceProfile(
                "voice<\"special\">\\1", "it", 1.0f, 0.0f, 1.0f, "natural", true);
        Assertions.assertEquals(vpSpecial.toJson().toString(), vpSpecial.toJsonString());
        Assertions.assertSame(CompanionProfile.DEFAULT_VOICE_PROFILE_JSON,
                CompanionProfile.VoiceProfile.DEFAULT.toJsonString());

        // Fast zero-alloc UUID parser & matcher across canonical, uppercase, padded, short, and invalid forms.
        String lower = id.toString();
        String upper = lower.toUpperCase(Locale.ROOT);
        Assertions.assertEquals(id, CompanionProfile.parseUuidFast(lower));
        Assertions.assertEquals(id, CompanionProfile.parseUuidFast(upper));
        Assertions.assertEquals(id, CompanionProfile.parseUuidFast("  " + upper + "\t"));
        Assertions.assertTrue(CompanionProfile.uuidEqualsString(lower, id));
        Assertions.assertTrue(CompanionProfile.uuidEqualsString(upper, id));
        Assertions.assertTrue(CompanionProfile.uuidEqualsString(" " + upper + " ", id));
        Assertions.assertFalse(CompanionProfile.uuidEqualsString(lower, UUID.randomUUID()));
        Assertions.assertFalse(CompanionProfile.uuidEqualsString("not-a-uuid", id));
        Assertions.assertFalse(CompanionProfile.uuidEqualsString("", id));
        Assertions.assertNull(CompanionProfile.parseUuidFast("zzzzzzzz-zzzz-zzzz-zzzz-zzzzzzzzzzzz"));
        Assertions.assertNull(CompanionProfile.parseUuidFast("   "));
        Assertions.assertNull(CompanionProfile.parseUuidFast(null));

        // Non-canonical short UUID fallback matches JDK UUID.fromString.
        UUID shortUuid = UUID.fromString("1-2-3-4-5");
        Assertions.assertEquals(shortUuid, CompanionProfile.parseUuidFast("1-2-3-4-5"));
        Assertions.assertTrue(CompanionProfile.uuidEqualsString("1-2-3-4-5", shortUuid));

        // Already-clean pose / combat style return same String reference without allocating.
        String pose = "sit_cross";
        Assertions.assertSame(pose, CompanionProfile.normalizeFbxPose(pose));
        String style = OalgoCompanionEntity.COMBAT_STYLE_DEFENSIVE;
        Assertions.assertSame(style, OalgoCompanionEntity.normalizeCombatStyle(style));

        // PassiveRegenDecision returns singleton constants (0 allocations).
        Assertions.assertSame(OalgoCompanionEntity.PassiveRegenDecision.FED_REGEN,
                OalgoCompanionEntity.computePassiveRegen(100.0F, 200.0F, 18, false, 0));
        Assertions.assertSame(OalgoCompanionEntity.PassiveRegenDecision.COMBAT_REGEN,
                OalgoCompanionEntity.computePassiveRegen(100.0F, 200.0F, 18, true, 0));
        Assertions.assertSame(OalgoCompanionEntity.PassiveRegenDecision.NONE,
                OalgoCompanionEntity.computePassiveRegen(200.0F, 200.0F, 20, false, 0));
    }

    // -------------------------------------------------------------------------
    // 3. CompanionManager zero-alloc identity, NBT scan & empty fast paths
    // -------------------------------------------------------------------------

    @Test
    void managerIdentityMatchingNbtScannerAndEmptyFastPaths() {
        UUID ownerA = UUID.randomUUID();
        UUID ownerB = UUID.randomUUID();
        UUID target = UUID.randomUUID();

        Assertions.assertTrue(CompanionManager.isSameCompanionIdentity(
                "  " + ownerA + " ", "  Azy ", ownerA.toString().toUpperCase(Locale.ROOT), "azy"));
        Assertions.assertTrue(CompanionManager.isSameCompanionIdentity("", "Azy", "  ", "AZY"));
        Assertions.assertFalse(CompanionManager.isSameCompanionIdentity(
                ownerA.toString(), "Azy", ownerB.toString(), "Azy"));
        Assertions.assertFalse(CompanionManager.isSameCompanionIdentity(
                ownerA.toString(), "   ", ownerA.toString(), "   "));

        // Case-insensitive NBT scan without lowercasing every string tag.
        CompoundTag root = new CompoundTag();
        root.putString("short", "abc");
        root.putString("mob", "prefix_OALGOMIND:AI_COMPANION_suffix");
        Assertions.assertTrue(CompanionManager.nbtContainsCompanion(root, target));

        CompoundTag byUuidUpper = new CompoundTag();
        ListTag entries = new ListTag();
        CompoundTag nested = new CompoundTag();
        nested.putString("ref", "carried:" + target.toString().toUpperCase(Locale.ROOT));
        entries.add(nested);
        byUuidUpper.put("list", entries);
        Assertions.assertTrue(CompanionManager.nbtContainsCompanion(byUuidUpper, target));

        CompoundTag byIntArr = new CompoundTag();
        byIntArr.putIntArray("UUID", UUIDUtil.uuidToIntArray(target));
        Assertions.assertTrue(CompanionManager.nbtContainsCompanion(byIntArr, target));

        CompoundTag unrelated = new CompoundTag();
        unrelated.putString("id", "minecraft:villager");
        unrelated.putString("otherUuid", ownerB.toString());
        Assertions.assertFalse(CompanionManager.nbtContainsCompanion(unrelated, target));

        // Empty manager fast paths return empty cleanly.
        CompanionManager mgr = new CompanionManager();
        Assertions.assertEquals(0, mgr.size());
        Assertions.assertEquals(0, mgr.countForOwner(ownerA));
        Assertions.assertTrue(mgr.allActive().isEmpty());
        Assertions.assertTrue(mgr.findByUuid(target).isEmpty());
        Assertions.assertTrue(mgr.findInVoiceRange(null, null, 16.0).isEmpty());
    }

    // -------------------------------------------------------------------------
    // 4. Strict server-side bytecode hygiene (0 dev.fbxskins.*, 0 client imports)
    // -------------------------------------------------------------------------

    @Test
    void serverEntityClassesHaveZeroFbxSkinsAndZeroClientBytecodeReferences() throws Exception {
        Class<?>[] targets = {
                OalgoCompanionEntity.class,
                CompanionManager.class,
                CompanionProfile.class,
                CompanionSavedData.class
        };
        for (Class<?> cls : targets) {
            String resource = cls.getName().replace('.', '/') + ".class";
            try (InputStream is = cls.getClassLoader().getResourceAsStream(resource)) {
                Assertions.assertNotNull(is, "Missing class bytecode for " + cls.getName());
                String raw = new String(is.readAllBytes(), StandardCharsets.ISO_8859_1);
                Assertions.assertFalse(raw.contains("dev/fbxskins/"),
                        cls.getSimpleName() + " must contain ZERO dev/fbxskins/ bytecode refs");
                Assertions.assertFalse(raw.contains("net/minecraft/client/"),
                        cls.getSimpleName() + " must contain ZERO net/minecraft/client/ bytecode refs");
            }
        }
    }
}
