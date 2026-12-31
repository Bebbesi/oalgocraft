package com.oalgocraft.core.perf;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class ServerEntityAutoCleanerTest {

    @AfterEach
    void tearDown() {
        ServerEntityAutoCleaner.resetCounter();
    }

    @Test
    void intervalAndWarningTimingsMatch120SecondsAnd60sItemGrace() {
        assertEquals(2400, ServerEntityAutoCleaner.INTERVAL_TICKS);
        assertEquals(2200, ServerEntityAutoCleaner.WARN_10S_TICK);
        assertEquals(1200, ServerEntityAutoCleaner.MIN_ITEM_AGE_TICKS);
        assertEquals(200, ServerEntityAutoCleaner.MIN_ARROW_AGE_TICKS);
        assertEquals(600, ServerEntityAutoCleaner.MIN_MAGAZINE_AGE_TICKS);
        assertEquals(1200, ServerEntityAutoCleaner.MIN_XP_AGE_TICKS);
        assertEquals(120, ServerEntityAutoCleaner.getSecondsUntilNextClean());
    }

    @Test
    void entityStateExclusionsProtectSubclassesAndActiveStates() {
        assertFalse(ServerEntityAutoCleaner.hasProtectedEntityState(
                true, false, false, false, false, false, false, false));

        // Modded ItemEntity subclass
        assertTrue(ServerEntityAutoCleaner.hasProtectedEntityState(
                false, false, false, false, false, false, false, false));
        // Custom name
        assertTrue(ServerEntityAutoCleaner.hasProtectedEntityState(
                true, true, false, false, false, false, false, false));
        // Invulnerable
        assertTrue(ServerEntityAutoCleaner.hasProtectedEntityState(
                true, false, true, false, false, false, false, false));
        // Pickup delay
        assertTrue(ServerEntityAutoCleaner.hasProtectedEntityState(
                true, false, false, true, false, false, false, false));
        // No gravity
        assertTrue(ServerEntityAutoCleaner.hasProtectedEntityState(
                true, false, false, false, true, false, false, false));
        // In water (Create washing, AE2/Botania in-world crafting)
        assertTrue(ServerEntityAutoCleaner.hasProtectedEntityState(
                true, false, false, false, false, true, false, false));
        // In lava (netherite / fireproof crafting)
        assertTrue(ServerEntityAutoCleaner.hasProtectedEntityState(
                true, false, false, false, false, false, true, false));
        // On fire (Occultism spirit fire / Create blasting)
        assertTrue(ServerEntityAutoCleaner.hasProtectedEntityState(
                true, false, false, false, false, false, false, true));

        assertTrue(ServerEntityAutoCleaner.isProtectedItemEntity(null));
    }

    @Test
    void itemComponentExclusionsProtectEnchantedAndContainerItems() {
        assertFalse(ServerEntityAutoCleaner.hasProtectedItemComponents(false, false, false, false, false));
        assertTrue(ServerEntityAutoCleaner.hasProtectedItemComponents(true, false, false, false, false));
        assertTrue(ServerEntityAutoCleaner.hasProtectedItemComponents(false, true, false, false, false));
        assertTrue(ServerEntityAutoCleaner.hasProtectedItemComponents(false, false, true, false, false));
        assertTrue(ServerEntityAutoCleaner.hasProtectedItemComponents(false, false, false, true, false));
        assertTrue(ServerEntityAutoCleaner.hasProtectedItemComponents(false, false, false, false, true));
    }

    @Test
    void protectedItemIdsPreserveValuableGearAndClearJunk() {
        // Existing protected exact IDs
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("minecraft:nether_star"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("minecraft:elytra"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("minecraft:heavy_core"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("minecraft:totem_of_undying"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("tacz:modern_kinetic_gun"));

        // Protected namespaces
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("oalgocraft:singularity_core"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("oalgocraft:custom_scrap"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("tconstruct:pickaxe"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("tconstruct:cleaver"));

        // Protected path substrings
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("ae2:item_storage_cell_64k"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("refinedstorage:64k_storage_disk"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("ae2:drive"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("sophisticatedbackpacks:netherite_backpack"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("minecraft:purple_shulker_box"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("thermal:satchel"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("botania:flower_pouch"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("enderstorage:ender_bag"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("immersiveengineering:crate"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("mekanism:mekasuit_helmet"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("mekanism:mekatool"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("draconicevolution:draconic_chestpiece"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("draconicevolution:chaotic_core"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("draconicevolution:wyvern_sword"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("avaritia:infinity_ingot"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("extendedcrafting:singularity"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("relics:space_dissector_relic"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("artifacts:umbrella_artifact"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("corail:tombstone"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("gravestone:gravestone"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("corpse:corpse"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("ars_nouveau:archmage_spell_book"));

        // Normal junk items still cleanable
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:cobblestone"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:gold_nugget"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:dirt"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:arrow"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:rotten_flesh"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId(null));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId(""));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("no_colon"));
    }

    @Test
    void customClutterMatchesShellCasingsAndAgedMagazinesOnly() {
        assertTrue(ServerEntityAutoCleaner.shouldCleanCustomClutter(
                ServerEntityAutoCleaner.SHELL_CASING_ENTITY_ID, 0, false));
        assertTrue(ServerEntityAutoCleaner.shouldCleanCustomClutter(
                ServerEntityAutoCleaner.SHELL_CASING_ENTITY_ID, 50, false));

        assertFalse(ServerEntityAutoCleaner.shouldCleanCustomClutter(
                ServerEntityAutoCleaner.DROPPED_MAGAZINE_ENTITY_ID, 100, false));
        assertTrue(ServerEntityAutoCleaner.shouldCleanCustomClutter(
                ServerEntityAutoCleaner.DROPPED_MAGAZINE_ENTITY_ID, 600, false));
        assertTrue(ServerEntityAutoCleaner.shouldCleanCustomClutter(
                ServerEntityAutoCleaner.DROPPED_MAGAZINE_ENTITY_ID, 10, true));

        assertFalse(ServerEntityAutoCleaner.shouldCleanCustomClutter("minecraft:villager", 5000, true));
        assertFalse(ServerEntityAutoCleaner.shouldCleanCustomClutter("minecraft:item_frame", 5000, true));
        assertFalse(ServerEntityAutoCleaner.shouldCleanCustomClutter("mts:builder_entity", 5000, true));
        assertFalse(ServerEntityAutoCleaner.shouldCleanCustomClutter(null, 5000, true));
    }

    @Test
    void cleanResultTotalsAllCategories() {
        ServerEntityAutoCleaner.CleanResult res = new ServerEntityAutoCleaner.CleanResult(5, 12, 3);
        assertEquals(20, res.total());
    }

    @Test
    void protectedSupportBlocksCoverVanillaCreateMagicAndConveyors() {
        // Vanilla hoppers & fire/campfire processing
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("minecraft:hopper"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("minecraft:fire"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("minecraft:soul_fire"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("minecraft:campfire"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("minecraft:soul_campfire"));

        // Create & addons
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:belt"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:depot"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:chute"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:smart_chute"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:basin"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:andesite_belt_funnel"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:brass_belt_funnel"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:weighted_ejector"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:chain_conveyor"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:crushing_wheel"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:millstone"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:encased_fan"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:nozzle"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:item_drain"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:drain"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:spout"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("createcasing:brass_depot"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("create_connected:brass_chute"));

        // Occultism
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("occultism:spirit_fire"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("occultism:sacrificial_bowl"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("occultism:golden_sacrificial_bowl"));

        // Ars Nouveau
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("ars_nouveau:arcane_pedestal"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("ars_nouveau:imbuement_chamber"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("ars_nouveau:enchanting_apparatus"));

        // Malum
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("malum:spirit_altar"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("malum:item_pedestal"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("malum:runewood_item_pedestal"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("malum:item_stand"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("malum:soulwood_item_stand"));

        // Forbidden & Arcanus
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("forbidden_arcanus:hephaestus_forge"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("forbidden_arcanus:hephaestus_forge_tier_1"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("forbidden_arcanus:darkstone_pedestal"));

        // Immersive Engineering & Industrial Foregoing
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("immersiveengineering:conveyor_basic"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("immersiveengineering:conveyor_dropper"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("immersiveengineering:conveyor_extract"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("immersiveengineering:conveyor_redstone"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("immersiveengineering:conveyor_splitter"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("immersiveengineering:conveyor_vertical"));
        assertTrue(ServerEntityAutoCleaner.isProtectedSupportBlockId("industrialforegoing:conveyor"));

        assertTrue(ServerEntityAutoCleaner.isVerticalConveyorBlockId("immersiveengineering:conveyor_vertical"));
        assertFalse(ServerEntityAutoCleaner.isVerticalConveyorBlockId("immersiveengineering:conveyor_basic"));
        assertFalse(ServerEntityAutoCleaner.isVerticalConveyorBlockId(null));

        // Non-protected blocks
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId("minecraft:stone"));
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId("minecraft:air"));
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId("minecraft:grass_block"));
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId("create:andesite_casing"));
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId("immersiveengineering:steel_scaffolding_standard"));
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId("occultism:otherstone"));
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId("ars_nouveau:sourcestone"));
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId(null));
        assertFalse(ServerEntityAutoCleaner.isProtectedSupportBlockId(""));
    }
}
