package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.entity.CompanionFakePlayerBridge;
import com.oalgocraft.mind.companion.entity.CompanionInventory;
import com.oalgocraft.mind.companion.entity.CompanionManager;
import com.oalgocraft.mind.companion.entity.CompanionProfile;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import net.minecraft.world.entity.EquipmentSlot;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java JUnit 5 tests for {@link CompanionProfile}, {@link CompanionInventory} static helpers,
 * {@link CompanionFakePlayerBridge.ActionResult}, and {@link CompanionManager} config bounds.
 * Runs cleanly without bootstrapping Minecraft registries.
 */
class CompanionEntityAndInventoryTest {
    private int savedMaxPerOwner;

    @BeforeEach
    void setUp() {
        savedMaxPerOwner = CompanionManager.getMaxPerOwner();
    }

    @AfterEach
    void tearDown() {
        CompanionManager.setMaxPerOwner(savedMaxPerOwner);
    }

    // -------------------------------------------------------------------------
    // CompanionProfile
    // -------------------------------------------------------------------------

    @Test
    void profilePresetsCatalogAndLookup() {
        List<CompanionProfile> presets = CompanionProfile.presets();
        Assertions.assertEquals(6, presets.size());
        Assertions.assertEquals(CompanionProfile.PRESET_ANTIGRAVITY, CompanionProfile.defaultPreset());

        // Lookup by id, name, case-insensitive, whitespace-padded.
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_KAIRA),
                CompanionProfile.findPreset("kaira"));
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_KAIRA),
                CompanionProfile.findPreset("  KAIRA  "));
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_ENGINEER),
                CompanionProfile.findPreset("Engineer"));
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_SENTINEL),
                CompanionProfile.findPreset("sentinel"));
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_BUILDER),
                CompanionProfile.findPreset("builder"));
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_SCOUT),
                CompanionProfile.findPreset("scout"));

        // Lookup by role fallback.
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_ENGINEER),
                CompanionProfile.findPreset("tester"));
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_SENTINEL),
                CompanionProfile.findPreset("guard"));
        Assertions.assertEquals(Optional.of(CompanionProfile.PRESET_SCOUT),
                CompanionProfile.findPreset("miner"));

        // Negative cases.
        Assertions.assertTrue(CompanionProfile.findPreset(null).isEmpty());
        Assertions.assertTrue(CompanionProfile.findPreset("").isEmpty());
        Assertions.assertTrue(CompanionProfile.findPreset("   ").isEmpty());
        Assertions.assertTrue(CompanionProfile.findPreset("nonexistent_npc").isEmpty());

        // Verify valid preset field invariants.
        for (CompanionProfile p : presets) {
            Assertions.assertTrue(CompanionProfile.VALID_ROLES.contains(p.role()));
            Assertions.assertTrue(CompanionProfile.VALID_SKINS.contains(p.skinId()));
            Assertions.assertTrue(CompanionProfile.VALID_AI_MODES.contains(p.aiMode()));
            Assertions.assertFalse(p.id().isBlank());
            Assertions.assertFalse(p.name().isBlank());
            Assertions.assertFalse(p.personality().isBlank());
        }
        Assertions.assertTrue(CompanionProfile.PRESET_KAIRA.slim());
        Assertions.assertTrue(CompanionProfile.PRESET_SCOUT.slim());
        Assertions.assertFalse(CompanionProfile.PRESET_ANTIGRAVITY.slim());
    }

    @Test
    void profileNormalizationSanitizationAndJsonRoundTrip() {
        UUID ownerId = UUID.randomUUID();
        CompanionProfile custom = CompanionProfile.PRESET_KAIRA
                .withOwner(ownerId, "OwnerPlayer")
                .withName("Kaira Prime")
                .withRole("tester")
                .withSkin("engineer", false)
                .withPersonality("Precise co-op test partner.")
                .withAiMode("external")
                .withAutoChat(false)
                .withVoiceEnabled(false);

        JsonObject json = custom.toJson();
        CompanionProfile roundTripped = CompanionProfile.fromJson(json);
        Assertions.assertEquals(custom, roundTripped);
        Assertions.assertEquals(Optional.of(ownerId), roundTripped.ownerUuidParsed());
        Assertions.assertTrue(roundTripped.isOwnedBy(ownerId));
        Assertions.assertTrue(roundTripped.isOwnedBy(UUID.fromString(ownerId.toString().toUpperCase())));
        Assertions.assertFalse(roundTripped.isOwnedBy(UUID.randomUUID()));
        Assertions.assertFalse(roundTripped.isOwnedBy(null));

        // Null JSON falls back to default preset.
        Assertions.assertEquals(CompanionProfile.defaultPreset(), CompanionProfile.fromJson(null));

        // Preset base defaults + alias keys ("skin", "mode").
        JsonObject partial = new JsonObject();
        partial.addProperty("preset", "scout");
        partial.addProperty("skin", "builder");
        partial.addProperty("mode", "external");
        CompanionProfile fromPartial = CompanionProfile.fromJson(partial);
        Assertions.assertEquals("scout", fromPartial.id());
        Assertions.assertEquals("Scout", fromPartial.name());
        Assertions.assertEquals("miner", fromPartial.role());
        Assertions.assertEquals("builder", fromPartial.skinId());
        Assertions.assertEquals("external", fromPartial.aiMode());
        Assertions.assertTrue(fromPartial.slim());

        // Normalization helpers.
        Assertions.assertEquals("assistant", CompanionProfile.normalizeRole(null));
        Assertions.assertEquals("assistant", CompanionProfile.normalizeRole("  "));
        Assertions.assertEquals("guard", CompanionProfile.normalizeRole("GUARD"));
        Assertions.assertEquals("custom", CompanionProfile.normalizeRole("wizard"));

        Assertions.assertEquals("antigravity", CompanionProfile.normalizeSkinId(null));
        Assertions.assertEquals("kaira", CompanionProfile.normalizeSkinId(" Kaira "));
        Assertions.assertEquals("antigravity", CompanionProfile.normalizeSkinId("unknown_skin"));

        Assertions.assertEquals("hybrid", CompanionProfile.normalizeAiMode(null));
        Assertions.assertEquals("local", CompanionProfile.normalizeAiMode("LOCAL"));
        Assertions.assertEquals("hybrid", CompanionProfile.normalizeAiMode("quantum"));

        // Sanitization truncation + blank fallbacks + invalid owner UUID.
        CompanionProfile sanitized = new CompanionProfile(
                "  ",
                "A".repeat(80),
                "invalid",
                "invalid",
                false,
                "P".repeat(700),
                "invalid",
                true,
                true,
                "not-a-uuid",
                "N".repeat(100)
        );
        Assertions.assertTrue(sanitized.id().startsWith("custom-"));
        Assertions.assertEquals(32, sanitized.name().length());
        Assertions.assertEquals(512, sanitized.personality().length());
        Assertions.assertEquals(64, sanitized.ownerName().length());
        Assertions.assertTrue(sanitized.ownerUuidParsed().isEmpty());
        Assertions.assertFalse(sanitized.isOwnedBy(ownerId));
    }

    // -------------------------------------------------------------------------
    // CompanionInventory pure-Java helpers
    // -------------------------------------------------------------------------

    @Test
    void inventorySlotConstantsAndNormalization() {
        Assertions.assertEquals(36, CompanionInventory.MAIN_SIZE);
        Assertions.assertEquals(9, CompanionInventory.HOTBAR_SIZE);
        Assertions.assertEquals(4, CompanionInventory.ARMOR_SIZE);
        Assertions.assertEquals(1, CompanionInventory.OFFHAND_SIZE);

        Assertions.assertEquals(0, CompanionInventory.normalizeHotbarSlot(-10));
        Assertions.assertEquals(0, CompanionInventory.normalizeHotbarSlot(0));
        Assertions.assertEquals(4, CompanionInventory.normalizeHotbarSlot(4));
        Assertions.assertEquals(8, CompanionInventory.normalizeHotbarSlot(8));
        Assertions.assertEquals(8, CompanionInventory.normalizeHotbarSlot(99));

        Assertions.assertEquals(0, CompanionInventory.armorIndexForSlot(EquipmentSlot.FEET));
        Assertions.assertEquals(1, CompanionInventory.armorIndexForSlot(EquipmentSlot.LEGS));
        Assertions.assertEquals(2, CompanionInventory.armorIndexForSlot(EquipmentSlot.CHEST));
        Assertions.assertEquals(3, CompanionInventory.armorIndexForSlot(EquipmentSlot.HEAD));
        Assertions.assertEquals(-1, CompanionInventory.armorIndexForSlot(EquipmentSlot.MAINHAND));
        Assertions.assertEquals(-1, CompanionInventory.armorIndexForSlot(EquipmentSlot.OFFHAND));
        Assertions.assertEquals(-1, CompanionInventory.armorIndexForSlot(null));

        for (int i = 0; i < CompanionInventory.ARMOR_SIZE; i++) {
            EquipmentSlot slot = CompanionInventory.slotForArmorIndex(i);
            Assertions.assertNotNull(slot);
            Assertions.assertEquals(i, CompanionInventory.armorIndexForSlot(slot));
        }
        Assertions.assertNull(CompanionInventory.slotForArmorIndex(-1));
        Assertions.assertNull(CompanionInventory.slotForArmorIndex(4));
    }

    @Test
    void inventoryQueryMatchingFindAndCount() {
        Assertions.assertEquals("", CompanionInventory.normalizeQuery(null));
        Assertions.assertEquals("diamond_pickaxe", CompanionInventory.normalizeQuery("  Diamond_Pickaxe "));

        Assertions.assertTrue(CompanionInventory.matchesQuery(
                "minecraft:diamond_pickaxe", "Diamond Pickaxe", "minecraft:diamond_pickaxe"));
        Assertions.assertTrue(CompanionInventory.matchesQuery(
                "minecraft:diamond_pickaxe", "Diamond Pickaxe", "diamond_pickaxe"));
        Assertions.assertTrue(CompanionInventory.matchesQuery(
                "minecraft:diamond_pickaxe", "Diamond Pickaxe", "pickaxe"));
        Assertions.assertTrue(CompanionInventory.matchesQuery(
                "minecraft:diamond_pickaxe", "Diamond Pickaxe", "Diamond Pick"));
        Assertions.assertTrue(CompanionInventory.matchesQuery(
                "mekanism:ingot_osmium", "Osmium Ingot", "osmium"));

        Assertions.assertFalse(CompanionInventory.matchesQuery("minecraft:cobblestone", "Cobblestone", ""));
        Assertions.assertFalse(CompanionInventory.matchesQuery("minecraft:cobblestone", "Cobblestone", "   "));
        Assertions.assertFalse(CompanionInventory.matchesQuery("minecraft:cobblestone", "Cobblestone", null));
        Assertions.assertFalse(CompanionInventory.matchesQuery("minecraft:cobblestone", "Cobblestone", "diamond"));

        List<String> ids = List.of(
                "minecraft:cobblestone",
                "minecraft:oak_log",
                "minecraft:diamond_pickaxe",
                "minecraft:spruce_log",
                "minecraft:cooked_beef"
        );
        List<String> names = List.of(
                "Cobblestone",
                "Oak Log",
                "Diamond Pickaxe",
                "Spruce Log",
                "Steak"
        );
        List<Integer> counts = Arrays.asList(64, 12, 1, 8, null);

        Assertions.assertEquals(2, CompanionInventory.findFirstMatchingIndex(ids, names, "pickaxe"));
        Assertions.assertEquals(4, CompanionInventory.findFirstMatchingIndex(ids, names, "steak"));
        Assertions.assertEquals(-1, CompanionInventory.findFirstMatchingIndex(ids, names, "emerald"));
        Assertions.assertEquals(-1, CompanionInventory.findFirstMatchingIndex(null, names, "oak"));
        Assertions.assertEquals(-1, CompanionInventory.findFirstMatchingIndex(List.of(), names, "oak"));

        Assertions.assertEquals(20, CompanionInventory.countMatching(ids, counts, "_log"));
        Assertions.assertEquals(64, CompanionInventory.countMatching(ids, counts, "cobble"));
        Assertions.assertEquals(0, CompanionInventory.countMatching(ids, counts, "cooked_beef"));
        Assertions.assertEquals(0, CompanionInventory.countMatching(null, counts, "log"));
        Assertions.assertEquals(0, CompanionInventory.countMatching(ids, null, "log"));
    }

    @Test
    void inventoryScoringHelpersForToolWeaponArmorAndFood() {
        // Tool score: correct-for-drops beats wrong tool even at higher raw speed.
        double bareHand = CompanionInventory.computeToolScore(false, 1.0F, 1.0);
        double wrongFast = CompanionInventory.computeToolScore(false, 6.0F, 1.0);
        double rightIron = CompanionInventory.computeToolScore(true, 6.0F, 0.8);
        double rightDiamondFresh = CompanionInventory.computeToolScore(true, 8.0F, 1.0);
        double rightDiamondWorn = CompanionInventory.computeToolScore(true, 8.0F, 0.1);
        Assertions.assertEquals(0.0, bareHand);
        Assertions.assertTrue(wrongFast > bareHand);
        Assertions.assertTrue(rightIron > wrongFast);
        Assertions.assertTrue(rightDiamondFresh > rightDiamondWorn);
        Assertions.assertTrue(rightDiamondWorn > rightIron);

        // Durability ratio clamped to [0, 1].
        Assertions.assertEquals(
                CompanionInventory.computeToolScore(true, 5.0F, 1.0),
                CompanionInventory.computeToolScore(true, 5.0F, 2.5));
        Assertions.assertEquals(
                CompanionInventory.computeToolScore(true, 5.0F, 0.0),
                CompanionInventory.computeToolScore(true, 5.0F, -0.5));

        // Weapon scoring.
        Assertions.assertEquals(0.0, CompanionInventory.computeWeaponScore(0.0, 1.0));
        Assertions.assertEquals(0.0, CompanionInventory.computeWeaponScore(-3.0, 1.0));
        double woodSword = CompanionInventory.computeWeaponScore(4.0, 1.0);
        double diamondSword = CompanionInventory.computeWeaponScore(7.0, 0.5);
        Assertions.assertTrue(diamondSword > woodSword);

        // Armor scoring.
        Assertions.assertEquals(0.0, CompanionInventory.computeArmorScore(0.0, 0.0, 1.0));
        double ironChest = CompanionInventory.computeArmorScore(6.0, 0.0, 1.0);
        double diamondChest = CompanionInventory.computeArmorScore(8.0, 2.0, 0.9);
        double netheriteChest = CompanionInventory.computeArmorScore(8.0, 3.0, 0.5);
        Assertions.assertTrue(diamondChest > ironChest);
        Assertions.assertTrue(netheriteChest > diamondChest);

        // Food scoring.
        Assertions.assertEquals(0.0, CompanionInventory.computeFoodScore(0, 1.0F));
        Assertions.assertEquals(0.0, CompanionInventory.computeFoodScore(-2, 1.0F));
        double apple = CompanionInventory.computeFoodScore(4, 0.3F);
        double steak = CompanionInventory.computeFoodScore(8, 0.8F);
        Assertions.assertTrue(steak > apple);

        // Best positive index ignores zeros, negatives, NaN, Infinity; keeps first on tie.
        Assertions.assertEquals(-1, CompanionInventory.selectBestPositiveScoreIndex(null));
        Assertions.assertEquals(-1, CompanionInventory.selectBestPositiveScoreIndex(new double[0]));
        Assertions.assertEquals(-1, CompanionInventory.selectBestPositiveScoreIndex(new double[]{0.0, -5.0, Double.NaN}));
        Assertions.assertEquals(2, CompanionInventory.selectBestPositiveScoreIndex(
                new double[]{Double.NaN, 3.5, 9.0, 9.0, Double.POSITIVE_INFINITY, -1.0}));
    }

    // -------------------------------------------------------------------------
    // CompanionFakePlayerBridge.ActionResult & CompanionManager limits
    // -------------------------------------------------------------------------

    @Test
    void fakePlayerActionResultAndManagerMaxPerOwnerClamping() {
        CompanionFakePlayerBridge.ActionResult okPlain =
                CompanionFakePlayerBridge.ActionResult.ok("break", "Broke stone");
        JsonObject okJson = okPlain.toJson();
        Assertions.assertTrue(okJson.get("ok").getAsBoolean());
        Assertions.assertEquals("break", okJson.get("action").getAsString());
        Assertions.assertEquals("Broke stone", okJson.get("message").getAsString());
        Assertions.assertFalse(okJson.has("error"));

        JsonObject extra = new JsonObject();
        extra.addProperty("count", 3);
        CompanionFakePlayerBridge.ActionResult okData =
                CompanionFakePlayerBridge.ActionResult.ok("place", "Placed", extra);
        Assertions.assertEquals(3, okData.toJson().getAsJsonObject("data").get("count").getAsInt());

        CompanionFakePlayerBridge.ActionResult fail =
                CompanionFakePlayerBridge.ActionResult.fail("attack", "Blocked", "Cannot harm owner");
        JsonObject failJson = fail.toJson();
        Assertions.assertFalse(failJson.get("ok").getAsBoolean());
        Assertions.assertEquals("Cannot harm owner", failJson.get("error").getAsString());

        // CompanionManager.setMaxPerOwner clamps to [1, 32].
        CompanionManager.setMaxPerOwner(0);
        Assertions.assertEquals(1, CompanionManager.getMaxPerOwner());
        CompanionManager.setMaxPerOwner(100);
        Assertions.assertEquals(32, CompanionManager.getMaxPerOwner());
        CompanionManager.setMaxPerOwner(6);
        Assertions.assertEquals(6, CompanionManager.getMaxPerOwner());
    }
}
