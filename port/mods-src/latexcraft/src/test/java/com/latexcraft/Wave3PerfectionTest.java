package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.client.fbx.FbxWearableLayer;
import com.latexcraft.client.fbx.FbxWearableSlot;
import com.latexcraft.client.fbx.polish.FbxMaterialPolisher;
import com.latexcraft.client.render.LatexArmorLayer;
import com.latexcraft.client.render.LatexClientFxEvents;
import com.latexcraft.client.render.LatexItemTints;
import com.latexcraft.client.render.LatexParticles;
import com.latexcraft.config.LatexClientConfig;
import com.latexcraft.config.LatexClientConfig.PieceKey;
import com.latexcraft.machine.client.VulcanizerScreen;
import java.io.IOException;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Set;
import java.util.stream.Stream;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.joml.Vector3f;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Wave-3 comprehensive regression &amp; perfection verification suite:
 * <ul>
 *   <li>13/13 {@link FbxWearableSlot} coverage across 100% of all 14 wearable items, 1st-person
 *       head-piece hide flags, hardware-preserving selective tinting, emissive cyan NV glow toggle,
 *       and calibrated dual collar D-ring offsets ({@code latex_collar} &amp;
 *       {@code reinforced_collar}).</li>
 *   <li>Temporary goo-trap dupe exploit permanently closed in
 *       {@code loot_table/blocks/latex_goo_trap.json} ({@code temporary=false}).</li>
 *   <li>All 9 advancements valid JSON, strictly acyclic DAG rooted at {@code latexcraft:root},
 *       100% EN/IT lang key parity, and zero unsupported MC {@code TranslatableContents} format
 *       specifiers.</li>
 *   <li>All 6 sculpted 3D weapon/leash models ({@code *_3d.json} + {@code items/*.json}), all 10
 *       tinted wearable definitions ({@code *_tinted.json} + {@code *_tint_base.png} +
 *       {@code *_hardware_overlay.png}), and all 12 upgraded 3D block models valid JSON with zero
 *       broken texture/model references.</li>
 *   <li>13-slot {@link LatexClientConfig} with NaN/Inf safe clamping and zero breaking change to
 *       Wave-2 keys.</li>
 *   <li>Curated {@link ModCreativeTab} listing all 50/50 canonical items with zero duplicates.</li>
 *   <li>Wave-3 pure-Java helpers ({@link LatexItemTints}, {@link LatexArmorLayer},
 *       {@link LatexParticles}, {@link LatexClientFxEvents}, {@link VulcanizerScreen}).</li>
 * </ul>
 */
class Wave3PerfectionTest {

    private static final byte[] PNG_MAGIC = {
            (byte) 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A
    };

    private static final List<String> ALL_14_WEARABLE_ITEMS = List.of(
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.LATEX_CATSUIT_CHEST,
            ModIds.LATEX_CATSUIT_LEGGINGS,
            ModIds.LATEX_HARNESS,
            ModIds.LATEX_GLOVES,
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.LATEX_COLLAR,
            ModIds.REINFORCED_COLLAR,
            ModIds.RUBBER_STEEL_HELMET,
            ModIds.RUBBER_STEEL_CHESTPLATE,
            ModIds.RUBBER_STEEL_LEGGINGS,
            ModIds.RUBBER_STEEL_BOOTS
    );

    private static final List<String> SIX_3D_WEAPON_ITEMS = List.of(
            ModIds.RUBBER_STEEL_BATON,
            ModIds.RUBBER_STEEL_MAUL,
            ModIds.LATEX_WHIP,
            ModIds.RUBBER_STEEL_BLADE,
            ModIds.GOO_SPRAYER,
            ModIds.LATEX_LEASH
    );

    private static final List<String> TEN_TINTED_WEARABLE_ITEMS = List.of(
            ModIds.GAS_MASK,
            ModIds.TACTICAL_GAS_MASK,
            ModIds.LATEX_CATSUIT_CHEST,
            ModIds.LATEX_CATSUIT_LEGGINGS,
            ModIds.LATEX_HARNESS,
            ModIds.LATEX_GLOVES,
            ModIds.LATEX_BOOTS,
            ModIds.LATEX_HEELS,
            ModIds.LATEX_COLLAR,
            ModIds.REINFORCED_COLLAR
    );

    private static final List<String> TWELVE_3D_BLOCK_MODELS = List.of(
            "latex_tap",
            "latex_tap_filled",
            "latex_tap_dripping",
            "latex_vat",
            "latex_vat_fill1",
            "latex_vat_fill2",
            "latex_vat_fill3",
            "latex_vat_fill4",
            "tether_post",
            "pressure_goo_mine",
            "pressure_goo_mine_triggered",
            "latex_goo_trap"
    );

    private static final Set<String> EXPECTED_NINE_ADVANCEMENTS = Set.of(
            "root",
            "tapping",
            "vulcanizing",
            "rubber_steel",
            "full_latex_set",
            "tactical_ops",
            "armored_rubber_steel",
            "mirror_finish",
            "collar_and_leash"
    );

    private static final Set<Double> VALID_MC_ROTATION_ANGLES = Set.of(-45.0, -22.5, 0.0, 22.5, 45.0);

    private static Path projectRoot;
    private static Path resourcesRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateResources() {
        projectRoot = locateProjectRoot();
        resourcesRoot = projectRoot.resolve("src/main/resources");
        assetsRoot = resourcesRoot.resolve("assets/" + ModIds.MOD_ID);
        dataRoot = resourcesRoot.resolve("data/" + ModIds.MOD_ID);
        assertTrue(Files.isDirectory(assetsRoot), "Assets directory missing: " + assetsRoot);
        assertTrue(Files.isDirectory(dataRoot), "Data directory missing: " + dataRoot);
    }

    // -------------------------------------------------------------------------
    // 1. 13/13 FbxWearableSlot coverage, 1st-person head hide, selective tinting,
    //    emissive NV glow toggle, and dual collar D-ring offsets
    // -------------------------------------------------------------------------

    @Test
    void thirteenFbxSlotsCoverAllFourteenWearablesAndFirstPersonHeadFlags() {
        assertEquals(13, FbxWearableSlot.values().length, "Expected exactly 13 FbxWearableSlots");
        assertEquals(14, ALL_14_WEARABLE_ITEMS.size());

        // Confirm ALL_14_WEARABLE_ITEMS == ModIds.WEARABLE_IDS minus latex_leash (held leash item)
        Set<String> expectedFromModIds = new HashSet<>(ModIds.WEARABLE_IDS);
        assertTrue(expectedFromModIds.remove(ModIds.LATEX_LEASH));
        assertEquals(expectedFromModIds, Set.copyOf(ALL_14_WEARABLE_ITEMS));
        assertNull(FbxWearableSlot.fromItemId(ModIds.LATEX_LEASH));

        // Every one of the 14 wearable items maps cleanly to a slot and every slot is covered
        EnumSet<FbxWearableSlot> coveredSlots = EnumSet.noneOf(FbxWearableSlot.class);
        for (String itemId : ALL_14_WEARABLE_ITEMS) {
            FbxWearableSlot byPath = FbxWearableSlot.fromItemId(itemId);
            FbxWearableSlot byFull = FbxWearableSlot.fromItemId(ModIds.full(itemId));
            FbxWearableSlot byIdent = FbxWearableSlot.fromItemId(ModIds.id(itemId));
            assertNotNull(byPath, "Wearable item has no FbxWearableSlot mapping: " + itemId);
            assertEquals(byPath, byFull);
            assertEquals(byPath, byIdent);
            coveredSlots.add(byPath);
        }
        assertEquals(EnumSet.allOf(FbxWearableSlot.class), coveredSlots,
                "All 13 FbxWearableSlots must be covered by the 14 wearable items");

        // Exact 1:1 mapping verification for each specialized Wave-3 slot
        assertEquals(FbxWearableSlot.GAS_MASK, FbxWearableSlot.fromItemId(ModIds.GAS_MASK));
        assertEquals(FbxWearableSlot.TACTICAL_GAS_MASK, FbxWearableSlot.fromItemId(ModIds.TACTICAL_GAS_MASK));
        assertEquals(FbxWearableSlot.CATSUIT, FbxWearableSlot.fromItemId(ModIds.LATEX_CATSUIT_CHEST));
        assertEquals(FbxWearableSlot.CATSUIT, FbxWearableSlot.fromItemId(ModIds.LATEX_CATSUIT_LEGGINGS));
        assertEquals(FbxWearableSlot.COLLAR, FbxWearableSlot.fromItemId(ModIds.LATEX_COLLAR));
        assertEquals(FbxWearableSlot.REINFORCED_COLLAR, FbxWearableSlot.fromItemId(ModIds.REINFORCED_COLLAR));
        assertEquals(FbxWearableSlot.RUBBER_STEEL_HELMET, FbxWearableSlot.fromItemId(ModIds.RUBBER_STEEL_HELMET));
        assertEquals(FbxWearableSlot.RUBBER_STEEL_CHESTPLATE, FbxWearableSlot.fromItemId(ModIds.RUBBER_STEEL_CHESTPLATE));
        assertEquals(FbxWearableSlot.RUBBER_STEEL_LEGGINGS, FbxWearableSlot.fromItemId(ModIds.RUBBER_STEEL_LEGGINGS));
        assertEquals(FbxWearableSlot.RUBBER_STEEL_BOOTS, FbxWearableSlot.fromItemId(ModIds.RUBBER_STEEL_BOOTS));

        // Classification helpers & head-piece 1st-person hide flags (FBX + vanilla armor fallback agree 100%)
        Set<FbxWearableSlot> headSlots = EnumSet.of(
                FbxWearableSlot.GAS_MASK,
                FbxWearableSlot.TACTICAL_GAS_MASK,
                FbxWearableSlot.RUBBER_STEEL_HELMET
        );
        Set<FbxWearableSlot> collarSlots = EnumSet.of(
                FbxWearableSlot.COLLAR,
                FbxWearableSlot.REINFORCED_COLLAR
        );
        Set<FbxWearableSlot> gasMaskSlots = EnumSet.of(
                FbxWearableSlot.GAS_MASK,
                FbxWearableSlot.TACTICAL_GAS_MASK
        );
        Set<FbxWearableSlot> rubberSteelSlots = EnumSet.of(
                FbxWearableSlot.RUBBER_STEEL_HELMET,
                FbxWearableSlot.RUBBER_STEEL_CHESTPLATE,
                FbxWearableSlot.RUBBER_STEEL_LEGGINGS,
                FbxWearableSlot.RUBBER_STEEL_BOOTS
        );

        for (FbxWearableSlot slot : FbxWearableSlot.values()) {
            assertEquals(headSlots.contains(slot), slot.hideInLocalFirstPerson(), "hideInLocalFirstPerson: " + slot);
            assertEquals(headSlots.contains(slot), slot.isHeadSlot(), "isHeadSlot: " + slot);
            assertEquals(headSlots.contains(slot), LatexArmorLayer.isHeadSlotHiddenInFirstPerson(slot),
                    "LatexArmorLayer 1st-person head hide mismatch for " + slot);
            assertEquals(collarSlots.contains(slot), slot.isCollarSlot(), "isCollarSlot: " + slot);
            assertEquals(gasMaskSlots.contains(slot), slot.isGasMaskSlot(), "isGasMaskSlot: " + slot);
            assertEquals(rubberSteelSlots.contains(slot), slot.isRubberSteelSlot(), "isRubberSteelSlot: " + slot);
        }
    }

    @Test
    void hardwarePreservingSelectiveTintingAndEmissiveNvGlowToggle() {
        int crimsonDye = 0xFFDC143C;

        // Every dyeable latex/rubber body part across all 13 FBX assets receives the dye tint
        List<String> dyeableParts = List.of(
                "Latex_Catsuit",
                "LatexHarness_Latex",
                "Latex_Collar_Band",
                "ReinfCollar_Latex",
                "LatexGloves_Latex",
                "LatexBoots_Latex",
                "LatexHeels_Latex",
                "GasMask_Latex",
                "GasMask_Filter",
                "GasMask_Straps",
                "TactMask_Latex",
                "RSHelm_Rubber",
                "RSChest_Rubber",
                "RSLegs_Rubber",
                "RSBoots_Rubber"
        );
        for (String part : dyeableParts) {
            assertTrue(FbxMaterialPolisher.isDyeableBodyPartName(part), "Expected dyeable body part: " + part);
            assertFalse(FbxMaterialPolisher.isPreservedHardwarePartName(part), "Must not classify as hardware: " + part);
            assertTrue(FbxMaterialPolisher.shouldTintPart(part, false), "shouldTintPart must be true for " + part);
            assertEquals(crimsonDye, FbxMaterialPolisher.resolvePartTintArgb(part, false, crimsonDye, false),
                    "Dyeable part must receive crimson tint: " + part);
            int drawColor = FbxMaterialPolisher.computePerPartDrawColor(
                    part, 0xFFFFFFFF, false, crimsonDye, 0.92f, 1.0f, false, false, false);
            assertNotEquals(FbxMaterialPolisher.UNTINTED_WHITE, drawColor,
                    "Dyeable part draw color must be tinted: " + part);
        }

        // Every metal/steel/chrome/hardware/buckle/ring/zipper/sole/crimson-outsole/visor/glass/lens/emissive part
        // MUST stay strictly un-tinted (0xFFFFFFFF) regardless of dye color
        List<String> preservedParts = List.of(
                "Latex_Catsuit_Hardware",
                "LatexHarness_Steel",
                "Latex_Collar_Chrome",
                "ReinfCollar_Steel",
                "LatexGloves_Metal",
                "LatexBoots_Sole",
                "LatexBoots_Hardware",
                "LatexHeels_Sole",
                "LatexHeels_CrimsonSole",
                "LatexHeels_Crimson",
                "LatexHeels_Hardware",
                "GasMask_Metal",
                "GasMask_Visor",
                "TactMask_Steel",
                "TactMask_Visor",
                "RSHelm_Steel",
                "RSHelm_Visor",
                "RSChest_Steel",
                "RSLegs_Steel",
                "RSBoots_Steel",
                "RSBoots_Sole",
                "Strap_Buckle",
                "Collar_DRing",
                "Catsuit_Zipper",
                "Optic_Glass",
                "Hud_Lens"
        );
        for (String part : preservedParts) {
            assertTrue(FbxMaterialPolisher.isPreservedHardwarePartName(part), "Expected preserved hardware part: " + part);
            assertFalse(FbxMaterialPolisher.isDyeableBodyPartName(part), "Hardware part must NOT be dyeable: " + part);
            assertFalse(FbxMaterialPolisher.shouldTintPart(part, false), "shouldTintPart must be false for " + part);
            assertEquals(FbxMaterialPolisher.UNTINTED_WHITE,
                    FbxMaterialPolisher.resolvePartTintArgb(part, false, crimsonDye, false),
                    "Preserved hardware part MUST resolve to 0xFFFFFFFF: " + part);
            assertEquals(0xFFFFFFFF,
                    FbxMaterialPolisher.computePerPartDrawColor(
                            part, 0xFFFFFFFF, false, crimsonDye, 1.0f, 1.5f, false, false, false),
                    "Preserved hardware draw color must remain untinted: " + part);
        }

        // Translucent visor/glass parts are never tinted even if part name is blank or latex-like
        assertFalse(FbxMaterialPolisher.shouldTintPart("Latex_Mask_Shell", true));
        assertEquals(FbxMaterialPolisher.UNTINTED_WHITE,
                FbxMaterialPolisher.resolvePartTintArgb("Latex_Mask_Shell", true, crimsonDye, false));

        // Emissive cyan Night Vision glow toggle (FBX polisher + vanilla LatexArmorLayer fallback)
        String emissivePart = "TactMask_Emissive";
        int dimWorldLight = 0x00200040;
        assertTrue(FbxMaterialPolisher.isEmissivePartName(emissivePart));
        assertTrue(FbxMaterialPolisher.isPreservedHardwarePartName(emissivePart));
        assertFalse(FbxMaterialPolisher.shouldTintPart(emissivePart, false));

        // NV ON -> full-bright 0x00F000F0 + untinted 0xFFFFFFFF (never tinted crimson!)
        assertEquals(FbxMaterialPolisher.FULL_BRIGHT_LIGHT,
                FbxMaterialPolisher.resolvePartPackedLight(emissivePart, true, dimWorldLight));
        assertEquals(FbxMaterialPolisher.UNTINTED_WHITE,
                FbxMaterialPolisher.resolvePartTintArgb(emissivePart, false, crimsonDye, true));
        assertEquals(FbxMaterialPolisher.UNTINTED_WHITE,
                FbxMaterialPolisher.computePerPartDrawColor(
                        emissivePart, 0xFFFFFFFF, false, crimsonDye, 1.0f, 1.0f, false, false, true));

        // NV OFF -> normal world light + dimmed slate-cyan EMISSIVE_NV_OFF_TINT
        assertEquals(dimWorldLight,
                FbxMaterialPolisher.resolvePartPackedLight(emissivePart, false, dimWorldLight));
        assertEquals(FbxMaterialPolisher.EMISSIVE_NV_OFF_TINT,
                FbxMaterialPolisher.resolvePartTintArgb(emissivePart, false, crimsonDye, false));
        assertEquals(FbxMaterialPolisher.EMISSIVE_NV_OFF_TINT,
                FbxMaterialPolisher.computePerPartDrawColor(
                        emissivePart, 0xFFFFFFFF, false, crimsonDye, 1.0f, 1.0f, false, false, false));

        // Non-emissive parts never get promoted to full-bright even when NV is ON
        assertEquals(dimWorldLight,
                FbxMaterialPolisher.resolvePartPackedLight("TactMask_Latex", true, dimWorldLight));
        assertEquals(dimWorldLight,
                FbxMaterialPolisher.resolvePartPackedLight("TactMask_Steel", true, dimWorldLight));
        assertEquals(dimWorldLight,
                FbxMaterialPolisher.resolvePartPackedLight("TactMask_Visor", true, dimWorldLight));

        // Vanilla fallback LatexArmorLayer NV optic helpers match full-bright cyan contract
        assertEquals(LatexArmorLayer.NV_OPTIC_ACTIVE_ARGB, LatexArmorLayer.resolveTacticalNvOpticArgb(true));
        assertEquals(LatexArmorLayer.NV_OPTIC_INACTIVE_ARGB, LatexArmorLayer.resolveTacticalNvOpticArgb(false));
        assertEquals(LatexArmorLayer.NV_OPTIC_FULL_BRIGHT, LatexArmorLayer.resolveTacticalNvOpticLight(dimWorldLight, true));
        assertEquals(dimWorldLight, LatexArmorLayer.resolveTacticalNvOpticLight(dimWorldLight, false));
    }

    @Test
    void bothCollarDRingOffsetsCalibratedAndIndependent() {
        Vector3f std = FbxWearableLayer.getDefaultCollarDRingOffset(FbxWearableSlot.COLLAR, new Vector3f());
        Vector3f reinf = FbxWearableLayer.getDefaultCollarDRingOffset(FbxWearableSlot.REINFORCED_COLLAR, new Vector3f());

        assertEquals(0.0f, std.x, 1.0e-6f);
        assertEquals(-0.02999f, std.y, 1.0e-6f);
        assertEquals(-0.06528f, std.z, 1.0e-6f);

        assertEquals(0.0f, reinf.x, 1.0e-6f);
        assertEquals(-0.03646f, reinf.y, 1.0e-6f);
        assertEquals(-0.06146f, reinf.z, 1.0e-6f);

        assertTrue(Float.isFinite(std.x) && Float.isFinite(std.y) && Float.isFinite(std.z));
        assertTrue(Float.isFinite(reinf.x) && Float.isFinite(reinf.y) && Float.isFinite(reinf.z));
        assertTrue(std.z < -0.04f && reinf.z < -0.04f, "Both collar D-rings must lie in front (-Z) of NECK");
        assertNotEquals(std, reinf, "Standard and reinforced collars must preserve distinct calibrated offsets");

        // Overrides remain strictly independent between COLLAR and REINFORCED_COLLAR
        try {
            FbxWearableLayer.setCollarDRingOffsetOverride(new Vector3f(0.01f, -0.02f, -0.07f));
            FbxWearableLayer.setReinforcedCollarDRingOffsetOverride(new Vector3f(-0.01f, -0.03f, -0.065f));

            Vector3f stdOv = FbxWearableLayer.getCollarDRingOffset(FbxWearableSlot.COLLAR, new Vector3f());
            Vector3f reinfOv = FbxWearableLayer.getCollarDRingOffset(FbxWearableSlot.REINFORCED_COLLAR, new Vector3f());
            assertEquals(0.01f, stdOv.x, 1.0e-6f);
            assertEquals(-0.02f, stdOv.y, 1.0e-6f);
            assertEquals(-0.07f, stdOv.z, 1.0e-6f);
            assertEquals(-0.01f, reinfOv.x, 1.0e-6f);
            assertEquals(-0.03f, reinfOv.y, 1.0e-6f);
            assertEquals(-0.065f, reinfOv.z, 1.0e-6f);
        } finally {
            FbxWearableLayer.setCollarDRingOffsetOverride(null);
            FbxWearableLayer.setReinforcedCollarDRingOffsetOverride(null);
        }

        // Restored cleanly to defaults
        assertEquals(std, FbxWearableLayer.getCollarDRingOffset(FbxWearableSlot.COLLAR, new Vector3f()));
        assertEquals(reinf, FbxWearableLayer.getCollarDRingOffset(FbxWearableSlot.REINFORCED_COLLAR, new Vector3f()));
    }

    // -------------------------------------------------------------------------
    // 2. Temporary goo-trap dupe exploit fix in loot_table/blocks/latex_goo_trap.json
    // -------------------------------------------------------------------------

    @Test
    void gooTrapLootTableRequiresTemporaryFalseBlockStateCondition() throws IOException {
        Path lootPath = dataRoot.resolve("loot_table/blocks/latex_goo_trap.json");
        JsonObject root = readJsonObjectNoBom(lootPath);

        assertEquals("minecraft:block", root.get("type").getAsString());
        JsonArray pools = root.getAsJsonArray("pools");
        assertNotNull(pools);
        assertEquals(1, pools.size());
        JsonObject pool = pools.get(0).getAsJsonObject();

        // Confirm entry drops latexcraft:latex_goo_trap
        JsonArray entries = pool.getAsJsonArray("entries");
        assertNotNull(entries);
        assertEquals(1, entries.size());
        assertEquals("latexcraft:latex_goo_trap", entries.get(0).getAsJsonObject().get("name").getAsString());

        // MC 26.4 singular `condition` with `minecraft:all_of` containing BOTH
        // `minecraft:survives_explosion` AND `minecraft:match_block` (`temporary=false`)
        assertTrue(pool.has("condition") && pool.get("condition").isJsonObject(),
                "MC 26.4 loot pool must use singular 'condition' object");
        JsonObject condition = pool.getAsJsonObject("condition");
        assertEquals("minecraft:all_of", condition.get("type").getAsString());
        JsonArray terms = condition.getAsJsonArray("terms");
        assertNotNull(terms);
        assertTrue(terms.size() >= 2, "Expected survives_explosion + match_block terms");

        boolean hasSurvivesExplosion = false;
        boolean hasTemporaryFalseMatchBlock = false;
        for (JsonElement elem : terms) {
            JsonObject term = elem.getAsJsonObject();
            String type = term.get("type").getAsString();
            if ("minecraft:survives_explosion".equals(type)) {
                hasSurvivesExplosion = true;
            } else if ("minecraft:match_block".equals(type)) {
                assertEquals("latexcraft:latex_goo_trap", term.get("blocks").getAsString());
                JsonObject state = term.getAsJsonObject("state");
                assertNotNull(state, "match_block condition must declare 'state' properties");
                assertEquals("false", state.get("temporary").getAsString(),
                        "Goo trap loot condition MUST require temporary=false to prevent sprayer dupe!");
                hasTemporaryFalseMatchBlock = true;
            }
        }
        assertTrue(hasSurvivesExplosion, "Missing minecraft:survives_explosion term in latex_goo_trap loot table");
        assertTrue(hasTemporaryFalseMatchBlock, "Missing minecraft:match_block(temporary=false) term in latex_goo_trap loot table");
    }

    // -------------------------------------------------------------------------
    // 3. All 9 advancements valid JSON + acyclic DAG + EN/IT 100% lang parity
    //    + zero unsupported TranslatableContents format specifiers
    // -------------------------------------------------------------------------

    @Test
    void allNineAdvancementsFormValidAcyclicDagWithFullEnItLangParityAndSafeFormatSpecifiers() throws IOException {
        Path advDir = dataRoot.resolve("advancement");
        assertTrue(Files.isDirectory(advDir), "Advancement directory missing: " + advDir);

        List<Path> advFiles;
        try (Stream<Path> stream = Files.list(advDir)) {
            advFiles = stream
                    .filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".json"))
                    .filter(p -> !p.getFileName().toString().startsWith("v2_"))
                    .sorted()
                    .toList();
        }
        assertEquals(9, advFiles.size(), "Expected exactly 9 advancements, found " + advFiles.size());

        // Load EN & IT lang tables first
        JsonObject enLang = readJsonObjectNoBom(assetsRoot.resolve("lang/en_us.json"));
        JsonObject itLang = readJsonObjectNoBom(assetsRoot.resolve("lang/it_it.json"));
        assertEquals(enLang.keySet(), itLang.keySet(),
                "en_us.json and it_it.json MUST have 100% key parity!");
        assertTrue(enLang.size() >= 210, "Expected complete EN/IT lang set (>= 210 keys), got " + enLang.size());

        // Verify new Wave-3 Vulcanizer tooltip keys exist in both EN & IT
        for (String vKey : List.of(
                "gui.latexcraft.vulcanizer.remaining",
                "gui.latexcraft.vulcanizer.burn_time",
                "gui.latexcraft.vulcanizer.fe_powered"
        )) {
            assertTrue(enLang.has(vKey), "Missing EN Vulcanizer lang key: " + vKey);
            assertTrue(itLang.has(vKey), "Missing IT Vulcanizer lang key: " + vKey);
        }

        // Validate ZERO unsupported format specifiers in EVERY EN & IT lang entry + matching placeholder counts
        for (String key : enLang.keySet()) {
            String enVal = enLang.get(key).getAsString();
            String itVal = itLang.get(key).getAsString();
            assertFalse(enVal.isBlank(), "Blank EN lang value for key: " + key);
            assertFalse(itVal.isBlank(), "Blank IT lang value for key: " + key);
            int enPlaceholders = validateMcTranslatableFormat(enVal, "en_us.json:" + key);
            int itPlaceholders = validateMcTranslatableFormat(itVal, "it_it.json:" + key);
            assertEquals(enPlaceholders, itPlaceholders,
                    "Placeholder count mismatch between EN and IT for key: " + key);
        }

        // Parse all 9 advancements, validate schema, icon IDs, criteria/requirements, lang keys, and DAG structure
        Set<String> canonicalIds = Set.copyOf(ModIds.ALL_CANONICAL_IDS);
        Map<String, String> parentOf = new HashMap<>();
        Set<String> foundAdvIds = new HashSet<>();

        for (Path advFile : advFiles) {
            String name = advFile.getFileName().toString();
            String id = name.substring(0, name.length() - ".json".length());
            foundAdvIds.add(id);

            JsonObject obj = readJsonObjectNoBom(advFile);

            // Display metadata & lang key presence
            JsonObject display = obj.getAsJsonObject("display");
            assertNotNull(display, "Missing display object in advancement " + id);
            JsonObject icon = display.getAsJsonObject("icon");
            assertNotNull(icon, "Missing display.icon in advancement " + id);
            String iconId = icon.get("id").getAsString();
            assertTrue(iconId.startsWith(ModIds.MOD_ID + ":"), "Advancement icon must use latexcraft: " + iconId);
            assertTrue(canonicalIds.contains(iconId.substring((ModIds.MOD_ID + ":").length())),
                    "Unknown canonical icon ID in advancement " + id + ": " + iconId);

            String titleKey = display.getAsJsonObject("title").get("translate").getAsString();
            String descKey = display.getAsJsonObject("description").get("translate").getAsString();
            assertTrue(enLang.has(titleKey), "Missing EN title lang key '" + titleKey + "' for advancement " + id);
            assertTrue(itLang.has(titleKey), "Missing IT title lang key '" + titleKey + "' for advancement " + id);
            assertTrue(enLang.has(descKey), "Missing EN desc lang key '" + descKey + "' for advancement " + id);
            assertTrue(itLang.has(descKey), "Missing IT desc lang key '" + descKey + "' for advancement " + id);

            // Criteria & requirements cross-reference
            JsonObject criteria = obj.getAsJsonObject("criteria");
            assertNotNull(criteria, "Missing criteria in advancement " + id);
            assertFalse(criteria.isEmpty(), "Empty criteria in advancement " + id);
            if (obj.has("requirements")) {
                JsonArray reqs = obj.getAsJsonArray("requirements");
                assertFalse(reqs.isEmpty(), "Empty requirements in advancement " + id);
                for (JsonElement groupElem : reqs) {
                    JsonArray group = groupElem.getAsJsonArray();
                    assertFalse(group.isEmpty(), "Empty requirement OR-group in advancement " + id);
                    for (JsonElement critElem : group) {
                        String critName = critElem.getAsString();
                        assertTrue(criteria.has(critName),
                                "Requirement '" + critName + "' references missing criterion in " + id);
                    }
                }
            }

            // Parent link
            if (obj.has("parent")) {
                String parentFull = obj.get("parent").getAsString();
                assertTrue(parentFull.startsWith(ModIds.MOD_ID + ":"),
                        "Unexpected parent namespace in advancement " + id + ": " + parentFull);
                parentOf.put(id, parentFull.substring((ModIds.MOD_ID + ":").length()));
            } else {
                parentOf.put(id, null);
            }
        }

        assertEquals(EXPECTED_NINE_ADVANCEMENTS, foundAdvIds, "Advancement set mismatch");

        // Verify strictly acyclic DAG rooted at "root" via Kahn's topological traversal + ancestor walk
        assertNull(parentOf.get("root"), "root advancement must not have a parent");
        for (String advId : foundAdvIds) {
            if (!"root".equals(advId)) {
                String p = parentOf.get(advId);
                assertNotNull(p, "Non-root advancement missing parent: " + advId);
                assertTrue(foundAdvIds.contains(p), "Advancement '" + advId + "' points to unknown parent: " + p);
            }
            // Walk parent chain detecting any cycle
            Set<String> visited = new HashSet<>();
            String cur = advId;
            while (cur != null) {
                assertTrue(visited.add(cur), "Cycle detected in advancement DAG involving: " + cur);
                cur = parentOf.get(cur);
            }
            assertTrue(visited.contains("root"), "Advancement '" + advId + "' is disconnected from root!");
        }

        // Kahn in-degree check: every node must be visited in topological order
        Map<String, List<String>> children = new HashMap<>();
        for (String id : foundAdvIds) {
            children.put(id, new ArrayList<>());
        }
        for (Map.Entry<String, String> e : parentOf.entrySet()) {
            if (e.getValue() != null) {
                children.get(e.getValue()).add(e.getKey());
            }
        }
        Queue<String> queue = new ArrayDeque<>();
        queue.add("root");
        int visitedCount = 0;
        while (!queue.isEmpty()) {
            String cur = queue.poll();
            visitedCount++;
            queue.addAll(children.get(cur));
        }
        assertEquals(9, visitedCount, "Topological DAG visit must cover all 9 advancements");
    }

    // -------------------------------------------------------------------------
    // 4. All 6 3D weapon models, 10 tinted wearable definitions, and 12 3D block
    //    models valid JSON with zero broken texture/model references
    // -------------------------------------------------------------------------

    @Test
    void allSix3DWeaponModelsAndSelectItemDefinitionsValidWithZeroBrokenRefs() throws IOException {
        Path atlasPng = assetsRoot.resolve("textures/item/weapon_3d_atlas.png");
        assertValidPngFile(atlasPng);

        Set<String> expected3DContexts = Set.of(
                "firstperson_righthand",
                "firstperson_lefthand",
                "thirdperson_righthand",
                "thirdperson_lefthand",
                "ground"
        );
        Set<String> expected2DContexts = Set.of("gui", "fixed");

        for (String weapon : SIX_3D_WEAPON_ITEMS) {
            // 1. Validate MC 26.4 items/<weapon>.json SelectItemModel schema
            Path itemDefPath = assetsRoot.resolve("items/" + weapon + ".json");
            JsonObject itemDef = readJsonObjectNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertNotNull(modelObj, "Missing 'model' in " + itemDefPath);
            assertEquals("minecraft:select", modelObj.get("type").getAsString(), itemDefPath.toString());
            assertEquals("minecraft:display_context", modelObj.get("property").getAsString(), itemDefPath.toString());

            JsonArray cases = modelObj.getAsJsonArray("cases");
            assertNotNull(cases, "Missing 'cases' in " + itemDefPath);
            Set<String> routedTo3D = new HashSet<>();
            Set<String> routedTo2D = new HashSet<>();

            for (JsonElement caseElem : cases) {
                JsonObject c = caseElem.getAsJsonObject();
                JsonObject targetModel = c.getAsJsonObject("model");
                assertEquals("minecraft:model", targetModel.get("type").getAsString());
                String ref = targetModel.get("model").getAsString();
                assertModelRefExists(ref, itemDefPath.toString());

                List<String> whenList = new ArrayList<>();
                JsonElement whenElem = c.get("when");
                if (whenElem.isJsonArray()) {
                    for (JsonElement w : whenElem.getAsJsonArray()) {
                        whenList.add(w.getAsString());
                    }
                } else {
                    whenList.add(whenElem.getAsString());
                }

                if ((ModIds.MOD_ID + ":item/" + weapon + "_3d").equals(ref)) {
                    routedTo3D.addAll(whenList);
                } else if ((ModIds.MOD_ID + ":item/" + weapon).equals(ref)) {
                    routedTo2D.addAll(whenList);
                }
            }
            assertTrue(routedTo3D.containsAll(expected3DContexts),
                    weapon + " must route all 5 held/ground contexts to _3d model, got: " + routedTo3D);
            assertTrue(routedTo2D.containsAll(expected2DContexts),
                    weapon + " must route gui/fixed contexts to 2D icon model, got: " + routedTo2D);

            JsonObject fallback = modelObj.getAsJsonObject("fallback");
            assertNotNull(fallback, "Missing fallback model in " + itemDefPath);
            assertModelRefExists(fallback.get("model").getAsString(), itemDefPath.toString());

            // 2. Validate sculpted models/item/<weapon>_3d.json elements, UVs, rotations, and texture refs
            Path model3dPath = assetsRoot.resolve("models/item/" + weapon + "_3d.json");
            validateSculptedCuboidModel(model3dPath, 10);

            // 3. Confirm untouched 2D icon model + PNG still exist
            Path model2dPath = assetsRoot.resolve("models/item/" + weapon + ".json");
            assertTrue(Files.isRegularFile(model2dPath), "Missing 2D fallback model: " + model2dPath);
            assertValidPngFile(assetsRoot.resolve("textures/item/" + weapon + ".png"));
        }
    }

    @Test
    void allTenTintedWearableItemDefinitionsAndHardwareOverlaysValid() throws IOException {
        for (String wearable : TEN_TINTED_WEARABLE_ITEMS) {
            // 1. items/<wearable>.json references *_tinted + latexcraft:latex_color tint source
            Path itemDefPath = assetsRoot.resolve("items/" + wearable + ".json");
            JsonObject itemDef = readJsonObjectNoBom(itemDefPath);
            JsonObject modelObj = itemDef.getAsJsonObject("model");
            assertNotNull(modelObj, "Missing 'model' in " + itemDefPath);
            assertEquals("minecraft:model", modelObj.get("type").getAsString(), itemDefPath.toString());

            String expectedTintedModelRef = ModIds.MOD_ID + ":item/" + wearable + "_tinted";
            assertEquals(expectedTintedModelRef, modelObj.get("model").getAsString(), itemDefPath.toString());
            assertModelRefExists(expectedTintedModelRef, itemDefPath.toString());

            JsonArray tints = modelObj.getAsJsonArray("tints");
            assertNotNull(tints, "Missing 'tints' array in " + itemDefPath);
            assertEquals(1, tints.size(), "Expected single layer0 tint source (keeping layer1 untinted) in " + itemDefPath);
            JsonObject tint0 = tints.get(0).getAsJsonObject();
            assertEquals(LatexItemTints.TINT_SOURCE_ID.toString(), tint0.get("type").getAsString(),
                    "Expected latexcraft:latex_color tint source in " + itemDefPath);
            if (tint0.has("default")) {
                assertEquals(LatexItemTints.DEFAULT_TINT_ARGB, tint0.get("default").getAsInt(),
                        "Default tint must match obsidian 0xFF14161A in " + itemDefPath);
            }

            // 2. models/item/<wearable>_tinted.json binds layer0 (*_tint_base) + layer1 (*_hardware_overlay)
            Path tintedModelPath = assetsRoot.resolve("models/item/" + wearable + "_tinted.json");
            JsonObject tintedModel = readJsonObjectNoBom(tintedModelPath);
            assertEquals("minecraft:item/generated", tintedModel.get("parent").getAsString());
            JsonObject textures = tintedModel.getAsJsonObject("textures");
            assertNotNull(textures, "Missing textures in " + tintedModelPath);

            String layer0 = textures.get("layer0").getAsString();
            String layer1 = textures.get("layer1").getAsString();
            assertEquals(ModIds.MOD_ID + ":item/" + wearable + "_tint_base", layer0);
            assertEquals(ModIds.MOD_ID + ":item/" + wearable + "_hardware_overlay", layer1);
            assertTextureRefExists(layer0, tintedModelPath.toString());
            assertTextureRefExists(layer1, tintedModelPath.toString());

            // 3. Both PNG files exist and have valid PNG signatures
            assertValidPngFile(assetsRoot.resolve("textures/item/" + wearable + "_tint_base.png"));
            assertValidPngFile(assetsRoot.resolve("textures/item/" + wearable + "_hardware_overlay.png"));
        }

        // Verify LatexItemTints pure-Java tint resolution priority
        assertEquals(LatexItemTints.DEFAULT_TINT_ARGB,
                LatexItemTints.resolveTintColor(null, null, LatexItemTints.DEFAULT_TINT_ARGB));
        assertEquals(0xFFFF2244,
                LatexItemTints.resolveTintColor(0x00FF2244, 0x0000FF00, LatexItemTints.DEFAULT_TINT_ARGB));
        assertEquals(0xFF00CCFF,
                LatexItemTints.resolveTintColor(LatexItemTints.DEFAULT_TINT_ARGB, 0x0000CCFF, LatexItemTints.DEFAULT_TINT_ARGB));
        assertEquals(0xFF00CCFF,
                LatexItemTints.resolveTintColor(null, 0x0000CCFF, LatexItemTints.DEFAULT_TINT_ARGB));
        assertEquals("latex_color", LatexItemTints.TINT_SOURCE_PATH);
        assertEquals(ModIds.id("latex_color"), LatexItemTints.TINT_SOURCE_ID);
    }

    @Test
    void allTwelveUpgraded3DBlockModelsAndBlockstateRefsValid() throws IOException {
        assertEquals(12, TWELVE_3D_BLOCK_MODELS.size());

        for (String blockModel : TWELVE_3D_BLOCK_MODELS) {
            Path modelPath = assetsRoot.resolve("models/block/" + blockModel + ".json");
            validateSculptedCuboidModel(modelPath, 10);
        }

        // Cross-check every blockstate referencing these 12 models has zero broken model paths
        for (String bsName : List.of("latex_tap", "latex_vat", "tether_post", "pressure_goo_mine", "latex_goo_trap")) {
            Path bsPath = assetsRoot.resolve("blockstates/" + bsName + ".json");
            JsonObject bs = readJsonObjectNoBom(bsPath);
            Set<String> modelRefs = new HashSet<>();
            collectBlockstateModelRefs(bs, modelRefs);
            assertFalse(modelRefs.isEmpty(), "No model refs found in blockstate: " + bsPath);
            for (String ref : modelRefs) {
                assertModelRefExists(ref, bsPath.toString());
            }
        }
    }

    @Test
    void allSculptedBlockAndWeaponModelsHaveZeroInvertedFacesZeroBadCullfaceAndZeroExposedHoles() throws IOException {
        List<Path> modelFiles = new ArrayList<>();
        for (String blockModel : TWELVE_3D_BLOCK_MODELS) {
            modelFiles.add(assetsRoot.resolve("models/block/" + blockModel + ".json"));
        }
        for (String weapon : SIX_3D_WEAPON_ITEMS) {
            modelFiles.add(assetsRoot.resolve("models/item/" + weapon + "_3d.json"));
        }

        double[] grid = {0.02, 0.2, 0.4, 0.5, 0.6, 0.8, 0.98};
        String[] dirs = {"west", "east", "down", "up", "north", "south"};
        int[] axes = {0, 0, 1, 1, 2, 2};
        int[] sides = {0, 1, 0, 1, 0, 1};

        for (Path modelPath : modelFiles) {
            String name = modelPath.getFileName().toString();
            JsonObject root = readJsonObjectNoBom(modelPath);
            JsonArray elements = root.getAsJsonArray("elements");
            assertNotNull(elements, "Missing elements in " + name);

            List<double[]> froms = new ArrayList<>();
            List<double[]> tos = new ArrayList<>();
            List<Boolean> rotated = new ArrayList<>();
            List<JsonObject> facesList = new ArrayList<>();

            for (int i = 0; i < elements.size(); i++) {
                JsonObject el = elements.get(i).getAsJsonObject();
                JsonArray fArr = el.getAsJsonArray("from");
                JsonArray tArr = el.getAsJsonArray("to");
                double[] fr = {fArr.get(0).getAsDouble(), fArr.get(1).getAsDouble(), fArr.get(2).getAsDouble()};
                double[] to = {tArr.get(0).getAsDouble(), tArr.get(1).getAsDouble(), tArr.get(2).getAsDouble()};
                for (int ax = 0; ax < 3; ax++) {
                    assertTrue(fr[ax] <= to[ax],
                            "Inverted bounds in " + name + " el[" + i + "] axis " + ax + ": " + fr[ax] + " > " + to[ax]);
                }
                JsonObject faces = el.getAsJsonObject("faces");
                for (String fn : faces.keySet()) {
                    JsonObject fo = faces.getAsJsonObject(fn);
                    if (fo.has("uv")) {
                        JsonArray uv = fo.getAsJsonArray("uv");
                        double u0 = uv.get(0).getAsDouble();
                        double v0 = uv.get(1).getAsDouble();
                        double u1 = uv.get(2).getAsDouble();
                        double v1 = uv.get(3).getAsDouble();
                        assertTrue(u0 <= u1 && v0 <= v1,
                                "Inverted UV in " + name + " el[" + i + "]." + fn + ": " + uv);
                    }
                    if (fo.has("cullface")) {
                        String cf = fo.get("cullface").getAsString();
                        boolean valid = ("down".equals(cf) && fr[1] <= 0.001)
                                || ("up".equals(cf) && to[1] >= 15.999)
                                || ("north".equals(cf) && fr[2] <= 0.001)
                                || ("south".equals(cf) && to[2] >= 15.999)
                                || ("west".equals(cf) && fr[0] <= 0.001)
                                || ("east".equals(cf) && to[0] >= 15.999);
                        assertTrue(valid, "Invalid non-boundary cullface '" + cf + "' in " + name + " el[" + i + "]." + fn);
                    }
                }
                froms.add(fr);
                tos.add(to);
                rotated.add(el.has("rotation"));
                facesList.add(faces);
            }

            // Verify zero exposed missing faces on non-rotated cuboids (excluding alpha=0 wafer border on latex_goo_trap el[0])
            for (int i = 0; i < elements.size(); i++) {
                if (rotated.get(i)) {
                    continue;
                }
                double[] a1 = froms.get(i);
                double[] a2 = tos.get(i);
                if (Math.abs(a1[0] - a2[0]) < 1e-6 || Math.abs(a1[1] - a2[1]) < 1e-6 || Math.abs(a1[2] - a2[2]) < 1e-6) {
                    continue;
                }
                JsonObject fa = facesList.get(i);
                for (int d = 0; d < dirs.length; d++) {
                    String fn = dirs[d];
                    if (fa.has(fn)) {
                        continue;
                    }
                    if ("latex_goo_trap.json".equals(name) && i == 0
                            && ("north".equals(fn) || "south".equals(fn) || "east".equals(fn) || "west".equals(fn))) {
                        continue;
                    }
                    int ax = axes[d];
                    int side = sides[d];
                    int o0 = ax == 0 ? 1 : 0;
                    int o1 = ax == 2 ? 1 : 2;
                    double ca = side == 0 ? a1[ax] : a2[ax];
                    for (double u : grid) {
                        for (double v : grid) {
                            double[] p = new double[3];
                            p[ax] = ca + (side == 0 ? -0.01 : 0.01);
                            p[o0] = a1[o0] + u * (a2[o0] - a1[o0]);
                            p[o1] = a1[o1] + v * (a2[o1] - a1[o1]);
                            boolean covered = false;
                            for (int j = 0; j < elements.size(); j++) {
                                if (i == j || rotated.get(j)) {
                                    continue;
                                }
                                double[] b1 = froms.get(j);
                                double[] b2 = tos.get(j);
                                if (b1[0] - 1e-4 <= p[0] && p[0] <= b2[0] + 1e-4
                                        && b1[1] - 1e-4 <= p[1] && p[1] <= b2[1] + 1e-4
                                        && b1[2] - 1e-4 <= p[2] && p[2] <= b2[2] + 1e-4) {
                                    covered = true;
                                    break;
                                }
                            }
                            assertTrue(covered, "Exposed missing face in " + name + " el[" + i + "]." + fn);
                        }
                    }
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 5. LatexClientConfig 13 PieceKeys, NaN/Inf clamping, zero Wave-2 breakage
    // -------------------------------------------------------------------------

    @Test
    void latexClientConfigSupportsAllThirteenPiecesWithNanInfSafeClampingAndWave2Compat() {
        assertEquals(13, PieceKey.all().length);
        assertEquals(13, LatexClientConfig.VALUES.pieceTuning.length);

        // Zero breaking change to all 7 Wave-2 piece keys & TOML names
        assertEquals(PieceKey.GAS_MASK, PieceKey.parse("gas_mask"));
        assertEquals(PieceKey.CATSUIT, PieceKey.parse("catsuit"));
        assertEquals(PieceKey.CATSUIT, PieceKey.parse("latex_catsuit"));
        assertEquals(PieceKey.CATSUIT, PieceKey.parse("latexcraft:latex_catsuit_chest"));
        assertEquals(PieceKey.CATSUIT, PieceKey.parse("latexcraft:latex_catsuit_leggings"));
        assertEquals(PieceKey.HARNESS, PieceKey.parse("harness"));
        assertEquals(PieceKey.GLOVES, PieceKey.parse("gloves"));
        assertEquals(PieceKey.BOOTS, PieceKey.parse("boots"));
        assertEquals(PieceKey.HEELS, PieceKey.parse("heels"));
        assertEquals(PieceKey.COLLAR, PieceKey.parse("collar"));

        // All 6 new Wave-3 PieceKeys parse cleanly (canonical, namespaced, short aliases)
        assertEquals(PieceKey.TACTICAL_GAS_MASK, PieceKey.parse("tactical_gas_mask"));
        assertEquals(PieceKey.TACTICAL_GAS_MASK, PieceKey.parse("latexcraft:tactical_gas_mask"));
        assertEquals(PieceKey.REINFORCED_COLLAR, PieceKey.parse("reinforced_collar"));
        assertEquals(PieceKey.REINFORCED_COLLAR, PieceKey.parse("latexcraft:reinforced_collar"));
        assertEquals(PieceKey.RUBBER_STEEL_HELMET, PieceKey.parse("rubber_steel_helmet"));
        assertEquals(PieceKey.RUBBER_STEEL_HELMET, PieceKey.parse("rs_helmet"));
        assertEquals(PieceKey.RUBBER_STEEL_CHESTPLATE, PieceKey.parse("rubber_steel_chestplate"));
        assertEquals(PieceKey.RUBBER_STEEL_CHESTPLATE, PieceKey.parse("rs_chest"));
        assertEquals(PieceKey.RUBBER_STEEL_LEGGINGS, PieceKey.parse("rubber_steel_leggings"));
        assertEquals(PieceKey.RUBBER_STEEL_LEGGINGS, PieceKey.parse("rs_legs"));
        assertEquals(PieceKey.RUBBER_STEEL_BOOTS, PieceKey.parse("rubber_steel_boots"));
        assertEquals(PieceKey.RUBBER_STEEL_BOOTS, PieceKey.parse("rs_boots"));

        // Unique TOML keys, exact head/rubber-steel/footwear predicates
        Set<String> keys = new HashSet<>();
        for (PieceKey pk : PieceKey.all()) {
            assertTrue(keys.add(pk.key()), "Duplicate PieceKey TOML key: " + pk.key());
            assertEquals(pk, PieceKey.parse(pk.key()));
            assertEquals(
                    pk == PieceKey.GAS_MASK || pk == PieceKey.TACTICAL_GAS_MASK || pk == PieceKey.RUBBER_STEEL_HELMET,
                    pk.isHeadWearable(), "isHeadWearable mismatch for " + pk);
            assertEquals(
                    pk == PieceKey.RUBBER_STEEL_HELMET || pk == PieceKey.RUBBER_STEEL_CHESTPLATE
                            || pk == PieceKey.RUBBER_STEEL_LEGGINGS || pk == PieceKey.RUBBER_STEEL_BOOTS,
                    pk.isRubberSteel(), "isRubberSteel mismatch for " + pk);
        }

        // Pure NaN / +/-Infinity / out-of-range safe clamping
        assertEquals(0.0f, LatexClientConfig.clampOffset(Double.NaN), 1.0e-6f);
        assertEquals(0.0f, LatexClientConfig.clampOffset(Double.POSITIVE_INFINITY), 1.0e-6f);
        assertEquals(0.0f, LatexClientConfig.clampOffset(Double.NEGATIVE_INFINITY), 1.0e-6f);
        assertEquals((float) LatexClientConfig.MIN_OFFSET, LatexClientConfig.clampOffset(-999.0), 1.0e-6f);
        assertEquals((float) LatexClientConfig.MAX_OFFSET, LatexClientConfig.clampOffset(999.0), 1.0e-6f);

        assertEquals(1.0f, LatexClientConfig.clampScale(Double.NaN), 1.0e-6f);
        assertEquals(1.0f, LatexClientConfig.clampScale(Double.POSITIVE_INFINITY), 1.0e-6f);
        assertEquals(1.0f, LatexClientConfig.clampScale(Double.NEGATIVE_INFINITY), 1.0e-6f);
        assertEquals((float) LatexClientConfig.MIN_SCALE, LatexClientConfig.clampScale(0.01), 1.0e-6f);
        assertEquals((float) LatexClientConfig.MAX_SCALE, LatexClientConfig.clampScale(10.0), 1.0e-6f);

        assertEquals(1.0f, LatexClientConfig.clampGlossSpecularBoost(Double.NaN), 1.0e-6f);
        assertEquals(1.0f, LatexClientConfig.clampGlossSpecularBoost(Double.POSITIVE_INFINITY), 1.0e-6f);
        assertEquals(1.0f, LatexClientConfig.clampGlossSpecularBoost(Double.NEGATIVE_INFINITY), 1.0e-6f);
        assertEquals(0.0f, LatexClientConfig.clampGlossSpecularBoost(-5.0), 1.0e-6f);
        assertEquals(2.0f, LatexClientConfig.clampGlossSpecularBoost(50.0), 1.0e-6f);

        // Live-tuning mutators across all 13 pieces (including NaN/Inf sanitization) + clean reset
        try {
            for (PieceKey pk : PieceKey.all()) {
                LatexClientConfig.setPieceOffset(pk, Double.NaN, Double.POSITIVE_INFINITY, -5.0);
                assertEquals(0.0f, LatexClientConfig.pieceOffsetX(pk), 1.0e-6f);
                assertEquals(0.0f, LatexClientConfig.pieceOffsetY(pk), 1.0e-6f);
                assertEquals((float) LatexClientConfig.MIN_OFFSET, LatexClientConfig.pieceOffsetZ(pk), 1.0e-6f);

                assertEquals((float) LatexClientConfig.MAX_SCALE,
                        LatexClientConfig.setPieceScale(pk, 9.5), 1.0e-6f);
                assertEquals(1.0f, LatexClientConfig.setPieceScale(pk, Double.NaN), 1.0e-6f);

                assertFalse(LatexClientConfig.togglePiece(pk));
                assertFalse(LatexClientConfig.isPieceVisible(pk));
                LatexClientConfig.resetPiece(pk);
                assertTrue(LatexClientConfig.isPieceVisible(pk));
                assertEquals(0.0f, LatexClientConfig.pieceOffsetZ(pk), 1.0e-6f);
                assertEquals(1.0f, LatexClientConfig.pieceScale(pk), 1.0e-6f);
            }
        } finally {
            LatexClientConfig.resetAll();
        }
    }

    // -------------------------------------------------------------------------
    // 6. Curated ModCreativeTab lists all 50/50 items with zero duplicates
    // -------------------------------------------------------------------------

    @Test
    void curatedCreativeTabListsAllFiftyCanonicalItemsWithZeroDuplicates() {
        List<String> curated = ModCreativeTab.CURATED_ITEM_ORDER;
        assertEquals(50, curated.size(), "Curated creative tab must list exactly 50 items");

        Set<String> uniqueCurated = new HashSet<>(curated);
        assertEquals(50, uniqueCurated.size(), "Duplicate item(s) detected in ModCreativeTab.CURATED_ITEM_ORDER!");

        // Expected canonical 50 items = 30 standalone items + 20 block items
        Set<String> expected50 = new HashSet<>(ModIds.STANDALONE_ITEM_IDS);
        expected50.addAll(ModIds.BLOCK_IDS);
        assertEquals(50, expected50.size());
        assertEquals(expected50, uniqueCurated, "CURATED_ITEM_ORDER must match all 50 canonical items 1:1");

        // Ensure every registered item in ModRegistries.ITEMS is covered with zero duplicates
        com.latexcraft.fluid.FluidRegistry.init();
        com.latexcraft.machine.MachineRegistry.init();
        com.latexcraft.item.armor.WearableRegistry.init();
        com.latexcraft.item.weapon.WeaponRegistry.init();
        com.latexcraft.block.BlockRegistry.init();
        com.latexcraft.leash.LeashRegistry.init();
        ModCreativeTab.init();

        List<String> registeredItemPaths = new ArrayList<>();
        for (DeferredHolder<?, ?> entry : ModRegistries.ITEMS.getEntries()) {
            registeredItemPaths.add(entry.getId().getPath());
        }
        List<String> resolved = ModCreativeTab.resolveOrderedItemPaths(registeredItemPaths);
        assertEquals(50, resolved.size(), "Resolved creative tab item list must contain all 50 items");
        assertEquals(50, new HashSet<>(resolved).size(), "Resolved creative tab item list must contain zero duplicates");
        assertEquals(curated, resolved, "Resolved order must match curated 7-row layout exactly");

        // Fallback appending for an unlisted future item preserves order and avoids duplicates
        List<String> withFuture = new ArrayList<>(registeredItemPaths);
        withFuture.add("future_item_test");
        withFuture.add(ModIds.GAS_MASK); // duplicate input
        List<String> resolvedWithFuture = ModCreativeTab.resolveOrderedItemPaths(withFuture);
        assertEquals(51, resolvedWithFuture.size());
        assertEquals("future_item_test", resolvedWithFuture.get(50));
    }

    // -------------------------------------------------------------------------
    // 7. Wave-3 GUI & FX pure-Java polish helpers
    // -------------------------------------------------------------------------

    @Test
    void wave3VulcanizerGuiAndClientFxPureHelpersBehaveSafely() throws IOException {
        // Vulcanizer GUI texture + tick-to-second formatter
        assertValidPngFile(assetsRoot.resolve("textures/gui/vulcanizer.png"));
        assertEquals("0.0", VulcanizerScreen.formatTicksAsSeconds(0));
        assertEquals("0.0", VulcanizerScreen.formatTicksAsSeconds(-5));
        assertEquals("1.0", VulcanizerScreen.formatTicksAsSeconds(20));
        assertEquals("10.0", VulcanizerScreen.formatTicksAsSeconds(200));

        // LatexParticles Wave-3 pure helpers
        assertEquals(4, LatexParticles.computeWhipArcSteps(Double.NaN));
        assertEquals(LatexParticles.MAX_WHIP_ARC_STEPS, LatexParticles.computeWhipArcSteps(500.0));
        assertEquals(0.0, LatexParticles.sampleWhipArchOffset(0.0, 0.5), 1.0e-6);
        assertEquals(0.5, LatexParticles.sampleWhipArchOffset(0.5, 0.5), 1.0e-6);
        assertEquals(0.0, LatexParticles.sampleWhipArchOffset(1.0, 0.5), 1.0e-6);
        assertEquals(0.0, LatexParticles.sampleWhipArchOffset(Double.NaN, 0.5), 1.0e-6);
        assertEquals(2, LatexParticles.clampElectricArcSegments(-3));
        assertEquals(LatexParticles.MAX_ELECTRIC_ARC_SEGMENTS, LatexParticles.clampElectricArcSegments(999));
        assertEquals(5, LatexParticles.computeHeelSparkCount(true));
        assertEquals(2, LatexParticles.computeHeelSparkCount(false));
        assertEquals(1, LatexParticles.clampSteamCount(0));
        assertEquals(LatexParticles.MAX_STEAM_PARTICLES, LatexParticles.clampSteamCount(99));

        // LatexClientFxEvents Mirror-Wet glint & stiletto heel spark pure gating
        assertTrue(LatexClientFxEvents.isMirrorWetGloss(1.0f));
        assertTrue(LatexClientFxEvents.isMirrorWetGloss(0.98f));
        assertFalse(LatexClientFxEvents.isMirrorWetGloss(0.92f));
        assertFalse(LatexClientFxEvents.isMirrorWetGloss(Float.NaN));
        assertTrue(LatexClientFxEvents.shouldEmitMirrorGlint(1.0f, 0.02, 7, false));
        assertFalse(LatexClientFxEvents.shouldEmitMirrorGlint(1.0f, 0.02, 7, true));
        assertFalse(LatexClientFxEvents.shouldEmitMirrorGlint(1.0f, 0.0001, 20, false));
        assertFalse(LatexClientFxEvents.shouldEmitMirrorGlint(1.0f, 0.02, 6, false));

        assertTrue(LatexClientFxEvents.isSparkableSurfaceId("minecraft:stone"));
        assertTrue(LatexClientFxEvents.isSparkableSurfaceId("latexcraft:rubber_steel_block"));
        assertFalse(LatexClientFxEvents.isSparkableSurfaceId("minecraft:oak_planks"));
        assertFalse(LatexClientFxEvents.isSparkableSurfaceId("minecraft:white_wool"));
        assertFalse(LatexClientFxEvents.isSparkableSurfaceId("latexcraft:padded_latex_block"));

        assertTrue(LatexClientFxEvents.shouldEmitSprintHeelSpark(true, true, false, true, 0.05, 6, true, true));
        assertFalse(LatexClientFxEvents.shouldEmitSprintHeelSpark(true, true, true, true, 0.05, 6, true, true));
        assertFalse(LatexClientFxEvents.shouldEmitSprintHeelSpark(true, true, false, true, 0.05, 6, true, false));
        assertTrue(LatexClientFxEvents.shouldEmitLandingHeelSpark(true, false, true, 5, 0.45, 8, true, true));
        assertFalse(LatexClientFxEvents.shouldEmitLandingHeelSpark(true, true, true, 5, 0.45, 8, true, true));
    }

    // -------------------------------------------------------------------------
    // Shared validation helpers
    // -------------------------------------------------------------------------

    private static void validateSculptedCuboidModel(Path modelPath, int minElements) throws IOException {
        JsonObject root = readJsonObjectNoBom(modelPath);
        String label = modelPath.getFileName().toString();

        JsonObject textures = root.getAsJsonObject("textures");
        assertNotNull(textures, "Missing 'textures' map in " + label);
        assertTrue(textures.has("particle"), "Missing '#particle' texture key in " + label);

        // Verify every texture entry resolves either to an existing texture PNG or another declared #var (acyclic)
        for (String key : textures.keySet()) {
            String resolved = resolveTextureVariable(textures, key, label);
            assertTextureRefExists(resolved, label + " texture '" + key + "'");
        }

        JsonArray elements = root.getAsJsonArray("elements");
        assertNotNull(elements, "Missing 'elements' array in " + label);
        assertTrue(elements.size() >= minElements,
                "Expected sculpted multi-element model (>=" + minElements + " elements) in " + label
                        + ", got " + elements.size());

        for (int i = 0; i < elements.size(); i++) {
            JsonObject elem = elements.get(i).getAsJsonObject();
            JsonArray from = elem.getAsJsonArray("from");
            JsonArray to = elem.getAsJsonArray("to");
            assertEquals(3, from.size(), "from must have 3 coords in " + label + " elem[" + i + "]");
            assertEquals(3, to.size(), "to must have 3 coords in " + label + " elem[" + i + "]");
            for (int c = 0; c < 3; c++) {
                double fv = from.get(c).getAsDouble();
                double tv = to.get(c).getAsDouble();
                assertTrue(fv >= -16.0 && fv <= 32.0,
                        "from[" + c + "]=" + fv + " out of MC [-16..32] in " + label + " elem[" + i + "]");
                assertTrue(tv >= -16.0 && tv <= 32.0,
                        "to[" + c + "]=" + tv + " out of MC [-16..32] in " + label + " elem[" + i + "]");
            }

            if (elem.has("rotation")) {
                JsonObject rot = elem.getAsJsonObject("rotation");
                if (rot.has("angle")) {
                    double angle = rot.get("angle").getAsDouble();
                    assertTrue(VALID_MC_ROTATION_ANGLES.contains(angle),
                            "Invalid MC rotation angle " + angle + " in " + label + " elem[" + i + "]");
                }
            }

            JsonObject faces = elem.getAsJsonObject("faces");
            assertNotNull(faces, "Missing faces in " + label + " elem[" + i + "]");
            for (String dir : faces.keySet()) {
                JsonObject face = faces.getAsJsonObject(dir);
                String tex = face.get("texture").getAsString();
                assertTrue(tex.startsWith("#"), "Face texture must be #var in " + label + ": " + tex);
                String varName = tex.substring(1);
                assertTrue(textures.has(varName),
                        "Face references undefined texture var '" + tex + "' in " + label + " elem[" + i + "]");
                if (face.has("uv")) {
                    JsonArray uv = face.getAsJsonArray("uv");
                    assertEquals(4, uv.size(), "UV must have 4 values in " + label + " elem[" + i + "]." + dir);
                    for (int u = 0; u < 4; u++) {
                        double val = uv.get(u).getAsDouble();
                        assertTrue(val >= 0.0 && val <= 16.0,
                                "UV[" + u + "]=" + val + " out of [0..16] in " + label + " elem[" + i + "]." + dir);
                    }
                }
            }
        }
    }

    private static String resolveTextureVariable(JsonObject textures, String startKey, String context) {
        String current = textures.get(startKey).getAsString();
        Set<String> seen = new HashSet<>();
        seen.add(startKey);
        while (current.startsWith("#")) {
            String nextKey = current.substring(1);
            assertTrue(seen.add(nextKey), "Circular texture variable reference in " + context + ": #" + nextKey);
            assertTrue(textures.has(nextKey), "Broken texture variable reference in " + context + ": #" + nextKey);
            current = textures.get(nextKey).getAsString();
        }
        return current;
    }

    private static void assertTextureRefExists(String textureRef, String context) throws IOException {
        if (textureRef.startsWith(ModIds.MOD_ID + ":")) {
            String rel = textureRef.substring((ModIds.MOD_ID + ":").length());
            Path png = assetsRoot.resolve("textures/" + rel + ".png");
            assertValidPngFile(png);
        } else {
            assertTrue(textureRef.startsWith("minecraft:"),
                    "Unexpected external texture namespace in " + context + ": " + textureRef);
        }
    }

    private static void assertModelRefExists(String modelRef, String context) {
        if (modelRef.startsWith(ModIds.MOD_ID + ":")) {
            String rel = modelRef.substring((ModIds.MOD_ID + ":").length());
            Path json = assetsRoot.resolve("models/" + rel + ".json");
            assertTrue(Files.isRegularFile(json),
                    "Broken model reference '" + modelRef + "' in " + context + " (missing " + json + ")");
        } else {
            assertTrue(modelRef.startsWith("minecraft:"),
                    "Unexpected external model namespace in " + context + ": " + modelRef);
        }
    }

    private static void collectBlockstateModelRefs(JsonElement elem, Set<String> out) {
        if (elem == null || elem.isJsonNull()) {
            return;
        }
        if (elem.isJsonArray()) {
            for (JsonElement child : elem.getAsJsonArray()) {
                collectBlockstateModelRefs(child, out);
            }
        } else if (elem.isJsonObject()) {
            JsonObject obj = elem.getAsJsonObject();
            if (obj.has("model") && obj.get("model").isJsonPrimitive()) {
                out.add(obj.get("model").getAsString());
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                if (!"model".equals(e.getKey())) {
                    collectBlockstateModelRefs(e.getValue(), out);
                }
            }
        }
    }

    /**
     * Validates a translation value against Minecraft's {@code TranslatableContents} parser rules:
     * ONLY {@code %s}, {@code %<pos>$s}, and {@code %%} are permitted (no {@code %.1f}, {@code %d},
     * {@code %06X}, or unescaped trailing/literal {@code %}). Returns the number of format slots.
     */
    private static int validateMcTranslatableFormat(String value, String context) {
        int placeholders = 0;
        int len = value.length();
        for (int i = 0; i < len; i++) {
            if (value.charAt(i) != '%') {
                continue;
            }
            assertTrue(i + 1 < len, "Unescaped trailing '%' in " + context + ": \"" + value + "\"");
            char next = value.charAt(i + 1);
            if (next == '%') {
                i++; // escaped literal '%%'
                continue;
            }
            if (next == 's') {
                placeholders++;
                i++;
                continue;
            }
            if (next >= '1' && next <= '9') {
                int j = i + 1;
                while (j < len && Character.isDigit(value.charAt(j))) {
                    j++;
                }
                assertTrue(j + 1 < len && value.charAt(j) == '$' && value.charAt(j + 1) == 's',
                        "Unsupported MC TranslatableContents specifier in " + context + ": \"" + value + "\"");
                placeholders++;
                i = j + 1;
                continue;
            }
            throw new AssertionError("Unsupported format specifier '%" + next + "' in " + context + ": \"" + value + "\"");
        }
        return placeholders;
    }

    private static JsonObject readJsonObjectNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Expected JSON file missing: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && (bytes[0] & 0xFF) == 0xEF
                        && (bytes[1] & 0xFF) == 0xBB
                        && (bytes[2] & 0xFF) == 0xBF,
                "File must be UTF-8 without BOM: " + path);
        String raw = new String(bytes, StandardCharsets.UTF_8);
        JsonElement parsed = JsonParser.parseString(raw);
        assertTrue(parsed.isJsonObject(), "Expected JSON object root in " + path);
        return parsed.getAsJsonObject();
    }

    private static void assertValidPngFile(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing PNG texture file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertTrue(bytes.length >= PNG_MAGIC.length, "Truncated PNG file: " + path);
        for (int i = 0; i < PNG_MAGIC.length; i++) {
            assertEquals(PNG_MAGIC[i], bytes[i], "Invalid PNG magic header in " + path);
        }
    }

    private static Path locateProjectRoot() {
        Path cwd = Path.of("").toAbsolutePath().normalize();
        if (Files.isRegularFile(cwd.resolve("build.gradle"))) {
            return cwd;
        }
        try {
            URI codeUri = LatexCraft.class.getProtectionDomain().getCodeSource().getLocation().toURI();
            Path cur = Path.of(codeUri).toAbsolutePath().normalize();
            while (cur != null) {
                if (Files.isRegularFile(cur.resolve("build.gradle"))) {
                    return cur;
                }
                cur = cur.getParent();
            }
        } catch (Exception ignored) {
        }
        return cwd;
    }
}
