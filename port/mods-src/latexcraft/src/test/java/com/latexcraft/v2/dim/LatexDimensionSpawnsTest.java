package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.ModIdsV2;
import java.io.IOException;
import java.lang.reflect.Field;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import net.minecraft.core.particles.SimpleParticleType;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Pure-Java mob ecology, natural spawn table, and ambient sound/particle cohesion validator
 * for all Latex Dimension biomes under {@code data/latexcraft/worldgen/biome/}.
 *
 * <p>Scans every live biome JSON dynamically (excluding {@code _*} reference spec files) so this
 * suite validates both the 6 baseline biomes and the full 10-biome Track D expansion seamlessly,
 * while also validating {@code _p3w_mob_ecology_spec.json} across all 10 biomes and all 10 mobs.
 */
class LatexDimensionSpawnsTest {

    private static final int MIN_WEIGHT = 1;
    private static final int MAX_WEIGHT = 80;
    private static final int MAX_PACK_SIZE = 4;
    private static final int MAX_BIOME_TOTAL_WEIGHT = 780;
    private static final double MAX_PARTICLE_PROBABILITY = 0.05;
    private static final double MAX_SOUND_ADDITION_CHANCE = 0.05;

    private static final Set<String> NATURAL_NINE_MOBS = Set.of(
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

    private static final Set<String> TRACK_D_TEN_BIOMES = Set.of(
            ModIdsV2.VELVET_RUBBER_FOREST,
            ModIdsV2.LATEX_BASIN,
            ModIdsV2.RUBBER_WASTES,
            ModIdsV2.CRIMSON_RESIN_GROTTOS,
            ModIdsV2.METALLIC_CANOPY_GLADES,
            ModIdsV2.CONTAINMENT_CITADEL_GROUNDS,
            "bioluminescent_abyss_canyon",
            "obsidian_spire_highlands",
            "amethyst_crystal_savanna",
            "pearlescent_latex_marsh"
    );

    private static final Set<String> NATURAL_ALL_MOBS = Set.of(
            ModIdsV2.GOO_SLIME_STALKER,
            ModIdsV2.LATEX_DRONE,
            ModIdsV2.LATEX_CULTIST,
            ModIdsV2.LATEX_PROWLER,
            ModIdsV2.RUBBER_WEAVER,
            ModIdsV2.GOO_SWOOPER,
            ModIdsV2.VULCANIZED_JUGGERNAUT,
            ModIdsV2.SPIRE_SENTINEL,
            ModIdsV2.ABYSSAL_GOO_HOUND,
            ModIdsV2.LATEX_MANTA_RAY,
            ModIdsV2.GOO_JELLYFISH,
            ModIdsV2.OBSIDIAN_EEL_SERPENT,
            ModIdsV2.PEARLESCENT_NAUTILUS,
            ModIdsV2.STALACTITE_LURKER,
            ModIdsV2.CRYSTAL_GOLEM_CRAWLER,
            ModIdsV2.CAVERN_SPORE_STALKER,
            ModIdsV2.BASALT_BURROWER,
            ModIdsV2.LATEX_TENDRIL_HORROR,
            ModIdsV2.VELVET_LASHER_POLYP,
            ModIdsV2.ABYSSAL_KRAKEN_SPAWN,
            ModIdsV2.VELVET_GLOW_MOTH,
            ModIdsV2.CHROME_HUMMINGBIRD,
            ModIdsV2.RUBBER_SLIME_PUP,
            ModIdsV2.AMETHYST_CRYSTAL_BEETLE,
            ModIdsV2.LUMINOUS_KOI_SWIMMER,
            ModIdsV2.CAVERN_CRYSTAL_WISP,
            ModIdsV2.ABYSSAL_ANGLER_LEVIATHAN,
            ModIdsV2.CORAL_MIMIC_CRAB,
            ModIdsV2.OBSIDIAN_SKY_WYVERN,
            ModIdsV2.AMETHYST_MIMIC_SENTINEL,
            ModIdsV2.ABYSSAL_SEAHORSE_DRAKE,
            ModIdsV2.OBSIDIAN_CAVE_CENTIPEDE,
            ModIdsV2.VELVET_TENTACLE_MIMIC,
            ModIdsV2.CRYSTAL_MANTIS_STALKER,
            ModIdsV2.ABYSSAL_RIBBON_LEVIATHAN,
            ModIdsV2.CAVERN_OBSIDIAN_BEETLE_TITAN,
            ModIdsV2.BIOLUMINESCENT_CAVE_AXOLOTL,
            ModIdsV2.CRIMSON_TENDRIL_WEAVER,
            ModIdsV2.VELVET_MANTA_GLIDER,
            ModIdsV2.PRISMATIC_CRYSTAL_WRAITH,
            ModIdsV2.OBSIDIAN_VELVET_STEED,
            ModIdsV2.ABYSSAL_MANTA_MOUNT,
            ModIdsV2.AMETHYST_CRYSTAL_FOX,
            ModIdsV2.OBSIDIAN_LANTERN_OWL,
            ModIdsV2.CRIMSON_CAVERN_SERPENT,
            ModIdsV2.PEARLESCENT_JELLY_LEVIATHAN,
            ModIdsV2.GEODE_CRYSTAL_CRAB,
            ModIdsV2.ABYSSAL_MAGMA_SALAMANDER,
            ModIdsV2.VELVET_SPORE_DRIFTER,
            ModIdsV2.OBSIDIAN_GARGOYLE_STALKER
    );

    private static final Set<String> ALL_FIVE_BOSSES = Set.of(
            ModIdsV2.LATEX_LEVIATHAN,
            ModIdsV2.ABYSSAL_TENTACLE_SOVEREIGN,
            ModIdsV2.CAVERN_BROOD_MOTHER,
            ModIdsV2.CHROME_ARCHITECT_WARDEN,
            ModIdsV2.CRIMSON_SERAPH_HYDRA,
            ModIdsV2.ABYSSAL_OBSIDIAN_EMPRESS,
            ModIdsV2.VULCANIZED_TITAN_COLOSSUS,
            ModIdsV2.ABYSSAL_TRENCH_BEHEMOTH,
            ModIdsV2.PRISMATIC_GEODE_MATRIARCH,
            ModIdsV2.OBSIDIAN_ECLIPSE_ARCHON,
            ModIdsV2.VELVET_ABYSS_HYDRA_QUEEN
    );

    private static final Set<String> THROTTLED_HEAVY_OR_FLYING_MOBS = Set.of(
            ModIdsV2.VULCANIZED_JUGGERNAUT,
            ModIdsV2.SPIRE_SENTINEL,
            ModIdsV2.GOO_SWOOPER
    );

    private static Path biomeDir;
    private static Path mobEcologySpecPath;
    private static Set<String> registeredEntityIds;
    private static Set<String> registeredSoundIds;
    private static Set<String> mc264SimpleParticleIds;

    @BeforeAll
    static void locateResourcesAndLoadRegistryMetadata() throws ClassNotFoundException {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/data/latexcraft"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft module root");
        biomeDir = candidate.resolve("src/main/resources/data/latexcraft/worldgen/biome");
        mobEcologySpecPath = candidate.resolve("src/test/resources/p3w_mob_ecology_spec.json");
        assertTrue(Files.isDirectory(biomeDir), "Missing worldgen/biome directory: " + biomeDir);

        registeredEntityIds = Set.copyOf(ModIdsV2.ENTITY_IDS);
        registeredSoundIds = Set.copyOf(ModIdsV2.SOUND_IDS);

        // Reflect on compiled MC 26.4 ParticleTypes without static bootstrap to verify SimpleParticleType IDs.
        Class<?> particleTypesClass = Class.forName(
                "net.minecraft.core.particles.ParticleTypes",
                false,
                LatexDimensionSpawnsTest.class.getClassLoader());
        Set<String> particles = new HashSet<>();
        for (Field field : particleTypesClass.getDeclaredFields()) {
            int mods = field.getModifiers();
            if (Modifier.isPublic(mods)
                    && Modifier.isStatic(mods)
                    && Modifier.isFinal(mods)
                    && SimpleParticleType.class.isAssignableFrom(field.getType())) {
                particles.add("minecraft:" + field.getName().toLowerCase(Locale.ROOT));
            }
        }
        assertTrue(particles.size() >= 60, "Expected >=60 MC 26.4 SimpleParticleType constants, found " + particles.size());
        mc264SimpleParticleIds = Set.copyOf(particles);
    }

    @Test
    void allLiveBiomeJsonsHaveRegisteredMobIdsSaneWeightsValidCountsAndNoBossLeaks() throws IOException {
        List<Path> liveBiomes = listLiveBiomeFiles();
        assertTrue(liveBiomes.size() >= 6, "Expected >=6 live biome JSONs, found " + liveBiomes.size());

        Set<String> observedMobsAcrossDimension = new LinkedHashSet<>();

        for (Path biomeFile : liveBiomes) {
            String biomeId = stemOf(biomeFile);
            JsonObject root = parseJsonNoBom(biomeFile);
            JsonObject attrs = root.getAsJsonObject("attributes");
            assertNotNull(attrs, biomeId + ": missing MC 26.4 'attributes' object");

            JsonObject naturalSpawns = attrs.getAsJsonObject("minecraft:gameplay/natural_mob_spawns");
            assertNotNull(naturalSpawns, biomeId + ": missing minecraft:gameplay/natural_mob_spawns");

            validateNaturalMobSpawnsBlock(biomeId, naturalSpawns, false, observedMobsAcrossDimension);
        }

        assertTrue(observedMobsAcrossDimension.containsAll(NATURAL_NINE_MOBS),
                "All 9 baseline natural LatexCraft dimension mobs must appear across live biome spawn tables");
    }

    @Test
    void allLiveBiomeJsonsHaveNonEmptyAmbientSoundAndParticlePolish() throws IOException {
        List<Path> liveBiomes = listLiveBiomeFiles();
        assertTrue(liveBiomes.size() >= 6, "Expected >=6 live biome JSONs, found " + liveBiomes.size());

        Set<String> distinctParticles = new HashSet<>();
        for (Path biomeFile : liveBiomes) {
            String biomeId = stemOf(biomeFile);
            JsonObject root = parseJsonNoBom(biomeFile);
            JsonObject attrs = root.getAsJsonObject("attributes");
            assertNotNull(attrs, biomeId + ": missing MC 26.4 'attributes' object");

            validateAmbientSounds(biomeId, attrs.getAsJsonObject("minecraft:audio/ambient_sounds"));
            validateAmbientParticles(biomeId, attrs.getAsJsonObject("minecraft:visual/ambient_particles"), 1, distinctParticles);
        }
        assertTrue(distinctParticles.size() >= 6,
                "Expected >=6 distinct ambient particle types across live biomes, found " + distinctParticles);
    }

    @Test
    void mobEcologySpecCoversAllTenBiomesAndTenMobsWithBalancedLagFreeSpawnCosts() throws IOException {
        Path specPath = mobEcologySpecPath;
        JsonObject spec = parseJsonNoBom(specPath);

        assertEquals("latexcraft:latex_dimension", spec.get("dimension").getAsString());

        // Validate mob roster accounts for all 10 mobs (9 natural + 1 altar-only boss)
        JsonObject roster = spec.getAsJsonObject("mob_roster");
        assertNotNull(roster, "Spec missing mob_roster");
        Set<String> listedNatural = new HashSet<>();
        for (JsonElement el : roster.getAsJsonArray("natural_dimension_mobs")) {
            String id = el.getAsJsonObject().get("id").getAsString();
            assertTrue(id.startsWith("latexcraft:"), "Unexpected mob namespace in spec roster: " + id);
            String path = id.substring("latexcraft:".length());
            assertTrue(registeredEntityIds.contains(path), "Unregistered entity in spec roster: " + id);
            assertTrue(listedNatural.add(path), "Duplicate natural mob in spec roster: " + id);
        }
        assertEquals(NATURAL_NINE_MOBS, listedNatural, "Spec natural_dimension_mobs must match all 9 natural mobs");

        JsonArray bossExclusions = roster.getAsJsonArray("boss_exclusions");
        assertNotNull(bossExclusions, "Spec missing boss_exclusions");
        assertEquals(1, bossExclusions.size(), "Expected exactly 1 altar-only boss exclusion");
        JsonObject boss = bossExclusions.get(0).getAsJsonObject();
        assertEquals("latexcraft:" + ModIdsV2.LATEX_LEVIATHAN, boss.get("id").getAsString());
        assertEquals("altar_only", boss.get("spawn_mode").getAsString());
        assertTrue(boss.get("natural_biome_spawn_forbidden").getAsBoolean());

        // Validate baseline audit summary matches the 6 baseline biomes
        JsonObject audit = spec.getAsJsonObject("baseline_audit_6_biomes");
        assertNotNull(audit, "Spec missing baseline_audit_6_biomes");
        assertEquals(6, audit.getAsJsonArray("audited_biomes").size());
        assertEquals(6, audit.get("empty_spawn_costs_count").getAsInt());

        // Validate all 10 biomes in the ecology reference table
        JsonObject biomesObj = spec.getAsJsonObject("biomes");
        assertNotNull(biomesObj, "Spec missing 'biomes' table");
        assertEquals(TRACK_D_TEN_BIOMES, biomesObj.keySet(),
                "Spec biomes table must cover all 10 Latex Dimension biomes (6 existing + 4 Track D)");

        Set<String> observedMobs = new LinkedHashSet<>();
        Set<String> observedParticles = new LinkedHashSet<>();
        Set<String> signaturePredators = new HashSet<>();

        for (Map.Entry<String, JsonElement> entry : biomesObj.entrySet()) {
            String biomeId = entry.getKey();
            JsonObject biomeSpec = entry.getValue().getAsJsonObject();

            String sigPred = biomeSpec.get("signature_predator").getAsString();
            assertTrue(sigPred.startsWith("latexcraft:"), biomeId + ": invalid signature_predator " + sigPred);
            String sigPath = sigPred.substring("latexcraft:".length());
            assertTrue(NATURAL_NINE_MOBS.contains(sigPath),
                    biomeId + ": signature_predator must be one of the 9 natural mobs, got " + sigPred);
            signaturePredators.add(sigPath);

            assertFalse(biomeSpec.get("ecological_identity").getAsString().isBlank(),
                    biomeId + ": ecological_identity must be non-blank");

            validateAmbientSounds("spec:" + biomeId, biomeSpec.getAsJsonObject("minecraft:audio/ambient_sounds"));
            validateAmbientParticles(
                    "spec:" + biomeId,
                    biomeSpec.getAsJsonObject("minecraft:visual/ambient_particles"),
                    2,
                    observedParticles);
            validateNaturalMobSpawnsBlock(
                    "spec:" + biomeId,
                    biomeSpec.getAsJsonObject("minecraft:gameplay/natural_mob_spawns"),
                    true,
                    observedMobs);
        }

        assertEquals(NATURAL_NINE_MOBS, observedMobs,
                "All 9 natural mobs must appear across the 10-biome ecology spec");
        assertTrue(signaturePredators.size() >= 7,
                "Expected >=7 distinct signature predators across the 10 biomes for rich ecological identity, found "
                        + signaturePredators);
        assertTrue(observedParticles.size() >= 9,
                "Expected >=9 distinct ambient particle types across the 10-biome spec, found " + observedParticles);
    }

    @Test
    void allBiomeAndSpecJsonFilesAreCleanUtf8WithoutBom() throws IOException {
        try (Stream<Path> stream = Files.list(biomeDir)) {
            List<Path> allJsons = stream
                    .filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList();
            assertTrue(allJsons.size() >= 10, "Expected 10 live biome JSONs, found " + allJsons.size());
            for (Path p : allJsons) {
                parseJsonNoBom(p);
            }
            parseJsonNoBom(mobEcologySpecPath);
        }
    }

    // -------------------------------------------------------------------------
    // Shared Validators
    // -------------------------------------------------------------------------

    private static void validateNaturalMobSpawnsBlock(
            String ctx,
            JsonObject naturalSpawns,
            boolean requireHeavyFlierSpawnCosts,
            Set<String> observedMobs
    ) {
        assertNotNull(naturalSpawns, ctx + ": missing natural_mob_spawns block");
        assertEquals("overlay", naturalSpawns.get("modifier").getAsString(),
                ctx + ": natural_mob_spawns modifier must be 'overlay'");

        JsonObject arg = naturalSpawns.getAsJsonObject("argument");
        assertNotNull(arg, ctx + ": natural_mob_spawns missing 'argument'");

        JsonObject spawnCosts = arg.getAsJsonObject("spawn_costs");
        assertNotNull(spawnCosts, ctx + ": natural_mob_spawns.argument missing 'spawn_costs'");
        Set<String> costedMobs = new HashSet<>();
        for (Map.Entry<String, JsonElement> costEntry : spawnCosts.entrySet()) {
            String mobType = costEntry.getKey();
            assertTrue(mobType.startsWith("latexcraft:"), ctx + ": unexpected spawn_costs entity " + mobType);
            String mobPath = mobType.substring("latexcraft:".length());
            assertTrue(NATURAL_ALL_MOBS.contains(mobPath),
                    ctx + ": spawn_costs references unknown or non-natural mob " + mobType);
            JsonObject cObj = costEntry.getValue().getAsJsonObject();
            double charge = cObj.get("charge").getAsDouble();
            double budget = cObj.get("energy_budget").getAsDouble();
            assertTrue(Double.isFinite(charge) && charge > 0.0 && charge <= 2.0,
                    ctx + ": invalid spawn_costs charge for " + mobType + ": " + charge);
            assertTrue(Double.isFinite(budget) && budget > 0.0 && budget <= 1.0,
                    ctx + ": invalid spawn_costs energy_budget for " + mobType + ": " + budget);
            costedMobs.add(mobPath);
        }

        JsonObject byCategory = arg.getAsJsonObject("spawns_by_category");
        assertNotNull(byCategory, ctx + ": natural_mob_spawns.argument missing 'spawns_by_category'");
        JsonArray monsters = byCategory.getAsJsonArray("monster");
        assertNotNull(monsters, ctx + ": missing 'monster' spawner list");
        assertTrue(monsters.size() >= 4, ctx + ": expected >=4 monster spawners for biome variety, got " + monsters.size());

        Set<String> seenInBiome = new HashSet<>();
        int totalWeight = 0;

        for (JsonElement spEl : monsters) {
            JsonObject sp = spEl.getAsJsonObject();
            String type = sp.get("type").getAsString();
            assertTrue(type.startsWith("latexcraft:"), ctx + ": expected latexcraft mob type, got " + type);
            String mobPath = type.substring("latexcraft:".length());

            assertTrue(registeredEntityIds.contains(mobPath),
                    ctx + ": unregistered entity ID in spawner: " + type);
            assertFalse(ALL_FIVE_BOSSES.contains(mobPath),
                    ctx + ": boss " + type + " must NEVER appear in natural biome spawners");
            assertTrue(NATURAL_ALL_MOBS.contains(mobPath),
                    ctx + ": non-mob/projectile entity in natural spawner: " + type);
            assertTrue(seenInBiome.add(mobPath),
                    ctx + ": duplicate mob spawner entry for " + type);

            int weight = sp.get("weight").getAsInt();
            assertTrue(weight >= MIN_WEIGHT && weight <= MAX_WEIGHT,
                    ctx + ": weight out of sane [" + MIN_WEIGHT + ".." + MAX_WEIGHT + "] range for " + type + ": " + weight);
            totalWeight += weight;

            // Validate pack size (MC 26.4 'count' scalar or uniform int provider) and forbid legacy minCount/maxCount
            assertFalse(sp.has("minCount") || sp.has("maxCount"),
                    ctx + ": legacy minCount/maxCount fields forbidden in MC 26.4 spawner for " + type);
            int[] minMax = parseMinMaxCount(ctx, type, sp.get("count"));
            int minCount = minMax[0];
            int maxCount = minMax[1];
            assertTrue(minCount >= 1, ctx + ": minCount < 1 for " + type + ": " + minCount);
            assertTrue(minCount <= maxCount,
                    ctx + ": minCount (" + minCount + ") > maxCount (" + maxCount + ") for " + type);
            assertTrue(maxCount <= MAX_PACK_SIZE,
                    ctx + ": maxCount > " + MAX_PACK_SIZE + " risks pack lag for " + type + ": " + maxCount);

            if (requireHeavyFlierSpawnCosts && THROTTLED_HEAVY_OR_FLYING_MOBS.contains(mobPath)) {
                assertTrue(costedMobs.contains(mobPath),
                        ctx + ": heavy/flying predator " + type + " must define spawn_costs to prevent mob-cap lag");
            }

            observedMobs.add(mobPath);
        }

        assertTrue(totalWeight > 0 && totalWeight <= MAX_BIOME_TOTAL_WEIGHT,
                ctx + ": total monster weight out of (0, " + MAX_BIOME_TOTAL_WEIGHT + "]: " + totalWeight);
    }

    private static int[] parseMinMaxCount(String ctx, String mobType, JsonElement countEl) {
        assertNotNull(countEl, ctx + ": missing MC 26.4 'count' field for " + mobType);
        if (countEl.isJsonPrimitive()) {
            int c = countEl.getAsInt();
            return new int[]{c, c};
        }
        JsonObject countObj = countEl.getAsJsonObject();
        assertEquals("minecraft:uniform", countObj.get("type").getAsString(),
                ctx + ": expected minecraft:uniform count provider for " + mobType);
        int minInc = countObj.get("min_inclusive").getAsInt();
        int maxInc = countObj.get("max_inclusive").getAsInt();
        return new int[]{minInc, maxInc};
    }

    private static void validateAmbientSounds(String ctx, JsonObject audio) {
        assertNotNull(audio, ctx + ": missing minecraft:audio/ambient_sounds");
        assertValidSoundRef(ctx + " loop", audio.get("loop").getAsString());

        JsonObject additions = audio.getAsJsonObject("additions");
        assertNotNull(additions, ctx + ": missing ambient_sounds.additions");
        assertValidSoundRef(ctx + " additions", additions.get("sound").getAsString());
        double chance = additions.get("tick_chance").getAsDouble();
        assertTrue(Double.isFinite(chance) && chance > 0.0 && chance <= MAX_SOUND_ADDITION_CHANCE,
                ctx + ": ambient_sounds.additions.tick_chance out of (0, 0.05]: " + chance);

        JsonObject mood = audio.getAsJsonObject("mood");
        assertNotNull(mood, ctx + ": missing ambient_sounds.mood");
        assertValidSoundRef(ctx + " mood", mood.get("sound").getAsString());
        assertTrue(mood.get("tick_delay").getAsInt() >= 1000,
                ctx + ": ambient_sounds.mood.tick_delay too low (<1000)");
        assertTrue(mood.get("block_search_extent").getAsInt() >= 4,
                ctx + ": ambient_sounds.mood.block_search_extent too small (<4)");
    }

    private static void validateAmbientParticles(
            String ctx,
            JsonObject particlesObj,
            int minLayers,
            Set<String> observedParticles
    ) {
        assertNotNull(particlesObj, ctx + ": missing minecraft:visual/ambient_particles");
        assertEquals("append", particlesObj.get("modifier").getAsString(),
                ctx + ": ambient_particles modifier must be 'append'");
        JsonArray args = particlesObj.getAsJsonArray("argument");
        assertNotNull(args, ctx + ": ambient_particles missing 'argument' array");
        assertTrue(args.size() >= minLayers,
                ctx + ": expected >=" + minLayers + " ambient particle layer(s), found " + args.size());

        Set<String> seenInBiome = new HashSet<>();
        for (JsonElement el : args) {
            JsonObject pEntry = el.getAsJsonObject();
            JsonObject particle = pEntry.getAsJsonObject("particle");
            assertNotNull(particle, ctx + ": ambient particle entry missing 'particle' object");
            String particleType = particle.get("type").getAsString();
            assertTrue(mc264SimpleParticleIds.contains(particleType),
                    ctx + ": invalid or non-SimpleParticleType particle '" + particleType + "'");
            assertTrue(seenInBiome.add(particleType),
                    ctx + ": duplicate ambient particle '" + particleType + "'");
            double prob = pEntry.get("probability").getAsDouble();
            assertTrue(Double.isFinite(prob) && prob > 0.0 && prob <= MAX_PARTICLE_PROBABILITY,
                    ctx + ": ambient particle '" + particleType + "' probability out of (0, 0.05]: " + prob);
            observedParticles.add(particleType);
        }
    }

    private static void assertValidSoundRef(String ctx, String ref) {
        assertNotNull(ref, ctx + ": null sound reference");
        assertFalse(ref.isBlank(), ctx + ": blank sound reference");
        assertTrue(ref.startsWith("latexcraft:"), ctx + ": expected latexcraft:* sound ref, got " + ref);
        String path = ref.substring("latexcraft:".length());
        assertTrue(registeredSoundIds.contains(path), ctx + ": unregistered sound ID '" + ref + "'");
    }

    private static List<Path> listLiveBiomeFiles() throws IOException {
        try (Stream<Path> stream = Files.list(biomeDir)) {
            return stream
                    .filter(p -> {
                        if (!Files.isRegularFile(p)) {
                            return false;
                        }
                        String fn = p.getFileName().toString();
                        return fn.endsWith(".json") && !fn.startsWith("_");
                    })
                    .sorted()
                    .toList();
        }
    }

    private static String stemOf(Path path) {
        String fn = path.getFileName().toString();
        return fn.substring(0, fn.length() - ".json".length());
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
