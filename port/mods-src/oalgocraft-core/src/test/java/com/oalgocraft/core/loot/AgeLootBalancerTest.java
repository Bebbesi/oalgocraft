package com.oalgocraft.core.loot;

import com.oalgocraft.core.loot.AgeLootBalancer.BalanceResult;
import com.oalgocraft.core.loot.AgeLootBalancer.LootEntry;
import net.minecraft.world.level.storage.loot.LootContext;
import net.minecraft.world.level.storage.loot.LootParams;
import org.junit.jupiter.api.Test;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

class AgeLootBalancerTest {

    private static final LootBalanceConfig DEFAULT = LootBalanceConfig.defaults();

    @Test
    void age1StrictFilteringStripsOverAgeItems() {
        List<LootEntry> raw = List.of(
                new LootEntry("minecraft:bread", 4, 1, false, 0),
                new LootEntry("minecraft:torch", 6, 1, false, 1),
                new LootEntry("mekanism:atomic_disassembler", 1, 10, false, 2),
                new LootEntry("tacz:modern_kinetic_gun", 1, 10, false, 3),
                new LootEntry("ae2:controller", 1, 11, false, 4),
                new LootEntry("ad_astra:rocket_tier_1", 1, 12, false, 5)
        );
        BalanceResult res = AgeLootBalancer.balanceEntries(raw, 1, 27, "minecraft:chests/simple_dungeon", DEFAULT, 42L);
        assertEquals(4, res.removedByAgeOrBan());
        assertFalse(res.kept().isEmpty());
        for (LootEntry e : res.kept()) {
            assertTrue(e.effectiveAge() <= 1, "Leaked over-age item: " + e);
        }
        for (LootEntry fb : res.fallbacks()) {
            assertTrue(fb.effectiveAge() <= 1, "Fallback over-age: " + fb);
        }
    }

    @Test
    void age5AndAge11ScalingRespectsTargetAge() {
        List<LootEntry> raw = List.of(
                new LootEntry("minecraft:bread", 4, 1, false, 0),
                new LootEntry("minecraft:iron_ingot", 4, 5, false, 1),
                new LootEntry("create:brass_ingot", 4, 8, false, 2),
                new LootEntry("ae2:fluix_crystal", 4, 11, false, 3),
                new LootEntry("draconicevolution:chaos_shard", 1, 15, false, 4)
        );
        BalanceResult age5 = AgeLootBalancer.balanceEntries(raw, 5, 27, "minecraft:chests/abandoned_mineshaft", DEFAULT, 7L);
        assertEquals(3, age5.removedByAgeOrBan());
        assertTrue(age5.kept().stream().allMatch(e -> e.effectiveAge() <= 5));

        BalanceResult age11 = AgeLootBalancer.balanceEntries(raw, 11, 27, "minecraft:chests/abandoned_mineshaft", DEFAULT, 7L);
        assertEquals(1, age11.removedByAgeOrBan());
        assertTrue(age11.kept().stream().allMatch(e -> e.effectiveAge() <= 11));
        assertTrue(age11.kept().stream().anyMatch(e -> e.itemId().equals("ae2:fluix_crystal")));
    }

    @Test
    void twentySevenStackOverflowTrimmedToAtMost7AndMax2PerMod() {
        List<LootEntry> raw = new ArrayList<>();
        int idx = 0;
        for (int i = 0; i < 10; i++) {
            raw.add(new LootEntry("minecraft:item_" + i, 32, 1, false, idx++));
        }
        for (int i = 0; i < 8; i++) {
            raw.add(new LootEntry("mod_alpha:item_" + i, 20, 1, false, idx++));
        }
        for (int i = 0; i < 9; i++) {
            raw.add(new LootEntry("mod_beta:item_" + i, 12, 1, false, idx++));
        }
        BalanceResult res = AgeLootBalancer.balanceEntries(raw, 1, 27, "minecraft:chests/desert_pyramid", DEFAULT, 12345L);
        assertTrue(res.kept().size() >= 4 && res.kept().size() <= 7, "Expected 4..7 stacks, got " + res.kept().size());
        assertTrue(res.trimmedByVolume() >= 20);

        Map<String, Integer> perMod = new HashMap<>();
        for (LootEntry e : res.kept()) {
            assertTrue(e.count() <= DEFAULT.maxStackCount(), "Stack count exceeded cap: " + e);
            if (!"minecraft".equals(e.namespace())) {
                perMod.merge(e.namespace(), 1, Integer::sum);
            }
        }
        for (Map.Entry<String, Integer> m : perMod.entrySet()) {
            assertTrue(m.getValue() <= 2, "Mod " + m.getKey() + " exceeded max 2 stacks: " + m.getValue());
        }
    }

    @Test
    void containerSizeScalingFor9And54Slots() {
        int[] r9 = DEFAULT.targetRangeForContainer(9);
        assertEquals(2, r9[0]);
        assertEquals(3, r9[1]);

        int[] r27 = DEFAULT.targetRangeForContainer(27);
        assertEquals(4, r27[0]);
        assertEquals(7, r27[1]);

        int[] r54 = DEFAULT.targetRangeForContainer(54);
        assertEquals(6, r54[0]);
        assertEquals(11, r54[1]);
    }

    @Test
    void nonEmptyAgeFallbackTriggersWhenAllItemsStrippedByAgeGate() {
        List<LootEntry> raw = List.of(
                new LootEntry("mekanism:alloy_atomic", 4, 10, false, 0),
                new LootEntry("ae2:cell_component_256k", 1, 11, false, 1),
                new LootEntry("powah:reactor_nitro", 1, 12, false, 2)
        );
        BalanceResult res = AgeLootBalancer.balanceEntries(raw, 1, 27, "minecraft:chests/end_city_treasure", DEFAULT, 99L);
        assertEquals(3, res.removedByAgeOrBan());
        assertTrue(res.kept().isEmpty());
        assertTrue(res.fallbacks().size() >= 2 && res.fallbacks().size() <= 4,
                "Expected 2..4 Age 1 fallback stacks, got " + res.fallbacks().size());

        // Originally empty chest stays empty (never injects fallbacks into empty chests)
        BalanceResult emptyRes = AgeLootBalancer.balanceEntries(List.of(), 1, 27, "minecraft:chests/simple_dungeon", DEFAULT, 99L);
        assertTrue(emptyRes.kept().isEmpty());
        assertTrue(emptyRes.fallbacks().isEmpty());
    }

    @Test
    void bannedRelicsAndGuideBooksAlwaysStripped() {
        List<LootEntry> raw = List.of(
                new LootEntry("oalgocraft:relic_age_01", 1, 1, false, 0),
                new LootEntry("oalgocraft:attunement_nether", 1, 1, false, 1),
                new LootEntry("oalgocraft:singularity_catalyst", 1, 1, false, 2),
                new LootEntry("patchouli:guide_book", 1, 1, false, 3),
                new LootEntry("minecraft:command_block", 1, 1, false, 4),
                new LootEntry("minecraft:bread", 3, 1, false, 5),
                new LootEntry("minecraft:torch", 4, 1, false, 6)
        );
        BalanceResult res = AgeLootBalancer.balanceEntries(raw, 16, 27, "minecraft:chests/stronghold_corridor", DEFAULT, 55L);
        assertEquals(5, res.removedByAgeOrBan());
        assertEquals(2, res.kept().size());
        assertTrue(res.kept().stream().noneMatch(e -> DEFAULT.isBanned(e.itemId())));
    }

    @Test
    void exemptTableAndNullPlayerFallback() {
        List<LootEntry> raw = List.of(
                new LootEntry("oalgocraft:relic_age_01", 1, 1, false, 0),
                new LootEntry("mekanism:alloy_atomic", 4, 10, false, 1)
        );
        BalanceResult exempt = AgeLootBalancer.balanceEntries(raw, 1, 27, "oalgocraft:chests/age_reward", DEFAULT, 1L);
        assertEquals(2, exempt.kept().size());
        assertEquals(0, exempt.removedByAgeOrBan());

        assertEquals(1, AgeLootBalancer.resolveTargetAge((LootParams) null));
        assertEquals(1, AgeLootBalancer.resolveTargetAge((LootContext) null));
    }

    @Test
    void deterministicSameSeedAndRepoConfigParsesAll16Ages() throws Exception {
        Path cfgPath = null;
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++, cursor = cursor.getParent()) {
            Path candidate = cursor.resolve("config").resolve("oalgocraft").resolve("loot_balance.json");
            if (Files.isRegularFile(candidate)) {
                cfgPath = candidate;
                break;
            }
        }
        assertNotNull(cfgPath, "Missing repo config/oalgocraft/loot_balance.json above " + Path.of("").toAbsolutePath());
        LootBalanceConfig parsed = LootBalanceConfig.parse(Files.readString(cfgPath, StandardCharsets.UTF_8));
        assertTrue(parsed.enabled());
        assertTrue(parsed.strictAgeGate());
        for (int age = 1; age <= 16; age++) {
            assertFalse(parsed.fallbackPoolForAge(age).isEmpty(), "Missing fallback pool for age_" + age);
        }

        List<LootEntry> raw = new ArrayList<>();
        for (int i = 0; i < 15; i++) {
            raw.add(new LootEntry((i % 2 == 0 ? "minecraft:item_" : "create:item_") + i, 10, 1, false, i));
        }
        BalanceResult r1 = AgeLootBalancer.balanceEntries(raw, 1, 27, "minecraft:chests/village_weaponsmith", parsed, 777L);
        BalanceResult r2 = AgeLootBalancer.balanceEntries(raw, 1, 27, "minecraft:chests/village_weaponsmith", parsed, 777L);
        assertEquals(r1, r2);
    }

    @Test
    void directGuardTargetsOnlyChestsArchaeologyAndVaults() {
        assertTrue(AgeLootBalancer.isDirectGuardedTable("minecraft:archaeology/desert_pyramid"));
        assertTrue(AgeLootBalancer.isDirectGuardedTable("minecraft:chests/trial_chambers/reward"));
        assertTrue(AgeLootBalancer.isDirectGuardedTable("minecraft:gameplay/vault"));
        assertTrue(AgeLootBalancer.isDirectGuardedTable("repurposed_structures:chests/villages/badlands"));
        assertFalse(AgeLootBalancer.isDirectGuardedTable("minecraft:blocks/diamond_ore"));
        assertFalse(AgeLootBalancer.isDirectGuardedTable("minecraft:entities/zombie"));
        assertFalse(AgeLootBalancer.isDirectGuardedTable("minecraft:gameplay/fishing"));
        assertFalse(AgeLootBalancer.isDirectGuardedTable("minecraft:pots/decorated_pot"));
    }

    @Test
    void selectFallbackEntryWrapsPastInvalidEntriesWithoutReturningEmpty() {
        List<LootBalanceConfig.FallbackEntry> pool = List.of(
                new LootBalanceConfig.FallbackEntry("minecraft:bread", 1, 2),
                new LootBalanceConfig.FallbackEntry("missingmod:gone", 1, 1),
                new LootBalanceConfig.FallbackEntry("create:over_age", 1, 1)
        );
        // Starting at index 1 (missingmod:gone) skips index 1 and 2, wrapping to index 0 (minecraft:bread).
        String picked = AgeLootBalancer.selectFallbackEntry(
                pool, 1, fb -> "minecraft:bread".equals(fb.itemId()) ? fb.itemId() : null);
        assertEquals("minecraft:bread", picked);

        // Handles negative startIndex and all-rejected pools cleanly.
        assertEquals("minecraft:bread", AgeLootBalancer.selectFallbackEntry(
                pool, -2, fb -> "minecraft:bread".equals(fb.itemId()) ? fb.itemId() : null));
        assertNull(AgeLootBalancer.selectFallbackEntry(pool, 0, fb -> null));
        assertNull(AgeLootBalancer.selectFallbackEntry(List.of(), 0, LootBalanceConfig.FallbackEntry::itemId));
    }

    @Test
    void zeroModdedRatioClampedFallbacksDirectBypassAndMalformedConfigAreHandledSafely() {
        // 1. maxModdedStackRatio == 0.0 must strictly select 0 modded stacks when vanilla items exist.
        LootBalanceConfig zeroModded = new LootBalanceConfig(
                true, true, 7, 2, 2, 0.0, 1.0, 16,
                List.of(), List.of(), Map.of());
        List<LootEntry> mixed = List.of(
                new LootEntry("minecraft:bread", 2, 1, false, 0),
                new LootEntry("create:andesite_alloy", 4, 1, false, 1),
                new LootEntry("mekanism:ingot_osmium", 4, 1, false, 2)
        );
        BalanceResult zeroModRes = AgeLootBalancer.balanceEntries(
                mixed, 1, 27, "minecraft:chests/simple_dungeon", zeroModded, 11L);
        assertEquals(1, zeroModRes.kept().size());
        assertEquals("minecraft:bread", zeroModRes.kept().getFirst().itemId());

        // 2. Fallback stack count clamping prevents illegal over-stacked stacks.
        assertEquals(16, AgeLootBalancer.clampFallbackCount(32, 16));
        assertEquals(1, AgeLootBalancer.clampFallbackCount(5, 1));
        assertEquals(1, AgeLootBalancer.clampFallbackCount(0, 64));
        assertEquals(4, AgeLootBalancer.clampFallbackCount(4, 64));

        // 3. Direct bypass ThreadLocal resets cleanly across nested and outer calls.
        assertFalse(AgeLootBalancer.isDirectBypassed());
        boolean outer = AgeLootBalancer.enterDirectBypass();
        assertFalse(outer);
        assertTrue(AgeLootBalancer.isDirectBypassed());
        boolean inner = AgeLootBalancer.enterDirectBypass();
        assertTrue(inner);
        AgeLootBalancer.exitDirectBypass(inner);
        assertTrue(AgeLootBalancer.isDirectBypassed());
        AgeLootBalancer.exitDirectBypass(outer);
        assertFalse(AgeLootBalancer.isDirectBypassed());

        // 4. Malformed fallback/banned entries are skipped without discarding valid config entries.
        LootBalanceConfig parsed = LootBalanceConfig.parse("""
                {
                  "enabled": true,
                  "banned_items": ["minecraft:bedrock", 123, {"bad": true}],
                  "exempt_tables": ["oalgocraft:", null],
                  "fallback_pools": {
                    "age_1": [
                      {"min": 1, "max": 2},
                      {"item": "", "min": 1},
                      {"item": "minecraft:bread", "min": "bad", "max": 3}
                    ]
                  }
                }
                """);
        assertTrue(parsed.isBanned("minecraft:bedrock"));
        assertTrue(parsed.isExemptTable("oalgocraft:reward"));
        assertEquals(1, parsed.fallbackPoolForAge(1).size());
        assertEquals("minecraft:bread", parsed.fallbackPoolForAge(1).getFirst().itemId());
        assertEquals(1, parsed.fallbackPoolForAge(1).getFirst().minCount());
        assertEquals(3, parsed.fallbackPoolForAge(1).getFirst().maxCount());
    }

    @Test
    void directGuardPathFastPathMatchesSingleAndMultiSlashEdgeCases() {
        assertFalse(AgeLootBalancer.isDirectGuardedPath(null));
        assertFalse(AgeLootBalancer.isDirectGuardedPath(""));
        assertFalse(AgeLootBalancer.isDirectGuardedPath("chests"));
        assertFalse(AgeLootBalancer.isDirectGuardedPath("vault"));
        assertFalse(AgeLootBalancer.isDirectGuardedPath("archaeology"));
        assertFalse(AgeLootBalancer.isDirectGuardedPath("blocks/stone"));
        assertFalse(AgeLootBalancer.isDirectGuardedPath("entities/zombie"));
        assertFalse(AgeLootBalancer.isDirectGuardedPath("gameplay/fishing"));
        assertFalse(AgeLootBalancer.isDirectGuardedPath("gameplay/hero_of_the_village/armorer_gift"));

        assertTrue(AgeLootBalancer.isDirectGuardedPath("chests/simple_dungeon"));
        assertTrue(AgeLootBalancer.isDirectGuardedPath("archaeology/trail_ruins_common"));
        assertTrue(AgeLootBalancer.isDirectGuardedPath("vault/ominous"));
        assertTrue(AgeLootBalancer.isDirectGuardedPath("gameplay/vault"));
        assertTrue(AgeLootBalancer.isDirectGuardedPath("gameplay/vault_ominous"));
        assertTrue(AgeLootBalancer.isDirectGuardedPath("mod/chests/tower"));
        assertTrue(AgeLootBalancer.isDirectGuardedPath("mod/archaeology/ruins"));
        assertTrue(AgeLootBalancer.isDirectGuardedPath("mod/vault/chamber"));
    }
}
