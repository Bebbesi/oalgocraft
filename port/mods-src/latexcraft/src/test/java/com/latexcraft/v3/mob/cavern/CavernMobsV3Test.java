package com.latexcraft.v3.mob.cavern;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.mob.cavern.client.CavernEchoStalkerModel;
import com.latexcraft.v3.mob.cavern.client.CavernEchoStalkerRenderState;
import com.latexcraft.v3.mob.cavern.client.GooMimicChestModel;
import com.latexcraft.v3.mob.cavern.client.GooMimicChestRenderState;
import com.latexcraft.v3.mob.cavern.client.ModCavernMobsV3Client;
import com.latexcraft.v3.mob.cavern.client.SubterraneanDrillWormModel;
import com.latexcraft.v3.mob.cavern.client.SubterraneanDrillWormRenderState;
import it.unimi.dsi.fastutil.floats.FloatConsumer;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import javax.sound.sampled.AudioFormat;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.sounds.JOrbisAudioStream;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Permanent verification suite for the 3 LatexCraft V3 Deep Subterranean Cavern Horrors
 * ({@code v3_cavern_echo_stalker}, {@code v3_goo_mimic_chest}, {@code v3_subterranean_drill_worm}):
 *
 * <ul>
 *   <li>Registry holders, attributes (42 / 46 / 58 HP), spawn eggs, and 12 sound events.</li>
 *   <li>Pure-Java gameplay math (blind acoustic motion ranges, cardinal mimic vault snap).</li>
 *   <li>Early {@code Difficulty.PEACEFUL} &amp; deep subterranean spawn guards.</li>
 *   <li>Dedicated-server side safety (zero client imports in common package).</li>
 *   <li>{@link LatexSoundThrottle} wiring, {@code ambientInterval >= 280}, {@code vol <= 0.75F}.</li>
 *   <li>Articulated {@code EntityModel} layer bake + finite transforms across all animation states.</li>
 *   <li>Entity diffuse/emissive PNGs + spawn eggs (zero RGB leaks, Bliss anti-bloom caps).</li>
 *   <li>12 mono 44.1 kHz OGG Vorbis files (peak, RMS, zero clipping, zero edge clicks).</li>
 *   <li>Strict MC 26.4 loot tables, NeoForge biome modifiers ({@code #latexcraft:is_cavern_latex}),
 *       {@code spawn_costs}, and {@code tools/v3_fragments/lc2_mob_cavern.json} EN/IT parity.</li>
 * </ul>
 */
final class CavernMobsV3Test {

    private static final double MAX_PEAK_DBFS = -1.50;
    private static final double MIN_PEAK_DBFS = -38.0;
    private static final double MAX_IDLE_RMS_DBFS = -17.5;
    private static final double MAX_SFX_RMS_DBFS = -14.0;
    private static final float CLIPPING_THRESHOLD = 0.985F;
    private static final float MAX_EDGE_CLICK = 0.015F;

    private static Path moduleRoot;
    private static Path javaCavernRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 10 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                moduleRoot = cursor;
                javaCavernRoot = cursor.resolve("src/main/java/com/latexcraft/v3/mob/cavern");
                assetsRoot = cursor.resolve("src/main/resources/assets/latexcraft");
                dataRoot = cursor.resolve("src/main/resources/data/latexcraft");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(moduleRoot, "Could not locate latexcraft module root containing build.gradle");
    }

    @Test
    void registriesExposeAllThreeSpeciesSpawnEggsSoundsAndExactHpAttributes() {
        // Null-bus calls must remain safe idempotent no-ops
        ModCavernMobsV3.register(null);
        ModCavernMobsV3Client.initClient(null);

        assertEquals(3, ModCavernMobsV3.ENTITY_TYPES.getEntries().size());
        assertEquals(3, ModCavernMobsV3.ITEMS.getEntries().size());
        assertEquals(12, ModCavernMobsV3.SOUNDS.getEntries().size());

        Set<String> registeredEntities = new HashSet<>();
        ModCavernMobsV3.ENTITY_TYPES.getEntries().forEach(h -> registeredEntities.add(h.getId().getPath()));
        assertEquals(Set.copyOf(CavernMobsIdsV3.ALL_ENTITY_IDS), registeredEntities);

        Set<String> registeredEggs = new HashSet<>();
        ModCavernMobsV3.ITEMS.getEntries().forEach(h -> registeredEggs.add(h.getId().getPath()));
        assertEquals(Set.copyOf(CavernMobsIdsV3.ALL_SPAWN_EGG_IDS), registeredEggs);

        Set<String> registeredSounds = new HashSet<>();
        ModCavernMobsV3.SOUNDS.getEntries().forEach(h -> registeredSounds.add(h.getId().getPath()));
        assertEquals(Set.copyOf(CavernMobsIdsV3.ALL_SOUND_IDS), registeredSounds);

        // Verify calibrated HP & combat attributes for all 3 deep cavern horrors
        AttributeSupplier stalker = CavernEchoStalkerEntity.createAttributes().build();
        assertEquals(42.0, stalker.getBaseValue(Attributes.MAX_HEALTH), 1e-6);
        assertEquals(8.0, stalker.getBaseValue(Attributes.ATTACK_DAMAGE), 1e-6);

        AttributeSupplier mimic = GooMimicChestEntity.createAttributes().build();
        assertEquals(46.0, mimic.getBaseValue(Attributes.MAX_HEALTH), 1e-6);
        assertEquals(9.0, mimic.getBaseValue(Attributes.ATTACK_DAMAGE), 1e-6);
        assertTrue(mimic.getBaseValue(Attributes.ARMOR) >= 8.0);

        AttributeSupplier worm = SubterraneanDrillWormEntity.createAttributes().build();
        assertEquals(58.0, worm.getBaseValue(Attributes.MAX_HEALTH), 1e-6);
        assertEquals(10.5, worm.getBaseValue(Attributes.ATTACK_DAMAGE), 1e-6);
        assertTrue(worm.getBaseValue(Attributes.ARMOR) >= 10.0);
    }

    @Test
    void gameplayMathAndNullSpawnGuardsBehaveDeterministically() {
        // Blind Echo Stalker motion detection rewards motionless crouching stealth
        double crouchStill = CavernEchoStalkerEntity.computeAcousticDetectRange(false, true, 0.0);
        double walkMove = CavernEchoStalkerEntity.computeAcousticDetectRange(false, false, 0.01);
        double sprintMove = CavernEchoStalkerEntity.computeAcousticDetectRange(true, false, 0.04);
        assertEquals(CavernEchoStalkerEntity.STEALTH_TOUCH_RANGE, crouchStill, 1e-6);
        assertTrue(crouchStill < walkMove && walkMove < sprintMove,
                "Expected stealth < walk < sprint detection radii");

        // Goo Mimic Chest snaps cleanly to cardinal 90-degree vault orientations
        assertEquals(0.0F, GooMimicChestEntity.snapToCardinalYaw(24.0F), 1e-5F);
        assertEquals(90.0F, GooMimicChestEntity.snapToCardinalYaw(72.0F), 1e-5F);
        assertEquals(180.0F, GooMimicChestEntity.snapToCardinalYaw(160.0F), 1e-5F);
        assertEquals(-90.0F, GooMimicChestEntity.snapToCardinalYaw(-80.0F), 1e-5F);

        // Early Peaceful / null guards on all 3 subterranean spawn predicates
        assertFalse(CavernEchoStalkerEntity.checkEchoStalkerSpawnRules(null, null, null, null, null));
        assertFalse(GooMimicChestEntity.checkMimicChestSpawnRules(null, null, null, null, null));
        assertFalse(SubterraneanDrillWormEntity.checkDrillWormSpawnRules(null, null, null, null, null));
        assertFalse(ModCavernMobsV3.checkDeepCavernSpawnRules(null, null, null, null, null, 2));
    }

    @Test
    void commonSourcesAreServerSafeAndEnforceSoundThrottleIntervalAndVolumeCaps() throws IOException {
        List<Path> commonSources;
        try (Stream<Path> walk = Files.list(javaCavernRoot)) {
            commonSources = walk.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".java"))
                    .sorted()
                    .toList();
        }
        assertEquals(5, commonSources.size(), "Expected 5 common Java sources under v3/mob/cavern");

        Pattern forbiddenClient = Pattern.compile(
                "(?m)^\\s*import\\s+(?:net\\.minecraft\\.client\\.|com\\.mojang\\.blaze3d\\.|com\\.latexcraft\\.(?:[^;]*\\.)?client\\.)");
        Pattern playSoundVol = Pattern.compile("playSound\\([^,]+,\\s*(\\d+\\.\\d+)[fF]");
        Pattern getVolPattern = Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]");
        Pattern intervalPattern = Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;");

        int checkedEntities = 0;
        for (Path p : commonSources) {
            String src = readUtf8NoBom(p);
            String name = p.getFileName().toString();
            assertFalse(forbiddenClient.matcher(src).find(),
                    name + " must contain zero client imports for dedicated-server safety");

            if (!name.endsWith("Entity.java")) {
                continue;
            }
            checkedEntities++;
            assertTrue(src.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                    name + " must gate playAmbientSound() via LatexSoundThrottle");

            Matcher itvM = intervalPattern.matcher(src);
            assertTrue(itvM.find(), name + " missing getAmbientSoundInterval()");
            int interval = Integer.parseInt(itvM.group(1));
            assertTrue(interval >= CavernMobsIdsV3.MIN_AMBIENT_INTERVAL_TICKS,
                    name + " ambientInterval=" + interval + " < 280");

            Matcher volM = getVolPattern.matcher(src);
            assertTrue(volM.find(), name + " missing getSoundVolume()");
            float baseVol = Float.parseFloat(volM.group(1));
            assertTrue(baseVol > 0.0F && baseVol <= CavernMobsIdsV3.MAX_SOUND_VOLUME,
                    name + " getSoundVolume()=" + baseVol + " > 0.75F");

            Matcher callVolM = playSoundVol.matcher(src);
            while (callVolM.find()) {
                float v = Float.parseFloat(callVolM.group(1));
                assertTrue(v <= CavernMobsIdsV3.MAX_SOUND_VOLUME,
                        name + " playSound call volume " + v + "F > 0.75F");
            }
            assertTrue(src.contains("Difficulty.PEACEFUL"), name + " must guard Difficulty.PEACEFUL");
        }
        assertEquals(3, checkedEntities);

        // Verify shared deep-cavern predicate strictly rejects sky visibility & surface altitudes
        String modSrc = readUtf8NoBom(javaCavernRoot.resolve("ModCavernMobsV3.java"));
        assertTrue(modSrc.contains("level.canSeeSky(pos)"), "Deep cavern spawn rule must reject open sky");
        assertTrue(modSrc.contains("FluidTags.LAVA"), "Deep cavern spawn rule must exclude lava");
        assertTrue(modSrc.contains(".fireImmune()"), "Subterranean Drill Worm must be fire-immune");
    }

    @Test
    void articulatedModelsBakeCleanlyAndProduceFiniteTransformsAcrossAllStates() {
        // 1. Cavern Echo Stalker
        ModelPart stalkerRoot = CavernEchoStalkerModel.createBodyLayer().bakeRoot();
        CavernEchoStalkerModel stalkerModel = new CavernEchoStalkerModel(stalkerRoot);
        CavernEchoStalkerRenderState stalkerState = new CavernEchoStalkerRenderState();
        for (float t : new float[]{0.0F, 12.5F, 64.0F}) {
            stalkerState.ageInTicks = t;
            stalkerState.walkAnimationPos = t * 0.4F;
            stalkerState.walkAnimationSpeed = 0.85F;
            stalkerState.alertLevel = 1.0F;
            stalkerState.echoPulsing = true;
            stalkerState.lungeProgress = 0.5F;
            stalkerState.slashProgress = 0.4F;
            stalkerModel.setupAnim(stalkerState);
            assertAllPartsFinite(stalkerRoot, "CavernEchoStalkerModel");
        }
        stalkerState.deathTime = 18.0F;
        stalkerModel.setupAnim(stalkerState);
        assertAllPartsFinite(stalkerRoot, "CavernEchoStalkerModel(death)");

        // 2. Goo Mimic Chest (disguised flush vault vs unfolded toothy maw)
        ModelPart mimicRoot = GooMimicChestModel.createBodyLayer().bakeRoot();
        GooMimicChestModel mimicModel = new GooMimicChestModel(mimicRoot);
        GooMimicChestRenderState mimicState = new GooMimicChestRenderState();
        mimicState.disguised = true;
        mimicState.unfoldProgress = 0.0F;
        mimicState.ageInTicks = 40.0F;
        mimicModel.setupAnim(mimicState);
        assertAllPartsFinite(mimicRoot, "GooMimicChestModel(disguised)");

        mimicState.disguised = false;
        mimicState.unfoldProgress = 1.0F;
        mimicState.chompProgress = 0.55F;
        mimicState.hopProgress = 0.45F;
        mimicState.walkAnimationPos = 8.0F;
        mimicState.walkAnimationSpeed = 0.75F;
        mimicModel.setupAnim(mimicState);
        assertAllPartsFinite(mimicRoot, "GooMimicChestModel(unfolded)");

        mimicState.deathTime = 18.0F;
        mimicModel.setupAnim(mimicState);
        assertAllPartsFinite(mimicRoot, "GooMimicChestModel(death)");

        // 3. Subterranean Drill Worm (surface, diving, subterranean, emerging, death)
        ModelPart wormRoot = SubterraneanDrillWormModel.createBodyLayer().bakeRoot();
        SubterraneanDrillWormModel wormModel = new SubterraneanDrillWormModel(wormRoot);
        SubterraneanDrillWormRenderState wormState = new SubterraneanDrillWormRenderState();
        for (int bState = 0; bState <= 3; bState++) {
            wormState.ageInTicks = 25.0F + bState * 10.0F;
            wormState.walkAnimationPos = 6.0F;
            wormState.walkAnimationSpeed = 0.80F;
            wormState.drillRpm = 1.0F;
            wormState.burrowState = bState;
            wormState.breachProgress = bState == 3 ? 0.5F : 0.0F;
            wormState.biteProgress = 0.4F;
            wormModel.setupAnim(wormState);
            assertAllPartsFinite(wormRoot, "SubterraneanDrillWormModel(state=" + bState + ")");
        }
        wormState.deathTime = 18.0F;
        wormModel.setupAnim(wormState);
        assertAllPartsFinite(wormRoot, "SubterraneanDrillWormModel(death)");
    }

    @Test
    void texturesAndEmissivesHaveZeroTransparentRgbLeaksAndRespectBlissAntiBloomCaps() throws IOException {
        Path entDir = assetsRoot.resolve("textures/entity");
        Path itemDir = assetsRoot.resolve("textures/item");

        for (String id : CavernMobsIdsV3.ALL_ENTITY_IDS) {
            Path diffPath = entDir.resolve(id + ".png");
            Path emisPath = entDir.resolve(id + "_emissive.png");
            Path eggTexPath = itemDir.resolve(id + "_spawn_egg.png");
            Path eggItemDef = assetsRoot.resolve("items/" + id + "_spawn_egg.json");
            Path eggModel = assetsRoot.resolve("models/item/" + id + "_spawn_egg.json");

            assertTrue(Files.isRegularFile(diffPath), "Missing entity diffuse PNG: " + diffPath);
            assertTrue(Files.isRegularFile(emisPath), "Missing entity emissive PNG: " + emisPath);
            assertTrue(Files.isRegularFile(eggTexPath), "Missing spawn egg PNG: " + eggTexPath);
            assertTrue(Files.isRegularFile(eggItemDef), "Missing MC 26.4 item def: " + eggItemDef);
            assertTrue(Files.isRegularFile(eggModel), "Missing spawn egg item model: " + eggModel);

            verifyCleanPng(diffPath, 128, 128, false);
            verifyCleanPng(emisPath, 128, 128, true);
            verifyCleanPng(eggTexPath, 16, 16, false);
        }
    }

    @Test
    void allTwelveCavernOggFilesMeetLoudnessZeroClipAndZeroClickBounds() throws IOException {
        Path v3SoundsDir = assetsRoot.resolve("sounds/v3");
        for (String soundId : CavernMobsIdsV3.ALL_SOUND_IDS) {
            Path ogg = v3SoundsDir.resolve(soundId + ".ogg");
            assertTrue(Files.isRegularFile(ogg), "Missing OGG file: " + ogg);

            byte[] magic = new byte[4];
            try (InputStream hin = Files.newInputStream(ogg)) {
                assertEquals(4, hin.read(magic));
            }
            assertEquals('O', magic[0]);
            assertEquals('g', magic[1]);
            assertEquals('g', magic[2]);
            assertEquals('S', magic[3]);

            float[] maxPeak = {0.0F};
            int[] clipCount = {0};
            double[] sumSq = {0.0};
            long[] samples = {0L};
            float[] first = {0.0F};
            float[] last = {0.0F};

            try (InputStream in = Files.newInputStream(ogg);
                 JOrbisAudioStream stream = new JOrbisAudioStream(in)) {
                AudioFormat fmt = stream.getFormat();
                assertEquals(44100.0F, fmt.getSampleRate(), 1.0F, soundId + " must be 44.1 kHz");
                assertEquals(1, fmt.getChannels(), soundId + " must be mono 3D SFX");

                FloatConsumer consumer = sample -> {
                    if (samples[0] == 0L) {
                        first[0] = sample;
                    }
                    last[0] = sample;
                    samples[0]++;
                    float abs = Math.abs(sample);
                    if (abs > maxPeak[0]) {
                        maxPeak[0] = abs;
                    }
                    if (abs >= CLIPPING_THRESHOLD) {
                        clipCount[0]++;
                    }
                    sumSq[0] += (double) sample * (double) sample;
                };
                while (stream.readChunk(consumer)) {
                    // Decode complete stream
                }
            }

            assertTrue(samples[0] > 4000L, soundId + " unexpectedly short");
            double peakDb = 20.0 * Math.log10(Math.max(1.0e-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1.0e-9, Math.sqrt(sumSq[0] / samples[0])));
            float edge = Math.max(Math.abs(first[0]), Math.abs(last[0]));
            float seam = Math.abs(last[0] - first[0]);

            assertEquals(0, clipCount[0], soundId + " clipped");
            assertTrue(peakDb <= MAX_PEAK_DBFS && peakDb >= MIN_PEAK_DBFS,
                    soundId + " peak=" + peakDb + " dBFS out of bounds");
            assertTrue(edge <= MAX_EDGE_CLICK && seam <= MAX_EDGE_CLICK,
                    soundId + " edge/seam click detected: edge=" + edge + ", seam=" + seam);
            double rmsCap = soundId.endsWith("_idle") ? MAX_IDLE_RMS_DBFS : MAX_SFX_RMS_DBFS;
            assertTrue(rmsDb <= rmsCap, soundId + " RMS=" + rmsDb + " dBFS > " + rmsCap);
        }
    }

    @Test
    void lootTablesFollowStrictMc264SchemaAndDropValidThemedMineralsAndRelics() throws IOException {
        Path lootDir = dataRoot.resolve("loot_table/entities");
        Path itemsDir = assetsRoot.resolve("items");

        Set<String> wormItems = new HashSet<>();
        Set<String> mimicItems = new HashSet<>();

        for (String id : CavernMobsIdsV3.ALL_ENTITY_IDS) {
            Path ltPath = lootDir.resolve(id + ".json");
            String raw = readUtf8NoBom(ltPath);
            assertFalse(raw.contains("\"functions\""), id + " loot table uses legacy plural 'functions'");
            assertFalse(raw.contains("\"conditions\""), id + " loot table uses legacy plural 'conditions'");

            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", obj.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, obj.get("random_sequence").getAsString());

            JsonArray pools = obj.getAsJsonArray("pools");
            assertTrue(pools.size() >= 3, id + " loot table must have >= 3 rich pools");

            for (JsonElement poolEl : pools) {
                JsonArray entries = poolEl.getAsJsonObject().getAsJsonArray("entries");
                assertTrue(entries.size() >= 1);
                for (JsonElement entryEl : entries) {
                    String itemRef = entryEl.getAsJsonObject().get("name").getAsString();
                    assertTrue(itemRef.startsWith("latexcraft:"), "Unexpected drop namespace: " + itemRef);
                    String stem = itemRef.substring("latexcraft:".length());
                    assertTrue(Files.isRegularFile(itemsDir.resolve(stem + ".json")),
                            id + " drops non-existent item: " + itemRef);
                    if (CavernMobsIdsV3.SUBTERRANEAN_DRILL_WORM.equals(id)) {
                        wormItems.add(stem);
                    } else if (CavernMobsIdsV3.GOO_MIMIC_CHEST.equals(id)) {
                        mimicItems.add(stem);
                    }
                }
            }
        }

        // Drill worm drops abyssal latexite & vulcanite
        assertTrue(wormItems.contains("raw_abyssal_latexite"), "Drill worm must drop raw_abyssal_latexite");
        assertTrue(wormItems.contains("raw_vulcanite"), "Drill worm must drop raw_vulcanite");
        assertTrue(wormItems.contains("vulcanite_crystal"), "Drill worm must drop vulcanite_crystal");

        // Goo mimic chest drops generous mineral & relic variety (>= 10 distinct treasures)
        assertTrue(mimicItems.size() >= 10, "Mimic chest must offer >= 10 distinct minerals/relics, got " + mimicItems.size());
        assertTrue(mimicItems.contains("prismatic_amber_gem"));
        assertTrue(mimicItems.contains("resonance_return_shard"));
    }

    @Test
    void biomeModifiersTargetCavernLatexOnlyUseMc264SpawnersAndConfigureSpawnCosts() throws IOException {
        // 1. Verify #latexcraft:is_cavern_latex contains strictly v3_cave_* biomes
        JsonObject cavernTag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/is_cavern_latex.json"));
        JsonArray cavernBiomes = cavernTag.getAsJsonArray("values");
        assertTrue(cavernBiomes.size() >= 10, "Expected 10 deep v3_cave_* biomes in #latexcraft:is_cavern_latex");
        for (JsonElement el : cavernBiomes) {
            String b = el.getAsString();
            assertTrue(b.startsWith("latexcraft:v3_cave_"),
                    "#latexcraft:is_cavern_latex must target deep v3_cave_* biomes only, got " + b);
        }

        // 2. Verify neoforge/biome_modifier/v3_cavern_spawns.json uses MC 26.4 SpawnerData ('count', not legacy minCount/maxCount)
        Path spawnsPath = dataRoot.resolve("neoforge/biome_modifier/v3_cavern_spawns.json");
        String spawnsRaw = readUtf8NoBom(spawnsPath);
        assertFalse(spawnsRaw.contains("\"minCount\"") || spawnsRaw.contains("\"maxCount\""),
                "v3_cavern_spawns.json must use MC 26.4 'count' IntProvider, never legacy minCount/maxCount");
        JsonObject spawns = JsonParser.parseString(spawnsRaw).getAsJsonObject();
        assertEquals("neoforge:add_spawns", spawns.get("type").getAsString());
        assertEquals("#latexcraft:is_cavern_latex", spawns.get("biomes").getAsString());

        Set<String> spawnedEntities = new HashSet<>();
        for (JsonElement el : spawns.getAsJsonArray("spawners")) {
            JsonObject sp = el.getAsJsonObject();
            String type = sp.get("type").getAsString();
            assertTrue(sp.get("weight").getAsInt() > 0);
            assertTrue(sp.has("count"), "MC 26.4 SpawnerData requires 'count' field for " + type);
            spawnedEntities.add(type);
        }
        assertEquals(Set.of(
                "latexcraft:v3_cavern_echo_stalker",
                "latexcraft:v3_goo_mimic_chest",
                "latexcraft:v3_subterranean_drill_worm"
        ), spawnedEntities);

        // 3. Verify spawn_costs modifier for Subterranean Drill Worm (and Mimic Chest)
        JsonObject wormCost = parseJsonNoBom(
                dataRoot.resolve("neoforge/biome_modifier/v3_subterranean_drill_worm_spawn_costs.json"));
        assertEquals("neoforge:add_spawn_costs", wormCost.get("type").getAsString());
        assertEquals("#latexcraft:is_cavern_latex", wormCost.get("biomes").getAsString());
        assertEquals("latexcraft:v3_subterranean_drill_worm", wormCost.get("entity_types").getAsString());
        JsonObject costObj = wormCost.getAsJsonObject("spawn_cost");
        assertTrue(costObj.get("energy_budget").getAsDouble() > 0.0);
        assertTrue(costObj.get("charge").getAsDouble() > 0.0);
    }

    @Test
    void fragmentHasStrictEnItParityItalianLatticeTerminologyAndCalibratedSounds() throws IOException {
        JsonObject frag = parseJsonNoBom(moduleRoot.resolve("tools/v3_fragments/lc2_mob_cavern.json"));
        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-mob-cavern", frag.get("worker").getAsString());

        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "Fragment lang_en and lang_it must have 100% key parity");

        boolean foundLattice = false;
        for (Map.Entry<String, JsonElement> e : it.entrySet()) {
            String val = e.getValue().getAsString();
            assertFalse(val.contains("Latex"), "Italian translation must use 'Lattice', not 'Latex': " + e.getKey());
            if (val.toLowerCase(java.util.Locale.ROOT).contains("lattice")) {
                foundLattice = true;
            }
        }
        assertTrue(foundLattice, "Italian fragment translations must use canonical 'Lattice' terminology");

        JsonObject soundsExtra = frag.getAsJsonObject("sounds_extra");
        assertEquals(Set.copyOf(CavernMobsIdsV3.ALL_SOUND_IDS), soundsExtra.keySet());
        for (String sId : CavernMobsIdsV3.ALL_SOUND_IDS) {
            JsonObject ev = soundsExtra.getAsJsonObject(sId);
            String subKey = ev.get("subtitle").getAsString();
            assertTrue(en.has(subKey) && it.has(subKey), "Missing EN/IT subtitle key: " + subKey);
            JsonObject entry = ev.getAsJsonArray("sounds").get(0).getAsJsonObject();
            double vol = entry.get("volume").getAsDouble();
            int atten = entry.get("attenuation_distance").getAsInt();
            assertTrue(vol >= 0.15 && vol <= (sId.endsWith("_idle") ? 0.65 : 0.75),
                    sId + " volume=" + vol + " out of calibrated range");
            assertTrue(atten >= 8 && atten <= 32, sId + " attenuation=" + atten + " out of [8, 32]");
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void verifyCleanPng(Path path, int expectedW, int expectedH, boolean isEmissive) throws IOException {
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Unreadable PNG: " + path);
        assertEquals(expectedW, img.getWidth(), "Unexpected width for " + path.getFileName());
        assertEquals(expectedH, img.getHeight(), "Unexpected height for " + path.getFileName());

        int[] px = img.getRGB(0, 0, expectedW, expectedH, null, 0, expectedW);
        int lit = 0;
        int leaks = 0;
        int maxRgb = 0;
        double maxLum = 0.0;
        for (int argb : px) {
            int a = (argb >>> 24) & 0xFF;
            int r = (argb >>> 16) & 0xFF;
            int g = (argb >>> 8) & 0xFF;
            int b = argb & 0xFF;
            if (a == 0) {
                if ((argb & 0x00FFFFFF) != 0) {
                    leaks++;
                }
            } else {
                lit++;
                maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                maxLum = Math.max(maxLum, 0.2126 * r + 0.7152 * g + 0.0722 * b);
            }
        }
        assertEquals(0, leaks, path.getFileName() + " contains transparent RGB leaks");
        assertTrue(lit > 0, path.getFileName() + " has zero opaque pixels");
        if (isEmissive) {
            assertTrue(maxRgb <= 232, path.getFileName() + " maxRgb=" + maxRgb + " > 232 (Bliss cap)");
            assertTrue(maxLum <= 210.0, path.getFileName() + " maxLum=" + maxLum + " > 210.0 (Bliss cap)");
        }
    }

    private static void assertAllPartsFinite(ModelPart root, String context) {
        List<String> bad = new ArrayList<>();
        root.getAllParts().forEach(part -> {
            if (!Float.isFinite(part.x) || !Float.isFinite(part.y) || !Float.isFinite(part.z)
                    || !Float.isFinite(part.xRot) || !Float.isFinite(part.yRot) || !Float.isFinite(part.zRot)) {
                bad.add(context + ": non-finite ModelPart transform");
            }
        });
        assertEquals(List.of(), bad, "Non-finite animation transforms detected");
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
