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
    void intervalAndWarningTimingsMatch120Seconds() {
        assertEquals(2400, ServerEntityAutoCleaner.INTERVAL_TICKS);
        assertEquals(1800, ServerEntityAutoCleaner.WARN_30S_TICK);
        assertEquals(2200, ServerEntityAutoCleaner.WARN_10S_TICK);
        assertEquals(200, ServerEntityAutoCleaner.MIN_ITEM_AGE_TICKS);
        assertEquals(120, ServerEntityAutoCleaner.getSecondsUntilNextClean());
    }

    @Test
    void protectedItemIdsPreserveValuableGearAndClearJunk() {
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("minecraft:nether_star"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("minecraft:elytra"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("minecraft:purple_shulker_box"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("sophisticatedbackpacks:netherite_backpack"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("tacz:modern_kinetic_gun"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("ars_nouveau:archmage_spell_book"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("oalgocraft:singularity_core"));
        assertTrue(ServerEntityAutoCleaner.isProtectedItemId("gravestone:gravestone"));

        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:cobblestone"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:gold_nugget"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:dirt"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId("minecraft:arrow"));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId(null));
        assertFalse(ServerEntityAutoCleaner.isProtectedItemId(""));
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
}
