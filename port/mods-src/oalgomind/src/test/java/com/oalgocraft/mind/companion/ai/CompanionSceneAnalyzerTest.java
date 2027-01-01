package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.List;
import net.minecraft.world.phys.Vec3;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java JUnit 5 tests for {@link CompanionSceneAnalyzer}: relative direction math,
 * perspective FOV frustum rays, glass/window detection, machine &amp; storage classification,
 * indoor/window state logic, and Italian scene summary generation.
 */
class CompanionSceneAnalyzerTest {

    @Test
    void classifyRelativeDirectionHandlesAllCardinalsAndWraparound() {
        // Observer facing South (yaw = 0, +Z)
        assertEquals("davanti", CompanionSceneAnalyzer.classifyRelativeDirection(0.0F, 0.0, 10.0));
        assertEquals("davanti", CompanionSceneAnalyzer.classifyRelativeDirection(0.0F, 2.0, 10.0));
        assertEquals("a destra", CompanionSceneAnalyzer.classifyRelativeDirection(0.0F, -10.0, 0.0)); // West is right of South
        assertEquals("a sinistra", CompanionSceneAnalyzer.classifyRelativeDirection(0.0F, 10.0, 0.0)); // East is left of South
        assertEquals("dietro", CompanionSceneAnalyzer.classifyRelativeDirection(0.0F, 0.0, -10.0)); // North is behind South

        // Observer facing North (yaw = 180 / -180, -Z)
        assertEquals("davanti", CompanionSceneAnalyzer.classifyRelativeDirection(180.0F, 0.0, -10.0));
        assertEquals("davanti", CompanionSceneAnalyzer.classifyRelativeDirection(-180.0F, 0.0, -10.0));
        assertEquals("a destra", CompanionSceneAnalyzer.classifyRelativeDirection(180.0F, 10.0, 0.0)); // East is right of North
        assertEquals("a sinistra", CompanionSceneAnalyzer.classifyRelativeDirection(180.0F, -10.0, 0.0)); // West is left of North
        assertEquals("dietro", CompanionSceneAnalyzer.classifyRelativeDirection(180.0F, 0.0, 10.0));

        // Observer facing East (yaw = -90, +X)
        assertEquals("davanti", CompanionSceneAnalyzer.classifyRelativeDirection(-90.0F, 10.0, 0.0));
        assertEquals("a destra", CompanionSceneAnalyzer.classifyRelativeDirection(-90.0F, 0.0, 10.0)); // South is right of East
        assertEquals("a sinistra", CompanionSceneAnalyzer.classifyRelativeDirection(-90.0F, 0.0, -10.0)); // North is left of East

        // Observer facing West (yaw = 90, -X)
        assertEquals("davanti", CompanionSceneAnalyzer.classifyRelativeDirection(90.0F, -10.0, 0.0));
        assertEquals("a destra", CompanionSceneAnalyzer.classifyRelativeDirection(90.0F, 0.0, -10.0)); // North is right of West
        assertEquals("a sinistra", CompanionSceneAnalyzer.classifyRelativeDirection(90.0F, 0.0, 10.0)); // South is left of West

        // Zero-distance defaults to davanti
        assertEquals("davanti", CompanionSceneAnalyzer.classifyRelativeDirection(45.0F, 0.0, 0.0));
    }

    @Test
    void isGlassBlockIdDetectsVanillaAndModdedGlassAndRejectsNonWindows() {
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("minecraft:glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("minecraft:glass_pane"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("minecraft:white_stained_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("minecraft:cyan_stained_glass_pane"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("minecraft:tinted_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("create:oak_window"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("create:oak_window_pane"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("create:framed_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("create:tiled_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("ae2:quartz_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("ae2:quartz_vibrant_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("mekanism:structural_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("mekanismgenerators:reactor_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("enderio:fused_quartz"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("enderio:clear_glass"));
        assertTrue(CompanionSceneAnalyzer.isGlassBlockId("xenoflux:reinforced_glass"));

        assertFalse(CompanionSceneAnalyzer.isGlassBlockId(null));
        assertFalse(CompanionSceneAnalyzer.isGlassBlockId(""));
        assertFalse(CompanionSceneAnalyzer.isGlassBlockId("minecraft:stone"));
        assertFalse(CompanionSceneAnalyzer.isGlassBlockId("minecraft:oak_planks"));
        assertFalse(CompanionSceneAnalyzer.isGlassBlockId("minecraft:spyglass"));
        assertFalse(CompanionSceneAnalyzer.isGlassBlockId("minecraft:glass_bottle"));
        assertFalse(CompanionSceneAnalyzer.isGlassBlockId("minecraft:hourglass"));
        assertFalse(CompanionSceneAnalyzer.isGlassBlockId("minecraft:cherry_leaves"));
    }

    @Test
    void machineAndStorageClassifiersRecognizeModpackTechAndStorage() {
        // Machines across Create, XenoFlux, AE2, RS2, Mekanism, Vanilla
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("create:mechanical_press"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("create:mechanical_mixer"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("create:crushing_wheel"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("create:blaze_burner"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("xenoflux:flux_reactor_core"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("xenoflux:molecular_infuser"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("ae2:inscriber"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("ae2:molecular_assembler"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("refinedstorage:autocrafter"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("mekanism:metallurgic_infuser"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("mekanism:enrichment_chamber"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("mekanismgenerators:wind_generator"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("minecraft:blast_furnace"));
        assertTrue(CompanionSceneAnalyzer.isMachineBlockId("minecraft:furnace"));

        // Non-machines rejected
        assertFalse(CompanionSceneAnalyzer.isMachineBlockId("minecraft:stone"));
        assertFalse(CompanionSceneAnalyzer.isMachineBlockId("minecraft:glass"));
        assertFalse(CompanionSceneAnalyzer.isMachineBlockId("create:andesite_casing"));
        assertFalse(CompanionSceneAnalyzer.isMachineBlockId("mekanism:osmium_ore"));

        // Storage & terminals
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("minecraft:chest"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("minecraft:barrel"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("minecraft:blue_shulker_box"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("ae2:crafting_terminal"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("ae2:me_drive"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("refinedstorage:crafting_grid"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("create:item_vault"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("create:stock_ticker"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("sophisticatedstorage:diamond_chest"));
        assertTrue(CompanionSceneAnalyzer.isStorageBlockId("functionalstorage:oak_4"));

        // Guard against chestnut false positives
        assertFalse(CompanionSceneAnalyzer.isStorageBlockId("biomesoplenty:chestnut_leaves"));
        assertFalse(CompanionSceneAnalyzer.isStorageBlockId("biomesoplenty:chestnut_planks"));
        assertFalse(CompanionSceneAnalyzer.isStorageBlockId("minecraft:iron_chestplate"));
    }

    @Test
    void indoorAndWindowDetectionDistinguishesRoomWindowAndTreeShade() {
        // Outdoors under open sky
        assertFalse(CompanionSceneAnalyzer.classifyIndoorState(true, false, 4, 4, false));
        // Outdoors under a tree canopy with open sky nearby
        assertFalse(CompanionSceneAnalyzer.classifyIndoorState(false, true, 2, 4, false));
        // Indoors under solid roof
        assertTrue(CompanionSceneAnalyzer.classifyIndoorState(false, false, 0, 4, false));
        // Indoors looking through a window at outdoor trees/sky
        assertTrue(CompanionSceneAnalyzer.isLookingThroughWindow(5, 4, true));
        assertTrue(CompanionSceneAnalyzer.isLookingThroughWindow(1, 1, true));
        assertTrue(CompanionSceneAnalyzer.classifyIndoorState(false, false, 0, 4, true));
        // Looking at an interior glass partition with no outdoor sky/foliage beyond
        assertFalse(CompanionSceneAnalyzer.isLookingThroughWindow(6, 0, true));
    }

    @Test
    void computeFovRayDirectionMatchesCameraBasisAndSymmetry() {
        // Facing South (yaw = 0, pitch = 0): center ray is (0, 0, 1)
        Vec3 center = CompanionSceneAnalyzer.computeFovRayDirection(0.0F, 0.0F, 0.0, 0.0);
        assertEquals(0.0, center.x, 1e-6);
        assertEquals(0.0, center.y, 1e-6);
        assertEquals(1.0, center.z, 1e-6);

        // Right edge (u = +1) points toward West (-X) when facing South
        Vec3 rightEdge = CompanionSceneAnalyzer.computeFovRayDirection(0.0F, 0.0F, 1.0, 0.0);
        assertTrue(rightEdge.x < -0.5, "Right of South must point toward -X (West)");
        assertEquals(0.0, rightEdge.y, 1e-6);
        assertEquals(1.0, rightEdge.length(), 1e-6);

        // Top edge (v = +1) points upward (+Y)
        Vec3 topEdge = CompanionSceneAnalyzer.computeFovRayDirection(0.0F, 0.0F, 0.0, 1.0);
        assertTrue(topEdge.y > 0.3, "Top of FOV must point upward (+Y)");
        assertEquals(1.0, topEdge.length(), 1e-6);

        // Looking straight down (pitch = 89) must remain well-formed and normalized
        Vec3 steepDown = CompanionSceneAnalyzer.computeFovRayDirection(90.0F, 89.0F, 0.5, -0.5);
        assertEquals(1.0, steepDown.length(), 1e-6);
        assertTrue(steepDown.y < -0.5);
    }

    @Test
    void summarizeSceneItProducesTruthfulItalianWindowAndOutdoorDescriptions() {
        // 1. Indoors looking through window at cherry & lavender trees + machine + terminal + player
        JsonObject scene = new JsonObject();
        scene.addProperty("indoor", true);
        scene.addProperty("lookingThroughWindow", true);
        scene.addProperty("biome", "minecraft:cherry_grove");
        scene.addProperty("timeOfDay", "giorno");
        scene.addProperty("weather", "sereno");

        JsonObject crosshair = new JsonObject();
        crosshair.addProperty("type", "block");
        crosshair.addProperty("blockId", "minecraft:cherry_leaves");
        crosshair.addProperty("colorIt", "rosa/ciliegio");
        crosshair.addProperty("distance", 11.4);
        crosshair.addProperty("throughGlass", true);
        scene.add("crosshair", crosshair);

        JsonArray treeColors = new JsonArray();
        JsonObject c1 = new JsonObject();
        c1.addProperty("color", "rosa/ciliegio");
        c1.addProperty("direction", "davanti");
        c1.addProperty("distance", 11.4);
        c1.addProperty("throughGlass", true);
        treeColors.add(c1);
        JsonObject c2 = new JsonObject();
        c2.addProperty("color", "viola/lavanda");
        c2.addProperty("direction", "a destra");
        c2.addProperty("distance", 18.0);
        c2.addProperty("throughGlass", true);
        treeColors.add(c2);
        scene.add("treeColors", treeColors);

        JsonArray machines = new JsonArray();
        JsonObject m1 = new JsonObject();
        m1.addProperty("blockId", "create:mechanical_press");
        m1.addProperty("direction", "a sinistra");
        m1.addProperty("distance", 3.5);
        machines.add(m1);
        scene.add("visibleMachines", machines);

        JsonArray storage = new JsonArray();
        JsonObject s1 = new JsonObject();
        s1.addProperty("blockId", "ae2:crafting_terminal");
        s1.addProperty("direction", "a sinistra");
        s1.addProperty("distance", 2.8);
        storage.add(s1);
        scene.add("visibleStorage", storage);

        JsonArray entities = new JsonArray();
        JsonObject e1 = new JsonObject();
        e1.addProperty("name", "Kaira");
        e1.addProperty("direction", "davanti");
        e1.addProperty("distance", 4.2);
        entities.add(e1);
        scene.add("visibleEntities", entities);

        String summary = CompanionSceneAnalyzer.summarizeSceneIt(scene);
        assertTrue(summary.contains("al chiuso"), summary);
        assertTrue(summary.contains("attraverso una finestra"), summary);
        assertTrue(summary.contains("cherry_grove"), summary);
        assertTrue(summary.contains("rosa/ciliegio"), summary);
        assertTrue(summary.contains("viola/lavanda"), summary);
        assertTrue(summary.contains("fuori dalla finestra"), summary);
        assertTrue(summary.contains("mechanical_press"), summary);
        assertTrue(summary.contains("crafting_terminal"), summary);
        assertTrue(summary.contains("Kaira"), summary);

        // 2. Typed overload for outdoors night rain
        String outdoorSummary = CompanionSceneAnalyzer.summarizeSceneIt(
                false, false, "minecraft:plains", "notte", "pioggia",
                "cielo (grigio/nuvoloso)",
                List.of("verde scuro (a sinistra, 9m)"),
                List.of(),
                List.of(),
                List.of()
        );
        assertTrue(outdoorSummary.startsWith("Sono all'aperto"), outdoorSummary);
        assertTrue(outdoorSummary.contains("notte"), outdoorSummary);
        assertTrue(outdoorSummary.contains("pioggia"), outdoorSummary);
        assertTrue(outdoorSummary.contains("verde scuro"), outdoorSummary);
    }

    @Test
    void analyzePovSceneHandlesNullInputsGracefully() {
        JsonObject err = CompanionSceneAnalyzer.analyzePovScene(null, null, 40, 0.0F, 0.0F);
        assertFalse(err.get("ok").getAsBoolean());
        assertEquals("NO_LEVEL", err.get("code").getAsString());
    }
}
