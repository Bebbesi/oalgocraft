package com.latexcraft.v3.worldgen;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.BufferedInputStream;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.CodeSource;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.EnumMap;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import java.util.zip.GZIPInputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import net.minecraft.world.level.block.Blocks;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Permanent LatexCraft V3 quantitative worldgen structure balance, salt uniqueness,
 * 200x200 chunk distribution simulation, NBT palette &amp; blockstate property validation,
 * anti-floating skirt &amp; underground dungeon enclosure, MC 26.4 loot table, Boss Mega-Arena
 * contract, and 100% CristelLib parity test suite across ALL 140 legacy + 66 Wave 2 (206+)
 * structures.
 */
class StructureBalanceV3Test {

    private static final String NS_PREFIX = "latexcraft:";
    private static final int MC_26_4_DATA_VERSION = 5136;

    private static final Pattern VALID_MINECRAFT_ID = Pattern.compile("^minecraft:[a-z0-9_]+$");
    private static final Pattern VALID_LATEX_PATH = Pattern.compile("^[a-z0-9_]+(/[a-z0-9_]+)*$");
    private static final Pattern BLOCK_COMMENT = Pattern.compile("/\\*.*?\\*/", Pattern.DOTALL);
    private static final Pattern LINE_COMMENT = Pattern.compile("(?m)^\\s*//.*$");
    private static final Pattern SALT_ENTRY = Pattern.compile("\"salt\"\\s*:\\s*(\\d+)");

    private static final Set<String> NON_STRUCTURAL_BLOCKS = Set.of(
            "minecraft:air",
            "minecraft:cave_air",
            "minecraft:void_air",
            "minecraft:structure_void"
    );

    private static final Set<String> AIR_BLOCKS = Set.of(
            "minecraft:air",
            "minecraft:cave_air",
            "minecraft:void_air"
    );

    private static final Set<String> FLUID_BLOCKS = Set.of(
            "minecraft:water",
            "minecraft:lava",
            "minecraft:bubble_column",
            "latexcraft:liquid_latex_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block",
            "latexcraft:molten_latex_block"
    );

    private static final Set<String> FORBIDDEN_BOSS_TREE_BLOCKS = Set.of(
            "latexcraft:latex_tree_seeds",
            "latexcraft:latex_tree_sapling",
            "latexcraft:latex_tree_fruit_block"
    );

    private static final Set<String> FORBIDDEN_MULTI_COLUMN_TANKS = Set.of(
            "latexcraft:latex_tank_medium",
            "latexcraft:latex_tank_large",
            "latexcraft:latex_tank_giant"
    );

    private static final Set<String> GIANT_BOSS_ENTITIES = Set.of(
            "latexcraft:v3_obsidian_leviathan",
            "latexcraft:v3_arch_inquisitor",
            "latexcraft:v3_abyssal_kraken_empress",
            "latexcraft:v3_ferro_juggernaut",
            "latexcraft:v3_prismatic_seraph",
            "latexcraft:v3_primordial_goomother"
    );

    private static final Map<String, String> BOSS_ARENA_REQUIRED_ALTARS = Map.of(
            "v3_boss_arena_caldera_crucible", "latexcraft:v3_leviathan_summon_altar",
            "v3_boss_arena_fanatic_basilica", "latexcraft:v3_inquisitor_summon_altar",
            "v3_boss_arena_abyssal_maw", "latexcraft:v3_kraken_summon_altar",
            "v3_boss_arena_titan_foundry", "latexcraft:v3_juggernaut_summon_altar",
            "v3_boss_arena_prismatic_sanctum", "latexcraft:v3_seraph_summon_altar",
            "v3_boss_arena_brood_nexus", "latexcraft:v3_goomother_summon_altar"
    );

    private static final Set<String> LEGACY_MEGA_SETS = Set.of(
            "mega_boss_dungeons",
            "mega_complexes",
            "v63_apex_boss_palaces",
            "v64_primordial_mega_dungeons",
            "v65_imperial_grand_palace",
            "v66_apotheosis_mega_dungeons",
            "v67_grand_arena_and_basilica"
    );

    private static final Set<String> LEGACY_MAJOR_SETS = Set.of(
            "latex_fortresses",
            "leviathan_citadel",
            "v61_village_outposts",
            "v61_scenic_wonders",
            "v62_grand_sanctuaries",
            "v62_industrial_complexes"
    );

    private static final Set<String> SUPPORTED_TERRAIN_ADAPTATIONS = Set.of(
            "beard_box",
            "beard_thin",
            "bury",
            "encapsulate",
            "none"
    );

    private static final Set<String> BOOL_VALS = Set.of("false", "true");
    private static final Set<String> CARDINAL_VALS = Set.of("north", "south", "east", "west");
    private static final Set<String> ALL_FACING_VALS = Set.of("north", "south", "east", "west", "up", "down");
    private static final Set<String> WALL_SIDE_VALS = Set.of("none", "low", "tall");
    private static final Set<String> STAIR_SHAPE_VALS = Set.of("straight", "inner_left", "inner_right", "outer_left", "outer_right");
    private static final Set<String> SLAB_TYPE_VALS = Set.of("bottom", "top", "double");
    private static final Set<String> HALF_VALS = Set.of("bottom", "top");
    private static final Set<String> DOUBLE_HALF_VALS = Set.of("lower", "upper");
    private static final Set<String> HINGE_VALS = Set.of("left", "right");
    private static final Set<String> LATEX_FLUID_VALS = Set.of("none", "black_latex", "white_latex", "liquid_goo");
    private static final Set<String> LIQUID_LEVEL_VALS = intRangeSet(0, 15);
    private static final Set<String> LEAVES_DIST_VALS = intRangeSet(1, 7);
    private static final Set<String> ROTATION_16_VALS = intRangeSet(0, 15);
    private static final Set<String> JIGSAW_ORIENTATIONS = Set.of(
            "down_east", "down_north", "down_south", "down_west",
            "up_east", "up_north", "up_south", "up_west",
            "west_up", "east_up", "north_up", "south_up"
    );

    enum Tier {
        V3_SMALL("V3 Small", 22, 30, 10, 15, true),
        V3_MEDIUM("V3 Medium", 34, 44, 16, 22, true),
        V3_DUNGEON("V3 Underground Dungeon", 40, 48, 18, 24, true),
        V3_LARGE("V3 Large", 52, 68, 24, 34, true),
        V3_COLOSSAL("V3 Colossal", 86, 96, 42, 50, true),
        V3_BOSS_ARENA("V3 Boss Mega-Arena", 100, 116, 50, 60, true),
        LEGACY_MID("Legacy Mid-Tier", 16, 24, 7, 11, false),
        LEGACY_MAJOR("Legacy Major", 26, 32, 12, 16, false),
        LEGACY_MEGA("Legacy Mega", 36, 52, 18, 26, false);

        final String label;
        final int minSpacing;
        final int maxSpacing;
        final int minSep;
        final int maxSep;
        final boolean wave2;

        Tier(String label, int minSpacing, int maxSpacing, int minSep, int maxSep, boolean wave2) {
            this.label = label;
            this.minSpacing = minSpacing;
            this.maxSpacing = maxSpacing;
            this.minSep = minSep;
            this.maxSep = maxSep;
            this.wave2 = wave2;
        }
    }

    private static Path moduleRoot;
    private static Path repoRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path structureSetDir;
    private static Path structureDir;
    private static Path templatePoolDir;
    private static Path nbtDir;
    private static Path lootTableDir;
    private static Path cristelDir;

    private static Map<String, Map<String, Set<String>>> latexBlockProps;
    private static Map<String, Map<String, Set<String>>> vanillaBlockPropsCache;
    private static ZipFile minecraftAssetsZip;
    private static Set<String> latexItemIds;
    private static Set<String> diskBiomeIds;
    private static Map<String, JsonObject> structureSets;
    private static Map<String, JsonObject> worldgenStructures;
    private static Map<String, JsonObject> templatePools;
    private static Map<String, Set<String>> poolToNbts;
    private static Map<String, ParsedTemplate> parsedNbts;

    @BeforeAll
    static void locateAndLoadAllData() throws IOException {
        // Walk up to build.gradle for latexcraft module root
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !(Files.isRegularFile(cur.resolve("build.gradle"))
                && Files.isDirectory(cur.resolve("src/main/resources/data/latexcraft")))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root containing build.gradle");
        moduleRoot = cur;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
        structureSetDir = dataRoot.resolve("worldgen/structure_set");
        structureDir = dataRoot.resolve("worldgen/structure");
        templatePoolDir = dataRoot.resolve("worldgen/template_pool");
        nbtDir = dataRoot.resolve("structure");
        lootTableDir = dataRoot.resolve("loot_table");

        Path repo = moduleRoot;
        while (repo != null && !Files.isDirectory(repo.resolve("config/cristellib/latexcraft"))) {
            repo = repo.getParent();
        }
        assertNotNull(repo, "Could not locate repo root containing config/cristellib/latexcraft");
        repoRoot = repo;
        cristelDir = repoRoot.resolve("config/cristellib/latexcraft");

        latexBlockProps = loadLatexBlockProperties(assetsRoot.resolve("blockstates"));
        vanillaBlockPropsCache = new HashMap<>();
        latexItemIds = loadLatexItemIds(assetsRoot);
        diskBiomeIds = loadDiskBiomes(dataRoot.resolve("worldgen/biome"));

        structureSets = loadJsonMap(structureSetDir, false);
        worldgenStructures = loadJsonMap(structureDir, true);
        templatePools = loadJsonMap(templatePoolDir, true);
        poolToNbts = extractPoolNbtRefs(templatePools);

        parsedNbts = new LinkedHashMap<>();
        List<Path> nbtPaths;
        try (Stream<Path> walk = Files.walk(nbtDir)) {
            nbtPaths = walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".nbt"))
                    .sorted()
                    .toList();
        }
        for (Path p : nbtPaths) {
            String rel = toRelId(nbtDir, p, ".nbt");
            parsedNbts.put(rel, parseGzipNbtTemplate(rel, p));
        }

        minecraftAssetsZip = locateMinecraftAssetsZip(moduleRoot);
    }

    @AfterAll
    static void closeResources() throws IOException {
        if (minecraftAssetsZip != null) {
            minecraftAssetsZip.close();
            minecraftAssetsZip = null;
        }
    }

    // =========================================================================
    // 1. Structure Sets, 206+ Coverage, Unique 32-Bit Salts & Tier Spacing
    // =========================================================================

    @Test
    void allStructureSetsCoverAll206PlusStructuresWithUniqueSaltsAndTierBalancedSpacing() throws IOException {
        assertTrue(worldgenStructures.size() >= 206,
                "Expected >= 206 total structures (140 legacy + 66 Wave 2), found " + worldgenStructures.size());

        // Verify all 6 Wave 2 tiers meet their exact minimum counts
        long smallCount = worldgenStructures.keySet().stream().filter(s -> s.startsWith("v3_str_sm_")).count();
        long mediumCount = worldgenStructures.keySet().stream().filter(s -> s.startsWith("v3_str_md_")).count();
        long largeCount = worldgenStructures.keySet().stream().filter(s -> s.startsWith("v3_str_lg_")).count();
        long dungeonCount = worldgenStructures.keySet().stream().filter(s -> s.startsWith("v3_str_dung_")).count();
        long colossalCount = worldgenStructures.keySet().stream().filter(s -> s.startsWith("v3_str_col_")).count();
        long bossArenaCount = worldgenStructures.keySet().stream().filter(s -> s.startsWith("v3_boss_arena_")).count();

        assertTrue(smallCount >= 20, "Expected >= 20 Wave 2 Small structures, found " + smallCount);
        assertTrue(mediumCount >= 16, "Expected >= 16 Wave 2 Medium structures, found " + mediumCount);
        assertTrue(largeCount >= 12, "Expected >= 12 Wave 2 Large structures, found " + largeCount);
        assertTrue(dungeonCount >= 6, "Expected >= 6 Wave 2 Underground Dungeons, found " + dungeonCount);
        assertTrue(colossalCount >= 6, "Expected >= 6 Wave 2 Colossal structures, found " + colossalCount);
        assertEquals(6, bossArenaCount, "Expected exactly 6 Wave 2 Boss Mega-Arenas, found " + bossArenaCount);
        for (String arenaId : BOSS_ARENA_REQUIRED_ALTARS.keySet()) {
            assertTrue(worldgenStructures.containsKey(arenaId), "Missing required Boss Mega-Arena: " + arenaId);
        }

        Set<Integer> lcSalts = new HashSet<>();
        Map<String, String> structToSet = new HashMap<>();
        EnumMap<Tier, Integer> tierMinSpacingObserved = new EnumMap<>(Tier.class);
        EnumMap<Tier, Integer> tierMaxSpacingObserved = new EnumMap<>(Tier.class);

        for (Map.Entry<String, JsonObject> e : structureSets.entrySet()) {
            String setId = e.getKey();
            JsonObject obj = e.getValue();
            JsonObject pl = obj.getAsJsonObject("placement");
            assertNotNull(pl, setId + ": missing placement");
            assertEquals("minecraft:random_spread", pl.get("type").getAsString(),
                    setId + ": placement.type must be minecraft:random_spread");

            int spacing = pl.get("spacing").getAsInt();
            int separation = pl.get("separation").getAsInt();
            int salt = pl.get("salt").getAsInt();

            assertTrue(salt > 0, setId + ": salt must be positive 32-bit int, got " + salt);
            assertTrue(lcSalts.add(salt), setId + ": duplicate LatexCraft salt " + salt);
            assertTrue(separation >= 1 && separation < spacing,
                    setId + ": invalid separation=" + separation + " vs spacing=" + spacing);

            JsonArray entries = obj.getAsJsonArray("structures");
            assertNotNull(entries, setId + ": missing structures array");
            assertFalse(entries.isEmpty(), setId + ": empty structures array");

            List<String> members = new ArrayList<>();
            for (JsonElement el : entries) {
                JsonObject entry = el.getAsJsonObject();
                String ref = entry.get("structure").getAsString();
                assertTrue(ref.startsWith(NS_PREFIX), setId + ": invalid structure ref " + ref);
                int weight = entry.get("weight").getAsInt();
                assertTrue(weight >= 1, setId + ": weight must be >= 1 for " + ref);
                String sid = ref.substring(NS_PREFIX.length());
                assertTrue(worldgenStructures.containsKey(sid), setId + ": references missing structure " + ref);
                String prevSet = structToSet.put(sid, setId);
                assertTrue(prevSet == null, "Structure '" + sid + "' assigned to multiple sets: " + prevSet + " & " + setId);
                members.add(sid);
            }

            Tier tier = inferTier(setId, members);
            assertTrue(spacing >= tier.minSpacing && spacing <= tier.maxSpacing,
                    setId + " (" + tier.label + "): spacing=" + spacing + " outside ["
                            + tier.minSpacing + ".." + tier.maxSpacing + "]");
            assertTrue(separation >= tier.minSep && separation <= tier.maxSep,
                    setId + " (" + tier.label + "): separation=" + separation + " outside ["
                            + tier.minSep + ".." + tier.maxSep + "]");

            tierMinSpacingObserved.merge(tier, spacing, Math::min);
            tierMaxSpacingObserved.merge(tier, spacing, Math::max);

            if (pl.has("exclusion_zone")) {
                JsonObject ez = pl.getAsJsonObject("exclusion_zone");
                String other = ez.get("other_set").getAsString();
                assertTrue(other.startsWith(NS_PREFIX), setId + ": invalid exclusion_zone.other_set " + other);
                String otherId = other.substring(NS_PREFIX.length());
                assertFalse(setId.equals(otherId), setId + ": self-referencing exclusion_zone");
                assertTrue(structureSets.containsKey(otherId), setId + ": exclusion_zone references missing set " + other);
                int cc = ez.get("chunk_count").getAsInt();
                assertTrue(cc >= 1 && cc <= 16, setId + ": invalid exclusion_zone.chunk_count " + cc);
            }
        }

        // 100% coverage of every worldgen/structure/*.json
        assertEquals(worldgenStructures.keySet(), structToSet.keySet(),
                "Every worldgen/structure/*.json must be covered by exactly one structure_set");

        // Strict monotonic Wave 2 tier spacing ordering: Small < Medium < Large < Colossal < Boss Mega-Arena
        assertTrue(tierMaxSpacingObserved.get(Tier.V3_SMALL) < tierMinSpacingObserved.get(Tier.V3_MEDIUM),
                "Wave 2 Small max spacing must stay strictly below Medium min spacing");
        assertTrue(tierMaxSpacingObserved.get(Tier.V3_MEDIUM) < tierMinSpacingObserved.get(Tier.V3_LARGE),
                "Wave 2 Medium max spacing must stay strictly below Large min spacing");
        assertTrue(tierMaxSpacingObserved.get(Tier.V3_LARGE) < tierMinSpacingObserved.get(Tier.V3_COLOSSAL),
                "Wave 2 Large max spacing must stay strictly below Colossal min spacing");
        assertTrue(tierMaxSpacingObserved.get(Tier.V3_COLOSSAL) < tierMinSpacingObserved.get(Tier.V3_BOSS_ARENA),
                "Wave 2 Colossal max spacing must stay strictly below Boss Mega-Arena min spacing");

        // Zero salt collisions against EVERY other mod's CristelLib placement config
        Path cristelRoot = repoRoot.resolve("config/cristellib");
        Map<Integer, String> otherModSalts = new HashMap<>();
        try (Stream<Path> walk = Files.walk(cristelRoot, 2)) {
            for (Path cfg : walk.filter(p -> p.getFileName().toString().equals("structure_placement_config.json5")).toList()) {
                String modDir = cfg.getParent().getFileName().toString();
                if ("latexcraft".equals(modDir)) {
                    continue;
                }
                String raw = Files.readString(cfg, StandardCharsets.UTF_8);
                Matcher m = SALT_ENTRY.matcher(raw);
                while (m.find()) {
                    otherModSalts.put(Integer.parseInt(m.group(1)), modDir);
                }
            }
        }
        for (int salt : lcSalts) {
            assertFalse(otherModSalts.containsKey(salt),
                    "LatexCraft salt " + salt + " collides with cross-mod CristelLib config for '"
                            + otherModSalts.get(salt) + "'");
        }
    }

    // =========================================================================
    // 2. 200x200 Chunk Worldgen Distribution Simulation (Zero Overcrowding)
    // =========================================================================

    @Test
    void twoHundredByTwoHundredChunkSimulationConfirmsCleanDensityAndZeroOvercrowding() throws IOException {
        Map<String, Double> surfFracs = new HashMap<>();
        Map<String, Double> caveFracs = new HashMap<>();
        computeBiomeFractions(dataRoot.resolve("dimension/latex_dimension.json"), surfFracs, caveFracs);

        Map<String, Double> setBiomeProb = new HashMap<>();
        Map<String, Boolean> setIsUnderground = new HashMap<>();
        Map<String, Tier> setTier = new HashMap<>();

        for (Map.Entry<String, JsonObject> e : structureSets.entrySet()) {
            String setId = e.getKey();
            List<String> members = new ArrayList<>();
            int totalW = 0;
            int ugW = 0;
            double weightedProb = 0.0;

            for (JsonElement el : e.getValue().getAsJsonArray("structures")) {
                JsonObject entry = el.getAsJsonObject();
                String sid = entry.get("structure").getAsString().substring(NS_PREFIX.length());
                int w = entry.get("weight").getAsInt();
                members.add(sid);
                totalW += w;

                JsonObject sObj = worldgenStructures.get(sid);
                Set<String> biomes = resolveBiomes(sObj.get("biomes"));
                boolean ug = isUndergroundStructure(sid, sObj, biomes);
                if (ug) {
                    ugW += w;
                }
                Map<String, Double> fracs = ug ? caveFracs : surfFracs;
                double p = 0.0;
                for (String b : biomes) {
                    p += fracs.getOrDefault(b, 0.0);
                }
                weightedProb += w * Math.min(1.0, p);
            }
            setTier.put(setId, inferTier(setId, members));
            setIsUnderground.put(setId, ugW * 2 >= totalW);
            setBiomeProb.put(setId, totalW > 0 ? weightedProb / totalW : 0.0);
        }

        final int gridSize = 200;
        final int minC = -100;
        final int maxC = 99;
        long[] seeds = {1337001L, 42424242L, 987654321L};

        EnumMap<Tier, Double> tierEffSum = new EnumMap<>(Tier.class);
        double maxV3Surface16x16Peak = 0.0;

        for (long worldSeed : seeds) {
            Map<String, List<int[]>> rawPts = new HashMap<>();
            for (Map.Entry<String, JsonObject> e : structureSets.entrySet()) {
                String setId = e.getKey();
                JsonObject pl = e.getValue().getAsJsonObject("placement");
                int spacing = pl.get("spacing").getAsInt();
                int sep = pl.get("separation").getAsInt();
                int salt = pl.get("salt").getAsInt();
                String spread = pl.has("spread_type") ? pl.get("spread_type").getAsString() : "linear";

                int rMin = Math.floorDiv(minC, spacing) - 1;
                int rMax = Math.floorDiv(maxC, spacing) + 1;
                List<int[]> pts = new ArrayList<>();
                for (int rx = rMin; rx <= rMax; rx++) {
                    for (int rz = rMin; rz <= rMax; rz++) {
                        int[] c = mcRandomSpreadChunk(worldSeed, rx, rz, spacing, sep, salt, spread);
                        if (c[0] >= minC && c[0] <= maxC && c[1] >= minC && c[1] <= maxC) {
                            pts.add(c);
                        }
                    }
                }
                rawPts.put(setId, pts);
            }

            // Apply exclusion zones and accumulate 2D prefix density grid for V3 surface
            double[][] v3Grid = new double[gridSize + 1][gridSize + 1];
            for (Map.Entry<String, JsonObject> e : structureSets.entrySet()) {
                String setId = e.getKey();
                JsonObject pl = e.getValue().getAsJsonObject("placement");
                List<int[]> pts = rawPts.get(setId);
                if (pl.has("exclusion_zone")) {
                    JsonObject ez = pl.getAsJsonObject("exclusion_zone");
                    String otherId = ez.get("other_set").getAsString().substring(NS_PREFIX.length());
                    int rad = ez.get("chunk_count").getAsInt();
                    List<int[]> otherPts = rawPts.getOrDefault(otherId, List.of());
                    List<int[]> kept = new ArrayList<>(pts.size());
                    for (int[] c : pts) {
                        boolean blocked = false;
                        for (int[] o : otherPts) {
                            if (Math.abs(c[0] - o[0]) <= rad && Math.abs(c[1] - o[1]) <= rad) {
                                blocked = true;
                                break;
                            }
                        }
                        if (!blocked) {
                            kept.add(c);
                        }
                    }
                    pts = kept;
                }

                Tier tier = setTier.get(setId);
                double prob = setBiomeProb.get(setId);
                tierEffSum.merge(tier, pts.size() * prob, Double::sum);
                if (tier.wave2 && !setIsUnderground.get(setId)) {
                    for (int[] c : pts) {
                        v3Grid[c[0] - minC + 1][c[1] - minC + 1] += prob;
                    }
                }
            }

            // 2D prefix sum for sliding 16x16 chunk window peak density
            for (int x = 1; x <= gridSize; x++) {
                double rowSum = 0.0;
                for (int z = 1; z <= gridSize; z++) {
                    rowSum += v3Grid[x][z];
                    v3Grid[x][z] = v3Grid[x - 1][z] + rowSum;
                }
            }
            for (int x = 16; x <= gridSize; x++) {
                for (int z = 16; z <= gridSize; z++) {
                    double win = v3Grid[x][z] - v3Grid[x - 16][z] - v3Grid[x][z - 16] + v3Grid[x - 16][z - 16];
                    if (win > maxV3Surface16x16Peak) {
                        maxV3Surface16x16Peak = win;
                    }
                }
            }
        }

        double smallEff = tierEffSum.getOrDefault(Tier.V3_SMALL, 0.0) / seeds.length;
        double mediumEff = tierEffSum.getOrDefault(Tier.V3_MEDIUM, 0.0) / seeds.length;
        double dungeonEff = tierEffSum.getOrDefault(Tier.V3_DUNGEON, 0.0) / seeds.length;
        double largeEff = tierEffSum.getOrDefault(Tier.V3_LARGE, 0.0) / seeds.length;
        double colossalEff = tierEffSum.getOrDefault(Tier.V3_COLOSSAL, 0.0) / seeds.length;
        double bossEff = tierEffSum.getOrDefault(Tier.V3_BOSS_ARENA, 0.0) / seeds.length;

        assertTrue(smallEff > 5.0, "V3 Small expected spawns in 200x200 chunks too low: " + smallEff);
        assertTrue(mediumEff > 2.0, "V3 Medium expected spawns in 200x200 chunks too low: " + mediumEff);
        assertTrue(dungeonEff > 2.0, "V3 Underground Dungeon expected spawns in 200x200 chunks too low: " + dungeonEff);
        assertTrue(largeEff > 0.5, "V3 Large expected spawns in 200x200 chunks too low: " + largeEff);
        assertTrue(colossalEff > 0.1, "V3 Colossal expected spawns in 200x200 chunks too low: " + colossalEff);
        assertTrue(bossEff > 0.1, "V3 Boss Mega-Arena expected spawns in 200x200 chunks too low: " + bossEff);

        assertTrue(smallEff > mediumEff,
                String.format(Locale.ROOT, "Expected Small (%.2f) > Medium (%.2f)", smallEff, mediumEff));
        assertTrue(mediumEff > largeEff,
                String.format(Locale.ROOT, "Expected Medium (%.2f) > Large (%.2f)", mediumEff, largeEff));
        assertTrue(largeEff > colossalEff,
                String.format(Locale.ROOT, "Expected Large (%.2f) > Colossal (%.2f)", largeEff, colossalEff));
        assertTrue(maxV3Surface16x16Peak <= 5.0,
                String.format(Locale.ROOT, "V3 surface overcrowded: peak 16x16 chunk window=%.2f (> 5.0)", maxV3Surface16x16Peak));
    }

    // =========================================================================
    // 3. NBT Schema, Palette IDs, Blockstate Properties, Skirts & Enclosures
    // =========================================================================

    @Test
    void allNbtTemplatesPassMc264PaletteBlockstatePropertySkirtAndUndergroundEnclosureAudits() throws IOException {
        assertFalse(parsedNbts.isEmpty(), "Expected structure .nbt templates on disk");

        // Map start NBT pieces & underground flags from worldgen/structure/*.json
        Set<String> startNbts = new HashSet<>();
        Set<String> undergroundNbts = new HashSet<>();
        for (Map.Entry<String, JsonObject> e : worldgenStructures.entrySet()) {
            String sid = e.getKey();
            JsonObject sObj = e.getValue();
            Set<String> biomes = resolveBiomes(sObj.get("biomes"));
            boolean ug = isUndergroundStructure(sid, sObj, biomes);
            if (sObj.has("start_pool")) {
                String sp = sObj.get("start_pool").getAsString();
                if (sp.startsWith(NS_PREFIX)) {
                    String pk = sp.substring(NS_PREFIX.length());
                    Set<String> locs = poolToNbts.getOrDefault(pk, Set.of());
                    startNbts.addAll(locs);
                    if (ug) {
                        undergroundNbts.addAll(locs);
                    }
                }
            }
        }

        List<String> failures = new ArrayList<>();
        for (ParsedTemplate t : parsedNbts.values()) {
            boolean isWave2 = t.id.startsWith("v3_") || t.id.contains("/v3_");
            boolean isStart = startNbts.contains(t.id);
            boolean isUnderground = undergroundNbts.contains(t.id)
                    || t.id.startsWith("v3_str_dung")
                    || t.id.startsWith("v3_boss_arena_brood");

            if (t.dataVersion != MC_26_4_DATA_VERSION) {
                failures.add(t.id + ": expected DataVersion " + MC_26_4_DATA_VERSION + ", got " + t.dataVersion);
            }
            if (t.sx <= 0 || t.sy <= 0 || t.sz <= 0) {
                failures.add(t.id + ": non-positive size " + t.sx + "x" + t.sy + "x" + t.sz);
            }

            // Palette ID + blockstate property validation
            for (int i = 0; i < t.palette.size(); i++) {
                PaletteEntry pe = t.palette.get(i);
                validatePaletteEntry(t.id, i, pe.id, pe.props, failures);
            }

            // Bounds, duplicate coords, jigsaw pools, connectivity, skirt & underground enclosure
            Set<BlockPos> seen = new HashSet<>(t.blocks.size() * 2);
            Set<BlockPos> structural = new HashSet<>();
            Set<BlockPos> jigsaws = new HashSet<>();
            int y0Solid = 0;
            Map<Long, List<Integer>> solidByCol = new HashMap<>();
            Map<Long, List<Integer>> airByCol = new HashMap<>();

            for (BlockEntry b : t.blocks) {
                if (b.pos.x < 0 || b.pos.x >= t.sx || b.pos.y < 0 || b.pos.y >= t.sy || b.pos.z < 0 || b.pos.z >= t.sz) {
                    failures.add(t.id + ": block out of bounds " + b.pos);
                    continue;
                }
                if (b.state < 0 || b.state >= t.palette.size()) {
                    failures.add(t.id + ": invalid palette index " + b.state);
                    continue;
                }
                if (!seen.add(b.pos)) {
                    failures.add(t.id + ": duplicate coordinate " + b.pos);
                }

                String bname = t.palette.get(b.state).id;
                long colKey = (((long) b.pos.x) << 32) | (b.pos.z & 0xFFFFFFFFL);
                if (!NON_STRUCTURAL_BLOCKS.contains(bname)) {
                    structural.add(b.pos);
                    if (b.pos.y == 0) {
                        y0Solid++;
                    }
                    if (!FLUID_BLOCKS.contains(bname)) {
                        solidByCol.computeIfAbsent(colKey, k -> new ArrayList<>()).add(b.pos.y);
                    }
                } else if (AIR_BLOCKS.contains(bname)) {
                    airByCol.computeIfAbsent(colKey, k -> new ArrayList<>()).add(b.pos.y);
                }

                if ("minecraft:jigsaw".equals(bname)) {
                    jigsaws.add(b.pos);
                    if (b.nbt != null && b.nbt.get("pool") instanceof String poolRef) {
                        if (!"minecraft:empty".equals(poolRef) && poolRef.startsWith(NS_PREFIX)) {
                            String pk = poolRef.substring(NS_PREFIX.length());
                            if (!templatePools.containsKey(pk)) {
                                failures.add(t.id + " " + b.pos + ": jigsaw references missing pool " + poolRef);
                            }
                        }
                    }
                }
            }

            // 6-neighbor BFS anti-floating connectivity check
            Set<BlockPos> anchors = new HashSet<>();
            for (BlockPos p : structural) {
                if (p.y == 0) {
                    anchors.add(p);
                }
            }
            if (!isStart) {
                anchors.addAll(jigsaws);
            }
            if (anchors.isEmpty() && !structural.isEmpty()) {
                failures.add(t.id + ": missing y=0 solid foundation skirt");
            } else if (!structural.isEmpty()) {
                Set<BlockPos> visited = new HashSet<>(anchors);
                ArrayDeque<BlockPos> q = new ArrayDeque<>(anchors);
                while (!q.isEmpty()) {
                    BlockPos c = q.poll();
                    for (int[] d : new int[][]{{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}}) {
                        BlockPos nb = new BlockPos(c.x + d[0], c.y + d[1], c.z + d[2]);
                        if (structural.contains(nb) && visited.add(nb)) {
                            q.add(nb);
                        }
                    }
                }
                if (visited.size() != structural.size()) {
                    failures.add(t.id + ": " + (structural.size() - visited.size()) + " floating/disconnected blocks");
                }
            }

            if (isWave2 && isStart && !isUnderground) {
                int minBase = Math.max(4, Math.min(t.sx, t.sz));
                if (y0Solid < minBase) {
                    failures.add(t.id + ": weak surface foundation skirt y0Solid=" + y0Solid + " < " + minBase);
                }
            }

            // Enclosed solid floor & ceiling check for Wave 2 underground dungeon pieces
            if (isWave2 && isUnderground && !airByCol.isEmpty()) {
                int interior = 0;
                int floored = 0;
                int roofed = 0;
                for (Map.Entry<Long, List<Integer>> ae : airByCol.entrySet()) {
                    long ck = ae.getKey();
                    int cx = (int) (ck >> 32);
                    int cz = (int) ck;
                    if (cx == 0 || cx == t.sx - 1 || cz == 0 || cz == t.sz - 1) {
                        continue;
                    }
                    List<Integer> sys = solidByCol.get(ck);
                    if (sys == null || sys.isEmpty()) {
                        continue;
                    }
                    int minAir = Collections.min(ae.getValue());
                    int maxAir = Collections.max(ae.getValue());
                    interior++;
                    boolean hasFloor = false;
                    boolean hasRoof = false;
                    for (int sy : sys) {
                        if (sy < minAir) hasFloor = true;
                        if (sy > maxAir) hasRoof = true;
                    }
                    if (hasFloor) floored++;
                    if (hasRoof) roofed++;
                }
                if (interior > 0) {
                    double floorPct = 100.0 * floored / interior;
                    double roofPct = 100.0 * roofed / interior;
                    if (floorPct < 90.0) {
                        failures.add(String.format(Locale.ROOT,
                                "%s: underground piece floor enclosure %.1f%% < 90%%", t.id, floorPct));
                    }
                    if (roofPct < 85.0) {
                        failures.add(String.format(Locale.ROOT,
                                "%s: underground piece roof enclosure %.1f%% < 85%%", t.id, roofPct));
                    }
                }
            }
        }

        assertTrue(failures.isEmpty(),
                "NBT palette / blockstate / skirt / enclosure failures (" + failures.size() + "):\n - "
                        + String.join("\n - ", failures.stream().limit(40).toList()));
    }

    // =========================================================================
    // 4. Template Pools, Biomes, MC 26.4 Loot Tables, Spawners & Boss Arenas
    // =========================================================================

    @Test
    void allTemplatePoolsBiomeTagsLootTablesSpawnersAndBossMegaArenasAreValid() throws IOException {
        List<String> failures = new ArrayList<>();
        Set<String> referencedNbts = new HashSet<>();

        // 4a. Validate every template_pool -> .nbt and fallback reference
        for (Map.Entry<String, JsonObject> pe : templatePools.entrySet()) {
            String poolId = pe.getKey();
            JsonObject pobj = pe.getValue();
            String fb = pobj.has("fallback") ? pobj.get("fallback").getAsString() : "";
            if (fb.isBlank()) {
                failures.add("template_pool/" + poolId + ": missing fallback");
            } else if (fb.startsWith(NS_PREFIX) && !templatePools.containsKey(fb.substring(NS_PREFIX.length()))) {
                failures.add("template_pool/" + poolId + ": missing fallback pool " + fb);
            }
            for (String nbtKey : poolToNbts.getOrDefault(poolId, Set.of())) {
                if (!parsedNbts.containsKey(nbtKey)) {
                    failures.add("template_pool/" + poolId + ": missing NBT " + nbtKey + ".nbt");
                } else {
                    referencedNbts.add(nbtKey);
                }
            }
        }
        for (String nbtKey : parsedNbts.keySet()) {
            if (!referencedNbts.contains(nbtKey)) {
                failures.add("Orphan NBT not referenced by any template_pool: " + nbtKey + ".nbt");
            }
        }

        // 4b. Validate every worldgen/structure/*.json biomes, terrain_adaptation, underground bounds & spawn_overrides
        for (Map.Entry<String, JsonObject> se : worldgenStructures.entrySet()) {
            String sid = se.getKey();
            JsonObject sObj = se.getValue();
            if (sObj.has("terrain_adaptation")) {
                String adapt = sObj.get("terrain_adaptation").getAsString();
                if (!SUPPORTED_TERRAIN_ADAPTATIONS.contains(adapt)) {
                    failures.add("structure/" + sid + ": invalid terrain_adaptation " + adapt);
                }
            }
            if (sObj.has("start_pool")) {
                String sp = sObj.get("start_pool").getAsString();
                if (!sp.startsWith(NS_PREFIX) || !templatePools.containsKey(sp.substring(NS_PREFIX.length()))) {
                    failures.add("structure/" + sid + ": missing start_pool " + sp);
                }
            }
            Set<String> biomes = resolveBiomes(sObj.get("biomes"));
            if (biomes.isEmpty()) {
                failures.add("structure/" + sid + ": biomes resolved to empty set");
            }
            for (String b : biomes) {
                if (b.startsWith(NS_PREFIX) && !diskBiomeIds.contains(b)) {
                    failures.add("structure/" + sid + ": unknown biome " + b);
                }
            }

            if (sObj.has("spawn_overrides") && sObj.get("spawn_overrides").isJsonObject()) {
                JsonObject so = sObj.getAsJsonObject("spawn_overrides");
                for (String cat : so.keySet()) {
                    JsonArray spawns = so.getAsJsonObject(cat).getAsJsonArray("spawns");
                    if (spawns == null) continue;
                    for (JsonElement el : spawns) {
                        JsonObject sp = el.getAsJsonObject();
                        String etype = sp.get("type").getAsString();
                        if (GIANT_BOSS_ENTITIES.contains(etype)) {
                            failures.add("structure/" + sid + ": giant boss forbidden in spawn_overrides: " + etype);
                        }
                        if (sp.has("minCount") || sp.has("maxCount")) {
                            failures.add("structure/" + sid + ": legacy minCount/maxCount in spawn_overrides");
                        }
                    }
                }
            }

            if (sid.startsWith("v3_str_dung_") || "v3_boss_arena_brood_nexus".equals(sid)) {
                String step = sObj.has("step") ? sObj.get("step").getAsString() : "";
                if (!"underground_structures".equals(step)) {
                    failures.add("structure/" + sid + ": underground structure must use step=underground_structures");
                }
            }
        }

        // 4c. Validate every chest/container LootTable and spawner entity in every .nbt
        Set<String> verifiedLoot = new HashSet<>();
        for (ParsedTemplate t : parsedNbts.values()) {
            for (BlockEntry b : t.blocks) {
                if (b.nbt == null) continue;
                Object rawLt = b.nbt.get("LootTable");
                if (rawLt instanceof String lt && !lt.isBlank()) {
                    if (lt.startsWith(NS_PREFIX)) {
                        String rel = lt.substring(NS_PREFIX.length());
                        if (!VALID_LATEX_PATH.matcher(rel).matches()) {
                            failures.add(t.id + " " + b.pos + ": invalid LootTable path " + lt);
                        } else {
                            Path ltPath = lootTableDir.resolve(rel + ".json");
                            if (!Files.isRegularFile(ltPath)) {
                                failures.add(t.id + " " + b.pos + ": missing loot_table/" + rel + ".json");
                            } else if (verifiedLoot.add(lt)) {
                                validateLootTable(lt, ltPath, failures);
                            }
                        }
                    }
                }
                if ("minecraft:spawner".equals(t.palette.get(b.state).id)) {
                    @SuppressWarnings("unchecked")
                    Map<String, Object> sd = (Map<String, Object>) b.nbt.get("SpawnData");
                    @SuppressWarnings("unchecked")
                    Map<String, Object> ent = sd != null ? (Map<String, Object>) sd.get("entity") : null;
                    String eid = ent != null && ent.get("id") != null ? String.valueOf(ent.get("id")) : "";
                    if (eid.isBlank()) {
                        failures.add(t.id + " " + b.pos + ": spawner missing SpawnData.entity.id");
                    } else if (GIANT_BOSS_ENTITIES.contains(eid)) {
                        failures.add(t.id + " " + b.pos + ": giant boss forbidden in mob spawner: " + eid);
                    }
                }
            }
        }

        // 4d. Verify all 6 Boss Mega-Arenas: exact summon altar + v3_struct_arena_sealed_trim + #latexcraft:v3_boss_arenas
        Set<String> bossArenaTagEntries = new HashSet<>();
        Path bossTagPath = dataRoot.resolve("tags/worldgen/structure/v3_boss_arenas.json");
        if (Files.isRegularFile(bossTagPath)) {
            JsonObject bt = parseJsonNoBom(bossTagPath);
            for (JsonElement el : bt.getAsJsonArray("values")) {
                bossArenaTagEntries.add(el.isJsonObject() ? el.getAsJsonObject().get("id").getAsString() : el.getAsString());
            }
        } else {
            failures.add("Missing merged structure tag: data/latexcraft/tags/worldgen/structure/v3_boss_arenas.json");
        }

        for (Map.Entry<String, String> ae : BOSS_ARENA_REQUIRED_ALTARS.entrySet()) {
            String arenaId = ae.getKey();
            String requiredAltar = ae.getValue();
            if (!bossArenaTagEntries.contains(NS_PREFIX + arenaId)) {
                failures.add("Boss arena " + arenaId + " missing from #latexcraft:v3_boss_arenas");
            }
            Set<String> blocksInArena = collectReachableBlocksForStructure(arenaId);
            if (!blocksInArena.contains(requiredAltar)) {
                failures.add("Boss arena " + arenaId + " missing summon altar " + requiredAltar);
            }
            if (!blocksInArena.contains("latexcraft:v3_struct_arena_sealed_trim")) {
                failures.add("Boss arena " + arenaId + " missing perimeter latexcraft:v3_struct_arena_sealed_trim");
            }
        }

        assertTrue(failures.isEmpty(),
                "Template pool / biome / loot / spawner / boss-arena failures (" + failures.size() + "):\n - "
                        + String.join("\n - ", failures.stream().limit(40).toList()));
    }

    // =========================================================================
    // 5. CristelLib 100% Parity Across ALL Structure Sets & Structures
    // =========================================================================

    @Test
    void cristelLibConfigsMaintainOneHundredPercentParityAcrossAllStructureSetsAndStructures() throws IOException {
        Path placementPath = cristelDir.resolve("structure_placement_config.json5");
        Path togglePath = cristelDir.resolve("structure_toggle_config.json5");
        assertTrue(Files.isRegularFile(placementPath), "Missing " + placementPath);
        assertTrue(Files.isRegularFile(togglePath), "Missing " + togglePath);

        String placementRaw = readUtf8NoBom(placementPath);
        String toggleRaw = readUtf8NoBom(togglePath);
        assertTrue(placementRaw.contains("Automatically generated by Cristel Lib"),
                "structure_placement_config.json5 missing CristelLib header");
        assertTrue(toggleRaw.contains("Automatically generated by Cristel Lib"),
                "structure_toggle_config.json5 missing CristelLib header");

        JsonObject placementCfg = parseJson5Object(placementRaw, placementPath);
        JsonObject toggleCfg = parseJson5Object(toggleRaw, togglePath);

        assertEquals(structureSets.keySet(), placementCfg.keySet(),
                "CristelLib structure_placement_config.json5 set keys mismatch worldgen/structure_set/*.json");
        assertEquals(structureSets.keySet(), toggleCfg.keySet(),
                "CristelLib structure_toggle_config.json5 set keys mismatch worldgen/structure_set/*.json");

        int totalEnabled = 0;
        for (Map.Entry<String, JsonObject> e : structureSets.entrySet()) {
            String setId = e.getKey();
            JsonObject ss = e.getValue();
            JsonObject pl = ss.getAsJsonObject("placement");
            JsonObject cPl = placementCfg.getAsJsonObject(setId);

            assertEquals(Set.of("salt", "separation", "spacing"), cPl.keySet(),
                    setId + ": unexpected keys in CristelLib placement config");
            assertEquals(pl.get("salt").getAsInt(), cPl.get("salt").getAsInt(), setId + ": salt mismatch");
            assertEquals(pl.get("spacing").getAsInt(), cPl.get("spacing").getAsInt(), setId + ": spacing mismatch");
            assertEquals(pl.get("separation").getAsInt(), cPl.get("separation").getAsInt(), setId + ": separation mismatch");

            JsonObject cTog = toggleCfg.getAsJsonObject(setId);
            Set<String> expectedMembers = new HashSet<>();
            for (JsonElement stEl : ss.getAsJsonArray("structures")) {
                String sid = stEl.getAsJsonObject().get("structure").getAsString().substring(NS_PREFIX.length());
                expectedMembers.add(sid);
                assertTrue(cTog.has(sid) && cTog.get(sid).isJsonPrimitive() && cTog.get(sid).getAsBoolean(),
                        "CristelLib toggle config missing/disabled structure '" + sid + "' in set '" + setId + "'");
                totalEnabled++;
            }
            assertEquals(expectedMembers, cTog.keySet(), setId + ": toggle members mismatch");
        }
        assertEquals(worldgenStructures.size(), totalEnabled,
                "CristelLib toggle config must enable all " + worldgenStructures.size() + " structures");
    }

    // =========================================================================
    // Helpers: Validation, Simulation, Blockstates & Pure-Java GZIP NBT Parser
    // =========================================================================

    private static Tier inferTier(String setId, List<String> members) {
        String s = setId.toLowerCase(Locale.ROOT);
        if (s.startsWith("v3_boss_arena") || members.stream().anyMatch(m -> m.startsWith("v3_boss_arena"))) {
            return Tier.V3_BOSS_ARENA;
        }
        if (s.startsWith("v3_str_col") || members.stream().anyMatch(m -> m.startsWith("v3_str_col"))) {
            return Tier.V3_COLOSSAL;
        }
        if (s.startsWith("v3_str_dung") || members.stream().anyMatch(m -> m.startsWith("v3_str_dung"))) {
            return Tier.V3_DUNGEON;
        }
        if (s.startsWith("v3_str_lg") || members.stream().anyMatch(m -> m.startsWith("v3_str_lg"))) {
            return Tier.V3_LARGE;
        }
        if (s.startsWith("v3_str_md") || members.stream().anyMatch(m -> m.startsWith("v3_str_md"))) {
            return Tier.V3_MEDIUM;
        }
        if (s.startsWith("v3_str_sm") || members.stream().anyMatch(m -> m.startsWith("v3_str_sm"))) {
            return Tier.V3_SMALL;
        }
        if (LEGACY_MEGA_SETS.contains(setId)) {
            return Tier.LEGACY_MEGA;
        }
        if (LEGACY_MAJOR_SETS.contains(setId)) {
            return Tier.LEGACY_MAJOR;
        }
        return Tier.LEGACY_MID;
    }

    private static boolean isUndergroundStructure(String sid, JsonObject sObj, Set<String> biomes) {
        String step = sObj.has("step") ? sObj.get("step").getAsString() : "surface_structures";
        if ("underground_structures".equals(step)
                || sid.startsWith("v3_str_dung_")
                || "v3_boss_arena_brood_nexus".equals(sid)) {
            return true;
        }
        return !biomes.isEmpty() && biomes.stream().allMatch(
                b -> b.contains("_cave_") || b.contains("cavern") || b.contains("magma_abyss") || b.contains("geode_caverns"));
    }

    private static Set<String> collectReachableBlocksForStructure(String arenaId) {
        JsonObject sObj = worldgenStructures.get(arenaId);
        if (sObj == null || !sObj.has("start_pool")) {
            return Set.of();
        }
        Set<String> blocks = new HashSet<>();
        Set<String> visitedPools = new HashSet<>();
        ArrayDeque<String> q = new ArrayDeque<>();
        String sp = sObj.get("start_pool").getAsString();
        if (sp.startsWith(NS_PREFIX)) {
            String key = sp.substring(NS_PREFIX.length());
            visitedPools.add(key);
            q.add(key);
        }
        while (!q.isEmpty()) {
            String pk = q.poll();
            for (String nbtKey : poolToNbts.getOrDefault(pk, Set.of())) {
                ParsedTemplate t = parsedNbts.get(nbtKey);
                if (t == null) continue;
                for (PaletteEntry pe : t.palette) {
                    blocks.add(pe.id);
                }
                for (BlockEntry b : t.blocks) {
                    if ("minecraft:jigsaw".equals(t.palette.get(b.state).id)
                            && b.nbt != null
                            && b.nbt.get("pool") instanceof String childPool
                            && childPool.startsWith(NS_PREFIX)) {
                        String ck = childPool.substring(NS_PREFIX.length());
                        if (visitedPools.add(ck) && templatePools.containsKey(ck)) {
                            q.add(ck);
                        }
                    }
                }
            }
        }
        return blocks;
    }

    private static void validateLootTable(String ltId, Path ltPath, List<String> failures) throws IOException {
        String raw = readUtf8NoBom(ltPath);
        if (raw.contains("latex_tree_seeds")) {
            failures.add("loot_table " + ltId + ": contains forbidden boss-exclusive latex_tree_seeds");
        }
        if (raw.contains("\"functions\"") || raw.contains("\"function\"")) {
            failures.add("loot_table " + ltId + ": uses legacy 'functions'/'function' instead of MC 26.4 'modifiers'/'modifier'");
        }
        JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
        JsonArray pools = obj.getAsJsonArray("pools");
        if (pools == null || pools.isEmpty()) {
            failures.add("loot_table " + ltId + ": missing or empty pools");
            return;
        }
        for (JsonElement pEl : pools) {
            JsonArray entries = pEl.getAsJsonObject().getAsJsonArray("entries");
            if (entries == null) continue;
            for (JsonElement eEl : entries) {
                JsonObject ent = eEl.getAsJsonObject();
                String etype = ent.has("type") ? ent.get("type").getAsString() : "minecraft:item";
                if (!"minecraft:item".equals(etype) || !ent.has("name")) continue;
                String item = ent.get("name").getAsString();
                if (item.startsWith(NS_PREFIX)) {
                    if (!latexItemIds.contains(item) && !latexBlockProps.containsKey(item)) {
                        failures.add("loot_table " + ltId + ": unknown LatexCraft item " + item);
                    }
                } else if (!VALID_MINECRAFT_ID.matcher(item).matches()) {
                    failures.add("loot_table " + ltId + ": malformed item ID " + item);
                }
            }
        }
    }

    private static void validatePaletteEntry(
            String nbtId,
            int idx,
            String blockId,
            Map<String, String> props,
            List<String> failures
    ) {
        if ("minecraft:chain".equals(blockId)) {
            failures.add(nbtId + " palette[" + idx + "]: legacy minecraft:chain forbidden in MC 26.4 (use minecraft:iron_chain)");
            return;
        }
        if (FORBIDDEN_BOSS_TREE_BLOCKS.contains(blockId)) {
            failures.add(nbtId + " palette[" + idx + "]: forbidden boss-exclusive tree block " + blockId);
            return;
        }
        if (FORBIDDEN_MULTI_COLUMN_TANKS.contains(blockId)) {
            failures.add(nbtId + " palette[" + idx + "]: multi-column tank breaks Jigsaw rotation: " + blockId);
            return;
        }

        Map<String, Set<String>> allowed;
        if (blockId.startsWith(NS_PREFIX)) {
            allowed = latexBlockProps.get(blockId);
            if (allowed == null) {
                failures.add(nbtId + " palette[" + idx + "]: unknown LatexCraft block '" + blockId + "'");
                return;
            }
        } else if (blockId.startsWith("minecraft:")) {
            if (!VALID_MINECRAFT_ID.matcher(blockId).matches()) {
                failures.add(nbtId + " palette[" + idx + "]: malformed vanilla block '" + blockId + "'");
                return;
            }
            allowed = resolveVanillaBlockProps(blockId);
            if (allowed == null) {
                failures.add(nbtId + " palette[" + idx + "]: unknown MC 26.4 vanilla block '" + blockId + "'");
                return;
            }
        } else {
            failures.add(nbtId + " palette[" + idx + "]: unexpected block namespace '" + blockId + "'");
            return;
        }

        for (Map.Entry<String, String> pe : props.entrySet()) {
            Set<String> vals = allowed.get(pe.getKey());
            if (vals == null) {
                failures.add(nbtId + " palette[" + idx + "] (" + blockId + "): invalid property '"
                        + pe.getKey() + "=" + pe.getValue() + "' (valid=" + allowed.keySet() + ")");
            } else if (!vals.contains(pe.getValue())) {
                failures.add(nbtId + " palette[" + idx + "] (" + blockId + "): invalid value '"
                        + pe.getValue() + "' for property '" + pe.getKey() + "' (valid=" + vals + ")");
            }
        }
    }

    private static Map<String, Set<String>> resolveVanillaBlockProps(String blockId) {
        if (vanillaBlockPropsCache.containsKey(blockId)) {
            return vanillaBlockPropsCache.get(blockId);
        }
        String stem = blockId.substring("minecraft:".length());
        String resource = "/assets/minecraft/blockstates/" + stem + ".json";
        try (InputStream is = openVanillaBlockstateStream(stem)) {
            if (is == null) {
                vanillaBlockPropsCache.put(blockId, null);
                return null;
            }
            JsonObject bs = JsonParser.parseString(new String(is.readAllBytes(), StandardCharsets.UTF_8)).getAsJsonObject();
            Map<String, Set<String>> pmap = parseBlockstateJson(bs);
            augmentVanillaProperties(stem, pmap);
            vanillaBlockPropsCache.put(blockId, pmap);
            return pmap;
        } catch (IOException ex) {
            throw new IllegalStateException("Failed reading vanilla blockstate " + resource, ex);
        }
    }

    private static InputStream openVanillaBlockstateStream(String stem) throws IOException {
        String absPath = "/assets/minecraft/blockstates/" + stem + ".json";
        String relPath = "assets/minecraft/blockstates/" + stem + ".json";

        // 1. Direct lookup inside the minecraft JPMS module / classloader (works under NeoForge FML unitTest)
        InputStream is = Blocks.class.getResourceAsStream(absPath);
        if (is != null) {
            return is;
        }
        ClassLoader mcCl = Blocks.class.getClassLoader();
        if (mcCl != null) {
            is = mcCl.getResourceAsStream(relPath);
            if (is != null) {
                return is;
            }
        }
        // 2. Fallback to test classloader (standalone javac/JUnit runs)
        is = StructureBalanceV3Test.class.getResourceAsStream(absPath);
        if (is != null) {
            return is;
        }
        // 3. Fallback to cached Minecraft JAR ZipFile (immune to JPMS resource encapsulation across all hosts)
        if (minecraftAssetsZip != null) {
            ZipEntry entry = minecraftAssetsZip.getEntry(relPath);
            if (entry != null) {
                return minecraftAssetsZip.getInputStream(entry);
            }
        }
        return null;
    }

    private static ZipFile locateMinecraftAssetsZip(Path modRoot) {
        List<Path> candidates = new ArrayList<>();
        try {
            CodeSource cs = Blocks.class.getProtectionDomain().getCodeSource();
            if (cs != null && cs.getLocation() != null) {
                URL url = cs.getLocation();
                if ("file".equals(url.getProtocol())) {
                    candidates.add(Path.of(url.toURI()));
                }
            }
        } catch (Exception ignored) {
            // Fall through to ModDev & Gradle cache locations
        }
        Path moddevDir = modRoot.resolve("build/moddev/artifacts");
        if (Files.isDirectory(moddevDir)) {
            try (Stream<Path> walk = Files.list(moddevDir)) {
                walk.filter(p -> p.getFileName().toString().startsWith("minecraft-patched-")
                                && p.getFileName().toString().endsWith(".jar")
                                && !p.getFileName().toString().endsWith("-sources.jar"))
                        .sorted()
                        .forEach(candidates::add);
            } catch (IOException ignored) {
                // Ignore
            }
        }
        Path home = Path.of(System.getProperty("user.home", "."));
        candidates.add(home.resolve(".gradle/caches/neoformruntime/artifacts/minecraft_26.4_client.jar"));
        candidates.add(home.resolve(".gradle/caches/neoformruntime/artifacts/minecraft_26.4.1_client.jar"));

        for (Path p : candidates) {
            if (Files.isRegularFile(p)) {
                try {
                    ZipFile zf = new ZipFile(p.toFile());
                    if (zf.getEntry("assets/minecraft/blockstates/air.json") != null) {
                        return zf;
                    }
                    zf.close();
                } catch (IOException ignored) {
                    // Try next candidate
                }
            }
        }
        return null;
    }

    private static Map<String, Map<String, Set<String>>> loadLatexBlockProperties(Path blockstatesDir) throws IOException {
        Map<String, Map<String, Set<String>>> map = new HashMap<>();
        try (Stream<Path> walk = Files.list(blockstatesDir)) {
            for (Path p : walk.filter(f -> f.getFileName().toString().endsWith(".json")).sorted().toList()) {
                String stem = p.getFileName().toString();
                stem = stem.substring(0, stem.length() - 5);
                JsonObject bs = parseJsonNoBom(p);
                Map<String, Set<String>> pmap = parseBlockstateJson(bs);
                augmentLatexProperties(stem, pmap);
                map.put(NS_PREFIX + stem, pmap);
            }
        }
        return map;
    }

    private static Map<String, Set<String>> parseBlockstateJson(JsonObject bs) {
        Map<String, Set<String>> pmap = new HashMap<>();
        if (bs.has("variants") && bs.get("variants").isJsonObject()) {
            for (String k : bs.getAsJsonObject("variants").keySet()) {
                if (k.isBlank()) continue;
                for (String part : k.split(",")) {
                    int eq = part.indexOf('=');
                    if (eq > 0) {
                        pmap.computeIfAbsent(part.substring(0, eq).trim(), x -> new HashSet<>())
                                .add(part.substring(eq + 1).trim());
                    }
                }
            }
        }
        if (bs.has("multipart") && bs.get("multipart").isJsonArray()) {
            for (JsonElement el : bs.getAsJsonArray("multipart")) {
                JsonObject mp = el.getAsJsonObject();
                if (mp.has("when")) {
                    walkMultipartWhen(mp.get("when"), pmap);
                }
            }
        }
        for (Map.Entry<String, Set<String>> e : pmap.entrySet()) {
            Set<String> vals = e.getValue();
            if (BOOL_VALS.containsAll(vals)) {
                vals.addAll(BOOL_VALS);
            } else if (WALL_SIDE_VALS.containsAll(vals) && (vals.contains("low") || vals.contains("tall"))) {
                vals.addAll(WALL_SIDE_VALS);
            }
        }
        return pmap;
    }

    private static void walkMultipartWhen(JsonElement when, Map<String, Set<String>> pmap) {
        if (when == null || !when.isJsonObject()) return;
        JsonObject obj = when.getAsJsonObject();
        for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
            String k = e.getKey();
            if ("OR".equals(k) || "AND".equals(k)) {
                if (e.getValue().isJsonArray()) {
                    for (JsonElement sub : e.getValue().getAsJsonArray()) {
                        walkMultipartWhen(sub, pmap);
                    }
                }
            } else {
                String raw = e.getValue().getAsString();
                for (String v : raw.split("\\|")) {
                    pmap.computeIfAbsent(k.trim(), x -> new HashSet<>()).add(v.trim());
                }
            }
        }
    }

    private static void augmentLatexProperties(String stem, Map<String, Set<String>> pmap) {
        if (stem.equals("liquid_latex_block") || stem.equals("black_liquid_latex_block")
                || stem.equals("white_liquid_latex_block") || stem.equals("liquid_goo_block")
                || stem.equals("molten_latex_block")) {
            addProps(pmap, "level", LIQUID_LEVEL_VALS);
        }
        if (stem.endsWith("_stairs") || (pmap.containsKey("half") && pmap.containsKey("shape"))) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "half", HALF_VALS);
            addProps(pmap, "shape", STAIR_SHAPE_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.endsWith("_slab")) {
            addProps(pmap, "type", SLAB_TYPE_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.endsWith("_wall") && !stem.equals("reinforced_prison_wall") && !stem.equals("padded_cell_wall")) {
            for (String d : CARDINAL_VALS) addProps(pmap, d, WALL_SIDE_VALS);
            addProps(pmap, "up", BOOL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.endsWith("_door") && !stem.endsWith("_trapdoor")) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "half", DOUBLE_HALF_VALS);
            addProps(pmap, "hinge", HINGE_VALS);
            addProps(pmap, "open", BOOL_VALS);
            addProps(pmap, "powered", BOOL_VALS);
        }
        if (stem.endsWith("_trapdoor")) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "half", HALF_VALS);
            addProps(pmap, "open", BOOL_VALS);
            addProps(pmap, "powered", BOOL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.endsWith("_fence") || stem.endsWith("_bars") || stem.endsWith("_pane")
                || stem.endsWith("_railing") || stem.equals("rubber_cage")) {
            for (String d : CARDINAL_VALS) addProps(pmap, d, BOOL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.endsWith("_fence_gate")) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "in_wall", BOOL_VALS);
            addProps(pmap, "open", BOOL_VALS);
            addProps(pmap, "powered", BOOL_VALS);
        }
        if (stem.endsWith("_leaves")) {
            addProps(pmap, "distance", LEAVES_DIST_VALS);
            addProps(pmap, "persistent", BOOL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.endsWith("_sapling")) {
            addProps(pmap, "stage", Set.of("0", "1"));
        }
        if (stem.startsWith("v3_decor_pressurized_pipe") || stem.startsWith("v3_decor_pipe_")) {
            for (String d : ALL_FACING_VALS) addProps(pmap, d, BOOL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
            addProps(pmap, "pressurized", BOOL_VALS);
        }
        if (stem.startsWith("v3_decor_") && !stem.endsWith("_door")) {
            addProps(pmap, "waterlogged", BOOL_VALS);
            if (stem.equals("v3_decor_jelly_lantern") || stem.equals("v3_decor_abyssal_sonar_buoy")
                    || stem.equals("v3_decor_sunken_anchor_pillar") || stem.equals("v3_decor_tide_brazier")) {
                addProps(pmap, "latex_fluid", LATEX_FLUID_VALS);
            }
            if (pmap.containsKey("facing")) {
                addProps(pmap, "mode", Set.of("0", "1", "2"));
            }
        }
        if (stem.startsWith("v3_flora_")
                || stem.equals("banyan_rubber_aerial_root")
                || stem.equals("weeping_white_latex_vine")
                || stem.equals("tendril_mangrove_roots")
                || (stem.startsWith("v3_geo_gem_") && !stem.endsWith("_budding_core"))
                || stem.startsWith("v3_geo_spire_")) {
            addProps(pmap, "waterlogged", BOOL_VALS);
            addProps(pmap, "latex_fluid", LATEX_FLUID_VALS);
        }
        if (stem.endsWith("_summon_altar")) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
            if (stem.contains("kraken")) {
                addProps(pmap, "latex_fluid", LATEX_FLUID_VALS);
            }
            if (stem.contains("goomother")) {
                addProps(pmap, "activated", BOOL_VALS);
            }
        }
        if (stem.equals("latex_tank_small")) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "part", Set.of("bottom", "middle", "top", "single"));
            addProps(pmap, "liquid", Set.of("empty", "black_latex", "white_latex", "goo"));
            addProps(pmap, "controller", BOOL_VALS);
        }
        if (stem.equals("velvet_alchemy_cauldron")) {
            addProps(pmap, "brew_mode", Set.of("0", "1", "2", "3"));
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.equals("crystal_resonance_bell") || stem.equals("abyssal_tentacle_fountain")) {
            addProps(pmap, "note", Set.of("0", "1", "2", "3", "4"));
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.equals("gilded_bookshelf_archive")) {
            addProps(pmap, "mode", Set.of("0", "1", "2", "3", "4"));
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.equals("volcanic_obsidian_vent_cap")) {
            addProps(pmap, "waterlogged", BOOL_VALS);
            addProps(pmap, "latex_fluid", LATEX_FLUID_VALS);
        }
        if ((pmap.containsKey("facing") || pmap.containsKey("hanging") || pmap.containsKey("part") || pmap.containsKey("latex_fluid"))
                && !stem.endsWith("_door") && !stem.endsWith("_vacbed") && !stem.endsWith("_cross")
                && !stem.startsWith("latex_tank_")
                && !Set.of("latex_tap", "latex_valve_wheel", "latex_shower", "latex_specimen_jar", "containment_monitor_terminal").contains(stem)) {
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.contains("anemone") || stem.contains("coral") || stem.contains("kelp") || stem.contains("sea_fan")
                || stem.contains("tube_worm") || stem.contains("reed_stalk") || stem.contains("lily_pad")
                || stem.contains("pebbles") || stem.contains("shell_cluster") || stem.contains("vent_chimney")
                || stem.contains("stalactite") || stem.contains("stalagmite") || stem.contains("geode_bud")
                || stem.contains("crystal_cluster") || stem.contains("crystal_step_stone") || stem.contains("bonsai_pot")
                || stem.contains("lotus_lantern") || stem.contains("tall_fern") || stem.contains("mushroom")
                || stem.contains("fungus") || stem.contains("orchid") || stem.contains("brazier")
                || stem.contains("lantern") || stem.contains("chandelier") || stem.contains("candelabra")
                || stem.contains("sconce") || stem.contains("globe") || stem.contains("plinth")
                || stem.contains("pedestal") || stem.contains("urn") || stem.contains("statue")
                || stem.contains("banner") || stem.contains("organ") || stem.contains("throne")
                || stem.contains("sofa") || stem.contains("ottoman") || stem.contains("canopy_bed")
                || stem.contains("curtain") || stem.contains("drape") || stem.contains("carpet")
                || stem.contains("hearth") || stem.contains("prism_lamp") || stem.contains("holo_projector")
                || stem.contains("fountain") || stem.contains("desk") || stem.contains("monitor")
                || stem.contains("display_case") || stem.contains("specimen_tube") || stem.contains("pressure_gauge")
                || stem.contains("containment_sign") || stem.contains("window_frame") || stem.contains("arch_trim")
                || stem.contains("stained_glass_window") || stem.contains("balustrade") || stem.contains("stake")
                || stem.contains("obelisk") || stem.contains("waystone") || stem.contains("beacon")
                || stem.contains("anvil") || stem.contains("cell_light_strip") || stem.contains("catwalk")
                || stem.contains("grate") || stem.contains("sapling_cluster") || stem.contains("tether_post")) {
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
    }

    private static void augmentVanillaProperties(String stem, Map<String, Set<String>> pmap) {
        if ("water".equals(stem) || "lava".equals(stem)) {
            addProps(pmap, "level", LIQUID_LEVEL_VALS);
        }
        if ("chest".equals(stem) || "trapped_chest".equals(stem)) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "type", Set.of("single", "left", "right"));
            addProps(pmap, "waterlogged", BOOL_VALS);
        } else if ("ender_chest".equals(stem)) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        } else if ("shulker_box".equals(stem) || stem.endsWith("_shulker_box")) {
            addProps(pmap, "facing", ALL_FACING_VALS);
        } else if ("barrel".equals(stem)) {
            addProps(pmap, "facing", ALL_FACING_VALS);
            addProps(pmap, "open", BOOL_VALS);
        } else if ("bell".equals(stem)) {
            addProps(pmap, "powered", BOOL_VALS);
        } else if ("lectern".equals(stem)) {
            addProps(pmap, "has_book", BOOL_VALS);
            addProps(pmap, "powered", BOOL_VALS);
        } else if ("jigsaw".equals(stem)) {
            addProps(pmap, "orientation", JIGSAW_ORIENTATIONS);
        } else if (stem.endsWith("_banner") && !stem.endsWith("_wall_banner")) {
            addProps(pmap, "rotation", ROTATION_16_VALS);
        } else if (stem.endsWith("_wall_banner")) {
            addProps(pmap, "facing", CARDINAL_VALS);
        } else if (stem.endsWith("_sign") && !stem.endsWith("_wall_sign") && !stem.endsWith("_hanging_sign")) {
            addProps(pmap, "rotation", ROTATION_16_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        } else if (stem.endsWith("_wall_sign") || stem.endsWith("_wall_hanging_sign")) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        } else if (stem.endsWith("_hanging_sign")) {
            addProps(pmap, "attached", BOOL_VALS);
            addProps(pmap, "rotation", ROTATION_16_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        } else if (stem.endsWith("_head") || stem.endsWith("_skull")) {
            if (stem.contains("_wall_")) {
                addProps(pmap, "facing", CARDINAL_VALS);
            } else {
                addProps(pmap, "rotation", ROTATION_16_VALS);
            }
            addProps(pmap, "powered", BOOL_VALS);
        } else if (stem.endsWith("_bed")) {
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "occupied", BOOL_VALS);
            addProps(pmap, "part", Set.of("head", "foot"));
        } else if ("decorated_pot".equals(stem)) {
            addProps(pmap, "cracked", BOOL_VALS);
            addProps(pmap, "facing", CARDINAL_VALS);
            addProps(pmap, "waterlogged", BOOL_VALS);
        } else if ("conduit".equals(stem) || "heavy_core".equals(stem)) {
            addProps(pmap, "waterlogged", BOOL_VALS);
        } else if ("kelp".equals(stem)) {
            addProps(pmap, "age", intRangeSet(0, 25));
        } else if ("bubble_column".equals(stem)) {
            addProps(pmap, "drag", BOOL_VALS);
        }

        if (stem.endsWith("_stairs") || stem.endsWith("_slab")
                || (stem.endsWith("_wall") && !stem.endsWith("_wall_torch") && !stem.endsWith("_wall_sign") && !stem.endsWith("_wall_banner"))
                || stem.endsWith("_fence") || stem.endsWith("_pane") || stem.endsWith("_bars")
                || stem.endsWith("_trapdoor") || stem.endsWith("_leaves") || stem.endsWith("_lantern")
                || "lantern".equals(stem) || "soul_lantern".equals(stem) || stem.endsWith("_chain")
                || stem.endsWith("_grate") || stem.endsWith("_candle") || "candle".equals(stem)
                || stem.endsWith("_coral") || stem.endsWith("_coral_fan") || stem.endsWith("_coral_wall_fan")
                || stem.endsWith("_rail") || "rail".equals(stem)
                || Set.of("ladder", "lightning_rod", "scaffolding", "sea_pickle",
                        "big_dripleaf", "big_dripleaf_stem", "small_dripleaf",
                        "glow_lichen", "hanging_roots", "mangrove_roots",
                        "pointed_dripstone", "amethyst_cluster",
                        "large_amethyst_bud", "medium_amethyst_bud", "small_amethyst_bud",
                        "campfire", "soul_campfire", "light", "barrier", "cobweb").contains(stem)) {
            addProps(pmap, "waterlogged", BOOL_VALS);
        }
        if (stem.endsWith("_leaves")) {
            addProps(pmap, "distance", LEAVES_DIST_VALS);
            addProps(pmap, "persistent", BOOL_VALS);
        }
        if ((stem.endsWith("_door") && !stem.endsWith("_trapdoor"))
                || stem.endsWith("_trapdoor") || stem.endsWith("_fence_gate") || "lightning_rod".equals(stem)) {
            addProps(pmap, "powered", BOOL_VALS);
        }
        if ("campfire".equals(stem) || "soul_campfire".equals(stem)) {
            addProps(pmap, "signal_fire", BOOL_VALS);
        }
        if ("light".equals(stem)) {
            addProps(pmap, "level", LIQUID_LEVEL_VALS);
        }
        if (stem.endsWith("_wall") && pmap.containsKey("north")
                && (pmap.get("north").contains("low") || pmap.get("north").contains("tall"))) {
            for (String d : CARDINAL_VALS) addProps(pmap, d, WALL_SIDE_VALS);
            addProps(pmap, "up", BOOL_VALS);
        }
    }

    private static void addProps(Map<String, Set<String>> pmap, String key, Set<String> vals) {
        pmap.computeIfAbsent(key, k -> new HashSet<>()).addAll(vals);
    }

    private static Set<String> intRangeSet(int lo, int hi) {
        Set<String> s = new HashSet<>();
        for (int i = lo; i <= hi; i++) s.add(String.valueOf(i));
        return Set.copyOf(s);
    }

    private static Set<String> resolveBiomes(JsonElement biomesEl) throws IOException {
        Set<String> out = new LinkedHashSet<>();
        if (biomesEl == null) return out;
        if (biomesEl.isJsonPrimitive()) {
            resolveBiomeRef(biomesEl.getAsString(), out, new HashSet<>());
        } else if (biomesEl.isJsonArray()) {
            for (JsonElement el : biomesEl.getAsJsonArray()) {
                resolveBiomeRef(el.getAsString(), out, new HashSet<>());
            }
        }
        return out;
    }

    private static void resolveBiomeRef(String ref, Set<String> out, Set<String> visited) throws IOException {
        if (ref.startsWith("#latexcraft:")) {
            if (!visited.add(ref)) return;
            Path tagPath = dataRoot.resolve("tags/worldgen/biome/" + ref.substring("#latexcraft:".length()) + ".json");
            if (!Files.isRegularFile(tagPath)) return;
            JsonObject obj = parseJsonNoBom(tagPath);
            for (JsonElement v : obj.getAsJsonArray("values")) {
                String id = v.isJsonObject() ? v.getAsJsonObject().get("id").getAsString() : v.getAsString();
                resolveBiomeRef(id, out, visited);
            }
        } else {
            out.add(ref);
        }
    }

    private static int[] mcRandomSpreadChunk(
            long worldSeed, int rx, int rz, int spacing, int separation, int salt, String spreadType
    ) {
        long lcgSeed = rx * 341873128712L + rz * 132897987541L + worldSeed + salt;
        long state = (lcgSeed ^ 25214903917L) & ((1L << 48) - 1L);
        int bound = Math.max(1, spacing - separation);
        long[] s = {state};
        int ox;
        int oz;
        if ("triangular".equals(spreadType)) {
            ox = (nextInt(s, bound) + nextInt(s, bound)) / 2;
            oz = (nextInt(s, bound) + nextInt(s, bound)) / 2;
        } else {
            ox = nextInt(s, bound);
            oz = nextInt(s, bound);
        }
        return new int[]{rx * spacing + ox, rz * spacing + oz};
    }

    private static int nextInt(long[] state, int bound) {
        if ((bound & -bound) == bound) {
            state[0] = (state[0] * 25214903917L + 11L) & ((1L << 48) - 1L);
            return (int) ((bound * (state[0] >>> 17)) >> 31);
        }
        while (true) {
            state[0] = (state[0] * 25214903917L + 11L) & ((1L << 48) - 1L);
            int bits = (int) (state[0] >>> 17);
            int val = bits % bound;
            if (bits - val + (bound - 1) >= 0) {
                return val;
            }
        }
    }

    private static void computeBiomeFractions(
            Path dimPath, Map<String, Double> surfOut, Map<String, Double> caveOut
    ) throws IOException {
        JsonObject dim = parseJsonNoBom(dimPath);
        JsonArray entries = dim.getAsJsonObject("generator").getAsJsonObject("biome_source").getAsJsonArray("biomes");
        record Box(String id, double[] c, double[] e, double[] t, double[] h, double[] w, double[] d, double off) {}
        List<Box> boxes = new ArrayList<>(entries.size());
        for (JsonElement el : entries) {
            JsonObject o = el.getAsJsonObject();
            JsonObject p = o.getAsJsonObject("parameters");
            boxes.add(new Box(
                    o.get("biome").getAsString(),
                    parseRange(p.get("continentalness")),
                    parseRange(p.get("erosion")),
                    parseRange(p.get("temperature")),
                    parseRange(p.get("humidity")),
                    parseRange(p.get("weirdness")),
                    parseRange(p.get("depth")),
                    p.get("offset").getAsDouble()
            ));
        }

        double[] surfDepths = {0.0};
        double[] caveDepths = {0.45, 0.85};
        for (int pass = 0; pass < 2; pass++) {
            double[] ds = pass == 0 ? surfDepths : caveDepths;
            Map<String, Double> out = pass == 0 ? surfOut : caveOut;
            Random rng = new Random(pass == 0 ? 0xA11CEL : 0xCA7E5L);
            int n = 10_000;
            Map<String, Integer> counts = new HashMap<>();
            for (int i = 0; i < n; i++) {
                double c = Math.max(-1.0, Math.min(1.0, rng.nextGaussian() * 0.45));
                double e = Math.max(-1.0, Math.min(1.0, rng.nextGaussian() * 0.45));
                double t = Math.max(-1.0, Math.min(1.0, rng.nextGaussian() * 0.45));
                double h = Math.max(-1.0, Math.min(1.0, rng.nextGaussian() * 0.45));
                double w = Math.max(-1.0, Math.min(1.0, rng.nextGaussian() * 0.45));
                double d = ds[i % ds.length];
                String best = null;
                double bestSq = Double.POSITIVE_INFINITY;
                for (Box b : boxes) {
                    double dc = adist(c, b.c), de = adist(e, b.e), dt = adist(t, b.t);
                    double dh = adist(h, b.h), dw = adist(w, b.w), dd = adist(d, b.d);
                    double sq = dc * dc + de * de + dt * dt + dh * dh + dw * dw + dd * dd + b.off * b.off;
                    if (sq < bestSq) {
                        bestSq = sq;
                        best = b.id;
                        if (sq == 0.0) break;
                    }
                }
                counts.merge(best, 1, Integer::sum);
            }
            for (Map.Entry<String, Integer> ce : counts.entrySet()) {
                out.put(ce.getKey(), ce.getValue() / (double) n);
            }
        }
    }

    private static double adist(double v, double[] r) {
        return v < r[0] ? r[0] - v : (v > r[1] ? v - r[1] : 0.0);
    }

    private static double[] parseRange(JsonElement el) {
        if (el.isJsonPrimitive()) {
            double v = el.getAsDouble();
            return new double[]{v, v};
        }
        JsonArray a = el.getAsJsonArray();
        return new double[]{a.get(0).getAsDouble(), a.get(1).getAsDouble()};
    }

    private static Set<String> loadLatexItemIds(Path assetsDir) throws IOException {
        Set<String> out = new HashSet<>();
        Path itemsDir = assetsDir.resolve("items");
        if (Files.isDirectory(itemsDir)) {
            try (Stream<Path> walk = Files.list(itemsDir)) {
                walk.filter(p -> p.getFileName().toString().endsWith(".json"))
                        .forEach(p -> {
                            String fn = p.getFileName().toString();
                            out.add(NS_PREFIX + fn.substring(0, fn.length() - 5));
                        });
            }
        }
        return out;
    }

    private static Set<String> loadDiskBiomes(Path biomeDir) throws IOException {
        Set<String> out = new HashSet<>();
        try (Stream<Path> walk = Files.list(biomeDir)) {
            walk.filter(p -> Files.isRegularFile(p)
                            && p.getFileName().toString().endsWith(".json")
                            && !p.getFileName().toString().startsWith("_"))
                    .forEach(p -> {
                        String fn = p.getFileName().toString();
                        out.add(NS_PREFIX + fn.substring(0, fn.length() - 5));
                    });
        }
        return out;
    }

    private static Map<String, JsonObject> loadJsonMap(Path dir, boolean recursive) throws IOException {
        Map<String, JsonObject> out = new LinkedHashMap<>();
        try (Stream<Path> walk = recursive ? Files.walk(dir) : Files.list(dir)) {
            List<Path> files = walk
                    .filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList();
            for (Path p : files) {
                out.put(toRelId(dir, p, ".json"), parseJsonNoBom(p));
            }
        }
        return out;
    }

    private static Map<String, Set<String>> extractPoolNbtRefs(Map<String, JsonObject> pools) {
        Map<String, Set<String>> out = new LinkedHashMap<>();
        for (Map.Entry<String, JsonObject> e : pools.entrySet()) {
            Set<String> locs = new LinkedHashSet<>();
            JsonArray elements = e.getValue().getAsJsonArray("elements");
            if (elements != null) {
                for (JsonElement wrapEl : elements) {
                    JsonObject el = wrapEl.getAsJsonObject().getAsJsonObject("element");
                    if (el == null) continue;
                    String etype = el.has("element_type") ? el.get("element_type").getAsString() : "";
                    if ("minecraft:empty_pool_element".equals(etype)) continue;
                    if ("minecraft:list_pool_element".equals(etype) && el.has("elements")) {
                        for (JsonElement sub : el.getAsJsonArray("elements")) {
                            addPoolLoc(sub.getAsJsonObject(), locs);
                        }
                    } else {
                        addPoolLoc(el, locs);
                    }
                }
            }
            out.put(e.getKey(), locs);
        }
        return out;
    }

    private static void addPoolLoc(JsonObject el, Set<String> out) {
        if (el.has("location") && el.get("location").isJsonPrimitive()) {
            String loc = el.get("location").getAsString();
            if (loc.startsWith(NS_PREFIX)) {
                out.add(loc.substring(NS_PREFIX.length()));
            }
        }
    }

    private static String toRelId(Path base, Path file, String suffix) {
        String rel = base.relativize(file).toString().replace('\\', '/');
        return rel.substring(0, rel.length() - suffix.length());
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && raw[0] == (byte) 0xEF
                        && raw[1] == (byte) 0xBB
                        && raw[2] == (byte) 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        JsonElement el = JsonParser.parseString(readUtf8NoBom(path));
        assertTrue(el.isJsonObject(), "Expected JSON object in " + path);
        return el.getAsJsonObject();
    }

    private static JsonObject parseJson5Object(String raw, Path path) {
        String cleaned = BLOCK_COMMENT.matcher(raw).replaceAll("");
        cleaned = LINE_COMMENT.matcher(cleaned).replaceAll("");
        JsonElement el = JsonParser.parseString(cleaned);
        assertTrue(el.isJsonObject(), "Expected JSON5 object in " + path);
        return el.getAsJsonObject();
    }

    private record BlockPos(int x, int y, int z) {
        @Override
        public String toString() {
            return "(" + x + "," + y + "," + z + ")";
        }
    }

    private record PaletteEntry(String id, Map<String, String> props) {}

    private record BlockEntry(BlockPos pos, int state, Map<String, Object> nbt) {}

    private record ParsedTemplate(
            String id, int dataVersion, int sx, int sy, int sz,
            List<PaletteEntry> palette, List<BlockEntry> blocks
    ) {}

    @SuppressWarnings("unchecked")
    private static ParsedTemplate parseGzipNbtTemplate(String id, Path nbtPath) throws IOException {
        byte[] raw = Files.readAllBytes(nbtPath);
        assertTrue(raw.length > 18 && raw[0] == (byte) 0x1F && raw[1] == (byte) 0x8B,
                id + ": invalid GZIP header");

        Map<String, Object> root;
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(
                new GZIPInputStream(new ByteArrayInputStream(raw))))) {
            assertEquals(10, in.readUnsignedByte(), id + ": NBT root must be TAG_Compound");
            in.readUTF();
            root = (Map<String, Object>) readTagPayload(in, 10);
        }

        int dataVersion = ((Number) root.get("DataVersion")).intValue();
        List<Integer> size = (List<Integer>) root.get("size");
        List<Map<String, Object>> rawPalette = root.get("palette") instanceof List<?> pl
                ? (List<Map<String, Object>>) pl
                : (List<Map<String, Object>>) ((List<?>) root.get("palettes")).get(0);

        List<PaletteEntry> palette = new ArrayList<>(rawPalette.size());
        for (Map<String, Object> pe : rawPalette) {
            assertFalse(pe.containsKey("Name"), id + ": legacy palette key 'Name' forbidden in MC 26.4");
            assertFalse(pe.containsKey("Properties"), id + ": legacy palette key 'Properties' forbidden in MC 26.4");
            String bid = (String) pe.get("id");
            assertNotNull(bid, id + ": palette entry missing 'id'");
            Map<String, String> props = new HashMap<>();
            if (pe.get("properties") instanceof Map<?, ?> rp) {
                for (Map.Entry<?, ?> e : rp.entrySet()) {
                    props.put(String.valueOf(e.getKey()), String.valueOf(e.getValue()));
                }
            }
            palette.add(new PaletteEntry(bid, Collections.unmodifiableMap(props)));
        }

        List<Map<String, Object>> rawBlocks = (List<Map<String, Object>>) root.get("blocks");
        List<BlockEntry> blocks = new ArrayList<>(rawBlocks.size());
        for (Map<String, Object> bm : rawBlocks) {
            List<Integer> p = (List<Integer>) bm.get("pos");
            blocks.add(new BlockEntry(
                    new BlockPos(p.get(0), p.get(1), p.get(2)),
                    ((Number) bm.get("state")).intValue(),
                    (Map<String, Object>) bm.get("nbt")
            ));
        }

        return new ParsedTemplate(id, dataVersion, size.get(0), size.get(1), size.get(2), palette, blocks);
    }

    private static Object readTagPayload(DataInputStream in, int tagType) throws IOException {
        return switch (tagType) {
            case 0 -> null;
            case 1 -> in.readByte();
            case 2 -> in.readShort();
            case 3 -> in.readInt();
            case 4 -> in.readLong();
            case 5 -> in.readFloat();
            case 6 -> in.readDouble();
            case 7 -> {
                byte[] arr = new byte[in.readInt()];
                in.readFully(arr);
                yield arr;
            }
            case 8 -> in.readUTF();
            case 9 -> {
                int et = in.readUnsignedByte();
                int len = in.readInt();
                List<Object> list = new ArrayList<>(Math.max(0, len));
                for (int i = 0; i < len; i++) list.add(readTagPayload(in, et));
                yield list;
            }
            case 10 -> {
                Map<String, Object> map = new LinkedHashMap<>();
                while (true) {
                    int ct = in.readUnsignedByte();
                    if (ct == 0) break;
                    map.put(in.readUTF(), readTagPayload(in, ct));
                }
                yield map;
            }
            case 11 -> {
                int[] arr = new int[in.readInt()];
                for (int i = 0; i < arr.length; i++) arr[i] = in.readInt();
                yield arr;
            }
            case 12 -> {
                long[] arr = new long[in.readInt()];
                for (int i = 0; i < arr.length; i++) arr[i] = in.readLong();
                yield arr;
            }
            default -> throw new IOException("Unsupported NBT tag type: " + tagType);
        };
    }
}
