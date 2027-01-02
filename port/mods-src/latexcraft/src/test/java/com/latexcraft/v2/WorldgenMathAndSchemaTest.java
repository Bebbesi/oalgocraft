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
import java.awt.Color;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.core.particles.SimpleParticleType;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Wave 4/5 + Wave 5/5 worldgen schema, atmospheric palette cohesion, terrain LabPBR 1.3,
 * and mathematical invariants lock-in suite for the Latex Dimension.
 *
 * <p>Parses all {@code dimension}, {@code dimension_type}, {@code noise_settings},
 * {@code density_function}, {@code material_rule}, all 6 {@code biome} JSONs under
 * {@code data/latexcraft/}, and all 9 terrain block texture sets (14 diffuse + 28 LabPBR
 * {@code _s}/{@code _n} maps = 42 PNGs) under {@code assets/latexcraft/textures/block/}.
 */
class WorldgenMathAndSchemaTest {

    private static final Pattern HEX_RGB_6 = Pattern.compile("^#[0-9a-fA-F]{6}$");
    private static final Pattern HEX_ARGB_8 = Pattern.compile("^#[0-9a-fA-F]{8}$");

    private static final int VANILLA_DECORATION_STEPS = 11;

    private static final Set<String> SUBTERRANEAN_CAVERN_BIOMES = Set.of(
            "bioluminescent_geode_caverns",
            "obsidian_magma_abyss"
    );

    private static final List<String> TERRAIN_FULL_TILING_12 = List.of(
            "dim_rubber_grass_top",
            "dim_rubber_grass_bottom",
            "glossy_obsidian_turf_top",
            "glossy_obsidian_turf_bottom",
            "latex_basin_mud",
            "rubber_waste_rock",
            "vulcanized_cobble",
            "citadel_slate_block",
            "crimson_resin_stone",
            "vulcanized_basalt_top",
            "vulcanized_basalt_side",
            "metallic_rubber_shale"
    );

    private static final List<String> TERRAIN_SIDE_CAP_2 = List.of(
            "dim_rubber_grass_side",
            "glossy_obsidian_turf_side"
    );

    private static final List<String> CANONICAL_NINE_DIMENSION_MOBS = List.of(
            ModIdsV2.GOO_SLIME_STALKER,
            ModIdsV2.LATEX_DRONE,
            ModIdsV2.LATEX_CULTIST,
            ModIdsV2.LATEX_PROWLER,
            ModIdsV2.RUBBER_WEAVER,
            ModIdsV2.GOO_SWOOPER,
            ModIdsV2.VULCANIZED_JUGGERNAUT,
            ModIdsV2.SPIRE_SENTINEL,
            ModIdsV2.ABYSSAL_GOO_HOUND
    );

    private static final List<String> CANONICAL_57_PLACED_FEATURES = List.of(
            "giant_latex_sequoia",
            "weeping_goo_willow",
            "crimson_resin_tree",
            "latex_tree_wild",
            "rubber_bush_patch",
            "glowing_resin_bush_patch",
            "giant_latex_mushroom_patch",
            "hanging_goo_tendril_patch",
            "metallic_fern_patch",
            "glossy_tall_grass_patch",
            "resin_lotus_patch",
            "rubber_boulder_patch",
            "rose_crystal_spire_patch",
            "goo_reed_patch",
            "latex_bulb_patch",
            "rubber_fern_patch",
            "black_latex_mushroom_patch",
            "obsidian_crystal_cluster",
            "containment_spire_cluster",
            "liquid_goo_pool",
            "white_latex_spring",
            // Phase 3: 18 new surface geology, flora & mega-tree features
            "chrome_cathedral_tree",
            "crimson_coral_bonsai",
            "giant_rose_mushroom",
            "hexagonal_basalt_columns",
            "latex_crystal_geode",
            "glossy_pebble_patch",
            "cracked_goo_vent_field",
            "striated_strata_veins",
            "amber_resin_deposits",
            "crystal_outcrop_patch",
            "velvet_rubber_blossom_patch",
            "chrome_orchid_patch",
            "luminous_goo_bell_patch",
            "rubber_clover_carpet_patch",
            "metallic_bramble_patch",
            "crimson_spore_cap_patch",
            "latex_pitcher_plant_patch",
            "rubber_lily_cluster_patch",
            // Track A: 10 underground cave features
            "cave_subterranean_goo_pools",
            "cave_basalt_rib_pillars",
            "cave_dripping_stalactites",
            "cave_stalagmite_spires",
            "cave_crystal_ceiling_clusters",
            "cave_hanging_goo_curtains",
            "cave_white_latex_springs",
            "cave_giant_rose_mushroom",
            "cave_luminous_mushroom_groves",
            "cave_bioluminescent_floor_oasis",
            // Track D: 3 sculptural mega-flora/megalith + 5 waterfall/lagoon/cairn/geyser features
            "p3w_obsidian_weeping_colossus",
            "p3w_fallen_chrome_log",
            "p3w_crystal_megalith_spire",
            "p3w_water_pearlescent_marsh_pools",
            "p3w_water_obsidian_boulder_cairn",
            "p3w_water_resin_geyser_mound",
            "p3w_water_white_latex_cliff_waterfall",
            "p3w_water_goo_canyon_cascade",
            // Wave v1.0.61 Track H: 4 aquatic/exotic lagoon & canyon features
            "v61_aquatic_coral_anemone_bed",
            "v61_floating_lotus_lantern_patch",
            "v61_abyssal_kelp_vent_grove",
            "v61_weeping_crystal_curtain_hang",
            // Wave v1.0.62 Track L: 3 living-world moss, lantern vine & crystal geode features
            "v62_velvet_moss_carpets",
            "v62_crimson_lantern_vines",
            "v62_crystal_geode_buds",
            // Wave v1.0.64 Centennial Nature & Flora: 6 inline MC 26.4 worldgen features
            "v64_bioluminescent_mushroom_grove",
            "v64_amethyst_crystal_arch",
            "v64_weeping_rose_vine_curtain",
            "v64_underwater_tube_worm_reef",
            "v64_mossy_obsidian_boulder_outcrop",
            "v64_velvet_orchid_meadow",
            // Wave v1.0.65 Primordial Pantheon: 8 signature exotic tree, cavern & hydrothermal reef features
            "v65_imperial_obsidian_banyan_tree",
            "v65_crystalline_prism_sequoia",
            "v65_crimson_bonsai_arch_grove",
            "v65_floating_amethyst_monolith",
            "v65_cavern_bioluminescent_bridge",
            "v65_cavern_liquid_goo_waterfall",
            "v65_cavern_giant_crystal_cluster_arch",
            "v65_abyssal_hydrothermal_chimney_reef",
            // Wave v1.0.66 Grand Sovereign Apotheosis: 8 native inline flora, geode & megalith features
            "v66_giant_amethyst_lantern_tree",
            "v66_velvet_willow_archway_grove",
            "v66_obsidian_basalt_ring_caldera",
            "v66_cavern_glowing_spore_canopy",
            "v66_cavern_amethyst_geode_chasm",
            "v66_abyssal_sea_fan_garden",
            "v66_marsh_crystal_reed_banks",
            "v66_highland_eclipse_standing_stones",
            // Underground mineable vanilla deepslate ores across latex_dimension
            "ore_coal",
            "ore_iron",
            "ore_copper",
            "ore_gold",
            "ore_redstone",
            "ore_lapis",
            "ore_diamond",
            "ore_emerald"
    );

    private static Path assetsRoot;
    private static Path dataRoot;
    private static Set<String> registeredBlockIds;
    private static Set<String> registeredEntityIds;
    private static Set<String> registeredSoundIds;
    private static Set<String> mc264SimpleParticleIds;

    @BeforeAll
    static void locateResourcesAndLoadVanillaParticleMetadata() throws ClassNotFoundException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root containing src/main/resources/data/latexcraft");
        assetsRoot = candidate.resolve("src/main/resources/assets/latexcraft");
        dataRoot = candidate.resolve("src/main/resources/data/latexcraft");

        registeredBlockIds = new HashSet<>(ModIdsV2.BLOCK_IDS);
        registeredBlockIds.addAll(com.latexcraft.ModIds.BLOCK_IDS);
        registeredBlockIds.addAll(com.latexcraft.v3.ModV3CreativeEntries.CURATED_V3_ITEM_IDS);
        registeredBlockIds.add("molten_latex_block");
        registeredEntityIds = new HashSet<>(ModIdsV2.ENTITY_IDS);
        registeredSoundIds = new HashSet<>(ModIdsV2.SOUND_IDS);

        // Reflect on the compiled MC 26.4 ParticleTypes class without triggering static bootstrap:
        // biome ambient_particles require parameterless SimpleParticleType IDs.
        Class<?> particleTypesClass = Class.forName(
                "net.minecraft.core.particles.ParticleTypes",
                false,
                WorldgenMathAndSchemaTest.class.getClassLoader());
        mc264SimpleParticleIds = new HashSet<>();
        for (Field field : particleTypesClass.getDeclaredFields()) {
            int mods = field.getModifiers();
            if (Modifier.isPublic(mods)
                    && Modifier.isStatic(mods)
                    && Modifier.isFinal(mods)
                    && SimpleParticleType.class.isAssignableFrom(field.getType())) {
                mc264SimpleParticleIds.add("minecraft:" + field.getName().toLowerCase(Locale.ROOT));
            }
        }
        assertTrue(mc264SimpleParticleIds.size() >= 60,
                "Expected >=60 MC 26.4 SimpleParticleType fields on ParticleTypes, found "
                        + mc264SimpleParticleIds.size());
    }

    // -------------------------------------------------------------------------
    // 1. Dimension Type: 8-digit #AARRGGBB cloud_color & 6-digit #RRGGBB palette
    // -------------------------------------------------------------------------

    @Test
    void dimensionTypeHasValidArgbCloudColorWarmPaletteAndSkyCycle() throws IOException {
        Path dimTypePath = dataRoot.resolve("dimension_type/latex_dimension.json");
        JsonObject dimType = parseJsonNoBom(dimTypePath);

        assertEquals(-64, dimType.get("min_y").getAsInt(), "dimension_type min_y must be -64 (V3 expanded caverns)");
        assertEquals(384, dimType.get("height").getAsInt(), "dimension_type height must be 384 (V3 -64..320)");
        assertEquals(384, dimType.get("logical_height").getAsInt(), "dimension_type logical_height must be 384");
        assertFalse(dimType.get("has_ceiling").getAsBoolean(), "dimension_type must be open-sky (has_ceiling=false)");
        assertFalse(dimType.get("has_fixed_time").getAsBoolean(), "dimension_type must keep day/night cycle");
        assertTrue(dimType.get("has_skylight").getAsBoolean(), "dimension_type must enable skylight");
        assertTrue(dimType.get("ambient_light").getAsDouble() >= 0.2, "dimension_type ambient_light too dark");
        assertFalse(dimType.get("default_clock").getAsString().isBlank(), "default_clock must be set");

        JsonObject attrs = dimType.getAsJsonObject("attributes");
        assertNotNull(attrs, "dimension_type missing attributes block");

        // MC 26.4 strictly requires 8-digit #AARRGGBB for minecraft:visual/cloud_color
        String cloudColor = attrs.get("minecraft:visual/cloud_color").getAsString();
        assertTrue(HEX_ARGB_8.matcher(cloudColor).matches(),
                "minecraft:visual/cloud_color must be 8-digit #AARRGGBB hex, got: " + cloudColor);

        for (String rgbKey : List.of(
                "minecraft:visual/sky_color",
                "minecraft:visual/fog_color",
                "minecraft:visual/sky_light_color",
                "minecraft:visual/ambient_light_color")) {
            String hex = attrs.get(rgbKey).getAsString();
            assertTrue(HEX_RGB_6.matcher(hex).matches(),
                    rgbKey + " must be 6-digit #RRGGBB hex, got: " + hex);
        }

        // Guard warm rosy open-sky visibility
        int skyRed = Integer.parseInt(attrs.get("minecraft:visual/sky_color").getAsString().substring(1, 3), 16);
        assertTrue(skyRed >= 0xD0, "Dimension sky should stay bright warm rosy, got red=0x" + Integer.toHexString(skyRed));
        assertEquals(1.0, attrs.get("minecraft:visual/sky_light_factor").getAsDouble(), 1e-6);
        assertTrue(attrs.get("minecraft:visual/cloud_height").getAsDouble() >= 160.0);

        validateAmbientAudioBlock("dimension_type/latex_dimension.json",
                attrs.getAsJsonObject("minecraft:audio/ambient_sounds"));
    }

    // -------------------------------------------------------------------------
    // 2. All 6 Biomes: Hex Colors, MC 26.4 SimpleParticleType Ambient Particles,
    //    Audio & All 9 Canonical Dimension Mob Spawners
    // -------------------------------------------------------------------------

    @Test
    void allSixBiomesHaveValidColorsSimpleParticlesAudioAndAllNineMobSpawners() throws IOException {
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        Set<String> diskBiomeIds = listJsonStems(biomeDir);
        assertEquals(62, diskBiomeIds.size(),
                "worldgen/biome/ must contain all 62 Latex Dimension biomes (12 legacy + 50 V3)");
        assertTrue(diskBiomeIds.containsAll(ModIdsV2.BIOME_IDS),
                "worldgen/biome/ must retain all 12 canonical ModIdsV2.BIOME_IDS");

        Set<String> observedParticles = new HashSet<>();
        Set<String> observedMobSpawners = new HashSet<>();

        for (String biomeId : ModIdsV2.BIOME_IDS) {
            JsonObject biome = parseJsonNoBom(biomeDir.resolve(biomeId + ".json"));
            JsonObject attrs = biome.getAsJsonObject("attributes");
            assertNotNull(attrs, biomeId + ": missing attributes");

            // 6-digit #RRGGBB color invariants on attributes + effects
            for (String attrColorKey : List.of("minecraft:visual/sky_color", "minecraft:visual/fog_color")) {
                String hex = attrs.get(attrColorKey).getAsString();
                assertTrue(HEX_RGB_6.matcher(hex).matches(),
                        biomeId + ": " + attrColorKey + " must be 6-digit #RRGGBB, got: " + hex);
            }
            JsonObject effects = biome.getAsJsonObject("effects");
            assertNotNull(effects, biomeId + ": missing effects");
            for (String effectColorKey : List.of("water_color", "grass_color", "foliage_color")) {
                String hex = effects.get(effectColorKey).getAsString();
                assertTrue(HEX_RGB_6.matcher(hex).matches(),
                        biomeId + ": effects." + effectColorKey + " must be 6-digit #RRGGBB, got: " + hex);
            }

            // Ambient audio references
            validateAmbientAudioBlock(biomeId, attrs.getAsJsonObject("minecraft:audio/ambient_sounds"));

            // MC 26.4 ambient_particles: real SimpleParticleType + 0 < probability <= 0.05
            JsonObject ambientParticles = attrs.getAsJsonObject("minecraft:visual/ambient_particles");
            assertNotNull(ambientParticles, biomeId + ": missing minecraft:visual/ambient_particles");
            assertEquals("append", ambientParticles.get("modifier").getAsString(),
                    biomeId + ": ambient_particles modifier must be 'append'");
            JsonArray particleArgs = ambientParticles.getAsJsonArray("argument");
            assertNotNull(particleArgs, biomeId + ": ambient_particles missing argument array");
            assertFalse(particleArgs.isEmpty(), biomeId + ": ambient_particles argument must not be empty");

            for (JsonElement pEl : particleArgs) {
                JsonObject pEntry = pEl.getAsJsonObject();
                JsonObject particleObj = pEntry.getAsJsonObject("particle");
                assertNotNull(particleObj, biomeId + ": particle entry missing 'particle' object");
                String particleType = particleObj.get("type").getAsString();
                assertTrue(mc264SimpleParticleIds.contains(particleType),
                        biomeId + ": invalid or non-SimpleParticleType ambient particle '" + particleType + "'");
                double prob = pEntry.get("probability").getAsDouble();
                assertTrue(prob > 0.0 && prob <= 0.05,
                        biomeId + ": ambient particle '" + particleType + "' probability out of (0, 0.05]: " + prob);
                observedParticles.add(particleType);
            }

            // MC 26.4 natural_mob_spawns: valid ModIdsV2.ENTITY_IDS, positive weight & valid count
            JsonObject mobSpawns = attrs.getAsJsonObject("minecraft:gameplay/natural_mob_spawns");
            assertNotNull(mobSpawns, biomeId + ": missing minecraft:gameplay/natural_mob_spawns");
            assertEquals("overlay", mobSpawns.get("modifier").getAsString(),
                    biomeId + ": natural_mob_spawns modifier must be 'overlay'");
            JsonArray monsters = mobSpawns.getAsJsonObject("argument")
                    .getAsJsonObject("spawns_by_category")
                    .getAsJsonArray("monster");
            assertNotNull(monsters, biomeId + ": missing monster spawns list");
            assertTrue(monsters.size() >= 4, biomeId + ": expected >=4 monster spawner entries");

            for (JsonElement spEl : monsters) {
                JsonObject sp = spEl.getAsJsonObject();
                String type = sp.get("type").getAsString();
                assertTrue(type.startsWith("latexcraft:"), biomeId + ": expected latexcraft mob type, got " + type);
                String mobPath = type.substring("latexcraft:".length());
                assertTrue(registeredEntityIds.contains(mobPath),
                        biomeId + ": spawner references unregistered entity '" + type + "'");
                assertFalse(ModIdsV2.LATEX_LEVIATHAN.equals(mobPath),
                        biomeId + ": boss latex_leviathan must NOT be in natural biome mob spawns");

                int weight = sp.get("weight").getAsInt();
                assertTrue(weight > 0 && weight <= 200,
                        biomeId + ": spawner weight out of (0, 200] for " + type + ": " + weight);

                assertFalse(sp.has("minCount") || sp.has("maxCount"),
                        biomeId + ": legacy minCount/maxCount forbidden in MC 26.4 spawner for " + type);
                JsonElement countEl = sp.get("count");
                assertNotNull(countEl, biomeId + ": missing MC 26.4 'count' field for " + type);
                if (countEl.isJsonPrimitive()) {
                    int c = countEl.getAsInt();
                    assertTrue(c >= 1 && c <= 6, biomeId + ": invalid scalar count " + c + " for " + type);
                } else {
                    JsonObject countObj = countEl.getAsJsonObject();
                    assertEquals("minecraft:uniform", countObj.get("type").getAsString(),
                            biomeId + ": unexpected count provider for " + type);
                    int minInc = countObj.get("min_inclusive").getAsInt();
                    int maxInc = countObj.get("max_inclusive").getAsInt();
                    assertTrue(minInc >= 1 && minInc <= maxInc && maxInc <= 6,
                            biomeId + ": invalid uniform count [" + minInc + ", " + maxInc + "] for " + type);
                }
                observedMobSpawners.add(mobPath);
            }
        }

        assertTrue(observedParticles.size() >= 6,
                "Expected >=6 distinct ambient particle types across the 6 biomes, found " + observedParticles);
        assertTrue(observedMobSpawners.containsAll(CANONICAL_NINE_DIMENSION_MOBS),
                "All 9 canonical dimension mobs must appear across the 10 biomes, got " + observedMobSpawners);
    }

    // -------------------------------------------------------------------------
    // 3. Multi-Noise Dimension Climate Partition & 100% Monte Carlo Coverage
    // -------------------------------------------------------------------------

    @Test
    void multiNoiseBiomeSourceCoversAllSixBiomesWithValidRangesAndBalancedCoverage() throws IOException {
        JsonObject dim = parseJsonNoBom(dataRoot.resolve("dimension/latex_dimension.json"));
        assertEquals("latexcraft:latex_dimension", dim.get("type").getAsString());

        JsonObject gen = dim.getAsJsonObject("generator");
        assertEquals("minecraft:noise", gen.get("type").getAsString());
        assertEquals("latexcraft:latex_dimension", gen.get("settings").getAsString());

        JsonObject biomeSource = gen.getAsJsonObject("biome_source");
        assertEquals("minecraft:multi_noise", biomeSource.get("type").getAsString());
        JsonArray entries = biomeSource.getAsJsonArray("biomes");
        Set<String> allDiskBiomes = listJsonStems(dataRoot.resolve("worldgen/biome"));
        assertEquals(62, allDiskBiomes.size(), "Expected all 62 Latex Dimension biomes on disk (12 legacy + 50 V3)");
        assertEquals(allDiskBiomes.size(), entries.size(),
                "multi_noise must list all 62 Latex Dimension biomes exactly once");

        List<ClimateBiomeBox> boxes = new ArrayList<>();
        Set<String> seenBiomes = new HashSet<>();
        Set<String> cavernBiomes = new HashSet<>(SUBTERRANEAN_CAVERN_BIOMES);
        for (String b : allDiskBiomes) {
            if (b.startsWith("v3_cave_")) {
                cavernBiomes.add(b);
            }
        }
        assertEquals(12, cavernBiomes.size(), "Expected 12 subterranean cavern biomes (2 legacy + 10 V3)");

        for (JsonElement el : entries) {
            JsonObject entry = el.getAsJsonObject();
            String biomeRef = entry.get("biome").getAsString();
            assertTrue(biomeRef.startsWith("latexcraft:"), "Expected latexcraft biome ref, got " + biomeRef);
            String biomeId = biomeRef.substring("latexcraft:".length());
            assertTrue(allDiskBiomes.contains(biomeId), "Unknown biome in multi_noise: " + biomeRef);
            assertTrue(seenBiomes.add(biomeId), "Duplicate biome in multi_noise: " + biomeRef);

            JsonObject p = entry.getAsJsonObject("parameters");
            double[] cont = parseClimateRange(biomeId, "continentalness", p.get("continentalness"));
            double[] temp = parseClimateRange(biomeId, "temperature", p.get("temperature"));
            double[] hum = parseClimateRange(biomeId, "humidity", p.get("humidity"));
            double[] ero = parseClimateRange(biomeId, "erosion", p.get("erosion"));
            double[] weird = parseClimateRange(biomeId, "weirdness", p.get("weirdness"));
            double[] depth = parseClimateRange(biomeId, "depth", p.get("depth"));
            double offset = p.get("offset").getAsDouble();
            assertTrue(Double.isFinite(offset) && offset >= 0.0 && offset <= 1.0,
                    biomeId + ": invalid multi_noise offset " + offset);

            boxes.add(new ClimateBiomeBox(biomeId, cont, temp, hum, ero, weird, depth, offset));
        }
        assertEquals(allDiskBiomes, seenBiomes);
        assertTrue(seenBiomes.containsAll(ModIdsV2.BIOME_IDS), "multi_noise must retain all 12 legacy biomes");

        // Deterministic Monte Carlo coverage & balance check over realistic [-1, 1]^5 climate space
        Random rng = new Random(0x56A1E7C0L);
        Map<String, Integer> hits = new LinkedHashMap<>();
        for (String b : allDiskBiomes) {
            hits.put(b, 0);
        }

        final int totalSamples = 20_000;
        int exactZeroDistHits = 0;
        for (int i = 0; i < totalSamples; i++) {
            double c = clampUnit(rng.nextGaussian() * 0.45);
            double t = clampUnit(rng.nextGaussian() * 0.45);
            double h = clampUnit(rng.nextGaussian() * 0.45);
            double e = clampUnit(rng.nextGaussian() * 0.45);
            double w = clampUnit(rng.nextGaussian() * 0.45);

            ClimateBiomeBox best = null;
            double bestDistSq = Double.POSITIVE_INFINITY;
            for (ClimateBiomeBox box : boxes) {
                double dSq = box.distanceSquared(c, t, h, e, w, 0.0);
                if (dSq < bestDistSq) {
                    bestDistSq = dSq;
                    best = box;
                }
            }
            assertNotNull(best);
            if (bestDistSq == 0.0) {
                exactZeroDistHits++;
            }
            hits.merge(best.biomeId, 1, Integer::sum);
        }

        assertEquals(totalSamples, exactZeroDistHits,
                "multi_noise climate partition has uncovered holes in [-1, 1]^5 at depth=0.0 (only "
                        + exactZeroDistHits + "/" + totalSamples + " exact hits)");

        for (Map.Entry<String, Integer> e : hits.entrySet()) {
            if (cavernBiomes.contains(e.getKey())) {
                assertEquals(0, e.getValue(),
                        "Subterranean cavern biome " + e.getKey() + " must NOT bleed onto surface depth=0.0");
            } else {
                double share = e.getValue() / (double) totalSamples;
                assertTrue(share >= 0.008 && share <= 0.06,
                        "Surface biome " + e.getKey() + " Monte Carlo area share out of balanced [0.8%, 6.0%] band: "
                                + String.format(Locale.ROOT, "%.2f%%", share * 100.0));
            }
        }

        // Subterranean deep-cavern coverage across upper (depth=0.45) & deep (depth=0.85) tiers:
        // ONLY the 12 cavern biomes win with 0 surface bleed and all 12 reachable.
        Map<String, Integer> caveHits = new LinkedHashMap<>();
        for (String b : allDiskBiomes) {
            caveHits.put(b, 0);
        }
        int caveExactHits = 0;
        for (int i = 0; i < totalSamples; i++) {
            double c = clampUnit(rng.nextGaussian() * 0.45);
            double t = clampUnit(rng.nextGaussian() * 0.45);
            double h = clampUnit(rng.nextGaussian() * 0.45);
            double e = clampUnit(rng.nextGaussian() * 0.45);
            double w = clampUnit(rng.nextGaussian() * 0.45);
            double d = (i % 2 == 0) ? 0.45 : 0.85;

            ClimateBiomeBox best = null;
            double bestDistSq = Double.POSITIVE_INFINITY;
            for (ClimateBiomeBox box : boxes) {
                double dSq = box.distanceSquared(c, t, h, e, w, d);
                if (dSq < bestDistSq) {
                    bestDistSq = dSq;
                    best = box;
                }
            }
            assertNotNull(best);
            if (bestDistSq == 0.0) {
                caveExactHits++;
            }
            caveHits.merge(best.biomeId, 1, Integer::sum);
        }
        assertEquals(totalSamples, caveExactHits,
                "multi_noise climate partition has uncovered holes at cavern depths (only "
                        + caveExactHits + "/" + totalSamples + " exact hits)");
        for (Map.Entry<String, Integer> e : caveHits.entrySet()) {
            if (cavernBiomes.contains(e.getKey())) {
                double share = e.getValue() / (double) totalSamples;
                assertTrue(share >= 0.04 && share <= 0.14,
                        "Cavern biome " + e.getKey() + " share out of [4%, 14%]: "
                                + String.format(Locale.ROOT, "%.2f%%", share * 100.0));
            } else {
                assertEquals(0, e.getValue(),
                        "Surface biome " + e.getKey() + " must not win subterranean cavern depth");
            }
        }
    }

    // -------------------------------------------------------------------------
    // 4. Noise Settings & Density Function Acyclic DAG + Calibrated Scales + Bedrock Guard
    // -------------------------------------------------------------------------

    @Test
    void noiseSettingsAndDensityFunctionGraphAreAcyclicWithCalibratedScalesAndBedrockGuard() throws IOException {
        JsonObject ns = parseJsonNoBom(dataRoot.resolve("worldgen/noise_settings/latex_dimension.json"));

        JsonObject noise = ns.getAsJsonObject("noise");
        assertEquals(-64, noise.get("min_y").getAsInt(), "noise_settings noise.min_y must be -64");
        assertEquals(384, noise.get("height").getAsInt(), "noise_settings noise.height must be 384");
        assertEquals(64, ns.get("sea_level").getAsInt(), "noise_settings sea_level must be 64");
        assertEquals("latexcraft:black_liquid_latex_block", ns.get("default_fluid").getAsString(),
                "noise_settings default_fluid must be latexcraft:black_liquid_latex_block");
        assertEquals("latexcraft:latex_dimension", ns.get("material_rule").getAsString());

        Path dfDir = dataRoot.resolve("worldgen/density_function");
        Set<String> existingDfs = listJsonStems(dfDir);
        assertFalse(existingDfs.isEmpty(), "Expected density_function JSONs");

        // Regression guard: noise_router.depth MUST resolve to a vertical MC 26.4 minecraft:gradient
        // (>= 1.0 deep underground -> 0.0 at surface) so all 12 subterranean cavern biomes generate!
        JsonElement depthEl = ns.getAsJsonObject("noise_router").get("depth");
        assertNotNull(depthEl, "noise_router missing depth");
        JsonObject depthObj;
        if (depthEl.isJsonPrimitive() && depthEl.getAsJsonPrimitive().isString()) {
            String depthRef = depthEl.getAsString();
            assertTrue(depthRef.startsWith("latexcraft:"), "Unexpected depth ref: " + depthRef);
            String depthStem = depthRef.substring("latexcraft:".length());
            assertTrue(existingDfs.contains(depthStem), "Missing depth density_function: " + depthRef);
            depthObj = parseJsonNoBom(dfDir.resolve(depthStem + ".json"));
        } else {
            assertTrue(depthEl.isJsonObject(),
                    "noise_router.depth must be a minecraft:gradient object or density_function ref");
            depthObj = depthEl.getAsJsonObject();
        }
        assertEquals("minecraft:gradient", depthObj.get("type").getAsString(),
                "MC 26.4 requires minecraft:gradient (not legacy y_clamped_gradient) for noise_router.depth");
        assertEquals("y", depthObj.get("axis").getAsString(), "noise_router.depth gradient axis must be 'y'");
        int dFromY = depthObj.get("from_coordinate").getAsInt();
        int dToY = depthObj.get("to_coordinate").getAsInt();
        double dFromVal = depthObj.get("from_value").getAsDouble();
        double dToVal = depthObj.get("to_value").getAsDouble();
        assertTrue(dFromY >= -64 && dFromY < dToY && dToY <= 52,
                "noise_router.depth gradient Y bounds must satisfy -64 <= from_coordinate < to_coordinate <= 52, got ["
                        + dFromY + ", " + dToY + "]");
        assertTrue(dFromVal >= 1.0 && dFromVal <= 1.2,
                "noise_router.depth from_value underground must be in [1.0, 1.2], got " + dFromVal);
        assertEquals(0.0, dToVal, 1e-6, "noise_router.depth to_value at surface must be 0.0");
        // Verify Y=0 and Y=-40 fall inside cavern depth [0.25, 1.1] and Y=64 clamps to 0.0 (zero surface bleed)
        double depthAt0 = dFromVal + Math.max(0.0, Math.min(1.0, (0.0 - dFromY) / (dToY - dFromY))) * (dToVal - dFromVal);
        double depthAtNeg40 = dFromVal + Math.max(0.0, Math.min(1.0, (-40.0 - dFromY) / (dToY - dFromY))) * (dToVal - dFromVal);
        double depthAt64 = dFromVal + Math.max(0.0, Math.min(1.0, (64.0 - dFromY) / (dToY - dFromY))) * (dToVal - dFromVal);
        assertTrue(depthAt0 >= 0.25 && depthAt0 <= 1.1,
                "noise_router.depth at Y=0 must be in cavern band [0.25, 1.1], got " + depthAt0);
        assertTrue(depthAtNeg40 >= 0.65 && depthAtNeg40 <= 1.1,
                "noise_router.depth at Y=-40 must be in deep cavern band [0.65, 1.1], got " + depthAtNeg40);
        assertEquals(0.0, depthAt64, 1e-6, "noise_router.depth at surface Y=64 must clamp to 0.0");

        // Verify every density function referenced by noise_settings (noise_router, debug_functions, spawn_target) exists
        Set<String> nsRefs = new LinkedHashSet<>();
        collectLatexRefs(ns.get("noise_router"), nsRefs);
        collectLatexRefs(ns.get("debug_functions"), nsRefs);
        JsonArray spawnTarget = ns.getAsJsonArray("spawn_target");
        assertNotNull(spawnTarget, "noise_settings missing spawn_target");
        assertFalse(spawnTarget.isEmpty());
        for (JsonElement stEl : spawnTarget) {
            for (String key : stEl.getAsJsonObject().keySet()) {
                if (key.startsWith("latexcraft:")) {
                    nsRefs.add(key);
                }
            }
        }
        assertFalse(nsRefs.isEmpty());
        for (String ref : nsRefs) {
            String stem = ref.substring("latexcraft:".length());
            assertTrue(existingDfs.contains(stem),
                    "noise_settings references missing density_function: " + ref);
        }

        // Parse every density_function/*.json and build dependency graph
        Map<String, JsonObject> dfJsons = new LinkedHashMap<>();
        Map<String, Set<String>> graph = new LinkedHashMap<>();
        for (String stem : existingDfs) {
            JsonObject df = parseJsonNoBom(dfDir.resolve(stem + ".json"));
            dfJsons.put(stem, df);
            Set<String> rawRefs = new LinkedHashSet<>();
            collectLatexRefs(df, rawRefs);
            Set<String> deps = new LinkedHashSet<>();
            for (String ref : rawRefs) {
                String depStem = ref.substring("latexcraft:".length());
                assertTrue(existingDfs.contains(depStem),
                        "density_function/" + stem + ".json references missing density_function: " + ref);
                deps.add(depStem);
            }
            graph.put(stem, deps);
        }

        // 3-color DFS cycle detection across the entire density function graph -> 0 cycles!
        Map<String, Integer> color = new HashMap<>(); // 0=unvisited, 1=visiting, 2=done
        for (String node : graph.keySet()) {
            assertFalse(hasCycleDfs(node, graph, color),
                    "Cycle detected in density_function dependency graph starting from: " + node);
        }

        // Guard calibrated climate xz_scale values on active V3 router functions
        assertClimateNoiseScale(dfJsons.get("v3/temperature"), "v3/temperature", 1.20, 2.20);
        assertClimateNoiseScale(dfJsons.get("v3/continents"), "v3/continents", 0.60, 1.40);
        assertClimateNoiseScale(dfJsons.get("v3/erosion"), "v3/erosion", 0.60, 1.40);
        assertClimateNoiseScale(dfJsons.get("v3/vegetation"), "v3/vegetation", 0.45, 1.20);
        assertClimateNoiseScale(dfJsons.get("v3/ridges"), "v3/ridges", 0.40, 1.00);

        // Verify bedrock & vanilla-lava safety floor in v3/final_density.json:
        // lerp(alpha = y-gradient(from>=-52 -> 0.0, to -> 1.0), first >= 1.0, second = min(base, caves))
        JsonObject finalDensity = dfJsons.get("v3/final_density");
        assertNotNull(finalDensity, "Missing v3/final_density.json");
        JsonObject lerp = findFirstNodeByType(finalDensity, "minecraft:lerp");
        assertNotNull(lerp, "v3/final_density.json must contain a minecraft:lerp bedrock safety shield");
        double solidFloor = lerp.get("first").getAsDouble();
        assertTrue(solidFloor >= 1.0,
                "Bedrock safety lerp 'first' density must be >= 1.0 solid, got " + solidFloor);

        JsonObject alpha = lerp.getAsJsonObject("alpha");
        assertEquals("minecraft:gradient", alpha.get("type").getAsString());
        assertEquals("y", alpha.get("axis").getAsString());
        int fromY = alpha.get("from_coordinate").getAsInt();
        int toY = alpha.get("to_coordinate").getAsInt();
        double fromVal = alpha.get("from_value").getAsDouble();
        double toVal = alpha.get("to_value").getAsDouble();
        assertTrue(fromY >= -52, "Bedrock/lava shield must stay 100% solid through y<=-52 (above MC y=-54 lava floor), got from_coordinate=" + fromY);
        assertTrue(toY > fromY, "Bedrock shield gradient to_coordinate must exceed from_coordinate");
        assertEquals(0.0, fromVal, 1e-6);
        assertEquals(1.0, toVal, 1e-6);

        // Mathematical worst-case cell-boundary proof at y=-60, -54, -50 (cave floor minimum >= -1.0)
        for (int y : new int[]{-60, -54, -50}) {
            double t = Math.max(0.0, Math.min(1.0, (y - fromY) / (double) (toY - fromY)));
            double worstCaseDensity = (1.0 - t) * solidFloor + t * (-1.0);
            assertTrue(worstCaseDensity > 0.5,
                    "Worst-case density at y=" + y + " must stay solidly positive (>0.5) to prevent bedrock/lava leaks, got "
                            + worstCaseDensity);
        }

        // Verify caves taper cleanly positive above high plateau ceiling so mesas/spires never shred
        JsonObject caves = dfJsons.get("v3/caves");
        assertNotNull(caves, "Missing v3/caves.json");
        JsonObject caveGrad = findFirstNodeByType(caves, "minecraft:gradient");
        assertNotNull(caveGrad, "v3/caves.json missing upper y-taper gradient");
        assertEquals("y", caveGrad.get("axis").getAsString());
        assertTrue(caveGrad.get("to_value").getAsDouble() >= 1.0,
                "v3/caves upper taper must reach >= 1.0 solid to prevent plateau shredding");
    }

    // -------------------------------------------------------------------------
    // 5. Material Rule: Bedrock Floor First, All 6 Biomes, Deep-Cave Guard & Valid Blocks
    // -------------------------------------------------------------------------

    @Test
    void materialRuleStartsWithBedrockFloorCoversAllSixBiomesGuardsDeepCavesAndUsesValidBlocks() throws IOException {
        JsonObject rule = parseJsonNoBom(dataRoot.resolve("worldgen/material_rule/latex_dimension.json"));
        assertEquals("minecraft:sequence", rule.get("type").getAsString());

        JsonArray seq = rule.getAsJsonArray("sequence");
        assertNotNull(seq);
        assertTrue(seq.size() >= 8, "Expected bedrock_floor + 6 biome branches + deep strata + fallback");

        // First rule MUST be minecraft:bedrock_floor
        assertTrue(seq.get(0).isJsonPrimitive() && "minecraft:bedrock_floor".equals(seq.get(0).getAsString()),
                "material_rule must start with 'minecraft:bedrock_floor'");

        // Last rule MUST be a solid fallback minecraft:block
        JsonObject lastRule = seq.get(seq.size() - 1).getAsJsonObject();
        assertEquals("minecraft:block", lastRule.get("type").getAsString(),
                "material_rule must end with an unconditional fallback minecraft:block");
        String fallbackBlock = lastRule.get("result_state").getAsString();
        assertValidLatexBlockRef("material_rule fallback", fallbackBlock);

        // Traverse entire tree: verify all result_state blocks & y_above anchors, and inspect all 62 biome branches
        Set<String> coveredBiomes = new HashSet<>();
        Map<String, JsonObject> biomeBranches = new LinkedHashMap<>();
        validateMaterialRuleTree(rule, coveredBiomes, biomeBranches);

        Set<String> allDiskBiomes = listJsonStems(dataRoot.resolve("worldgen/biome"));
        assertEquals(allDiskBiomes, coveredBiomes,
                "material_rule must explicitly handle all 62 Latex Dimension biomes");
        assertTrue(coveredBiomes.containsAll(ModIdsV2.BIOME_IDS),
                "material_rule must retain all 12 canonical legacy biomes");

        // Verify every surface biome guards its on_floor surface/mud logic behind a lower-Y cave cutoff (y_above in [20..50])
        // so deep subterranean caves never get coated in mud or surface grass, while subterranean deep-cavern biomes
        // (depth >= 0.25) emit valid cavern floor strata directly on_floor.
        for (String biomeId : ModIdsV2.BIOME_IDS) {
            JsonObject branch = biomeBranches.get(biomeId);
            assertNotNull(branch, "Missing material_rule branch for " + biomeId);
            JsonObject onFloorThen = findOnFloorThenRun(branch);
            assertNotNull(onFloorThen, biomeId + ": missing minecraft:on_floor rule");

            Set<String> onFloorBlocks = new HashSet<>();
            collectResultStates(onFloorThen, onFloorBlocks);
            if (SUBTERRANEAN_CAVERN_BIOMES.contains(biomeId)) {
                assertTrue(onFloorBlocks.size() >= 2,
                        biomeId + ": subterranean cavern on_floor must emit >= 2 distinct terrain blocks, got " + onFloorBlocks);
                continue;
            }

            assertEquals("minecraft:condition", onFloorThen.get("type").getAsString(),
                    biomeId + ": on_floor must be guarded by a lower-Y cavern cutoff condition");
            JsonObject guardCond = onFloorThen.getAsJsonObject("if_true");
            assertEquals("minecraft:y_above", guardCond.get("type").getAsString(),
                    biomeId + ": on_floor guard must be minecraft:y_above");
            int cutoffY = guardCond.getAsJsonObject("anchor").get("absolute").getAsInt();
            assertTrue(cutoffY >= 20 && cutoffY <= 50,
                    biomeId + ": on_floor deep-cave y_above cutoff must be in [20..50], got " + cutoffY);

            assertTrue(onFloorBlocks.contains("latexcraft:latex_basin_mud"),
                    biomeId + ": on_floor should transition lakebeds/shorelines cleanly to latexcraft:latex_basin_mud");
        }
    }

    // -------------------------------------------------------------------------
    // 6. Placed-Feature Kahn Topological DAG Acyclicity & 21/21 Canonical Coverage
    // -------------------------------------------------------------------------

    @Test
    void biomePlacedFeaturesFormAcyclicDagCoveringAll21CanonicalFeatures() throws IOException {
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        Path placedDir = dataRoot.resolve("worldgen/placed_feature");

        Set<String> allPlacedFeaturesUsed = new HashSet<>();
        Map<String, Integer> featureStepMap = new HashMap<>();

        // Per-step directed edges (feature[i] -> feature[i+1] within each biome's step list),
        // matching MC's FeatureSorter.buildFeaturesPerStep topological ordering contract.
        List<Map<String, Set<String>>> stepGraphs = new ArrayList<>(VANILLA_DECORATION_STEPS);
        for (int s = 0; s < VANILLA_DECORATION_STEPS; s++) {
            stepGraphs.add(new LinkedHashMap<>());
        }

        for (String biomeId : ModIdsV2.BIOME_IDS) {
            JsonObject biome = parseJsonNoBom(biomeDir.resolve(biomeId + ".json"));
            JsonArray steps = biome.getAsJsonArray("features");
            assertNotNull(steps, biomeId + ": missing features array");
            assertEquals(VANILLA_DECORATION_STEPS, steps.size(),
                    biomeId + ": features array must have exactly 11 vanilla decoration steps");

            for (int stepIdx = 0; stepIdx < VANILLA_DECORATION_STEPS; stepIdx++) {
                JsonArray stepFeatures = steps.get(stepIdx).getAsJsonArray();
                Map<String, Set<String>> graph = stepGraphs.get(stepIdx);
                Set<String> seenInStep = new HashSet<>();
                String prev = null;

                for (JsonElement fEl : stepFeatures) {
                    String featRef = fEl.getAsString();
                    assertTrue(featRef.startsWith("latexcraft:"),
                            biomeId + " step " + stepIdx + ": expected latexcraft placed_feature ref, got " + featRef);
                    String stem = featRef.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(placedDir.resolve(stem + ".json")),
                            biomeId + " step " + stepIdx + ": missing placed_feature JSON for " + featRef);
                    assertTrue(seenInStep.add(stem),
                            biomeId + " step " + stepIdx + ": duplicate placed_feature " + featRef);

                    Integer priorStep = featureStepMap.putIfAbsent(stem, stepIdx);
                    if (priorStep != null) {
                        assertEquals(priorStep.intValue(), stepIdx,
                                "Placed feature " + featRef + " assigned to conflicting decoration steps ("
                                        + priorStep + " vs " + stepIdx + ")");
                    }

                    allPlacedFeaturesUsed.add(stem);
                    graph.computeIfAbsent(stem, k -> new LinkedHashSet<>());
                    if (prev != null) {
                        graph.get(prev).add(stem);
                    }
                    prev = stem;
                }
            }
        }

        // Kahn's topological sort on every decoration step -> 0 feature-order cycles!
        for (int stepIdx = 0; stepIdx < VANILLA_DECORATION_STEPS; stepIdx++) {
            Map<String, Set<String>> graph = stepGraphs.get(stepIdx);
            if (graph.isEmpty()) {
                continue;
            }
            Map<String, Integer> inDegree = new LinkedHashMap<>();
            for (String node : graph.keySet()) {
                inDegree.put(node, 0);
            }
            for (Set<String> targets : graph.values()) {
                for (String t : targets) {
                    inDegree.merge(t, 1, Integer::sum);
                }
            }

            ArrayDeque<String> queue = new ArrayDeque<>();
            for (Map.Entry<String, Integer> e : inDegree.entrySet()) {
                if (e.getValue() == 0) {
                    queue.add(e.getKey());
                }
            }

            int visited = 0;
            while (!queue.isEmpty()) {
                String cur = queue.poll();
                visited++;
                for (String next : graph.get(cur)) {
                    int deg = inDegree.merge(next, -1, Integer::sum);
                    if (deg == 0) {
                        queue.add(next);
                    }
                }
            }

            if (visited != graph.size()) {
                List<String> stuck = inDegree.entrySet().stream()
                        .filter(e -> e.getValue() > 0)
                        .map(Map.Entry::getKey)
                        .toList();
                fail("FEATURE_DAG_ACYCLIC=FAIL in decoration step " + stepIdx
                        + ": cycle involving features " + stuck);
            }
        }

        // All 57 canonical worldgen placed features must be wired across the 10 biomes
        for (String expected : CANONICAL_57_PLACED_FEATURES) {
            assertTrue(allPlacedFeaturesUsed.contains(expected),
                    "Canonical placed_feature not wired into any of the 10 biomes: " + expected);
        }
        assertEquals(Set.copyOf(CANONICAL_57_PLACED_FEATURES), allPlacedFeaturesUsed,
                "Unexpected or missing placed features across the 10 biomes");
    }

    // -------------------------------------------------------------------------
    // 7. All Dimension / Worldgen Schema JSONs Are Clean UTF-8 Without BOM
    // -------------------------------------------------------------------------

    @Test
    void allDimensionWorldgenSchemaJsonsHaveZeroUtf8Bom() throws IOException {
        List<Path> roots = List.of(
                dataRoot.resolve("dimension"),
                dataRoot.resolve("dimension_type"),
                dataRoot.resolve("worldgen/biome"),
                dataRoot.resolve("worldgen/noise_settings"),
                dataRoot.resolve("worldgen/density_function"),
                dataRoot.resolve("worldgen/material_rule")
        );
        int checked = 0;
        for (Path dir : roots) {
            assertTrue(Files.isDirectory(dir), "Missing worldgen schema directory: " + dir);
            try (Stream<Path> walk = Files.walk(dir)) {
                List<Path> files = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".json")).toList();
                assertFalse(files.isEmpty(), "Empty worldgen schema directory: " + dir);
                for (Path p : files) {
                    parseJsonNoBom(p);
                    checked++;
                }
            }
        }
        assertTrue(checked >= 19, "Expected >=19 worldgen schema JSONs, checked " + checked);
    }

    // -------------------------------------------------------------------------
    // 8. Atmospheric & Biome Palette Cohesion with Bliss world0_Latex_Dimension
    // -------------------------------------------------------------------------

    @Test
    void allSixBiomesMaintainWarmRosyPaletteCohesionWithoutJarringBorders() throws IOException {
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        Map<String, int[]> skyColors = new LinkedHashMap<>();
        Map<String, int[]> fogColors = new LinkedHashMap<>();

        for (String biomeId : ModIdsV2.BIOME_IDS) {
            JsonObject biome = parseJsonNoBom(biomeDir.resolve(biomeId + ".json"));
            JsonObject attrs = biome.getAsJsonObject("attributes");
            JsonObject effects = biome.getAsJsonObject("effects");

            int[] sky = parseRgb6(attrs.get("minecraft:visual/sky_color").getAsString());
            int[] fog = parseRgb6(attrs.get("minecraft:visual/fog_color").getAsString());
            int[] water = parseRgb6(effects.get("water_color").getAsString());
            int[] grass = parseRgb6(effects.get("grass_color").getAsString());
            int[] foliage = parseRgb6(effects.get("foliage_color").getAsString());

            boolean isCavern = SUBTERRANEAN_CAVERN_BIOMES.contains(biomeId);
            float[] skyHsb = Color.RGBtoHSB(sky[0], sky[1], sky[2], null);
            float skyHueDeg = skyHsb[0] * 360.0f;
            float[] fogHsb = Color.RGBtoHSB(fog[0], fog[1], fog[2], null);
            float fogHueDeg = fogHsb[0] * 360.0f;

            if (isCavern) {
                // Subterranean deep-cavern biomes (never open sky): rich amethyst-violet or obsidian-crimson cavern palette
                assertTrue(skyHueDeg >= 260.0f || skyHueDeg <= 15.0f,
                        biomeId + ": cavern sky hue drifted outside violet/crimson cavern band: " + skyHueDeg);
                assertTrue(fogHueDeg >= 260.0f || fogHueDeg <= 15.0f,
                        biomeId + ": cavern fog hue drifted outside violet/crimson cavern band: " + fogHueDeg);
                float[] waterHsb = Color.RGBtoHSB(water[0], water[1], water[2], null);
                assertTrue(waterHsb[2] <= 0.48f,
                        biomeId + ": cavern water color too bright: V=" + waterHsb[2]);
            } else {
                // Surface sky & fog must harmonize with Bliss world0_Latex_Dimension warm rosy sunset band
                assertTrue(skyHueDeg >= 325.0f || skyHueDeg <= 15.0f,
                        biomeId + ": sky hue drifted outside warm rosy band: " + skyHueDeg);
                assertTrue(skyHsb[1] >= 0.28f && skyHsb[1] <= 0.52f,
                        biomeId + ": sky saturation outside harmonious [0.28, 0.52]: " + skyHsb[1]);
                assertTrue(skyHsb[2] >= 0.88f,
                        biomeId + ": sky brightness too dark (<0.88): " + skyHsb[2]);

                assertTrue(fogHueDeg >= 325.0f || fogHueDeg <= 15.0f,
                        biomeId + ": fog hue drifted outside warm rosy band: " + fogHueDeg);
                assertTrue(fogHsb[1] >= 0.34f && fogHsb[1] <= 0.56f,
                        biomeId + ": fog saturation outside harmonious [0.34, 0.56]: " + fogHsb[1]);
                assertTrue(fogHsb[2] >= 0.78f,
                        biomeId + ": fog brightness too dark (<0.78): " + fogHsb[2]);

                // Water stays deep glossy dark plum/indigo (V <= 0.30)
                float[] waterHsb = Color.RGBtoHSB(water[0], water[1], water[2], null);
                assertTrue(waterHsb[2] <= 0.30f,
                        biomeId + ": water color too bright for glossy obsidian/latex lakes: V=" + waterHsb[2]);
            }

            for (int[] veg : List.of(grass, foliage)) {
                float[] vegHsb = Color.RGBtoHSB(veg[0], veg[1], veg[2], null);
                float vegHue = vegHsb[0] * 360.0f;
                assertFalse(vegHue >= 70.0f && vegHue <= 170.0f,
                        biomeId + ": jarring neon/overworld-green vegetation hue detected: " + vegHue);
                assertTrue(vegHsb[2] <= (isCavern ? 0.65f : 0.58f),
                        biomeId + ": vegetation color too bright/neon for dark latex flora: V=" + vegHsb[2]);
            }

            if (!isCavern) {
                skyColors.put(biomeId, sky);
                fogColors.put(biomeId, fog);
            }
        }

        // Pairwise surface biome border smoothness: zero harsh sky/fog color cliffs between adjacent open-sky biomes
        List<String> ids = new ArrayList<>(skyColors.keySet());
        for (int i = 0; i < ids.size(); i++) {
            for (int j = i + 1; j < ids.size(); j++) {
                String a = ids.get(i);
                String b = ids.get(j);
                double skyDist = rgbEuclidean(skyColors.get(a), skyColors.get(b));
                double fogDist = rgbEuclidean(fogColors.get(a), fogColors.get(b));
                assertTrue(skyDist <= 45.0,
                        "Jarring sky border delta (" + skyDist + ") between " + a + " and " + b);
                assertTrue(fogDist <= 45.0,
                        "Jarring fog border delta (" + fogDist + ") between " + a + " and " + b);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 9. All 9 Terrain Block Texture Sets (14 Diffuse + 28 LabPBR _s/_n = 42 PNGs)
    // -------------------------------------------------------------------------

    @Test
    void allNineTerrainBlockTextureSetsPassZeroSeamAndLabPbr13Integrity() throws IOException {
        Path texDir = assetsRoot.resolve("textures/block");
        List<String> all14 = new ArrayList<>(TERRAIN_FULL_TILING_12);
        all14.addAll(TERRAIN_SIDE_CAP_2);
        assertEquals(14, all14.size());

        for (String stem : all14) {
            boolean fullTiling = TERRAIN_FULL_TILING_12.contains(stem);

            BufferedImage diff = readPng(texDir.resolve(stem + ".png"));
            BufferedImage spec = readPng(texDir.resolve(stem + "_s.png"));
            BufferedImage norm = readPng(texDir.resolve(stem + "_n.png"));

            assertEquals(64, diff.getWidth(), stem + ": expected 64x64 studio terrain texture");
            assertEquals(64, diff.getHeight(), stem + ": expected 64x64 studio terrain texture");
            assertEquals(64, spec.getWidth(), stem + "_s: width mismatch");
            assertEquals(64, spec.getHeight(), stem + "_s: height mismatch");
            assertEquals(64, norm.getWidth(), stem + "_n: width mismatch");
            assertEquals(64, norm.getHeight(), stem + "_n: height mismatch");

            // Zero-seam checks across diffuse, _s, AND _n
            double[] diffSeam = computeSeamDeltas(diff);
            double[] specSeam = computeSeamDeltas(spec);
            double[] normSeam = computeSeamDeltas(norm);

            assertTrue(diffSeam[0] < 8.0, stem + " diffuse dx seam too high: " + diffSeam[0]);
            assertTrue(specSeam[0] < 8.0, stem + "_s dx seam too high: " + specSeam[0]);
            assertTrue(normSeam[0] < 8.0, stem + "_n dx seam too high: " + normSeam[0]);

            if (fullTiling) {
                assertTrue(diffSeam[1] < 8.0, stem + " diffuse dy seam too high: " + diffSeam[1]);
                assertTrue(specSeam[1] < 8.0, stem + "_s dy seam too high: " + specSeam[1]);
                assertTrue(normSeam[1] < 8.0, stem + "_n dy seam too high: " + normSeam[1]);
            }

            // LabPBR 1.3 normal map invariants: valid AO (B >= 160) & POM height (A >= 48) everywhere
            for (int y = 0; y < 64; y++) {
                for (int x = 0; x < 64; x++) {
                    int argb = norm.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int b = argb & 0xFF;
                    assertTrue(b >= 160, stem + "_n AO blue channel < 160 at (" + x + "," + y + "): " + b);
                    assertTrue(a >= 48, stem + "_n POM height alpha < 48 at (" + x + "," + y + "): " + a);
                }
            }
        }

        // Hero LabPBR 1.3 material semantics across terrain archetypes
        BufferedImage crimsonSpec = readPng(texDir.resolve("crimson_resin_stone_s.png"));
        assertTrue(countPixels(crimsonSpec, (r, g, b, a) -> a >= 150 && a <= 250) >= 200,
                "crimson_resin_stone_s must carry LabPBR emissive resin veins (A in 150..250)");
        assertTrue(countPixels(crimsonSpec, (r, g, b, a) -> b >= 65 && b <= 200) >= 200,
                "crimson_resin_stone_s must carry LabPBR subsurface scattering (B in 65..200)");

        BufferedImage metallicSpec = readPng(texDir.resolve("metallic_rubber_shale_s.png"));
        assertTrue(countPixels(metallicSpec, (r, g, b, a) -> g >= 230 && g <= 254) >= 800,
                "metallic_rubber_shale_s must carry LabPBR metallic F0 bands (G in 230..254)");

        for (String glossyTex : List.of("latex_basin_mud", "glossy_obsidian_turf_top", "dim_rubber_grass_top")) {
            double meanR = meanChannel(readPng(texDir.resolve(glossyTex + "_s.png")), 16);
            assertTrue(meanR >= 195.0,
                    glossyTex + "_s should encode high wet/glossy rubber smoothness (mean R >= 195), got " + meanR);
        }

        for (String matteTex : List.of("vulcanized_basalt_top", "vulcanized_basalt_side")) {
            double meanR = meanChannel(readPng(texDir.resolve(matteTex + "_s.png")), 16);
            assertTrue(meanR <= 110.0,
                    matteTex + "_s should preserve matte volcanic basalt contrast (mean R <= 110), got " + meanR);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    @FunctionalInterface
    private interface RgbaPredicate {
        boolean test(int r, int g, int b, int a);
    }

    private static BufferedImage readPng(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing terrain PNG: " + path);
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Unreadable terrain PNG: " + path);
        return img;
    }

    private static double[] computeSeamDeltas(BufferedImage img) {
        int w = img.getWidth();
        int h = img.getHeight();
        double dx = 0.0;
        for (int y = 0; y < h; y++) {
            dx += rgbAbsDiff(img.getRGB(0, y), img.getRGB(w - 1, y));
        }
        double dy = 0.0;
        for (int x = 0; x < w; x++) {
            dy += rgbAbsDiff(img.getRGB(x, 0), img.getRGB(x, h - 1));
        }
        return new double[]{dx / (h * 3.0), dy / (w * 3.0)};
    }

    private static double rgbAbsDiff(int argb1, int argb2) {
        int r1 = (argb1 >>> 16) & 0xFF, g1 = (argb1 >>> 8) & 0xFF, b1 = argb1 & 0xFF;
        int r2 = (argb2 >>> 16) & 0xFF, g2 = (argb2 >>> 8) & 0xFF, b2 = argb2 & 0xFF;
        return Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2);
    }

    private static int countPixels(BufferedImage img, RgbaPredicate pred) {
        int hits = 0;
        for (int y = 0; y < img.getHeight(); y++) {
            for (int x = 0; x < img.getWidth(); x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                if (pred.test(r, g, b, a)) {
                    hits++;
                }
            }
        }
        return hits;
    }

    private static double meanChannel(BufferedImage img, int shift) {
        long sum = 0;
        int w = img.getWidth();
        int h = img.getHeight();
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                sum += (img.getRGB(x, y) >>> shift) & 0xFF;
            }
        }
        return sum / (double) (w * h);
    }

    private static int[] parseRgb6(String hex) {
        assertTrue(HEX_RGB_6.matcher(hex).matches(), "Expected #RRGGBB hex, got: " + hex);
        return new int[]{
                Integer.parseInt(hex.substring(1, 3), 16),
                Integer.parseInt(hex.substring(3, 5), 16),
                Integer.parseInt(hex.substring(5, 7), 16)
        };
    }

    private static double rgbEuclidean(int[] a, int[] b) {
        double dr = a[0] - b[0];
        double dg = a[1] - b[1];
        double db = a[2] - b[2];
        return Math.sqrt(dr * dr + dg * dg + db * db);
    }

    private record ClimateBiomeBox(
            String biomeId,
            double[] cont,
            double[] temp,
            double[] hum,
            double[] ero,
            double[] weird,
            double[] depth,
            double offset
    ) {
        double distanceSquared(double c, double t, double h, double e, double w, double d) {
            double dc = axisDist(c, cont);
            double dt = axisDist(t, temp);
            double dh = axisDist(h, hum);
            double de = axisDist(e, ero);
            double dw = axisDist(w, weird);
            double dd = axisDist(d, depth);
            return dc * dc + dt * dt + dh * dh + de * de + dw * dw + dd * dd + offset * offset;
        }

        private static double axisDist(double v, double[] range) {
            if (v < range[0]) {
                return range[0] - v;
            }
            if (v > range[1]) {
                return v - range[1];
            }
            return 0.0;
        }
    }

    private static double[] parseClimateRange(String biomeId, String axis, JsonElement el) {
        assertNotNull(el, biomeId + ": missing multi_noise axis '" + axis + "'");
        double min;
        double max;
        if (el.isJsonPrimitive()) {
            min = el.getAsDouble();
            max = min;
        } else {
            JsonArray arr = el.getAsJsonArray();
            assertEquals(2, arr.size(), biomeId + ": axis '" + axis + "' must have 2 bounds");
            min = arr.get(0).getAsDouble();
            max = arr.get(1).getAsDouble();
        }
        assertTrue(Double.isFinite(min) && Double.isFinite(max),
                biomeId + ": non-finite climate bounds on " + axis);
        assertTrue(min <= max,
                biomeId + ": inverted climate range on " + axis + ": [" + min + ", " + max + "]");
        assertTrue(min >= -2.0 && max <= 2.0,
                biomeId + ": climate range out of [-2.0, 2.0] on " + axis + ": [" + min + ", " + max + "]");
        return new double[]{min, max};
    }

    private static double clampUnit(double v) {
        return Math.max(-1.0, Math.min(1.0, v));
    }

    private static void validateAmbientAudioBlock(String ctx, JsonObject audio) {
        assertNotNull(audio, ctx + ": missing minecraft:audio/ambient_sounds");
        assertValidSoundRef(ctx + " loop", audio.get("loop").getAsString());
        JsonObject mood = audio.getAsJsonObject("mood");
        assertNotNull(mood, ctx + ": missing ambient_sounds.mood");
        assertValidSoundRef(ctx + " mood", mood.get("sound").getAsString());
        assertTrue(mood.get("tick_delay").getAsInt() >= 1000, ctx + ": mood tick_delay too low");
        JsonObject additions = audio.getAsJsonObject("additions");
        assertNotNull(additions, ctx + ": missing ambient_sounds.additions");
        assertValidSoundRef(ctx + " additions", additions.get("sound").getAsString());
        double chance = additions.get("tick_chance").getAsDouble();
        assertTrue(chance > 0.0 && chance <= 0.05, ctx + ": additions tick_chance out of range: " + chance);
    }

    private static void assertValidSoundRef(String ctx, String ref) {
        assertTrue(ref.startsWith("latexcraft:"), ctx + ": expected latexcraft sound ref, got " + ref);
        String stem = ref.substring("latexcraft:".length());
        assertTrue(registeredSoundIds.contains(stem), ctx + ": unregistered sound ID '" + ref + "'");
    }

    private static void assertValidLatexBlockRef(String ctx, String ref) {
        assertTrue(ref.startsWith("latexcraft:"), ctx + ": expected latexcraft block ref, got " + ref);
        String stem = ref.substring("latexcraft:".length());
        assertTrue(registeredBlockIds.contains(stem), ctx + ": unregistered block ID '" + ref + "'");
    }

    private static void assertClimateNoiseScale(JsonObject df, String name, double minScale, double maxScale) {
        assertNotNull(df, "Missing climate density_function: " + name);
        JsonObject noiseNode = findFirstNodeByType(df, "minecraft:noise");
        assertNotNull(noiseNode, name + ": missing minecraft:noise node");
        double xzScale = noiseNode.get("xz_scale").getAsDouble();
        assertTrue(xzScale >= minScale && xzScale <= maxScale,
                name + ": calibrated xz_scale=" + xzScale + " drifted outside [" + minScale + ", " + maxScale + "]");
    }

    private static boolean hasCycleDfs(String node, Map<String, Set<String>> graph, Map<String, Integer> color) {
        int state = color.getOrDefault(node, 0);
        if (state == 1) {
            return true;
        }
        if (state == 2) {
            return false;
        }
        color.put(node, 1);
        for (String dep : graph.getOrDefault(node, Set.of())) {
            if (hasCycleDfs(dep, graph, color)) {
                return true;
            }
        }
        color.put(node, 2);
        return false;
    }

    private static void collectLatexRefs(JsonElement node, Set<String> out) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonPrimitive() && node.getAsJsonPrimitive().isString()) {
            String s = node.getAsString();
            if (s.startsWith("latexcraft:")) {
                out.add(s);
            }
        } else if (node.isJsonObject()) {
            for (Map.Entry<String, JsonElement> e : node.getAsJsonObject().entrySet()) {
                collectLatexRefs(e.getValue(), out);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectLatexRefs(el, out);
            }
        }
    }

    private static JsonObject findFirstNodeByType(JsonElement node, String targetType) {
        if (node == null || node.isJsonNull()) {
            return null;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if (obj.has("type") && obj.get("type").isJsonPrimitive()
                    && targetType.equals(obj.get("type").getAsString())) {
                return obj;
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                JsonObject found = findFirstNodeByType(e.getValue(), targetType);
                if (found != null) {
                    return found;
                }
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                JsonObject found = findFirstNodeByType(el, targetType);
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static void validateMaterialRuleTree(
            JsonElement node,
            Set<String> coveredBiomes,
            Map<String, JsonObject> biomeBranches
    ) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if (obj.has("result_state") && obj.get("result_state").isJsonPrimitive()) {
                assertValidLatexBlockRef("material_rule result_state", obj.get("result_state").getAsString());
            }
            if (obj.has("type") && obj.get("type").isJsonPrimitive()) {
                String type = obj.get("type").getAsString();
                if ("minecraft:y_above".equals(type)) {
                    int y = obj.getAsJsonObject("anchor").get("absolute").getAsInt();
                    assertTrue(y >= -64 && y <= 320, "y_above anchor out of [-64, 320]: " + y);
                } else if ("minecraft:condition".equals(type) && obj.has("if_true") && obj.get("if_true").isJsonObject()) {
                    JsonObject cond = obj.getAsJsonObject("if_true");
                    if ("minecraft:biome".equals(cond.get("type").getAsString())) {
                        String biomeRef = cond.get("biome_is").getAsString();
                        assertTrue(biomeRef.startsWith("latexcraft:"), "Unexpected biome ref: " + biomeRef);
                        String biomeId = biomeRef.substring("latexcraft:".length());
                        assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/biome/" + biomeId + ".json")),
                                "Unknown biome in material_rule: " + biomeRef);
                        coveredBiomes.add(biomeId);
                        biomeBranches.put(biomeId, obj.getAsJsonObject("then_run"));
                    }
                }
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                validateMaterialRuleTree(e.getValue(), coveredBiomes, biomeBranches);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                validateMaterialRuleTree(el, coveredBiomes, biomeBranches);
            }
        }
    }

    private static JsonObject findOnFloorThenRun(JsonElement node) {
        if (node == null || node.isJsonNull()) {
            return null;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if (obj.has("type")
                    && "minecraft:condition".equals(obj.get("type").getAsString())
                    && obj.has("if_true")
                    && obj.get("if_true").isJsonPrimitive()
                    && "minecraft:on_floor".equals(obj.get("if_true").getAsString())) {
                return obj.getAsJsonObject("then_run");
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                JsonObject found = findOnFloorThenRun(e.getValue());
                if (found != null) {
                    return found;
                }
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                JsonObject found = findOnFloorThenRun(el);
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    private static void collectResultStates(JsonElement node, Set<String> out) {
        if (node == null || node.isJsonNull()) {
            return;
        }
        if (node.isJsonObject()) {
            JsonObject obj = node.getAsJsonObject();
            if (obj.has("result_state") && obj.get("result_state").isJsonPrimitive()) {
                out.add(obj.get("result_state").getAsString());
            }
            for (Map.Entry<String, JsonElement> e : obj.entrySet()) {
                collectResultStates(e.getValue(), out);
            }
        } else if (node.isJsonArray()) {
            for (JsonElement el : node.getAsJsonArray()) {
                collectResultStates(el, out);
            }
        }
    }

    private static Set<String> listJsonStems(Path dir) throws IOException {
        Set<String> stems = new LinkedHashSet<>();
        try (Stream<Path> stream = Files.walk(dir)) {
            stream.filter(Files::isRegularFile)
                    .map(p -> dir.relativize(p).toString().replace('\\', '/'))
                    .filter(rel -> rel.endsWith(".json"))
                    .sorted()
                    .forEach(rel -> stems.add(rel.substring(0, rel.length() - 5)));
        }
        return stems;
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON file: " + path);
        byte[] bytes = Files.readAllBytes(path);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in JSON file: " + path);
        JsonElement el = JsonParser.parseString(new String(bytes, StandardCharsets.UTF_8));
        assertTrue(el.isJsonObject(), "Expected root JSON object in: " + path);
        return el.getAsJsonObject();
    }
}
