package com.oalgocraft.mind.companion.ai;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge.StorageCandidate;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge.StorageSourceAmount;
import com.oalgocraft.mind.companion.ai.CompanionStorageNetworkBridge.WithdrawAllocation;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Pure-Java JUnit 5 tests for {@link CompanionStorageNetworkBridge} covering query matching
 * (Italian/English aliases, #tags, wildcards, multi-word), double-chest deduplication keys,
 * backend ranking, withdrawal allocation planning, and null-safety of server API methods.
 */
class CompanionStorageBridgeTest {

    @Test
    void matchesStorageQuerySupportsExactPathSubstringAndWildcards() {
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:iron_ingot", "Iron Ingot", ""));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:iron_ingot", "Iron Ingot", "*"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:iron_ingot", "Iron Ingot", "all"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:iron_ingot", "Iron Ingot", "tutto"));

        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:iron_ingot", "Iron Ingot", "minecraft:iron_ingot"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:iron_ingot", "Iron Ingot", "iron_ingot"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:oak_planks", "Oak Planks", "oak planks"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("create:brass_ingot", "Brass Ingot", "brass"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:oak_planks", "Oak Planks", "diamond"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("", "Empty", "iron"));
    }

    @Test
    void matchesStorageQuerySupportsItalianAndEnglishAliases() {
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:iron_ingot", "Iron Ingot", "ferro"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:raw_iron", "Raw Iron", "ferro"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:oak_log", "Oak Log", "legno"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:spruce_planks", "Spruce Planks", "assi"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:stick", "Stick", "bastoni"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:cobblestone", "Cobblestone", "pietra"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:charcoal", "Charcoal", "carbone"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:diamond", "Diamond", "diamanti"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:gold_ingot", "Gold Ingot", "oro"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:copper_ingot", "Copper Ingot", "rame"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:torch", "Torch", "torce"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:bread", "Bread", "cibo"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:arrow", "Arrow", "frecce"));

        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:diamond", "Diamond", "ferro"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery("minecraft:cobblestone", "Cobblestone", "diamanti"));
    }

    @Test
    void matchesStorageQuerySupportsItemTagsExplicitAndHeuristic() {
        Set<String> customTags = Set.of("c:ingots/steel", "c:ingots", "oalgocraft:metals");
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "mekanism:ingot_steel", "Steel Ingot", customTags, "#c:ingots/steel"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "mekanism:ingot_steel", "Steel Ingot", customTags, "#ingots"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "mekanism:ingot_steel", "Steel Ingot", customTags, "#oalgocraft:metals"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery(
                "mekanism:ingot_steel", "Steel Ingot", customTags, "#minecraft:planks"));

        // Heuristic fallback when tag set is null/empty
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "minecraft:birch_planks", "Birch Planks", null, "#minecraft:planks"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "latexcraft:latex_tree_log", "Latex Log", null, "#minecraft:logs"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "minecraft:white_wool", "White Wool", null, "#minecraft:wool"));
        assertTrue(CompanionStorageNetworkBridge.matchesStorageQuery(
                "minecraft:coal", "Coal", null, "#minecraft:coals"));
        assertFalse(CompanionStorageNetworkBridge.matchesStorageQuery(
                "minecraft:diamond", "Diamond", null, "#minecraft:planks"));
    }

    @Test
    void canonicalDoubleChestKeyDeduplicatesBothHalvesSymmetrically() {
        BlockPos left = new BlockPos(10, 64, 20);
        BlockPos right = new BlockPos(11, 64, 20);
        BlockPos unrelated = new BlockPos(12, 64, 20);

        long keyLR = CompanionStorageNetworkBridge.canonicalDoubleChestKey(left, right);
        long keyRL = CompanionStorageNetworkBridge.canonicalDoubleChestKey(right, left);
        long keyOther = CompanionStorageNetworkBridge.canonicalDoubleChestKey(right, unrelated);

        assertEquals(keyLR, keyRL, "Both halves of a double chest MUST map to the identical canonical key");
        assertNotEquals(keyLR, keyOther, "Distinct double chests MUST map to distinct keys");
    }

    @Test
    void rankStorageBackendsPrefersPreferredPosThenTerminalsThenMatchingChestsThenDistance() {
        BlockPos preferred = new BlockPos(50, 64, 50);

        StorageCandidate farVanilla = new StorageCandidate(
                50, 64, 50, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER, 15.0, false, false, true, 16);
        StorageCandidate nearChestEmpty = new StorageCandidate(
                1, 64, 1, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER, 2.0, false, false, true, 0);
        StorageCandidate midChestMatching = new StorageCandidate(
                4, 64, 4, CompanionStorageNetworkBridge.BACKEND_DOUBLE_CHEST, 5.0, false, true, true, 32);
        StorageCandidate rs2Terminal = new StorageCandidate(
                8, 64, 8, CompanionStorageNetworkBridge.BACKEND_RS2, 9.0, true, false, true, 128);
        StorageCandidate ae2Terminal = new StorageCandidate(
                10, 64, 10, CompanionStorageNetworkBridge.BACKEND_AE2, 11.0, true, false, true, 512);
        StorageCandidate ssnTerminal = new StorageCandidate(
                6, 64, 6, CompanionStorageNetworkBridge.BACKEND_SSN, 7.0, true, false, true, 64);

        List<StorageCandidate> all = List.of(
                farVanilla, nearChestEmpty, midChestMatching, rs2Terminal, ae2Terminal, ssnTerminal);

        // 1. With preferredPosOpt -> preferredPosOpt is #1, then AE2 > RS2 > SSN > matching double chest > vanilla chest
        List<StorageCandidate> withPref = CompanionStorageNetworkBridge.rankStorageBackends(all, true, true, preferred);
        assertEquals(preferred, withPref.get(0).toBlockPos());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_AE2, withPref.get(1).backend());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_RS2, withPref.get(2).backend());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_SSN, withPref.get(3).backend());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_DOUBLE_CHEST, withPref.get(4).backend());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER, withPref.get(5).backend());

        // 2. Without preferredPosOpt, among containers only -> matching chest beats closer non-matching chest
        List<StorageCandidate> containersOnly = List.of(nearChestEmpty, midChestMatching, farVanilla);
        List<StorageCandidate> rankedContainers = CompanionStorageNetworkBridge.rankStorageBackends(
                containersOnly, false, true, null);
        assertEquals(midChestMatching.toBlockPos(), rankedContainers.get(0).toBlockPos());
        assertEquals(nearChestEmpty.toBlockPos(), rankedContainers.get(1).toBlockPos());
        assertEquals(farVanilla.toBlockPos(), rankedContainers.get(2).toBlockPos());
    }

    @Test
    void planWithdrawAllocationsGreedilySplitsAcrossSourcesWithoutOverdrawing() {
        List<StorageSourceAmount> sources = List.of(
                new StorageSourceAmount(0, 64, 0, CompanionStorageNetworkBridge.BACKEND_AE2, 20),
                new StorageSourceAmount(2, 64, 0, CompanionStorageNetworkBridge.BACKEND_DOUBLE_CHEST, 0),
                new StorageSourceAmount(4, 64, 0, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER, 35),
                new StorageSourceAmount(6, 64, 0, CompanionStorageNetworkBridge.BACKEND_NEOFORGE_CAPABILITY, 50)
        );

        List<WithdrawAllocation> plan = CompanionStorageNetworkBridge.planWithdrawAllocations(sources, 50);
        assertEquals(2, plan.size());
        assertEquals(20, plan.get(0).take());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_AE2, plan.get(0).backend());
        assertEquals(30, plan.get(1).take());
        assertEquals(CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER, plan.get(1).backend());

        // Requesting more than total available returns all positive sources capped at their stock
        List<WithdrawAllocation> capped = CompanionStorageNetworkBridge.planWithdrawAllocations(sources, 500);
        assertEquals(3, capped.size());
        int sum = capped.stream().mapToInt(WithdrawAllocation::take).sum();
        assertEquals(105, sum);

        // Edge cases
        assertTrue(CompanionStorageNetworkBridge.planWithdrawAllocations(sources, 0).isEmpty());
        assertTrue(CompanionStorageNetworkBridge.planWithdrawAllocations(List.of(), 10).isEmpty());
    }

    @Test
    void normalizeItemIdAndTerminalBackendClassificationWorkCorrectly() {
        assertEquals("minecraft:oak_planks", CompanionStorageNetworkBridge.normalizeItemId("oak_planks"));
        assertEquals("create:andesite_alloy", CompanionStorageNetworkBridge.normalizeItemId(" Create:Andesite_Alloy "));
        assertEquals("#minecraft:logs", CompanionStorageNetworkBridge.normalizeItemId("#Minecraft:Logs"));
        assertEquals("", CompanionStorageNetworkBridge.normalizeItemId("  "));

        assertTrue(CompanionStorageNetworkBridge.isTerminalBackend(CompanionStorageNetworkBridge.BACKEND_AE2));
        assertTrue(CompanionStorageNetworkBridge.isTerminalBackend(CompanionStorageNetworkBridge.BACKEND_RS2));
        assertTrue(CompanionStorageNetworkBridge.isTerminalBackend(CompanionStorageNetworkBridge.BACKEND_SSN));
        assertFalse(CompanionStorageNetworkBridge.isTerminalBackend(CompanionStorageNetworkBridge.BACKEND_DOUBLE_CHEST));
        assertFalse(CompanionStorageNetworkBridge.isTerminalBackend(CompanionStorageNetworkBridge.BACKEND_NEOFORGE_CAPABILITY));
    }

    @Test
    void serverApiMethodsHandleNullInputsSafelyWithoutCrashing() {
        JsonObject scanErr = CompanionStorageNetworkBridge.scanNearbyStorage(null, null, 16, "", 16, 32);
        assertFalse(scanErr.get("ok").getAsBoolean());

        JsonObject searchErr = CompanionStorageNetworkBridge.searchStorage(null, null, 16, "iron", 10);
        assertFalse(searchErr.get("ok").getAsBoolean());

        Map<String, Integer> emptyStock = CompanionStorageNetworkBridge.getCombinedStockMap(null, 16);
        assertTrue(emptyStock.isEmpty());

        Set<String> emptyCraftables = CompanionStorageNetworkBridge.getAutocraftableItems(null, null, 16);
        assertTrue(emptyCraftables.isEmpty());

        JsonObject withdrawErr = CompanionStorageNetworkBridge.withdrawFromPos(null, BlockPos.ZERO, "iron", 10);
        assertFalse(withdrawErr.get("ok").getAsBoolean());

        JsonObject depositErr = CompanionStorageNetworkBridge.depositToPos(null, BlockPos.ZERO, "");
        assertFalse(depositErr.get("ok").getAsBoolean());

        JsonObject nearWithdrawErr = CompanionStorageNetworkBridge.withdrawFromNearbyStorage(null, "iron", 10, 16, null);
        assertFalse(nearWithdrawErr.get("ok").getAsBoolean());

        JsonObject nearDepositErr = CompanionStorageNetworkBridge.depositToNearbyStorage(null, "", 16, null);
        assertFalse(nearDepositErr.get("ok").getAsBoolean());

        JsonObject autocraftErr = CompanionStorageNetworkBridge.requestTerminalAutocraft(null, "iron_ingot", 4, 16, null);
        assertFalse(autocraftErr.get("ok").getAsBoolean());
    }

    @Test
    void shouldDepositOffhandProtectsShieldOnBlankOrWildcardAndAllowsExplicitMatch() {
        // Blank or wildcard filter MUST keep offhand shield/totem untouched
        assertFalse(CompanionStorageNetworkBridge.shouldDepositOffhand("", "minecraft:shield", "Shield", Set.of()));
        assertFalse(CompanionStorageNetworkBridge.shouldDepositOffhand("   ", "minecraft:totem_of_undying", "Totem of Undying", Set.of()));
        assertFalse(CompanionStorageNetworkBridge.shouldDepositOffhand("*", "minecraft:shield", "Shield", Set.of()));
        assertFalse(CompanionStorageNetworkBridge.shouldDepositOffhand("all", "minecraft:shield", "Shield", Set.of()));
        assertFalse(CompanionStorageNetworkBridge.shouldDepositOffhand("tutto", "minecraft:shield", "Shield", Set.of()));

        // Explicit non-wildcard filter deposits matching offhand item (e.g. dripping_latex_stalactite)
        assertTrue(CompanionStorageNetworkBridge.shouldDepositOffhand(
                "dripping_latex_stalactite", "latexcraft:dripping_latex_stalactite", "Dripping Latex Stalactite", Set.of()));
        assertTrue(CompanionStorageNetworkBridge.shouldDepositOffhand(
                "stalactite", "latexcraft:dripping_latex_stalactite", "Dripping Latex Stalactite", Set.of()));
        assertFalse(CompanionStorageNetworkBridge.shouldDepositOffhand(
                "dripping_latex_stalactite", "minecraft:shield", "Shield", Set.of()));
    }

    @Test
    void rankStorageBackendsSkipsFullContainersInFavorOfContainersWithSpace() {
        StorageCandidate fullCloseMatching = new StorageCandidate(
                1, 64, 1, CompanionStorageNetworkBridge.BACKEND_DOUBLE_CHEST, 1.5, false, true, false, 64);
        StorageCandidate openFartherChest = new StorageCandidate(
                5, 64, 5, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER, 6.0, false, false, true, 0);
        StorageCandidate openMatchingChest = new StorageCandidate(
                7, 64, 7, CompanionStorageNetworkBridge.BACKEND_VANILLA_CONTAINER, 8.0, false, true, true, 12);

        List<StorageCandidate> ranked = CompanionStorageNetworkBridge.rankStorageBackends(
                List.of(fullCloseMatching, openFartherChest, openMatchingChest), true, true, null);

        assertEquals(openMatchingChest.toBlockPos(), ranked.get(0).toBlockPos());
        assertEquals(openFartherChest.toBlockPos(), ranked.get(1).toBlockPos());
        assertEquals(fullCloseMatching.toBlockPos(), ranked.get(2).toBlockPos());
    }
}
