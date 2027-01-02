package com.latexcraft.v3.mob.crystal;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.mob.crystal.client.ChromeDroneAutomatonModel;
import com.latexcraft.v3.mob.crystal.client.ChromeDroneAutomatonRenderState;
import com.latexcraft.v3.mob.crystal.client.FerroPolymerSentinelModel;
import com.latexcraft.v3.mob.crystal.client.FerroPolymerSentinelRenderState;
import com.latexcraft.v3.mob.crystal.client.ModCrystalMobsV3Client;
import com.latexcraft.v3.mob.crystal.client.PrismaticCrystalStagModel;
import com.latexcraft.v3.mob.crystal.client.PrismaticCrystalStagRenderState;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import javax.sound.sampled.AudioFormat;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.sounds.JOrbisAudioStream;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for the 3 LatexCraft V3 Crystalline &amp; Chrome-Industrial
 * creatures ({@code v3_ferro_polymer_sentinel}, {@code v3_prismatic_crystal_stag},
 * {@code v3_chrome_drone_automaton}).
 */
class CrystalMobsV3Test {

    private static final Pattern AMBIENT_INTERVAL_PAT =
            Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;");
    private static final Pattern SOUND_VOL_PAT =
            Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]\\s*;");
    private static final Pattern PLAY_SOUND_VOL_PAT =
            Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(\\d+\\.\\d+)[fF]");

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        while (cursor != null && !Files.isRegularFile(cursor.resolve("build.gradle"))) {
            cursor = cursor.getParent();
        }
        assertNotNull(cursor, "Could not locate latexcraft module root");
        moduleRoot = cursor;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void registryContractStatsDedicatedServerSafetyAndSoundThrottlePass() throws IOException {
        assertEquals(
                List.of(
                        "v3_ferro_polymer_sentinel",
                        "v3_prismatic_crystal_stag",
                        "v3_chrome_drone_automaton"
                ),
                ModCrystalMobsV3.REGISTERED_ENTITY_IDS);

        assertEquals(54.0, FerroPolymerSentinelEntity.MAX_HEALTH);
        assertEquals(36.0, PrismaticCrystalStagEntity.MAX_HEALTH);
        assertEquals(26.0, ChromeDroneAutomatonEntity.MAX_HEALTH);

        Set<String> registeredEntities = ModCrystalMobsV3.ENTITIES.getEntries().stream()
                .map(h -> h.getId().getPath())
                .collect(Collectors.toSet());
        assertEquals(Set.copyOf(CrystalMobsV3Ids.ALL_ENTITY_IDS), registeredEntities);

        Set<String> registeredEggs = ModCrystalMobsV3.ITEMS.getEntries().stream()
                .map(h -> h.getId().getPath())
                .collect(Collectors.toSet());
        assertEquals(Set.copyOf(CrystalMobsV3Ids.ALL_SPAWN_EGG_IDS), registeredEggs);

        Set<String> registeredSounds = ModCrystalMobsV3.SOUNDS.getEntries().stream()
                .map(DeferredHolder::getId)
                .map(id -> id.getPath())
                .collect(Collectors.toSet());
        assertEquals(Set.copyOf(CrystalMobsV3Ids.ALL_SOUND_IDS), registeredSounds);

        // Null bus calls must be safe no-ops
        ModCrystalMobsV3.register(null);
        ModCrystalMobsV3Client.initClient(null);

        // Common files: ZERO client refs, ZERO vanilla SoundEvents, ZERO ConcurrentHashMap, ZERO Vec3 allocs
        Path commonDir = moduleRoot.resolve("src/main/java/com/latexcraft/v3/mob/crystal");
        String forbiddenClient = "net.minecraft." + "client.";
        for (String fn : List.of(
                "CrystalMobsV3Ids.java",
                "ModCrystalMobsV3.java",
                "FerroPolymerSentinelEntity.java",
                "PrismaticCrystalStagEntity.java",
                "ChromeDroneAutomatonEntity.java"
        )) {
            String src = Files.readString(commonDir.resolve(fn), StandardCharsets.UTF_8);
            assertFalse(src.contains(forbiddenClient), fn + " must NOT reference client classes!");
            assertFalse(src.contains("SoundEvents."), fn + " must NOT use vanilla SoundEvents!");
            assertFalse(src.contains("ConcurrentHashMap"), fn + " must NOT store static entity maps!");
            assertFalse(src.contains("new Vec3("), fn + " must avoid Vec3 hot-path allocations!");
        }

        // Strict LatexSoundThrottle contract on all 3 entity classes (ambientInterval>=280, vol<=0.72F)
        for (String entityFn : List.of(
                "FerroPolymerSentinelEntity.java",
                "PrismaticCrystalStagEntity.java",
                "ChromeDroneAutomatonEntity.java"
        )) {
            String src = Files.readString(commonDir.resolve(entityFn), StandardCharsets.UTF_8);
            assertTrue(src.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                    entityFn + " missing LatexSoundThrottle.tryAcquireMobAmbientSlot(this)");

            Matcher itv = AMBIENT_INTERVAL_PAT.matcher(src);
            assertTrue(itv.find(), entityFn + " missing getAmbientSoundInterval()");
            int interval = Integer.parseInt(itv.group(1));
            assertTrue(interval >= 280, entityFn + " ambientInterval must be >= 280, got " + interval);

            Matcher vol = SOUND_VOL_PAT.matcher(src);
            assertTrue(vol.find(), entityFn + " missing getSoundVolume()");
            float soundVol = Float.parseFloat(vol.group(1));
            assertTrue(soundVol > 0.0F && soundVol <= 0.72F,
                    entityFn + " getSoundVolume() must be <= 0.72F, got " + soundVol);

            Matcher playVol = PLAY_SOUND_VOL_PAT.matcher(src);
            while (playVol.find()) {
                float pv = Float.parseFloat(playVol.group(1));
                assertTrue(pv <= 0.72F, entityFn + " playSound volume > 0.72F: " + pv);
            }
        }

        // Prismatic Crystal Stag must remain neutral (no NearestAttackableTargetGoal)
        String stagSrc = Files.readString(commonDir.resolve("PrismaticCrystalStagEntity.java"), StandardCharsets.UTF_8);
        assertFalse(stagSrc.contains("NearestAttackableTargetGoal"),
                "PrismaticCrystalStagEntity must be neutral (no NearestAttackableTargetGoal)");
        assertTrue(stagSrc.contains("HurtByTargetGoal"),
                "PrismaticCrystalStagEntity must retaliate via HurtByTargetGoal");
    }

    @Test
    void articulatedModelsBakeCleanlyAndAnimateWithNaNSafety() {
        ModelPart sentinelRoot = FerroPolymerSentinelModel.createBodyLayer().bakeRoot();
        FerroPolymerSentinelModel sentinelModel = new FerroPolymerSentinelModel(sentinelRoot);
        FerroPolymerSentinelRenderState sentinelState = new FerroPolymerSentinelRenderState();
        sentinelState.ageInTicks = 42.0F;
        sentinelState.walkAnimationPos = 2.5F;
        sentinelState.walkAnimationSpeed = 0.8F;
        sentinelState.shieldPulseActive = true;
        sentinelState.shieldCharge = 0.9F;
        sentinelModel.setupAnim(sentinelState);
        sentinelState.ageInTicks = Float.NaN;
        sentinelState.walkAnimationPos = Float.NaN;
        sentinelState.shieldCharge = Float.NaN;
        sentinelModel.setupAnim(sentinelState);

        ModelPart stagRoot = PrismaticCrystalStagModel.createBodyLayer().bakeRoot();
        PrismaticCrystalStagModel stagModel = new PrismaticCrystalStagModel(stagRoot);
        PrismaticCrystalStagRenderState stagState = new PrismaticCrystalStagRenderState();
        stagState.ageInTicks = 60.0F;
        stagState.walkAnimationPos = 4.1F;
        stagState.walkAnimationSpeed = 0.75F;
        stagState.antlerResonating = true;
        stagModel.setupAnim(stagState);
        stagState.antlerResonating = false;
        stagState.charging = true;
        stagModel.setupAnim(stagState);
        stagState.ageInTicks = Float.NaN;
        stagState.walkAnimationSpeed = Float.NaN;
        stagModel.setupAnim(stagState);

        ModelPart droneRoot = ChromeDroneAutomatonModel.createBodyLayer().bakeRoot();
        ChromeDroneAutomatonModel droneModel = new ChromeDroneAutomatonModel(droneRoot);
        ChromeDroneAutomatonRenderState droneState = new ChromeDroneAutomatonRenderState();
        droneState.ageInTicks = 35.0F;
        droneState.lockingOn = true;
        droneState.recoilTicks = 6;
        droneModel.setupAnim(droneState);
        droneState.ageInTicks = Float.NaN;
        droneState.xRot = Float.NaN;
        droneModel.setupAnim(droneState);
    }

    @Test
    void blissSafeTexturesZeroTransparentLeaksAndStrictMc264LootTablesPass() throws IOException {
        Map<String, Integer> expectedSizes = Map.of(
                CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL, 128,
                CrystalMobsV3Ids.PRISMATIC_CRYSTAL_STAG, 128,
                CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON, 64
        );
        Map<String, List<String>> expectedDrops = Map.of(
                CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL,
                List.of("latexcraft:ferro_polymer_ingot", "latexcraft:ferro_polymer_plate"),
                CrystalMobsV3Ids.PRISMATIC_CRYSTAL_STAG,
                List.of("latexcraft:prismatic_amber_gem", "latexcraft:silicone_beryl_crystal"),
                CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON,
                List.of("latexcraft:chrome_ferrite_ingot", "latexcraft:aether_elastomer_ingot")
        );

        for (Map.Entry<String, Integer> e : expectedSizes.entrySet()) {
            String id = e.getKey();
            int size = e.getValue();
            verifyEntityTexture(assetsRoot.resolve("textures/entity/v3/" + id + ".png"), size, 400, false);
            verifyEntityTexture(assetsRoot.resolve("textures/entity/v3/" + id + "_emissive.png"), size, 40, true);

            Path lootPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            String raw = Files.readString(lootPath, StandardCharsets.UTF_8);
            assertFalse(raw.contains("latex_tree_seeds"), id + " loot must NOT drop latex_tree_seeds");
            assertFalse(raw.contains("\"conditions\""), id + " loot must use singular 'condition'");
            assertFalse(raw.contains("\"functions\""), id + " loot must use singular 'modifier'");

            JsonObject loot = parseNoBom(lootPath);
            assertEquals("minecraft:entity", loot.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, loot.get("random_sequence").getAsString());
            JsonArray pools = loot.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, id + " loot requires >= 3 pools");

            Set<String> drops = new HashSet<>();
            for (JsonElement pEl : pools) {
                JsonObject pool = pEl.getAsJsonObject();
                assertTrue(pool.has("condition"), id + " pool missing singular 'condition'");
                for (JsonElement entEl : pool.getAsJsonArray("entries")) {
                    String itemId = entEl.getAsJsonObject().get("name").getAsString();
                    drops.add(itemId);
                    if (itemId.startsWith("latexcraft:")) {
                        String shortItem = itemId.substring("latexcraft:".length());
                        assertTrue(
                                Files.isRegularFile(assetsRoot.resolve("items/" + shortItem + ".json")),
                                id + " loot references missing latexcraft item: " + itemId);
                    }
                }
            }
            for (String req : expectedDrops.get(id)) {
                assertTrue(drops.contains(req), id + " loot missing required drop " + req);
            }
        }
    }

    @Test
    void spawnEggsHaveGloballyUniqueTintsAndValidMc264Models() throws IOException {
        Set<String> ownFiles = CrystalMobsV3Ids.ALL_SPAWN_EGG_IDS.stream()
                .map(id -> id + ".json")
                .collect(Collectors.toSet());

        Map<String, int[]> existingPairs = new LinkedHashMap<>();
        try (Stream<Path> walk = Files.list(assetsRoot.resolve("items"))) {
            for (Path p : walk.filter(f -> f.getFileName().toString().endsWith("_spawn_egg.json")).sorted().toList()) {
                String fn = p.getFileName().toString();
                if (ownFiles.contains(fn)) {
                    continue;
                }
                JsonObject obj = parseNoBom(p);
                JsonObject m = obj.getAsJsonObject("model");
                if (m != null && m.has("tints")) {
                    JsonArray t = m.getAsJsonArray("tints");
                    if (t.size() == 2) {
                        existingPairs.put(fn, new int[]{
                                t.get(0).getAsJsonObject().get("value").getAsInt(),
                                t.get(1).getAsJsonObject().get("value").getAsInt()
                        });
                    }
                }
            }
        }

        for (String eggId : CrystalMobsV3Ids.ALL_SPAWN_EGG_IDS) {
            Path itemDef = assetsRoot.resolve("items/" + eggId + ".json");
            Path modelDef = assetsRoot.resolve("models/item/" + eggId + ".json");
            assertTrue(Files.isRegularFile(itemDef), "Missing spawn egg item def: " + itemDef);
            assertTrue(Files.isRegularFile(modelDef), "Missing spawn egg model: " + modelDef);

            JsonObject def = parseNoBom(itemDef).getAsJsonObject("model");
            assertEquals("minecraft:model", def.get("type").getAsString());
            assertEquals("latexcraft:item/" + eggId, def.get("model").getAsString());
            JsonArray tints = def.getAsJsonArray("tints");
            assertEquals(2, tints.size());
            int primary = tints.get(0).getAsJsonObject().get("value").getAsInt();
            int secondary = tints.get(1).getAsJsonObject().get("value").getAsInt();
            assertNotEquals(primary, secondary);
            assertTrue(redmeanDistance(primary, secondary) >= 250.0, eggId + " self-contrast too low");

            for (Map.Entry<String, int[]> other : existingPairs.entrySet()) {
                int[] o = other.getValue();
                assertTrue(pairEuclidean6D(primary, secondary, o[0], o[1]) >= 80.0,
                        eggId + " 6D RGB distance too close to " + other.getKey());
                assertTrue(pairRedmeanDistance(primary, secondary, o[0], o[1]) >= 135.0,
                        eggId + " Redmean distance too close to " + other.getKey());
            }
            existingPairs.put(eggId + ".json", new int[]{primary, secondary});

            JsonObject model = parseNoBom(modelDef);
            assertEquals("minecraft:item/generated", model.get("parent").getAsString());
            JsonObject tex = model.getAsJsonObject("textures");
            assertEquals("latexcraft:item/v3_spawn_egg_base", tex.get("layer0").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_overlay", tex.get("layer1").getAsString());
            assertEquals("latexcraft:item/v3_spawn_egg_gloss", tex.get("layer2").getAsString());
        }
    }

    @Test
    void biomeModifiersTargetAllCrysBiomesAndDefineSpawnCosts() throws IOException {
        Path bmDir = dataRoot.resolve("neoforge/biome_modifier");
        JsonObject spawns = parseNoBom(bmDir.resolve("v3_crystal_spawns.json"));
        assertEquals("neoforge:add_spawns", spawns.get("type").getAsString());
        assertEquals("#latexcraft:is_crystalline_latex", spawns.get("biomes").getAsString());

        // Confirm #latexcraft:is_crystalline_latex covers all 10 v3_crys_* biomes
        JsonObject crysTag = parseNoBom(dataRoot.resolve("tags/worldgen/biome/is_crystalline_latex.json"));
        JsonArray crysBiomes = crysTag.getAsJsonArray("values");
        assertTrue(crysBiomes.size() >= 10, "Expected >= 10 v3_crys_* biomes in is_crystalline_latex tag");
        for (JsonElement bEl : crysBiomes) {
            assertTrue(bEl.getAsString().startsWith("latexcraft:v3_crys_"),
                    "Unexpected non-v3_crys biome in is_crystalline_latex: " + bEl.getAsString());
        }

        JsonArray spawnerArr = spawns.getAsJsonArray("spawners");
        assertEquals(3, spawnerArr.size());
        Set<String> seen = new HashSet<>();
        for (JsonElement sEl : spawnerArr) {
            JsonObject sp = sEl.getAsJsonObject();
            String type = sp.get("type").getAsString();
            assertTrue(type.startsWith("latexcraft:"));
            seen.add(type.substring("latexcraft:".length()));
            assertFalse(sp.has("minCount") || sp.has("maxCount"), "MC 26.4 forbids legacy minCount/maxCount");
            int weight = sp.get("weight").getAsInt();
            assertTrue(weight >= 1 && weight <= 40, "Unbalanced spawn weight: " + weight);
            JsonObject count = sp.getAsJsonObject("count");
            assertEquals("minecraft:uniform", count.get("type").getAsString());
            int min = count.get("min_inclusive").getAsInt();
            int max = count.get("max_inclusive").getAsInt();
            assertTrue(min >= 1 && min <= max && max <= 4, "Pack size out of [1..4]");
        }
        assertEquals(Set.copyOf(CrystalMobsV3Ids.ALL_ENTITY_IDS), seen);

        // Sentinel & Drone spawn_costs modifiers
        for (String entityId : List.of(
                CrystalMobsV3Ids.FERRO_POLYMER_SENTINEL,
                CrystalMobsV3Ids.CHROME_DRONE_AUTOMATON
        )) {
            JsonObject costMod = parseNoBom(bmDir.resolve(entityId + "_spawn_costs.json"));
            assertEquals("neoforge:add_spawn_costs", costMod.get("type").getAsString());
            assertEquals("#latexcraft:is_crystalline_latex", costMod.get("biomes").getAsString());
            assertEquals("latexcraft:" + entityId, costMod.get("entity_types").getAsString());
            JsonObject cost = costMod.getAsJsonObject("spawn_cost");
            double budget = cost.get("energy_budget").getAsDouble();
            double charge = cost.get("charge").getAsDouble();
            assertTrue(budget > 0.0 && budget <= 1.0, entityId + " invalid energy_budget: " + budget);
            assertTrue(charge > 0.0 && charge <= 2.0, entityId + " invalid charge: " + charge);
        }
    }

    @Test
    void studioOggSfxAndV3FragmentComplyWithAudioAndLocalizationContracts() throws IOException {
        JsonObject frag = parseNoBom(moduleRoot.resolve("tools/v3_fragments/lc2_mob_crystal.json"));
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-mob-crystal", frag.get("worker").getAsString());

        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "100% EN/IT key parity required");
        assertTrue(langEn.size() >= 9, "Expected >= 9 EN/IT localization keys");

        for (String key : langEn.keySet()) {
            String en = langEn.get(key).getAsString();
            String it = langIt.get(key).getAsString();
            assertFalse(en.isBlank());
            assertFalse(it.isBlank());
            assertNotEquals(en, it, "IT translation must be localized: " + key);
            assertFalse(it.toLowerCase().contains("latex"),
                    "Italian localization must use 'Lattice', not 'Latex': " + key + " -> " + it);
        }
        assertTrue(langIt.get("entity.latexcraft.v3_chrome_drone_automaton").getAsString().contains("Lattice"),
                "Italian drone translation should use 'Lattice'");

        // Verify all 3 bespoke studio OGG files decode cleanly through MC 26.4 JOrbisAudioStream
        JsonObject soundsExtra = frag.getAsJsonObject("sounds_extra");
        assertEquals(Set.copyOf(CrystalMobsV3Ids.ALL_SOUND_IDS), soundsExtra.keySet());
        for (String soundId : CrystalMobsV3Ids.ALL_SOUND_IDS) {
            JsonObject ev = soundsExtra.getAsJsonObject(soundId);
            String subKey = ev.get("subtitle").getAsString();
            assertTrue(langEn.has(subKey) && langIt.has(subKey), "Missing subtitle key " + subKey);
            JsonObject entry = ev.getAsJsonArray("sounds").get(0).getAsJsonObject();
            double vol = entry.get("volume").getAsDouble();
            int atten = entry.get("attenuation_distance").getAsInt();
            assertTrue(vol >= 0.15 && vol <= 0.65, soundId + " volume outside [0.15..0.65]: " + vol);
            assertTrue(atten >= 8 && atten <= 32, soundId + " attenuation outside [8..32]: " + atten);

            String ref = entry.get("name").getAsString();
            assertTrue(ref.startsWith("latexcraft:"));
            Path oggPath = assetsRoot.resolve("sounds/" + ref.substring("latexcraft:".length()) + ".ogg");
            assertTrue(Files.isRegularFile(oggPath), "Missing OGG file: " + oggPath);

            byte[] bytes = Files.readAllBytes(oggPath);
            float[] maxPeak = {0.0F};
            double[] sumSq = {0.0};
            long[] samples = {0L};
            float[] first = {0.0F};
            float[] last = {0.0F};
            try (JOrbisAudioStream stream = new JOrbisAudioStream(new ByteArrayInputStream(bytes))) {
                AudioFormat fmt = stream.getFormat();
                assertEquals(1, fmt.getChannels(), soundId + " must be mono");
                assertEquals(44_100.0F, fmt.getSampleRate(), 1.0F, soundId + " must be 44.1kHz");
                while (stream.readChunk(sample -> {
                    assertTrue(Float.isFinite(sample));
                    if (samples[0] == 0L) {
                        first[0] = sample;
                    }
                    last[0] = sample;
                    samples[0]++;
                    float abs = Math.abs(sample);
                    if (abs > maxPeak[0]) {
                        maxPeak[0] = abs;
                    }
                    sumSq[0] += (double) sample * (double) sample;
                })) {
                    // consume stream
                }
            }
            assertTrue(samples[0] > 20_000L, soundId + " unexpectedly short");
            double peakDb = 20.0 * Math.log10(Math.max(1.0e-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1.0e-9, Math.sqrt(sumSq[0] / samples[0])));
            assertTrue(peakDb <= -1.50 && peakDb >= -12.0, soundId + " peak out of bounds: " + peakDb);
            assertTrue(rmsDb <= -17.5 && rmsDb >= -30.0, soundId + " RMS out of bounds: " + rmsDb);
            assertTrue(Math.abs(first[0]) < 0.015F && Math.abs(last[0]) < 0.015F,
                    soundId + " missing smooth fade-in/out");
        }
    }

    private static void verifyEntityTexture(Path path, int expectedSize, int minLit, boolean emissive) throws IOException {
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Missing texture: " + path);
        assertEquals(expectedSize, img.getWidth(), "Width mismatch: " + path);
        assertEquals(expectedSize, img.getHeight(), "Height mismatch: " + path);
        int lit = 0;
        int maxRgb = 0;
        double maxLum = 0.0;
        for (int y = 0; y < expectedSize; y++) {
            for (int x = 0; x < expectedSize; x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                if (a == 0) {
                    assertEquals(0, r | g | b, "Transparent RGB leak in " + path + " at (" + x + "," + y + ")");
                } else {
                    lit++;
                    maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                    maxLum = Math.max(maxLum, 0.2126 * r + 0.7152 * g + 0.0722 * b);
                }
            }
        }
        assertTrue(lit >= minLit, "Sparse texture " + path + ": " + lit + " lit px");
        assertTrue(maxRgb <= 232, "Bliss maxRGB > 232 in " + path + ": " + maxRgb);
        if (emissive) {
            assertTrue(maxLum <= 210.0, "Emissive maxLum > 210 in " + path + ": " + maxLum);
        }
    }

    private static double redmeanDistance(int rgb1, int rgb2) {
        int r1 = (rgb1 >>> 16) & 0xFF;
        int g1 = (rgb1 >>> 8) & 0xFF;
        int b1 = rgb1 & 0xFF;
        int r2 = (rgb2 >>> 16) & 0xFF;
        int g2 = (rgb2 >>> 8) & 0xFF;
        int b2 = rgb2 & 0xFF;
        double rMean = (r1 + r2) * 0.5;
        double dr = r1 - r2;
        double dg = g1 - g2;
        double db = b1 - b2;
        return Math.sqrt((2.0 + rMean / 256.0) * dr * dr + 4.0 * dg * dg + (2.0 + (255.0 - rMean) / 256.0) * db * db);
    }

    private static double pairRedmeanDistance(int p1, int s1, int p2, int s2) {
        return Math.hypot(redmeanDistance(p1, p2), redmeanDistance(s1, s2));
    }

    private static double pairEuclidean6D(int p1, int s1, int p2, int s2) {
        int dr1 = ((p1 >>> 16) & 0xFF) - ((p2 >>> 16) & 0xFF);
        int dg1 = ((p1 >>> 8) & 0xFF) - ((p2 >>> 8) & 0xFF);
        int db1 = (p1 & 0xFF) - (p2 & 0xFF);
        int dr2 = ((s1 >>> 16) & 0xFF) - ((s2 >>> 16) & 0xFF);
        int dg2 = ((s1 >>> 8) & 0xFF) - ((s2 >>> 8) & 0xFF);
        int db2 = (s1 & 0xFF) - (s2 & 0xFF);
        return Math.sqrt(dr1 * dr1 + dg1 * dg1 + db1 * db1 + dr2 * dr2 + dg2 * dg2 + db2 * db2);
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing JSON: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }
}
