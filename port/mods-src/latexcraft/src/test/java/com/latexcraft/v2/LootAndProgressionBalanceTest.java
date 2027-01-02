package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import java.util.zip.GZIPInputStream;
import net.minecraft.world.item.Item;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Wave v1.0.62 Track N full-mod loot table, structure chest coverage, Age 9+ Boss Mega-Dungeon
 * reward progression, and 10-biome mob spawn ecology QA balance audit.
 *
 * <p>Dynamically scans every live JSON under {@code data/latexcraft/loot_table/},
 * {@code data/latexcraft/worldgen/biome/}, and {@code data/latexcraft/structure/} so all
 * invariants hold both at 64/64 structures / 25 mobs and after future Wave v1.0.62 Track K/M
 * wildlife and structure merges.
 */
final class LootAndProgressionBalanceTest {

    private static final String MOD_PREFIX = "latexcraft:";

    private static final Set<String> ALL_FIVE_BOSSES = Set.of(
            "latex_leviathan",
            "abyssal_tentacle_sovereign",
            "cavern_brood_mother",
            "chrome_architect_warden",
            "crimson_seraph_hydra"
    );

    private static final Map<String, String> BOSS_SIGNATURE_DROPS = Map.of(
            "latex_leviathan", "latexcraft:latex_tree_seeds",
            "abyssal_tentacle_sovereign", "latexcraft:sovereign_abyssal_crown",
            "cavern_brood_mother", "latexcraft:broodmother_crystal_heart",
            "chrome_architect_warden", "latexcraft:architect_prime_core",
            "crimson_seraph_hydra", "latexcraft:crimson_seraph_halo"
    );

    private static final List<String> APEX_BOSS_DUNGEON_CHEST_TABLES = List.of(
            "chests/mega_sunken_sovereign_basilica/treasury.json",
            "chests/mega_abyssal_brood_hive_crypt.json",
            "chests/mega/mega_prime_containment_nexus.json",
            "chests/mega_crimson_seraph_sanctuary_reliquary.json",
            "chests/mega_grand_latex_refinery_complex_vault.json",
            "chests/mega_abyssal_labyrinth_vault/treasury.json",
            "chests/leviathan_citadel_loot.json"
    );

    private static final Set<String> AGE9_VANILLA_ENDGAME_ANCHORS = Set.of(
            "minecraft:diamond",
            "minecraft:netherite_scrap",
            "minecraft:golden_apple",
            "minecraft:enchanted_golden_apple"
    );

    private static final Set<String> AGE9_HIGH_TIER_GEAR_AND_RELICS = Set.of(
            "latexcraft:cult_goo_glaive",
            "latexcraft:rubber_rope_launcher",
            "latexcraft:rubber_steel_blade",
            "latexcraft:rubber_steel_maul",
            "latexcraft:rubber_steel_chestplate",
            "latexcraft:rubber_steel_helmet",
            "latexcraft:tactical_gas_mask",
            "latexcraft:vulcanizer",
            "latexcraft:latex_tank_small",
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:obsidian_relic_pedestal"
    );

    private static final Set<String> LOW_TIER_MEGA_JUNK = Set.of(
            "minecraft:torch",
            "minecraft:stick",
            "minecraft:dirt",
            "minecraft:cobblestone"
    );

    private static final Set<String> BASELINE_TWENTY_NATURAL_MOBS = Set.of(
            "goo_slime_stalker",
            "latex_drone",
            "latex_cultist",
            "latex_prowler",
            "rubber_weaver",
            "goo_swooper",
            "vulcanized_juggernaut",
            "spire_sentinel",
            "abyssal_goo_hound",
            "latex_manta_ray",
            "goo_jellyfish",
            "obsidian_eel_serpent",
            "pearlescent_nautilus",
            "stalactite_lurker",
            "crystal_golem_crawler",
            "cavern_spore_stalker",
            "basalt_burrower",
            "latex_tendril_horror",
            "velvet_lasher_polyp",
            "abyssal_kraken_spawn"
    );

    private static final Set<String> FOUR_CAVE_MOBS = Set.of(
            "stalactite_lurker",
            "crystal_golem_crawler",
            "cavern_spore_stalker",
            "basalt_burrower"
    );

    private static final Set<String> FOUR_AQUATIC_MOBS = Set.of(
            "latex_manta_ray",
            "goo_jellyfish",
            "obsidian_eel_serpent",
            "pearlescent_nautilus"
    );

    private static final Set<String> AQUATIC_BIOMES = Set.of(
            "latex_basin",
            "pearlescent_latex_marsh",
            "bioluminescent_abyss_canyon"
    );

    private static final Set<String> HEAVY_OR_ELITE_THROTTLED_MOBS = Set.of(
            "goo_swooper",
            "vulcanized_juggernaut",
            "spire_sentinel",
            "abyssal_goo_hound",
            "latex_cultist",
            "obsidian_eel_serpent",
            "crystal_golem_crawler",
            "basalt_burrower",
            "latex_tendril_horror",
            "velvet_lasher_polyp",
            "abyssal_kraken_spawn"
    );

    private static Path dataRoot;
    private static Path lootTableRoot;
    private static Path biomeRoot;
    private static Set<String> validLatexItems;
    private static Set<String> validLatexEntities;
    private static Set<String> validVanillaItems;

    @BeforeAll
    static void loadModuleMetadata() throws IOException, ClassNotFoundException {
        Path modRoot = findModuleRoot();
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");
        lootTableRoot = dataRoot.resolve("loot_table");
        biomeRoot = dataRoot.resolve("worldgen/biome");
        Path itemsDir = modRoot.resolve("src/main/resources/assets/latexcraft/items");

        assertTrue(Files.isDirectory(lootTableRoot), "Missing loot_table dir: " + lootTableRoot);
        assertTrue(Files.isDirectory(biomeRoot), "Missing worldgen/biome dir: " + biomeRoot);
        assertTrue(Files.isDirectory(itemsDir), "Missing assets/latexcraft/items dir: " + itemsDir);

        Set<String> items = new HashSet<>();
        try (Stream<Path> s = Files.list(itemsDir)) {
            s.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                items.add(MOD_PREFIX + fn.substring(0, fn.length() - 5));
            });
        }
        assertTrue(items.size() >= 250, "Expected >=250 registered latexcraft item defs, got " + items.size());
        validLatexItems = Set.copyOf(items);

        Set<String> entities = new HashSet<>(ModIdsV2.ENTITY_IDS);
        entities.addAll(com.latexcraft.v3.V3TestRegistrySupport.allV3EntityIds());
        try (Stream<Path> s = Files.list(lootTableRoot.resolve("entities"))) {
            s.filter(p -> p.toString().endsWith(".json")).forEach(p -> {
                String fn = p.getFileName().toString();
                entities.add(fn.substring(0, fn.length() - 5));
            });
        }
        assertTrue(entities.size() >= 25, "Expected >=25 registered latexcraft entities, got " + entities.size());
        validLatexEntities = Set.copyOf(entities);

        // Reflect on compiled MC 26.4 Items without triggering static bootstrap
        Class<?> itemsClass = Class.forName(
                "net.minecraft.world.item.Items",
                false,
                LootAndProgressionBalanceTest.class.getClassLoader()
        );
        Set<String> vanilla = new HashSet<>();
        for (Field f : itemsClass.getDeclaredFields()) {
            int mods = f.getModifiers();
            if (Modifier.isPublic(mods)
                    && Modifier.isStatic(mods)
                    && Modifier.isFinal(mods)
                    && Item.class.isAssignableFrom(f.getType())) {
                vanilla.add("minecraft:" + f.getName().toLowerCase(Locale.ROOT));
            }
        }
        assertTrue(vanilla.size() >= 1000, "Expected >=1000 MC 26.4 vanilla Items, got " + vanilla.size());
        validVanillaItems = Set.copyOf(vanilla);
    }

    // -------------------------------------------------------------------------
    // 1. All Loot Tables: MC 26.4 Schema, Zero Dups, Zero Seeds, 100% Valid IDs
    // -------------------------------------------------------------------------

    @Test
    void allLootTablesHaveValidMc264SchemaZeroDuplicatesZeroSeedLeaksAndValidItemIds() throws IOException {
        List<Path> allTables;
        try (Stream<Path> walk = Files.walk(lootTableRoot)) {
            allTables = walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".json"))
                    .sorted()
                    .toList();
        }
        assertTrue(allTables.size() >= 282, "Expected >=282 loot tables, found " + allTables.size());

        int chestCount = 0;
        int entityCount = 0;
        int blockCount = 0;
        Set<String> chestSequences = new HashSet<>();

        for (Path tablePath : allTables) {
            String rel = lootTableRoot.relativize(tablePath).toString().replace('\\', '/');
            String raw = readUtf8NoBom(tablePath);

            assertFalse(raw.contains("\"functions\"") || raw.contains("\"function\""),
                    rel + ": legacy 'functions'/'function' forbidden in MC 26.4 loot tables");
            assertFalse(raw.contains("\"conditions\""),
                    rel + ": legacy 'conditions' plural forbidden in MC 26.4 loot tables");

            JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
            String type = root.get("type").getAsString();
            boolean isChest = rel.startsWith("chests/");
            boolean isEntity = rel.startsWith("entities/");
            boolean isBlock = rel.startsWith("blocks/");

            if (isChest) {
                chestCount++;
                assertEquals("minecraft:chest", type, rel + ": chest loot table must have type minecraft:chest");
                String expectedSeq = MOD_PREFIX + rel.substring(0, rel.length() - 5);
                assertTrue(root.has("random_sequence"), rel + ": chest loot table missing random_sequence");
                assertEquals(expectedSeq, root.get("random_sequence").getAsString(),
                        rel + ": random_sequence must match path");
                assertTrue(chestSequences.add(expectedSeq), "Duplicate chest random_sequence: " + expectedSeq);
            } else if (isEntity) {
                entityCount++;
                assertEquals("minecraft:entity", type, rel + ": entity loot table must have type minecraft:entity");
            } else if (isBlock) {
                blockCount++;
                assertEquals("minecraft:block", type, rel + ": block loot table must have type minecraft:block");
            }

            JsonArray pools = root.getAsJsonArray("pools");
            assertNotNull(pools, rel + ": missing pools array");
            if (isChest) {
                assertTrue(pools.size() >= 2, rel + ": chest loot table must have >=2 pools");
            }

            Set<String> seenAcrossChestPools = new HashSet<>();
            for (int pi = 0; pi < pools.size(); pi++) {
                JsonObject pool = pools.get(pi).getAsJsonObject();
                int[] rollBounds = parseIntRange(rel + " pool#" + pi + " rolls", pool.get("rolls"));
                assertTrue(rollBounds[0] >= 0 && rollBounds[1] >= 1 && rollBounds[0] <= rollBounds[1],
                        rel + " pool#" + pi + ": invalid rolls [" + rollBounds[0] + ".." + rollBounds[1] + "]");

                JsonArray entries = pool.getAsJsonArray("entries");
                assertNotNull(entries, rel + " pool#" + pi + ": missing entries");
                assertFalse(entries.isEmpty(), rel + " pool#" + pi + ": empty entries");

                Set<String> seenInPool = new HashSet<>();
                for (int ei = 0; ei < entries.size(); ei++) {
                    JsonObject entry = entries.get(ei).getAsJsonObject();
                    validateLootEntry(rel, pi, ei, isChest, entry, seenInPool, seenAcrossChestPools);
                }
            }
        }

        assertTrue(chestCount >= 73, "Expected >=73 chest loot tables, found " + chestCount);
        assertTrue(entityCount >= 25, "Expected >=25 entity loot tables, found " + entityCount);
        assertTrue(blockCount >= 184, "Expected >=184 block loot tables, found " + blockCount);
    }

    // -------------------------------------------------------------------------
    // 2. All 64+ Structures: Every Structure Has Chests, 0 Broken NBT Refs
    // -------------------------------------------------------------------------

    @Test
    void allStructuresAndNbtsHaveValidChestLootTablesValidSpawnersAndZeroOrphans() throws IOException {
        Set<String> existingChestTables = new HashSet<>();
        try (Stream<Path> walk = Files.walk(lootTableRoot.resolve("chests"))) {
            walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".json"))
                    .forEach(p -> {
                        String rel = lootTableRoot.relativize(p).toString().replace('\\', '/');
                        existingChestTables.add(MOD_PREFIX + rel.substring(0, rel.length() - 5));
                    });
        }

        Map<String, List<String>> poolLocations = new HashMap<>();
        Path poolDir = dataRoot.resolve("worldgen/template_pool");
        try (Stream<Path> walk = Files.walk(poolDir)) {
            for (Path pp : walk.filter(Files::isRegularFile).filter(p -> p.toString().endsWith(".json")).toList()) {
                String rel = poolDir.relativize(pp).toString().replace('\\', '/');
                String poolId = MOD_PREFIX + rel.substring(0, rel.length() - 5);
                JsonObject obj = JsonParser.parseString(readUtf8NoBom(pp)).getAsJsonObject();
                List<String> locs = new ArrayList<>();
                for (JsonElement el : obj.getAsJsonArray("elements")) {
                    JsonObject elem = el.getAsJsonObject().getAsJsonObject("element");
                    if (elem != null && elem.has("location")) {
                        locs.add(elem.get("location").getAsString());
                    }
                }
                poolLocations.put(poolId, locs);
            }
        }

        Path nbtDir = dataRoot.resolve("structure");
        Map<String, NbtLootSummary> nbtSummaries = new HashMap<>();
        Set<String> allReferencedChestTables = new HashSet<>();

        try (Stream<Path> walk = Files.walk(nbtDir)) {
            for (Path np : walk.filter(Files::isRegularFile).filter(p -> p.toString().endsWith(".nbt")).toList()) {
                String rel = nbtDir.relativize(np).toString().replace('\\', '/');
                String nbtId = MOD_PREFIX + rel.substring(0, rel.length() - 4);
                NbtLootSummary summary = inspectNbtForLootAndSpawners(np);
                nbtSummaries.put(nbtId, summary);

                for (String lt : summary.chestLootTables) {
                    if (lt.startsWith(MOD_PREFIX)) {
                        assertTrue(existingChestTables.contains(lt),
                                rel + ": chest references missing loot table " + lt);
                        allReferencedChestTables.add(lt);
                    }
                }
                for (String spawnerEntity : summary.spawnerEntities) {
                    if (spawnerEntity.startsWith(MOD_PREFIX)) {
                        String shortId = spawnerEntity.substring(MOD_PREFIX.length());
                        assertTrue(validLatexEntities.contains(shortId),
                                rel + ": spawner references unknown entity " + spawnerEntity);
                        assertFalse(ALL_FIVE_BOSSES.contains(shortId)
                                        || com.latexcraft.v3.V3TestRegistrySupport.allV3BossEntityIds().contains(shortId),
                                rel + ": mob spawner must NEVER spawn boss " + spawnerEntity);
                    }
                }
            }
        }
        assertTrue(nbtSummaries.size() >= 109, "Expected >=109 structure .nbt pieces, found " + nbtSummaries.size());

        // Every structure JSON must reach at least one chest loot table through its template pools
        Path structDir = dataRoot.resolve("worldgen/structure");
        List<Path> structFiles;
        try (Stream<Path> s = Files.list(structDir)) {
            structFiles = s.filter(p -> p.toString().endsWith(".json")).sorted().toList();
        }
        assertTrue(structFiles.size() >= 64, "Expected >=64 structures, found " + structFiles.size());

        for (Path sp : structFiles) {
            String structId = sp.getFileName().toString().replace(".json", "");
            JsonObject sobj = JsonParser.parseString(readUtf8NoBom(sp)).getAsJsonObject();
            String startPool = sobj.get("start_pool").getAsString();
            Set<String> visitedPools = new HashSet<>();
            Deque<String> queue = new ArrayDeque<>();
            queue.add(startPool);
            int chestsInStructure = 0;

            while (!queue.isEmpty()) {
                String pid = queue.removeFirst();
                if (!visitedPools.add(pid)) {
                    continue;
                }
                List<String> locs = poolLocations.getOrDefault(pid, List.of());
                for (String loc : locs) {
                    NbtLootSummary sum = nbtSummaries.get(loc);
                    if (sum != null) {
                        chestsInStructure += sum.chestLootTables.size();
                        for (String nextPool : sum.jigsawPools) {
                            if (!visitedPools.contains(nextPool)) {
                                queue.addLast(nextPool);
                            }
                        }
                    }
                }
            }
            assertTrue(chestsInStructure >= 1,
                    "Structure '" + structId + "' has 0 loot chests across its reachable Jigsaw pieces");
        }

        // Zero unreferenced orphan chest loot tables
        Set<String> orphans = new LinkedHashSet<>(existingChestTables);
        orphans.removeAll(allReferencedChestTables);
        assertTrue(orphans.isEmpty(), "Orphaned chest loot tables not referenced by any structure .nbt: " + orphans);
    }

    // -------------------------------------------------------------------------
    // 3. Boss Mega-Dungeons & Boss Citadels: Age 9+ Endgame Reward Parity
    // -------------------------------------------------------------------------

    @Test
    void allSevenBossMegaDungeonsAndCitadelsDeliverRichAge9PlusEndgameRewards() throws IOException {
        for (String rel : APEX_BOSS_DUNGEON_CHEST_TABLES) {
            Path p = lootTableRoot.resolve(rel);
            assertTrue(Files.isRegularFile(p), "Missing apex boss dungeon loot table: " + rel);
            JsonObject obj = JsonParser.parseString(readUtf8NoBom(p)).getAsJsonObject();
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, rel + ": apex boss treasury must have >=3 pools, got " + pools.size());

            int minRolls = 0;
            int maxRolls = 0;
            Set<String> allItems = new HashSet<>();
            for (int pi = 0; pi < pools.size(); pi++) {
                JsonObject pool = pools.get(pi).getAsJsonObject();
                int[] rb = parseIntRange(rel + " pool#" + pi, pool.get("rolls"));
                minRolls += rb[0];
                maxRolls += rb[1];
                for (JsonElement eEl : pool.getAsJsonArray("entries")) {
                    allItems.add(eEl.getAsJsonObject().get("name").getAsString());
                }
            }

            assertTrue(minRolls >= 5 && maxRolls >= 9,
                    rel + ": expected generous boss treasury roll budget (>=5..>=9), got " + minRolls + ".." + maxRolls);

            for (String anchor : AGE9_VANILLA_ENDGAME_ANCHORS) {
                assertTrue(allItems.contains(anchor),
                        rel + ": Age 9+ boss mega-dungeon treasury missing endgame reward " + anchor);
            }
            assertTrue(allItems.contains("latexcraft:processed_latex_orb")
                            || allItems.contains("latexcraft:rubber_steel_ingot"),
                    rel + ": missing core Age 9+ LatexCraft progression material");

            long highTierGearCount = allItems.stream().filter(AGE9_HIGH_TIER_GEAR_AND_RELICS::contains).count();
            assertTrue(highTierGearCount >= 2,
                    rel + ": expected >=2 high-tier LatexCraft gear/machine/relic drops, got " + highTierGearCount);

            for (String junk : LOW_TIER_MEGA_JUNK) {
                assertFalse(allItems.contains(junk),
                        rel + ": low-tier filler '" + junk + "' must not dilute boss mega-dungeon treasury");
            }
        }

        // Also ensure supporting mega-dungeon chests contain zero low-tier junk (e.g. torches/sticks)
        List<Path> megaTables;
        try (Stream<Path> walk = Files.walk(lootTableRoot.resolve("chests"))) {
            megaTables = walk.filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".json"))
                    .filter(p -> p.toString().replace('\\', '/').contains("mega"))
                    .sorted()
                    .toList();
        }
        assertTrue(megaTables.size() >= 15, "Expected >=15 mega-dungeon chest tables, got " + megaTables.size());
        for (Path mp : megaTables) {
            String rel = lootTableRoot.relativize(mp).toString().replace('\\', '/');
            JsonObject obj = JsonParser.parseString(readUtf8NoBom(mp)).getAsJsonObject();
            for (JsonElement pEl : obj.getAsJsonArray("pools")) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    String item = eEl.getAsJsonObject().get("name").getAsString();
                    assertFalse(LOW_TIER_MEGA_JUNK.contains(item),
                            rel + ": low-tier filler '" + item + "' forbidden inside Mega-Dungeon chest");
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. All 5 Boss Entity Loot Tables: Guaranteed Unique Trophies & Boss Seeds
    // -------------------------------------------------------------------------

    @Test
    void allFiveBossEntityLootTablesDropUniqueSignatureRelicsWithoutCrossLeaks() throws IOException {
        for (Map.Entry<String, String> entry : BOSS_SIGNATURE_DROPS.entrySet()) {
            String bossId = entry.getKey();
            String expectedDrop = entry.getValue();
            Path p = lootTableRoot.resolve("entities/" + bossId + ".json");
            assertTrue(Files.isRegularFile(p), "Missing boss entity loot table: " + bossId);
            JsonObject obj = JsonParser.parseString(readUtf8NoBom(p)).getAsJsonObject();
            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 5, bossId + ": boss entity loot must have >=5 pools, got " + pools.size());

            Set<String> drops = new HashSet<>();
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    drops.add(eEl.getAsJsonObject().get("name").getAsString());
                }
            }
            assertTrue(drops.contains(expectedDrop),
                    bossId + ": boss loot table missing guaranteed signature drop " + expectedDrop);

            for (Map.Entry<String, String> other : BOSS_SIGNATURE_DROPS.entrySet()) {
                if (!other.getKey().equals(bossId)) {
                    assertFalse(drops.contains(other.getValue()),
                            bossId + ": boss loot leaked another boss's exclusive drop " + other.getValue());
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // 5. All 10 Biomes: Balanced Spawn Ecology, Zero Boss Leaks & Spawn Costs
    // -------------------------------------------------------------------------

    @Test
    void allTenDimensionBiomesHaveBalancedSpawnsZeroBossLeaksAndConsistentHeavyMobCosts() throws IOException {
        List<Path> biomeFiles;
        try (Stream<Path> s = Files.list(biomeRoot)) {
            biomeFiles = s.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".json")
                            && !p.getFileName().toString().startsWith("_"))
                    .sorted()
                    .toList();
        }
        assertEquals(62, biomeFiles.size(), "Expected all 62 Latex Dimension biome JSONs (50 surface + 12 deep cavern)");

        Map<String, Set<String>> mobToBiomes = new LinkedHashMap<>();

        for (Path bp : biomeFiles) {
            String biomeId = bp.getFileName().toString().replace(".json", "");
            JsonObject root = JsonParser.parseString(readUtf8NoBom(bp)).getAsJsonObject();
            JsonObject attrs = root.getAsJsonObject("attributes");
            assertNotNull(attrs, biomeId + ": missing attributes");
            JsonObject nms = attrs.getAsJsonObject("minecraft:gameplay/natural_mob_spawns");
            assertNotNull(nms, biomeId + ": missing natural_mob_spawns");
            JsonObject arg = nms.getAsJsonObject("argument");
            JsonObject sbc = arg.getAsJsonObject("spawns_by_category");
            JsonObject spawnCosts = arg.getAsJsonObject("spawn_costs");
            assertNotNull(sbc, biomeId + ": missing spawns_by_category");
            assertNotNull(spawnCosts, biomeId + ": missing spawn_costs");

            Set<String> presentInBiome = new HashSet<>();
            Set<String> presentMonsters = new HashSet<>();
            Set<String> presentAquatic = new HashSet<>();

            for (Map.Entry<String, JsonElement> catEntry : sbc.entrySet()) {
                String cat = catEntry.getKey();
                JsonArray list = catEntry.getValue().getAsJsonArray();
                Set<String> seenInCategory = new HashSet<>();
                int totalWeight = 0;

                for (JsonElement spEl : list) {
                    JsonObject sp = spEl.getAsJsonObject();
                    String type = sp.get("type").getAsString();
                    assertTrue(type.startsWith(MOD_PREFIX), biomeId + "/" + cat + ": unexpected entity " + type);
                    String shortId = type.substring(MOD_PREFIX.length());

                    assertTrue(validLatexEntities.contains(shortId),
                            biomeId + "/" + cat + ": unregistered entity " + type);
                    assertFalse(ALL_FIVE_BOSSES.contains(shortId)
                                    || com.latexcraft.v3.V3TestRegistrySupport.allV3BossEntityIds().contains(shortId),
                            biomeId + "/" + cat + ": boss " + type + " forbidden in natural biome spawns");
                    assertTrue(seenInCategory.add(shortId),
                            biomeId + "/" + cat + ": duplicate mob spawn entry " + type);

                    int weight = sp.get("weight").getAsInt();
                    assertTrue(weight >= 1 && weight <= 80,
                            biomeId + "/" + cat + "/" + shortId + ": weight out of [1..80]: " + weight);
                    totalWeight += weight;

                    assertFalse(sp.has("minCount") || sp.has("maxCount"),
                            biomeId + "/" + cat + "/" + shortId + ": legacy minCount/maxCount forbidden");
                    int[] cnt = parseBiomeCount(biomeId + "/" + cat + "/" + shortId, sp.get("count"));
                    assertTrue(cnt[0] >= 1 && cnt[0] <= cnt[1] && cnt[1] <= 4,
                            biomeId + "/" + cat + "/" + shortId + ": pack size out of [1..4]: "
                                    + cnt[0] + ".." + cnt[1]);

                    presentInBiome.add(shortId);
                    if ("monster".equals(cat)) {
                        presentMonsters.add(shortId);
                    } else if ("water_creature".equals(cat)) {
                        presentAquatic.add(shortId);
                    }
                    mobToBiomes.computeIfAbsent(shortId, k -> new LinkedHashSet<>()).add(biomeId);
                }

                if ("monster".equals(cat)) {
                    assertTrue(totalWeight > 0 && totalWeight <= 520,
                            biomeId + ": monster total weight out of (0..520]: " + totalWeight);
                }
            }

            // Every legacy v2 biome must retain all 4 subterranean cave monsters (V3 introduces dedicated deep cavern biomes)
            if (ModIdsV2.BIOME_IDS.contains(biomeId)) {
                for (String caveMob : FOUR_CAVE_MOBS) {
                    assertTrue(presentMonsters.contains(caveMob),
                            biomeId + ": missing subterranean cave monster " + caveMob);
                }
            }

            // All 3 aquatic biomes must have all 4 aquatic species
            if (AQUATIC_BIOMES.contains(biomeId)) {
                for (String aquaticMob : FOUR_AQUATIC_MOBS) {
                    assertTrue(presentAquatic.contains(aquaticMob),
                            biomeId + ": aquatic biome missing water_creature " + aquaticMob);
                }
            }

            // Validate spawn_costs entries and require consistent throttling for every heavy/elite mob present
            for (Map.Entry<String, JsonElement> costEntry : spawnCosts.entrySet()) {
                String type = costEntry.getKey();
                assertTrue(type.startsWith(MOD_PREFIX), biomeId + ": invalid spawn_costs key " + type);
                String shortId = type.substring(MOD_PREFIX.length());
                assertTrue(validLatexEntities.contains(shortId),
                        biomeId + ": spawn_costs references unknown entity " + type);
                JsonObject cObj = costEntry.getValue().getAsJsonObject();
                double charge = cObj.get("charge").getAsDouble();
                double budget = cObj.get("energy_budget").getAsDouble();
                assertTrue(Double.isFinite(charge) && charge > 0.0 && charge <= 2.0,
                        biomeId + ": invalid spawn_costs.charge for " + type + ": " + charge);
                assertTrue(Double.isFinite(budget) && budget > 0.0 && budget <= 1.0,
                        biomeId + ": invalid spawn_costs.energy_budget for " + type + ": " + budget);
            }
            for (String heavy : HEAVY_OR_ELITE_THROTTLED_MOBS) {
                if (presentInBiome.contains(heavy)) {
                    assertTrue(spawnCosts.has(MOD_PREFIX + heavy),
                            biomeId + ": heavy/elite mob " + heavy + " spawns here without spawn_costs throttling");
                }
            }
        }

        // All 20 baseline natural non-boss species must spawn naturally in at least 1 biome
        for (String naturalMob : BASELINE_TWENTY_NATURAL_MOBS) {
            Set<String> biomes = mobToBiomes.getOrDefault(naturalMob, Set.of());
            assertFalse(biomes.isEmpty(), "Natural mob '" + naturalMob + "' never spawns in any of the 10 biomes");
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void validateLootEntry(
            String rel,
            int poolIdx,
            int entryIdx,
            boolean isChest,
            JsonObject entry,
            Set<String> seenInPool,
            Set<String> seenAcrossChestPools
    ) {
        String ctx = rel + " pool#" + poolIdx + " entry#" + entryIdx;
        String entryType = entry.get("type").getAsString();

        if (entry.has("weight")) {
            int w = entry.get("weight").getAsInt();
            assertTrue(w > 0, ctx + ": non-positive weight " + w);
        }

        if ("minecraft:item".equals(entryType)) {
            String itemName = entry.get("name").getAsString();
            assertTrue(seenInPool.add(itemName), ctx + ": duplicate item within pool: " + itemName);
            if (isChest) {
                assertTrue(seenAcrossChestPools.add(itemName),
                        ctx + ": duplicate item across chest loot pools: " + itemName);
            }
            if ("latexcraft:latex_tree_seeds".equals(itemName)) {
                assertEquals("entities/latex_leviathan.json", rel,
                        ctx + ": boss-exclusive latexcraft:latex_tree_seeds leaked into " + rel);
            }
            if (itemName.startsWith(MOD_PREFIX)) {
                assertTrue(validLatexItems.contains(itemName), ctx + ": broken latexcraft item ID " + itemName);
            } else if (itemName.startsWith("minecraft:")) {
                assertTrue(validVanillaItems.contains(itemName), ctx + ": broken vanilla item ID " + itemName);
            } else {
                fail(ctx + ": unexpected item namespace " + itemName);
            }
        } else if ("minecraft:loot_table".equals(entryType)) {
            String ref = entry.get("value").getAsString();
            if (ref.startsWith(MOD_PREFIX)) {
                Path target = lootTableRoot.resolve(ref.substring(MOD_PREFIX.length()) + ".json");
                assertTrue(Files.isRegularFile(target), ctx + ": broken sub loot_table ref " + ref);
            }
        }

        if (entry.has("modifier")) {
            validateModifierElement(ctx, entry.get("modifier"));
        }
        if (entry.has("children")) {
            for (JsonElement ch : entry.getAsJsonArray("children")) {
                validateLootEntry(rel, poolIdx, entryIdx, false, ch.getAsJsonObject(), new HashSet<>(), seenAcrossChestPools);
            }
        }
    }

    private static void validateModifierElement(String ctx, JsonElement modEl) {
        if (modEl.isJsonArray()) {
            for (JsonElement sub : modEl.getAsJsonArray()) {
                validateModifierElement(ctx, sub);
            }
            return;
        }
        JsonObject mod = modEl.getAsJsonObject();
        assertTrue(mod.has("type"), ctx + ": MC 26.4 modifier missing 'type' field");
        String type = mod.get("type").getAsString();
        if ("minecraft:set_count".equals(type)) {
            int[] bounds = parseIntRange(ctx + " set_count", mod.get("count"));
            assertTrue(bounds[0] >= 0 && bounds[1] >= 1 && bounds[0] <= bounds[1] && bounds[1] <= 64,
                    ctx + ": invalid set_count [" + bounds[0] + ".." + bounds[1] + "]");
        } else if ("minecraft:sequence".equals(type) && mod.has("modifiers")) {
            validateModifierElement(ctx, mod.get("modifiers"));
        }
    }

    private static int[] parseIntRange(String ctx, JsonElement el) {
        assertNotNull(el, ctx + ": missing numeric/provider field");
        if (el.isJsonPrimitive()) {
            int v = el.getAsInt();
            return new int[]{v, v};
        }
        JsonObject obj = el.getAsJsonObject();
        int min = obj.get("min").getAsInt();
        int max = obj.get("max").getAsInt();
        return new int[]{min, max};
    }

    private static int[] parseBiomeCount(String ctx, JsonElement el) {
        assertNotNull(el, ctx + ": missing MC 26.4 'count'");
        if (el.isJsonPrimitive()) {
            int v = el.getAsInt();
            return new int[]{v, v};
        }
        JsonObject obj = el.getAsJsonObject();
        assertEquals("minecraft:uniform", obj.get("type").getAsString(), ctx + ": expected minecraft:uniform");
        return new int[]{obj.get("min_inclusive").getAsInt(), obj.get("max_inclusive").getAsInt()};
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static Path findModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null) {
            if (Files.isDirectory(cur.resolve("src/main/resources/data/latexcraft"))) {
                return cur;
            }
            Path sub = cur.resolve(Path.of("port", "mods-src", "latexcraft"));
            if (Files.isDirectory(sub.resolve("src/main/resources/data/latexcraft"))) {
                return sub;
            }
            cur = cur.getParent();
        }
        throw new IllegalStateException("Could not locate latexcraft module root");
    }

    // -------------------------------------------------------------------------
    // Minimal Pure-Java GZIP NBT Reader for Structure Chest & Spawner Audit
    // -------------------------------------------------------------------------

    private record NbtLootSummary(List<String> chestLootTables, List<String> spawnerEntities, Set<String> jigsawPools) {}

    @SuppressWarnings("unchecked")
    private static NbtLootSummary inspectNbtForLootAndSpawners(Path nbtPath) throws IOException {
        byte[] raw;
        try (GZIPInputStream gz = new GZIPInputStream(Files.newInputStream(nbtPath))) {
            raw = gz.readAllBytes();
        }
        DataInputStream in = new DataInputStream(new ByteArrayInputStream(raw));
        int rootType = in.readUnsignedByte();
        assertEquals(10, rootType, nbtPath + ": NBT root must be TAG_Compound");
        in.readUTF(); // root name
        Map<String, Object> root = readCompound(in);

        List<String> chestLts = new ArrayList<>();
        List<String> spawners = new ArrayList<>();
        Set<String> jigsawPools = new HashSet<>();

        List<Object> blocks = (List<Object>) root.getOrDefault("blocks", List.of());
        for (Object bObj : blocks) {
            Map<String, Object> blk = (Map<String, Object>) bObj;
            Object nbtObj = blk.get("nbt");
            if (!(nbtObj instanceof Map<?, ?> rawNbt)) {
                continue;
            }
            Map<String, Object> nbt = (Map<String, Object>) rawNbt;
            Object lt = nbt.get("LootTable");
            if (lt instanceof String s && !s.isBlank()) {
                chestLts.add(s);
            }
            Object pool = nbt.get("pool");
            if (pool instanceof String s && s.startsWith(MOD_PREFIX)) {
                jigsawPools.add(s);
            }
            Object spawnDataObj = nbt.get("SpawnData");
            if (spawnDataObj instanceof Map<?, ?> spawnData) {
                Object entObj = spawnData.get("entity");
                if (entObj instanceof Map<?, ?> ent && ent.get("id") instanceof String eid && !eid.isBlank()) {
                    spawners.add(eid);
                }
            }
        }
        return new NbtLootSummary(chestLts, spawners, jigsawPools);
    }

    private static Map<String, Object> readCompound(DataInputStream in) throws IOException {
        Map<String, Object> map = new HashMap<>();
        while (true) {
            int tag = in.readUnsignedByte();
            if (tag == 0) {
                return map;
            }
            String key = in.readUTF();
            map.put(key, readPayload(in, tag));
        }
    }

    private static Object readPayload(DataInputStream in, int tag) throws IOException {
        return switch (tag) {
            case 1 -> in.readByte();
            case 2 -> in.readShort();
            case 3 -> in.readInt();
            case 4 -> in.readLong();
            case 5 -> in.readFloat();
            case 6 -> in.readDouble();
            case 7 -> {
                int len = in.readInt();
                yield in.readNBytes(len);
            }
            case 8 -> in.readUTF();
            case 9 -> {
                int elemTag = in.readUnsignedByte();
                int len = in.readInt();
                List<Object> list = new ArrayList<>(Math.max(0, len));
                for (int i = 0; i < len; i++) {
                    list.add(readPayload(in, elemTag));
                }
                yield list;
            }
            case 10 -> readCompound(in);
            case 11 -> {
                int len = in.readInt();
                in.skipBytes(len * 4);
                yield null;
            }
            case 12 -> {
                int len = in.readInt();
                in.skipBytes(len * 8);
                yield null;
            }
            default -> throw new IOException("Unsupported NBT tag type: " + tag);
        };
    }
}
