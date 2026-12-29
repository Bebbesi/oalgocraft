package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.HashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.resources.Identifier;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.junit.jupiter.api.Test;

/**
 * Verifies canonical ID uniqueness, lowercase {@code [a-z0-9_]+} compliance, expected category
 * counts, scaffold data-component/config helpers, and registry invariants.
 */
class ModIdsAndRegistryTest {

    @Test
    void canonicalCategoryCountsMatchSpecification() {
        assertEquals(4, ModIds.FLUID_IDS.size(), "Expected 4 fluid IDs");
        assertEquals(9, ModIds.INGREDIENT_IDS.size(), "Expected 9 ingredient IDs");
        assertEquals(15, ModIds.WEARABLE_IDS.size(), "Expected 15 wearable IDs");
        assertEquals(5, ModIds.WEAPON_IDS.size(), "Expected 5 weapon IDs");
        assertEquals(1, ModIds.ENTITY_IDS.size(), "Expected 1 entity ID");
        assertEquals(20, ModIds.BLOCK_IDS.size(), "Expected 20 block IDs");
        assertEquals(8, ModIds.SOUND_IDS.size(), "Expected 8 sound IDs");

        assertEquals(30, ModIds.STANDALONE_ITEM_IDS.size(), "Expected 30 standalone non-block item IDs");
        assertEquals(62, ModIds.ALL_CANONICAL_IDS.size(), "Expected 62 total canonical content IDs");
    }

    @Test
    void allCanonicalIdsAreUniqueAndValidLowercasePaths() {
        Set<String> seen = new HashSet<>();
        for (String id : ModIds.ALL_CANONICAL_IDS) {
            assertTrue(ModIds.isValidPath(id), "Invalid path format: " + id);
            assertTrue(seen.add(id), "Duplicate canonical ID detected: " + id);

            Identifier identifier = ModIds.id(id);
            assertEquals(ModIds.MOD_ID, identifier.getNamespace());
            assertEquals(id, identifier.getPath());
            assertEquals(ModIds.MOD_ID + ":" + id, ModIds.full(id));
        }
        assertEquals(ModIds.ALL_CANONICAL_IDS.size(), seen.size());
    }

    @Test
    void standaloneItemIdsAreUniqueAndSubsetOfCanonicalIds() {
        Set<String> canonical = Set.copyOf(ModIds.ALL_CANONICAL_IDS);
        Set<String> seen = new HashSet<>();
        for (String itemId : ModIds.STANDALONE_ITEM_IDS) {
            assertTrue(canonical.contains(itemId), "Standalone item ID not in ALL_CANONICAL_IDS: " + itemId);
            assertTrue(seen.add(itemId), "Duplicate standalone item ID: " + itemId);
        }
        assertTrue(seen.contains(ModIds.LIQUID_LATEX_BUCKET));
        assertTrue(seen.containsAll(ModIds.INGREDIENT_IDS));
        assertTrue(seen.containsAll(ModIds.WEARABLE_IDS));
        assertTrue(seen.containsAll(ModIds.WEAPON_IDS));
    }

    @Test
    void auxiliaryAndOptionalModIdsAreValidLowercasePaths() {
        List<String> auxIds = List.of(
                ModIds.MOD_ID,
                ModIds.MOD_INDUSTRIAL_FOREGOING,
                ModIds.MOD_CURIOS,
                ModIds.MOD_FBXSKINS,
                ModIds.MOD_TITANIUM,
                ModIds.MOD_JEI,
                ModIds.CREATIVE_TAB_MAIN,
                ModIds.COMPONENT_LATEX_COLOR,
                ModIds.COMPONENT_LATEX_GLOSS,
                ModIds.COMPONENT_FILTER_CHARGE,
                ModIds.COMPONENT_LEASH_TARGET,
                ModIds.VULCANIZER_RECIPE,
                ModIds.VULCANIZER_MENU,
                ModIds.ATTACHMENT_LEASH_STATE
        );
        for (String id : auxIds) {
            assertTrue(ModIds.isValidPath(id), "Invalid auxiliary/mod ID: " + id);
        }
    }

    @Test
    void isValidPathRejectsMalformedInputs() {
        assertFalse(ModIds.isValidPath(null));
        assertFalse(ModIds.isValidPath(""));
        assertFalse(ModIds.isValidPath("LatexBlock"));
        assertFalse(ModIds.isValidPath("latex-block"));
        assertFalse(ModIds.isValidPath("latex block"));
        assertFalse(ModIds.isValidPath("latexcraft:latex_tap"));
        assertFalse(ModIds.isValidPath("path/sub"));
        assertTrue(ModIds.isValidPath("rubber_steel_26"));
    }

    @Test
    void expectedKeyCanonicalEntriesPresentInEachCategory() {
        assertTrue(ModIds.FLUID_IDS.containsAll(List.of(
                "liquid_latex", "liquid_latex_flowing", "liquid_latex_block", "liquid_latex_bucket")));
        assertTrue(ModIds.INGREDIENT_IDS.containsAll(List.of(
                "raw_latex_bottle", "latex_sheet", "vulcanized_rubber",
                "rubber_steel_ingot", "rubber_steel_nugget", "latex_goo_ball",
                "filter_cartridge", "steel_ring", "latex_strap")));
        assertTrue(ModIds.WEARABLE_IDS.containsAll(List.of(
                "gas_mask", "tactical_gas_mask", "latex_catsuit_chest", "latex_catsuit_leggings",
                "latex_harness", "latex_gloves", "latex_boots", "latex_heels",
                "latex_collar", "reinforced_collar", "rubber_steel_helmet",
                "rubber_steel_chestplate", "rubber_steel_leggings", "rubber_steel_boots", "latex_leash")));
        assertTrue(ModIds.WEAPON_IDS.containsAll(List.of(
                "rubber_steel_baton", "rubber_steel_maul", "latex_whip",
                "rubber_steel_blade", "goo_sprayer")));
        assertEquals(List.of("latex_goo_projectile"), ModIds.ENTITY_IDS);
        assertTrue(ModIds.BLOCK_IDS.containsAll(List.of(
                "latex_tap", "latex_vat", "vulcanizer", "black_latex_block", "crimson_latex_block",
                "pink_latex_block", "cyan_latex_block", "white_latex_block", "smoked_latex_block",
                "latex_panel", "latex_tiles", "padded_latex_block", "rubber_block",
                "rubber_steel_block", "rubber_steel_grate", "hazard_rubber_block",
                "latex_goo_trap", "pressure_goo_mine", "solid_goo_block", "tether_post")));
        assertTrue(ModIds.SOUND_IDS.containsAll(List.of(
                "whip_crack", "heel_click", "goo_squelch", "rubber_bounce",
                "gas_mask_breath", "latex_squeak", "baton_shock", "leash_attach")));
    }

    @Test
    void sharedDeferredRegistersAreCompleteAndUnique() {
        assertEquals(13, ModRegistries.ALL_REGISTERS.size());
        Set<DeferredRegister<?>> unique = new HashSet<>(ModRegistries.ALL_REGISTERS);
        assertEquals(ModRegistries.ALL_REGISTERS.size(), unique.size());
        for (DeferredRegister<?> register : ModRegistries.ALL_REGISTERS) {
            assertNotNull(register);
            assertEquals(ModIds.MOD_ID, register.getNamespace());
        }
    }

    @Test
    void soundAndDataComponentRegistriesMatchCanonicalIds() {
        ModSounds.init();
        ModDataComponents.init();

        Set<String> registeredSoundPaths = new HashSet<>();
        for (DeferredHolder<?, ?> holder : ModRegistries.SOUNDS.getEntries()) {
            assertEquals(ModIds.MOD_ID, holder.getId().getNamespace());
            registeredSoundPaths.add(holder.getId().getPath());
        }
        assertEquals(Set.copyOf(ModIds.SOUND_IDS), registeredSoundPaths);

        Set<String> registeredComponentPaths = new HashSet<>();
        for (DeferredHolder<?, ?> holder : ModRegistries.DATA_COMPONENTS.getEntries()) {
            assertEquals(ModIds.MOD_ID, holder.getId().getNamespace());
            assertTrue(ModIds.isValidPath(holder.getId().getPath()),
                    "Invalid data component path: " + holder.getId().getPath());
            registeredComponentPaths.add(holder.getId().getPath());
        }
        assertTrue(registeredComponentPaths.containsAll(Set.of(
                ModIds.COMPONENT_LATEX_COLOR,
                ModIds.COMPONENT_LATEX_GLOSS,
                ModIds.COMPONENT_FILTER_CHARGE,
                ModIds.COMPONENT_LEASH_TARGET
        )), "All 4 canonical scaffold data components must be registered");
    }

    @Test
    void allCanonicalContentRegisteredAcrossDeferredRegisters() {
        // Ensure all feature registries have run (idempotent if ModRegistries.registerAll already executed)
        com.latexcraft.fluid.FluidRegistry.init();
        com.latexcraft.machine.MachineRegistry.init();
        com.latexcraft.item.armor.WearableRegistry.init();
        com.latexcraft.item.weapon.WeaponRegistry.init();
        com.latexcraft.block.BlockRegistry.init();
        com.latexcraft.leash.LeashRegistry.init();
        ModCreativeTab.init();

        // Every registered entry across all 13 DeferredRegisters must have valid namespace + lowercase path
        for (DeferredRegister<?> reg : ModRegistries.ALL_REGISTERS) {
            for (DeferredHolder<?, ?> holder : reg.getEntries()) {
                assertEquals(ModIds.MOD_ID, holder.getId().getNamespace(),
                        "Unexpected namespace in " + reg.getRegistryKey().identifier());
                assertTrue(ModIds.isValidPath(holder.getId().getPath()),
                        "Invalid registry path: " + holder.getId());
            }
        }

        // Fluids: liquid_latex + liquid_latex_flowing
        Set<String> fluids = registeredPaths(ModRegistries.FLUIDS);
        assertEquals(Set.of(ModIds.LIQUID_LATEX, ModIds.LIQUID_LATEX_FLOWING), fluids);

        // Blocks: all 20 canonical blocks + liquid_latex_block (21 total)
        Set<String> expectedBlocks = new HashSet<>(ModIds.BLOCK_IDS);
        expectedBlocks.add(ModIds.LIQUID_LATEX_BLOCK);
        assertEquals(expectedBlocks, registeredPaths(ModRegistries.BLOCKS));

        // Items: all 30 standalone items + all 20 canonical block items (50 total)
        Set<String> expectedItems = new HashSet<>(ModIds.STANDALONE_ITEM_IDS);
        expectedItems.addAll(ModIds.BLOCK_IDS);
        assertTrue(registeredPaths(ModRegistries.ITEMS).containsAll(expectedItems),
                "Missing canonical items in ModRegistries.ITEMS");

        // Entity types, block entities, menus, recipes, attachments, creative tab
        assertTrue(registeredPaths(ModRegistries.ENTITY_TYPES).contains(ModIds.LATEX_GOO_PROJECTILE));
        assertTrue(registeredPaths(ModRegistries.BLOCK_ENTITIES).containsAll(
                Set.of(ModIds.LATEX_TAP, ModIds.LATEX_VAT, ModIds.VULCANIZER)));
        assertTrue(registeredPaths(ModRegistries.MENUS).contains(ModIds.VULCANIZER_MENU));
        assertTrue(registeredPaths(ModRegistries.RECIPE_TYPES).contains(ModIds.VULCANIZER_RECIPE));
        assertTrue(registeredPaths(ModRegistries.RECIPE_SERIALIZERS).containsAll(
                Set.of(ModIds.VULCANIZER_RECIPE, "gas_mask_recharge")));
        assertTrue(registeredPaths(ModRegistries.ATTACHMENT_TYPES).contains(ModIds.ATTACHMENT_LEASH_STATE));
        assertTrue(registeredPaths(ModRegistries.CREATIVE_TABS).contains(ModIds.CREATIVE_TAB_MAIN));
    }

    private static Set<String> registeredPaths(DeferredRegister<?> register) {
        Set<String> paths = new HashSet<>();
        for (DeferredHolder<?, ?> holder : register.getEntries()) {
            paths.add(holder.getId().getPath());
        }
        return paths;
    }

    @Test
    void dataComponentPureHelpersNormalizeAndClampCorrectly() {
        assertEquals(0xFFFF2244, ModDataComponents.normalizeArgb(0x00FF2244));
        assertEquals(0xFF000000, ModDataComponents.normalizeArgb(0x00000000));
        assertEquals(0x80112233, ModDataComponents.normalizeArgb(0x80112233));
        assertEquals(ModDataComponents.DEFAULT_LATEX_COLOR,
                ModDataComponents.normalizeArgb(ModDataComponents.DEFAULT_LATEX_COLOR));

        assertEquals(0.0f, ModDataComponents.clampGloss(-0.5f));
        assertEquals(0.75f, ModDataComponents.clampGloss(0.75f));
        assertEquals(1.0f, ModDataComponents.clampGloss(1.5f));
        assertEquals(ModDataComponents.DEFAULT_LATEX_GLOSS, ModDataComponents.clampGloss(Float.NaN));
        assertEquals(ModDataComponents.DEFAULT_LATEX_GLOSS, ModDataComponents.clampGloss(Float.POSITIVE_INFINITY));
        assertEquals(ModDataComponents.DEFAULT_LATEX_GLOSS, ModDataComponents.clampGloss(Float.NEGATIVE_INFINITY));

        assertEquals(0, ModDataComponents.clampFilterCharge(-10, 100));
        assertEquals(42, ModDataComponents.clampFilterCharge(42, 100));
        assertEquals(100, ModDataComponents.clampFilterCharge(150, 100));
        assertEquals(0, ModDataComponents.clampFilterCharge(50, -5));
        assertEquals(ModDataComponents.MAX_FILTER_CHARGE_STORAGE,
                ModDataComponents.clampFilterCharge(999_999, 500_000));
    }

    @Test
    void configFallbackAccessorsWorkWithoutLoadedSpec() {
        assertEquals(ModConfig.DEFAULT_TAP_DRIP_INTERVAL_TICKS, ModConfig.tapDripIntervalTicks());
        assertEquals(ModConfig.DEFAULT_TAP_DRIP_AMOUNT_MB, ModConfig.tapDripAmountMb());
        assertEquals(4000, ModConfig.vatCapacityMb());
        assertEquals(ModConfig.DEFAULT_VULCANIZER_BASE_TICKS, ModConfig.vulcanizerBaseTicks());
        assertEquals(ModConfig.DEFAULT_VULCANIZER_FE_PER_TICK, ModConfig.vulcanizerFePerTick());
        assertEquals(ModConfig.DEFAULT_GAS_MASK_FILTER_TICKS, ModConfig.gasMaskFilterDurationTicks());
        assertEquals(6.0, ModConfig.leashDefaultLength());
        assertEquals(8.0, ModConfig.leashReinforcedLength());
        assertEquals(24.0, ModConfig.leashSnapDistance());
        assertEquals(ModConfig.DEFAULT_GOO_TEMPORARY_DECAY_TICKS, ModConfig.gooTemporaryDecayTicks());
        assertEquals(500, ModConfig.fbxBoneCacheTimeoutMs());
        assertTrue(ModConfig.enableIfCompat());
        assertTrue(ModConfig.enableCuriosCompat());
        assertTrue(ModConfig.enableFbxWearables());
        assertTrue(ModConfig.enableGasMaskHudOverlay());
        assertTrue(ModConfig.enableLatexAmbientSounds());
    }
}
