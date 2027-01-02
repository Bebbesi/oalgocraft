package com.latexcraft.v3.mob.fanatic;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.mob.fanatic.client.FanaticAcolyteModel;
import com.latexcraft.v3.mob.fanatic.client.FanaticAcolyteRenderState;
import com.latexcraft.v3.mob.fanatic.client.FanaticCenobiteWardenModel;
import com.latexcraft.v3.mob.fanatic.client.FanaticCenobiteWardenRenderState;
import com.latexcraft.v3.mob.fanatic.client.FanaticChoristerModel;
import com.latexcraft.v3.mob.fanatic.client.FanaticChoristerRenderState;
import com.latexcraft.v3.mob.fanatic.client.FanaticFlagellantModel;
import com.latexcraft.v3.mob.fanatic.client.FanaticFlagellantRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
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
import net.minecraft.client.model.geom.ModelPart;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for all 4 Latex Fanatic Cultist mobs:
 * {@code v3_fanatic_acolyte}, {@code v3_fanatic_flagellant},
 * {@code v3_fanatic_cenobite_warden}, and {@code v3_fanatic_chorister}.
 *
 * <p>Validates registries, calibrated HP/combat stats, pure-Java combat math, real MC 26.4
 * {@code EntityModel} baking &amp; animation sweeps, entity/emissive/item PNGs (zero transparent
 * RGB leaks, Bliss anti-bloom bounds), MC 26.4 strict loot tables, NeoForge biome modifiers +
 * heavy Warden {@code spawn_costs}, {@link LatexSoundThrottle} audio bounds, dedicated-server
 * side safety, and {@code tools/v3_fragments/lc2_mob_fanatics.json} EN/IT ('Lattice') parity.
 */
class FanaticMobsV3Test {

    private static final Pattern HIGH_PLAYSOUND_VOL =
            Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(\\d+\\.\\d+)[fF]");
    private static final Pattern AMBIENT_INTERVAL_PAT =
            Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;");
    private static final Pattern SOUND_VOLUME_PAT =
            Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]\\s*;");

    private static Path projectRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path javaFanaticRoot;

    @BeforeAll
    static void locateProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                projectRoot = cursor;
                assetsRoot = cursor.resolve("src/main/resources/assets/latexcraft");
                dataRoot = cursor.resolve("src/main/resources/data/latexcraft");
                javaFanaticRoot = cursor.resolve("src/main/java/com/latexcraft/v3/mob/fanatic");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(projectRoot, "Could not locate latexcraft module root");
    }

    // -------------------------------------------------------------------------
    // 1. Registry Counts, Stat Calibration & Pure-Java Combat Math
    // -------------------------------------------------------------------------

    @Test
    void deferredRegistersExposeAllFourFanaticsFourSpawnEggsAndFanaticCloth() {
        assertEquals(4, ModMobFanaticsV3.ALL_ENTITY_IDS.size());
        assertEquals(4, ModMobFanaticsV3.ALL_SPAWN_EGG_IDS.size());
        assertEquals(5, ModMobFanaticsV3.ALL_ITEM_IDS.size());
        assertEquals(4, ModMobFanaticsV3.ENTITIES.getEntries().size());
        assertEquals(5, ModMobFanaticsV3.ITEMS.getEntries().size());

        // Exact HP calibration from design specification
        assertEquals(28.0, FanaticAcolyteEntity.MAX_HEALTH, 1.0E-6);
        assertEquals(32.0, FanaticFlagellantEntity.MAX_HEALTH, 1.0E-6);
        assertEquals(56.0, FanaticCenobiteWardenEntity.MAX_HEALTH, 1.0E-6);
        assertEquals(30.0, FanaticChoristerEntity.MAX_HEALTH, 1.0E-6);

        // Speed & armor role differentiation
        assertTrue(FanaticFlagellantEntity.MOVEMENT_SPEED > FanaticAcolyteEntity.MOVEMENT_SPEED);
        assertTrue(FanaticAcolyteEntity.MOVEMENT_SPEED > FanaticCenobiteWardenEntity.MOVEMENT_SPEED);
        assertTrue(FanaticCenobiteWardenEntity.ARMOR >= 10.0);
        assertTrue(FanaticCenobiteWardenEntity.KNOCKBACK_RESISTANCE >= 0.70);

        // Null bus safe no-op
        ModMobFanaticsV3.register(null);
    }

    @Test
    void pureJavaCombatMathCoversFlankDashSlamFalloffAndFrenzyCurve() {
        // Acolyte flanking ambush velocity preserves exact speed magnitude & rotates cleanly
        double[] straight = FanaticCombatMath.computeFlankDashVelocity(10.0, 0.0, 0.0, 0.5);
        assertEquals(0.5, straight[0], 1.0E-6);
        assertEquals(0.0, straight[1], 1.0E-6);

        double[] flanked = FanaticCombatMath.computeFlankDashVelocity(
                10.0, 0.0, FanaticCombatMath.ACOLYTE_FLANK_ANGLE_RAD, 0.5);
        assertEquals(0.5, Math.hypot(flanked[0], flanked[1]), 1.0E-6);
        assertTrue(flanked[1] > 0.15, "Positive flank angle must add lateral Z velocity");

        double[] zero = FanaticCombatMath.computeFlankDashVelocity(0.0, 0.0, 0.4, 0.5);
        assertEquals(0.0, zero[0], 1.0E-6);
        assertEquals(0.0, zero[1], 1.0E-6);

        // Warden slam shockwave radial falloff: 100% at center, ~45% at edge, 0 outside radius
        float centerDmg = FanaticCombatMath.computeSlamFalloffDamage(
                FanaticCombatMath.WARDEN_SLAM_BASE_DAMAGE, 0.0, FanaticCombatMath.WARDEN_SLAM_RADIUS);
        float midDmg = FanaticCombatMath.computeSlamFalloffDamage(
                FanaticCombatMath.WARDEN_SLAM_BASE_DAMAGE, 2.3, FanaticCombatMath.WARDEN_SLAM_RADIUS);
        float edgeDmg = FanaticCombatMath.computeSlamFalloffDamage(
                FanaticCombatMath.WARDEN_SLAM_BASE_DAMAGE,
                FanaticCombatMath.WARDEN_SLAM_RADIUS,
                FanaticCombatMath.WARDEN_SLAM_RADIUS);
        float outsideDmg = FanaticCombatMath.computeSlamFalloffDamage(
                FanaticCombatMath.WARDEN_SLAM_BASE_DAMAGE, 5.5, FanaticCombatMath.WARDEN_SLAM_RADIUS);

        assertEquals(FanaticCombatMath.WARDEN_SLAM_BASE_DAMAGE, centerDmg, 1.0E-4F);
        assertTrue(midDmg < centerDmg && midDmg > edgeDmg);
        assertEquals(FanaticCombatMath.WARDEN_SLAM_BASE_DAMAGE * 0.45F, edgeDmg, 1.0E-3F);
        assertEquals(0.0F, outsideDmg, 1.0E-6F);

        // Flagellant frenzy speed ramp activates strictly below 50% HP
        assertEquals(1.0, FanaticCombatMath.computeFrenzySpeedMultiplier(20.0F, 32.0F), 1.0E-6);
        assertTrue(FanaticCombatMath.computeFrenzySpeedMultiplier(10.0F, 32.0F) > 1.05);
        assertEquals(1.18, FanaticCombatMath.computeFrenzySpeedMultiplier(0.0F, 32.0F), 1.0E-4);
    }

    // -------------------------------------------------------------------------
    // 2. Real MC 26.4 EntityModel Baking & Multi-Phase Animation Sweeps
    // -------------------------------------------------------------------------

    @Test
    void allFourFanaticModelsBakeAndAnimateDistinctFiniteCombatPoses() {
        // 1. Acolyte: idle vs crouch ambush vs blade slash vs NaN safety
        ModelPart acolyteRoot = FanaticAcolyteModel.createBodyLayer().bakeRoot();
        FanaticAcolyteModel acolyteModel = new FanaticAcolyteModel(acolyteRoot);
        FanaticAcolyteRenderState aIdle = new FanaticAcolyteRenderState();
        aIdle.ageInTicks = 12.0F;
        acolyteModel.setupAnim(aIdle);
        float idleBodyY = acolyteModel.getBody().y;
        float idleBladeXRot = acolyteModel.getRitualBlade().xRot;

        FanaticAcolyteRenderState aAmbush = new FanaticAcolyteRenderState();
        aAmbush.ageInTicks = 24.0F;
        aAmbush.ambushProgress = 1.0F;
        acolyteModel.setupAnim(aAmbush);
        assertTrue(acolyteModel.getBody().y > idleBodyY + 2.0F, "Acolyte ambush crouch must lower body");

        FanaticAcolyteRenderState aSlash = new FanaticAcolyteRenderState();
        aSlash.ageInTicks = 30.0F;
        aSlash.attackProgress = 0.5F;
        acolyteModel.setupAnim(aSlash);
        assertTrue(Math.abs(acolyteModel.getRitualBlade().xRot - idleBladeXRot) > 0.25F,
                "Acolyte slash must animate ritual blade");
        assertAllPartsFinite(acolyteRoot);

        FanaticAcolyteRenderState aNan = new FanaticAcolyteRenderState();
        aNan.ageInTicks = Float.NaN;
        aNan.walkAnimationPos = Float.POSITIVE_INFINITY;
        aNan.attackProgress = Float.NaN;
        acolyteModel.setupAnim(aNan);
        assertAllPartsFinite(acolyteRoot);

        // 2. Flagellant: idle vs dual-whip lash vs death collapse
        ModelPart flagRoot = FanaticFlagellantModel.createBodyLayer().bakeRoot();
        FanaticFlagellantModel flagModel = new FanaticFlagellantModel(flagRoot);
        FanaticFlagellantRenderState fIdle = new FanaticFlagellantRenderState();
        fIdle.ageInTicks = 10.0F;
        flagModel.setupAnim(fIdle);
        float restWhipX = flagModel.getRightWhipBase().xRot;

        FanaticFlagellantRenderState fLash = new FanaticFlagellantRenderState();
        fLash.ageInTicks = 20.0F;
        fLash.rightWhipProgress = 0.5F;
        fLash.leftWhipProgress = 0.5F;
        fLash.frenzyProgress = 1.0F;
        flagModel.setupAnim(fLash);
        assertTrue(Math.abs(flagModel.getRightWhipBase().xRot - restWhipX) > 0.4F,
                "Flagellant lash must snap right whip chain");
        assertAllPartsFinite(flagRoot);

        // 3. Cenobite Warden: idle vs overhead slam windup vs slam impact
        ModelPart wardenRoot = FanaticCenobiteWardenModel.createBodyLayer().bakeRoot();
        FanaticCenobiteWardenModel wardenModel = new FanaticCenobiteWardenModel(wardenRoot);
        FanaticCenobiteWardenRenderState wIdle = new FanaticCenobiteWardenRenderState();
        wIdle.ageInTicks = 10.0F;
        wardenModel.setupAnim(wIdle);
        float idleRightArm = wardenModel.getRightArm().xRot;

        FanaticCenobiteWardenRenderState wWindup = new FanaticCenobiteWardenRenderState();
        wWindup.ageInTicks = 30.0F;
        wWindup.windupProgress = 1.0F;
        wardenModel.setupAnim(wWindup);
        assertTrue(wardenModel.getRightArm().xRot < idleRightArm - 1.8F,
                "Warden slam windup must hoist chain-flail overhead");
        assertAllPartsFinite(wardenRoot);

        // 4. Chorister: idle vs Hymn of the Lattice hover + censer swing
        ModelPart chorRoot = FanaticChoristerModel.createBodyLayer().bakeRoot();
        FanaticChoristerModel chorModel = new FanaticChoristerModel(chorRoot);
        FanaticChoristerRenderState cIdle = new FanaticChoristerRenderState();
        cIdle.ageInTicks = 10.0F;
        chorModel.setupAnim(cIdle);
        float idleCenserX = chorModel.getCenserChain().xRot;

        FanaticChoristerRenderState cHymn = new FanaticChoristerRenderState();
        cHymn.ageInTicks = 22.0F;
        cHymn.hymnProgress = 1.0F;
        cHymn.censerSwingProgress = 0.5F;
        chorModel.setupAnim(cHymn);
        assertTrue(Math.abs(chorModel.getCenserChain().xRot - idleCenserX) > 0.45F,
                "Chorister hymn must vigorously swing liturgical censer");
        assertAllPartsFinite(chorRoot);
    }

    // -------------------------------------------------------------------------
    // 3. Entity Diffuse, Emissive & Item PNGs (Zero Leaks, Bliss Anti-Bloom)
    // -------------------------------------------------------------------------

    @Test
    void allEntityEmissiveAndItemTexturesHaveZeroTransparentRgbLeaksAndValidBlissCaps() throws IOException {
        for (String entityId : FanaticCombatMath.ALL_ENTITY_IDS) {
            Path diff = assetsRoot.resolve("textures/entity/" + entityId + ".png");
            Path emis = assetsRoot.resolve("textures/entity/" + entityId + "_emissive.png");
            assertTrue(Files.isRegularFile(diff), "Missing diffuse texture: " + diff);
            assertTrue(Files.isRegularFile(emis), "Missing emissive texture: " + emis);

            validatePngClean(diff, 128, 128, false);
            validatePngClean(emis, 128, 128, true);
        }

        for (String itemId : FanaticCombatMath.ALL_ITEM_IDS) {
            Path itemDef = assetsRoot.resolve("items/" + itemId + ".json");
            Path itemModel = assetsRoot.resolve("models/item/" + itemId + ".json");
            Path itemPng = assetsRoot.resolve("textures/item/" + itemId + ".png");
            assertTrue(Files.isRegularFile(itemDef), "Missing item def: " + itemDef);
            assertTrue(Files.isRegularFile(itemModel), "Missing item model: " + itemModel);
            assertTrue(Files.isRegularFile(itemPng), "Missing item texture: " + itemPng);

            parseJsonNoBom(itemDef);
            parseJsonNoBom(itemModel);
            validatePngClean(itemPng, 32, 32, false);
        }
    }

    // -------------------------------------------------------------------------
    // 4. MC 26.4 Strict Loot Tables & NeoForge Biome Modifiers + Spawn Costs
    // -------------------------------------------------------------------------

    @Test
    void allFourLootTablesFollowMc264StrictSchemaAndDropExpectedCultistMaterials() throws IOException {
        Set<String> allDropsAcrossOrder = new HashSet<>();

        for (String entityId : FanaticCombatMath.ALL_ENTITY_IDS) {
            Path lt = dataRoot.resolve("loot_table/entities/" + entityId + ".json");
            assertTrue(Files.isRegularFile(lt), "Missing entity loot table: " + lt);
            String raw = readUtf8NoBom(lt);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""),
                    entityId + ": legacy plural loot keys forbidden in MC 26.4");

            JsonObject root = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", root.get("type").getAsString());
            assertEquals("latexcraft:entities/" + entityId, root.get("random_sequence").getAsString());

            JsonArray pools = root.getAsJsonArray("pools");
            assertTrue(pools.size() >= 4, entityId + ": expected >=4 loot pools");

            Set<String> drops = new HashSet<>();
            for (JsonElement pEl : pools) {
                for (JsonElement eEl : pEl.getAsJsonObject().getAsJsonArray("entries")) {
                    drops.add(eEl.getAsJsonObject().get("name").getAsString());
                }
            }
            assertTrue(drops.contains("latexcraft:latex_strap"), entityId + " must drop latex_strap");
            assertTrue(drops.contains("latexcraft:v3_fanatic_cloth"), entityId + " must drop v3_fanatic_cloth");
            allDropsAcrossOrder.addAll(drops);
        }

        // Order collectively drops chrome & cinnabar catalysts
        assertTrue(allDropsAcrossOrder.contains("latexcraft:cinnabar_dust")
                || allDropsAcrossOrder.contains("latexcraft:cinnabar_crystal"));
        assertTrue(allDropsAcrossOrder.contains("latexcraft:chrome_ferrite_dust")
                || allDropsAcrossOrder.contains("latexcraft:chrome_ferrite_ingot"));
    }

    @Test
    void biomeModifiersUseValidMc264FormatRealFanaticBiomesAndHeavyWardenSpawnCosts() throws IOException {
        Path spawnsMod = dataRoot.resolve("neoforge/biome_modifier/v3_fanatics_spawns.json");
        Path wardenCostMod = dataRoot.resolve("neoforge/biome_modifier/v3_fanatic_warden_spawn_costs.json");
        assertTrue(Files.isRegularFile(spawnsMod), "Missing v3_fanatics_spawns.json");
        assertTrue(Files.isRegularFile(wardenCostMod), "Missing v3_fanatic_warden_spawn_costs.json");

        JsonObject spawns = parseJsonNoBom(spawnsMod);
        assertEquals("neoforge:add_spawns", spawns.get("type").getAsString());

        JsonArray biomes = spawns.getAsJsonArray("biomes");
        assertTrue(biomes.size() >= 5, "Expected fanatic/catacomb biome list");
        Set<String> biomeIds = new HashSet<>();
        for (JsonElement bEl : biomes) {
            String bId = bEl.getAsString();
            biomeIds.add(bId);
            String shortId = bId.substring("latexcraft:".length());
            assertTrue(Files.isRegularFile(dataRoot.resolve("worldgen/biome/" + shortId + ".json")),
                    "Biome modifier references missing biome: " + bId);
        }
        assertTrue(biomeIds.contains("latexcraft:v3_crys_fanatic_cathedral_wastes"));
        assertTrue(biomeIds.contains("latexcraft:v3_cave_sunken_fanatic_catacombs"));

        JsonArray spawners = spawns.getAsJsonArray("spawners");
        assertEquals(4, spawners.size());
        Set<String> spawnedEntities = new HashSet<>();
        for (JsonElement sEl : spawners) {
            JsonObject sObj = sEl.getAsJsonObject();
            assertTrue(sObj.has("type") && sObj.has("weight") && sObj.has("count"),
                    "MC 26.4 Weighted<SpawnerData> requires type, weight, and count");
            assertFalse(sObj.has("minCount") || sObj.has("maxCount"),
                    "Legacy minCount/maxCount invalid in MC 26.4 SpawnerData");
            spawnedEntities.add(sObj.get("type").getAsString());
        }
        for (String id : FanaticCombatMath.ALL_ENTITY_IDS) {
            assertTrue(spawnedEntities.contains("latexcraft:" + id), "Missing from v3_fanatics_spawns.json: " + id);
        }

        // Heavy spawn_costs for Cenobite Warden
        JsonObject wardenCost = parseJsonNoBom(wardenCostMod);
        assertEquals("neoforge:add_spawn_costs", wardenCost.get("type").getAsString());
        assertEquals("latexcraft:v3_fanatic_cenobite_warden", wardenCost.get("entity_types").getAsString());
        JsonObject cost = wardenCost.getAsJsonObject("spawn_cost");
        assertTrue(cost.get("charge").getAsDouble() >= 0.90, "Warden must have heavy spawn charge (>= 0.90)");
        assertTrue(cost.get("energy_budget").getAsDouble() <= 0.16, "Warden must have tight energy_budget (<= 0.16)");
    }

    // -------------------------------------------------------------------------
    // 5. Audio Throttle, Volume Caps, Side-Safety & Fragment EN/IT Parity
    // -------------------------------------------------------------------------

    @Test
    void allFanaticEntitiesEnforceLatexSoundThrottleIntervalsVolumesAndDedicatedServerSafety() throws IOException {
        List<String> entityFiles = List.of(
                "FanaticAcolyteEntity.java",
                "FanaticFlagellantEntity.java",
                "FanaticCenobiteWardenEntity.java",
                "FanaticChoristerEntity.java"
        );

        String baseSrc = readUtf8NoBom(javaFanaticRoot.resolve("AbstractFanaticMobEntity.java"));
        assertTrue(baseSrc.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                "AbstractFanaticMobEntity must throttle playAmbientSound via LatexSoundThrottle");

        for (String file : entityFiles) {
            String src = readUtf8NoBom(javaFanaticRoot.resolve(file));
            Matcher itv = AMBIENT_INTERVAL_PAT.matcher(src);
            assertTrue(itv.find(), file + ": missing getAmbientSoundInterval()");
            int interval = Integer.parseInt(itv.group(1));
            assertTrue(interval >= 280, file + ": ambientInterval " + interval + " < 280");

            Matcher vol = SOUND_VOLUME_PAT.matcher(src);
            assertTrue(vol.find(), file + ": missing getSoundVolume()");
            float baseVol = Float.parseFloat(vol.group(1));
            assertTrue(baseVol <= 0.75F, file + ": getSoundVolume " + baseVol + " > 0.75F");

            Matcher playM = HIGH_PLAYSOUND_VOL.matcher(src);
            while (playM.find()) {
                double pv = Double.parseDouble(playM.group(1));
                assertTrue(pv <= 1.05, file + ": playSound volume " + pv + " > 1.05F");
            }
        }

        // Strict zero client imports in common package
        try (Stream<Path> files = Files.list(javaFanaticRoot)) {
            for (Path p : files.filter(f -> f.toString().endsWith(".java")).toList()) {
                String src = readUtf8NoBom(p);
                assertFalse(src.contains("net.minecraft.client."),
                        p.getFileName() + " must NOT import net.minecraft.client.*");
                assertFalse(src.contains(".client."),
                        p.getFileName() + " must NOT reference any .client. package");
            }
        }
    }

    @Test
    void fragmentJsonHasValidSchemaEnItParityAndItalianLatticeTerminology() throws IOException {
        Path fragPath = projectRoot.resolve("tools/v3_fragments/lc2_mob_fanatics.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        JsonObject frag = parseJsonNoBom(fragPath);

        assertEquals(1, frag.get("schema_version").getAsInt());
        assertEquals("lc2-mob-fanatics", frag.get("worker").getAsString());

        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "EN/IT lang keys must match 100%");
        assertTrue(langEn.size() >= 9, "Expected 4 entities + 4 spawn eggs + 1 cloth = 9 lang keys");

        for (Map.Entry<String, JsonElement> e : langIt.entrySet()) {
            String itVal = e.getValue().getAsString();
            assertTrue(itVal.contains("Lattice"),
                    "Italian translation must use 'Lattice': " + e.getKey() + " -> " + itVal);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void validatePngClean(Path path, int expectedW, int expectedH, boolean emissive)
            throws IOException {
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Unreadable PNG: " + path);
        assertEquals(expectedW, img.getWidth(), "Unexpected width in " + path.getFileName());
        assertEquals(expectedH, img.getHeight(), "Unexpected height in " + path.getFileName());

        int[] pixels = img.getRGB(0, 0, expectedW, expectedH, null, 0, expectedW);
        int lit = 0;
        int leaks = 0;
        int maxRgb = 0;
        double maxLum = 0.0;
        for (int argb : pixels) {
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
        assertEquals(0, leaks, "Transparent RGB leaks in " + path.getFileName());
        assertTrue(lit > 0, "Zero lit pixels in " + path.getFileName());
        if (emissive) {
            assertTrue(maxRgb <= 232, "Emissive maxRGB > 232 in " + path.getFileName() + ": " + maxRgb);
            assertTrue(maxLum <= 210.0, "Emissive maxLum > 210.0 in " + path.getFileName() + ": " + maxLum);
        }
    }

    private static void assertAllPartsFinite(ModelPart root) {
        List<ModelPart> parts = new ArrayList<>();
        root.getAllParts().forEach(parts::add);
        assertFalse(parts.isEmpty());
        for (ModelPart p : parts) {
            assertTrue(Float.isFinite(p.x) && Float.isFinite(p.y) && Float.isFinite(p.z));
            assertTrue(Float.isFinite(p.xRot) && Float.isFinite(p.yRot) && Float.isFinite(p.zRot));
            assertTrue(Float.isFinite(p.xScale) && Float.isFinite(p.yScale) && Float.isFinite(p.zScale));
        }
    }

    private static String readUtf8NoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM forbidden in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readUtf8NoBom(path)).getAsJsonObject();
    }
}
