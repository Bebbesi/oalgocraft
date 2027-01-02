package com.latexcraft.v3.mob.lush;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.client.AmberSapBeetleModel;
import com.latexcraft.v3.mob.lush.client.AmberSapBeetleRenderState;
import com.latexcraft.v3.mob.lush.client.CanopyLatexGliderModel;
import com.latexcraft.v3.mob.lush.client.CanopyLatexGliderRenderState;
import com.latexcraft.v3.mob.lush.client.ModLushMobsV3Client;
import com.latexcraft.v3.mob.lush.client.RubberVineLurkerModel;
import com.latexcraft.v3.mob.lush.client.RubberVineLurkerRenderState;
import com.latexcraft.v3.mob.lush.client.VelvetStalkerLynxModel;
import com.latexcraft.v3.mob.lush.client.VelvetStalkerLynxRenderState;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Permanent contract, pure-math, articulated model bake, audio throttle, texture anti-leak,
 * MC 26.4 strict loot table, biome-modifier, dedicated-server side-safety, and fragment parity
 * suite for all 4 Dense Lush Rainforest &amp; Canopy Creatures ({@code com.latexcraft.v3.mob.lush}).
 */
final class LushMobsV3Test {

    private static final Pattern AMBIENT_INTERVAL_RE =
            Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;");
    private static final Pattern SOUND_VOLUME_RE =
            Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+(?:\\.\\d+)?)[fF]\\s*;");
    private static final Pattern PLAY_SOUND_VOL_RE =
            Pattern.compile("playSound\\([^,]+,\\s*(\\d+(?:\\.\\d+)?)[fF]");

    private static Path moduleRoot;
    private static Path javaLushRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModule() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                moduleRoot = cursor;
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(moduleRoot, "Could not locate latexcraft module root containing build.gradle");
        javaLushRoot = moduleRoot.resolve("src/main/java/com/latexcraft/v3/mob/lush");
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void allFourLushEntitiesAndSpawnEggsRegisterCleanlyWithExactHpAndNullSafeBootstrap() {
        ModLushMobsV3.init();
        ModLushMobsV3.register(null);
        ModLushMobsV3Client.initClient(null);

        assertEquals(4, ModLushMobsV3.REGISTERED_ENTITY_IDS.size());
        assertEquals(4, ModLushMobsV3.REGISTERED_SPAWN_EGG_IDS.size());

        Set<String> registeredEntities = new HashSet<>();
        for (DeferredHolder<?, ?> h : ModLushMobsV3.ENTITY_TYPES.getEntries()) {
            String path = h.getId().getPath();
            assertTrue(ModIds.isValidPath(path), "Invalid entity path: " + path);
            assertTrue(registeredEntities.add(path), "Duplicate entity path: " + path);
        }
        assertEquals(Set.copyOf(ModLushMobsV3.REGISTERED_ENTITY_IDS), registeredEntities);

        Set<String> registeredEggs = new HashSet<>();
        for (DeferredHolder<?, ?> h : ModLushMobsV3.ITEMS.getEntries()) {
            String path = h.getId().getPath();
            assertTrue(ModIds.isValidPath(path), "Invalid spawn egg path: " + path);
            assertTrue(registeredEggs.add(path), "Duplicate spawn egg path: " + path);
        }
        assertEquals(Set.copyOf(ModLushMobsV3.REGISTERED_SPAWN_EGG_IDS), registeredEggs);

        // Lock exact requested HP values
        assertEquals(30.0, RubberVineLurkerEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(18.0, CanopyLatexGliderEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(20.0, AmberSapBeetleEntity.MAX_HEALTH, 1.0e-6);
        assertEquals(34.0, VelvetStalkerLynxEntity.MAX_HEALTH, 1.0e-6);
    }

    @Test
    void pureMathAndNullSafeSpawnPredicatesBehaveDeterministically() {
        // Null-safe spawn guards
        assertFalse(RubberVineLurkerEntity.checkLurkerSpawnRules(null, null, null, null, null));
        assertFalse(CanopyLatexGliderEntity.checkGliderSpawnRules(null, null, null, null, null));
        assertFalse(AmberSapBeetleEntity.checkBeetleSpawnRules(null, null, null, null, null));
        assertFalse(VelvetStalkerLynxEntity.checkLynxSpawnRules(null, null, null, null, null));

        // Pull-lash vector drags target cleanly toward lurker
        Vec3 pull = RubberVineLurkerEntity.computePullVelocity(0.0, 64.0, 0.0, 8.0, 64.0, 0.0);
        assertTrue(pull.x < -0.40 && pull.x > -0.70, "Unexpected pull X: " + pull.x);
        assertTrue(pull.y >= 0.14 && pull.y <= 0.30, "Unexpected pull Y: " + pull.y);
        assertEquals(Vec3.ZERO, RubberVineLurkerEntity.computePullVelocity(Double.NaN, 0, 0, 1, 0, 0));

        // Canopy altitude clamp respects canopy band and build limits
        double clamped = CanopyLatexGliderEntity.clampCanopyAltitude(120.0, 64.0, -64.0, 320.0);
        assertEquals(64.0 + CanopyLatexGliderEntity.CANOPY_MAX_CLEARANCE, clamped, 1.0e-6);
        double lowClamp = CanopyLatexGliderEntity.clampCanopyAltitude(50.0, 64.0, -64.0, 320.0);
        assertEquals(64.0 + CanopyLatexGliderEntity.CANOPY_MIN_CLEARANCE, lowClamp, 1.0e-6);

        // Amber sap level clamp
        assertEquals(0, AmberSapBeetleEntity.clampSapLevel(-5));
        assertEquals(AmberSapBeetleEntity.MAX_SAP_LEVEL, AmberSapBeetleEntity.clampSapLevel(99));

        // Lynx pounce velocity launches toward prey with bounded arc
        Vec3 pounce = VelvetStalkerLynxEntity.computePounceVelocity(0.0, 70.0, 0.0, 0.0, 71.0, 10.0);
        assertTrue(pounce.z >= 0.80 && pounce.z <= 1.08, "Unexpected pounce Z: " + pounce.z);
        assertTrue(pounce.y >= 0.40 && pounce.y <= 0.64, "Unexpected pounce Y: " + pounce.y);
        assertEquals(Vec3.ZERO, VelvetStalkerLynxEntity.computePounceVelocity(0, Double.NaN, 0, 5, 0, 5));
    }

    @Test
    void allFourClientModelsBakeAndAnimateSafelyUnderNormalActiveExtremeAndDeathStates() {
        // 1. Rubber-Vine Lurker
        ModelPart lurkerRoot = RubberVineLurkerModel.createBodyLayer().bakeRoot();
        RubberVineLurkerModel lurkerModel = new RubberVineLurkerModel(lurkerRoot);
        RubberVineLurkerRenderState lurkerState = new RubberVineLurkerRenderState();
        lurkerState.ageInTicks = 42.0F;
        lurkerState.walkAnimationPos = 12.0F;
        lurkerState.walkAnimationSpeed = 0.7F;
        lurkerState.camouflaged = true;
        lurkerModel.setupAnim(lurkerState);
        lurkerState.camouflaged = false;
        lurkerState.lashCharge = 0.8F;
        lurkerState.lashProgress = 0.5F;
        lurkerState.attackProgress = 0.4F;
        lurkerModel.setupAnim(lurkerState);
        lurkerState.ageInTicks = Float.NaN;
        lurkerState.deathTime = 14.0F;
        lurkerModel.setupAnim(lurkerState);
        assertFiniteTree(lurkerRoot, "RubberVineLurkerModel");

        // 2. Canopy Latex Glider
        ModelPart gliderRoot = CanopyLatexGliderModel.createBodyLayer().bakeRoot();
        CanopyLatexGliderModel gliderModel = new CanopyLatexGliderModel(gliderRoot);
        CanopyLatexGliderRenderState gliderState = new CanopyLatexGliderRenderState();
        gliderState.ageInTicks = 28.0F;
        gliderState.gliding = true;
        gliderState.bankRoll = 0.35F;
        gliderModel.setupAnim(gliderState);
        gliderState.gliding = false;
        gliderState.swooping = true;
        gliderState.swoopProgress = 0.6F;
        gliderModel.setupAnim(gliderState);
        gliderState.bankRoll = Float.NaN;
        gliderState.deathTime = 16.0F;
        gliderModel.setupAnim(gliderState);
        assertFiniteTree(gliderRoot, "CanopyLatexGliderModel");

        // 3. Amber-Sap Beetle
        ModelPart beetleRoot = AmberSapBeetleModel.createBodyLayer().bakeRoot();
        AmberSapBeetleModel beetleModel = new AmberSapBeetleModel(beetleRoot);
        AmberSapBeetleRenderState beetleState = new AmberSapBeetleRenderState();
        beetleState.ageInTicks = 55.0F;
        beetleState.walkAnimationPos = 8.0F;
        beetleState.walkAnimationSpeed = 0.85F;
        beetleState.harvesting = true;
        beetleState.sapLevel = 3;
        beetleModel.setupAnim(beetleState);
        beetleState.harvesting = false;
        beetleState.startled = true;
        beetleModel.setupAnim(beetleState);
        beetleState.ageInTicks = Float.POSITIVE_INFINITY;
        beetleState.deathTime = 18.0F;
        beetleModel.setupAnim(beetleState);
        assertFiniteTree(beetleRoot, "AmberSapBeetleModel");

        // 4. Velvet Stalker Lynx
        ModelPart lynxRoot = VelvetStalkerLynxModel.createBodyLayer().bakeRoot();
        VelvetStalkerLynxModel lynxModel = new VelvetStalkerLynxModel(lynxRoot);
        VelvetStalkerLynxRenderState lynxState = new VelvetStalkerLynxRenderState();
        lynxState.ageInTicks = 34.0F;
        lynxState.walkAnimationPos = 15.0F;
        lynxState.walkAnimationSpeed = 0.9F;
        lynxState.stalking = true;
        lynxState.pounceCharge = 0.8F;
        lynxModel.setupAnim(lynxState);
        lynxState.stalking = false;
        lynxState.pounceProgress = 0.5F;
        lynxState.attackProgress = 0.5F;
        lynxModel.setupAnim(lynxState);
        lynxState.yRot = Float.NaN;
        lynxState.deathTime = 15.0F;
        lynxModel.setupAnim(lynxState);
        assertFiniteTree(lynxRoot, "VelvetStalkerLynxModel");
    }

    @Test
    void allTexturesEmissivesAndSpawnEggsHaveZeroLeaksAndRespectBlissAntiBloomCaps() throws IOException {
        for (String id : ModLushMobsV3.REGISTERED_ENTITY_IDS) {
            // Base 128x128 entity texture
            Path basePng = assetsRoot.resolve("textures/entity/" + id + ".png");
            assertTrue(Files.isRegularFile(basePng), "Missing base texture: " + basePng);
            auditPng(basePng, 128, 128, false);

            // Emissive 128x128 overlay
            Path emPng = assetsRoot.resolve("textures/entity/" + id + "_emissive.png");
            assertTrue(Files.isRegularFile(emPng), "Missing emissive texture: " + emPng);
            auditPng(emPng, 128, 128, true);

            // Spawn egg 16x16 texture + MC 26.4 item def + item model
            String eggId = id + "_spawn_egg";
            Path eggPng = assetsRoot.resolve("textures/item/" + eggId + ".png");
            assertTrue(Files.isRegularFile(eggPng), "Missing spawn egg texture: " + eggPng);
            auditPng(eggPng, 16, 16, false);

            JsonObject itemDef = parseJsonNoBom(assetsRoot.resolve("items/" + eggId + ".json"));
            assertEquals("latexcraft:item/" + eggId,
                    itemDef.getAsJsonObject("model").get("model").getAsString());

            JsonObject itemModel = parseJsonNoBom(assetsRoot.resolve("models/item/" + eggId + ".json"));
            assertEquals("latexcraft:item/" + eggId,
                    itemModel.getAsJsonObject("textures").get("layer0").getAsString());
        }
    }

    @Test
    void lootTablesAndBiomeModifierMatchStrictMc264Schema() throws IOException {
        for (String id : ModLushMobsV3.REGISTERED_ENTITY_IDS) {
            Path ltPath = dataRoot.resolve("loot_table/entities/" + id + ".json");
            String raw = readNoBom(ltPath);
            assertFalse(raw.contains("\"functions\""), id + " loot table uses legacy plural 'functions'");
            assertFalse(raw.contains("\"conditions\""), id + " loot table uses legacy plural 'conditions'");
            JsonObject lt = JsonParser.parseString(raw).getAsJsonObject();
            assertEquals("minecraft:entity", lt.get("type").getAsString());
            assertEquals("latexcraft:entities/" + id, lt.get("random_sequence").getAsString());
            assertTrue(lt.getAsJsonArray("pools").size() >= 3, id + " loot table should have >=3 pools");
        }

        // Verify Amber-Sap Beetle specifically drops raw amber & sap
        String beetleLootRaw = readNoBom(dataRoot.resolve("loot_table/entities/" + AmberSapBeetleEntity.ENTITY_ID + ".json"));
        assertTrue(beetleLootRaw.contains("latexcraft:raw_latex_bottle"), "Beetle must drop raw sap bottle");
        assertTrue(beetleLootRaw.contains("latexcraft:prismatic_amber_dust"), "Beetle must drop raw amber dust");
        assertTrue(beetleLootRaw.contains("latexcraft:prismatic_amber_gem"), "Beetle must drop rare amber gem");

        // Verify NeoForge biome modifier across all v3_lush_* biomes (#latexcraft:is_lush_latex)
        Path bmPath = dataRoot.resolve("neoforge/biome_modifier/v3_lush_spawns.json");
        JsonObject bm = parseJsonNoBom(bmPath);
        assertEquals("neoforge:add_spawns", bm.get("type").getAsString());
        assertEquals("#latexcraft:is_lush_latex", bm.get("biomes").getAsString());

        JsonObject lushTag = parseJsonNoBom(dataRoot.resolve("tags/worldgen/biome/is_lush_latex.json"));
        JsonArray lushBiomes = lushTag.getAsJsonArray("values");
        assertEquals(10, lushBiomes.size(), "Expected all 10 v3_lush_* biomes in #latexcraft:is_lush_latex");
        for (JsonElement el : lushBiomes) {
            assertTrue(el.getAsString().startsWith("latexcraft:v3_lush_"),
                    "Unexpected non-lush biome in tag: " + el.getAsString());
        }

        JsonArray spawners = bm.getAsJsonArray("spawners");
        assertEquals(4, spawners.size(), "Expected exactly 4 lush spawner entries");
        Set<String> seen = new HashSet<>();
        for (JsonElement el : spawners) {
            JsonObject sp = el.getAsJsonObject();
            String type = sp.get("type").getAsString();
            assertTrue(type.startsWith("latexcraft:"), "Unexpected spawner namespace: " + type);
            assertTrue(seen.add(type.substring("latexcraft:".length())), "Duplicate spawner: " + type);
            assertFalse(sp.has("minCount") || sp.has("maxCount"), "Legacy minCount/maxCount forbidden in MC 26.4");
            int weight = sp.get("weight").getAsInt();
            assertTrue(weight >= 10 && weight <= 40, "Unbalanced spawn weight for " + type + ": " + weight);
            JsonObject count = sp.getAsJsonObject("count");
            assertEquals("minecraft:uniform", count.get("type").getAsString());
            int minInc = count.get("min_inclusive").getAsInt();
            int maxInc = count.get("max_inclusive").getAsInt();
            assertTrue(minInc >= 1 && minInc <= maxInc && maxInc <= 4,
                    "Invalid pack count [" + minInc + ".." + maxInc + "] for " + type);
        }
        assertEquals(Set.copyOf(ModLushMobsV3.REGISTERED_ENTITY_IDS), seen);
    }

    @Test
    void soundThrottlePeacefulGuardsServerSafetyAndFragmentParityHold() throws IOException {
        List<String> entityFiles = List.of(
                "RubberVineLurkerEntity.java",
                "CanopyLatexGliderEntity.java",
                "AmberSapBeetleEntity.java",
                "VelvetStalkerLynxEntity.java"
        );
        for (String name : entityFiles) {
            String src = readNoBom(javaLushRoot.resolve(name));
            assertTrue(src.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"),
                    name + ": missing LatexSoundThrottle.tryAcquireMobAmbientSlot(this)");
            Matcher itv = AMBIENT_INTERVAL_RE.matcher(src);
            assertTrue(itv.find(), name + ": missing getAmbientSoundInterval()");
            assertTrue(Integer.parseInt(itv.group(1)) >= 280,
                    name + ": getAmbientSoundInterval() must be >= 280, got " + itv.group(1));

            Matcher vol = SOUND_VOLUME_RE.matcher(src);
            assertTrue(vol.find(), name + ": missing getSoundVolume()");
            assertTrue(Float.parseFloat(vol.group(1)) <= 0.70F,
                    name + ": getSoundVolume() must be <= 0.70F, got " + vol.group(1));

            Matcher playVol = PLAY_SOUND_VOL_RE.matcher(src);
            while (playVol.find()) {
                float pv = Float.parseFloat(playVol.group(1));
                assertTrue(pv <= 0.70F, name + ": playSound volume " + pv + "F exceeds 0.70F cap");
            }
        }

        // Verify peaceful difficulty rejection on hostile lush monsters
        assertTrue(readNoBom(javaLushRoot.resolve("RubberVineLurkerEntity.java"))
                .contains("Difficulty.PEACEFUL"));
        assertTrue(readNoBom(javaLushRoot.resolve("VelvetStalkerLynxEntity.java"))
                .contains("Difficulty.PEACEFUL"));

        // Verify zero client imports/references in executable code of common lush package
        try (Stream<Path> walk = Files.list(javaLushRoot)) {
            for (Path f : walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java")).toList()) {
                String code = stripComments(readNoBom(f));
                assertFalse(code.contains("net.minecraft.client"), f.getFileName() + " must not reference net.minecraft.client");
                assertFalse(code.contains("com.mojang.blaze3d"), f.getFileName() + " must not reference blaze3d");
                assertFalse(code.contains(".mob.lush.client."), f.getFileName() + " must not reference .client subpackage");
            }
        }

        // Verify fragment lc2_mob_lush.json: UTF-8 no BOM, 100% EN/IT parity, Italian uses 'Lattice' (never 'Latex')
        JsonObject frag = parseJsonNoBom(moduleRoot.resolve("tools/v3_fragments/lc2_mob_lush.json"));
        assertEquals("lc2-mob-lush", frag.get("worker").getAsString());
        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "EN/IT lang key parity mismatch in lc2_mob_lush.json");
        assertEquals(8, en.size(), "Expected 4 entity + 4 spawn_egg lang entries");
        boolean sawLattice = false;
        for (Map.Entry<String, JsonElement> e : it.entrySet()) {
            String v = e.getValue().getAsString();
            assertFalse(v.toLowerCase(java.util.Locale.ROOT).contains("latex"),
                    "Italian translation must use 'Lattice', not 'Latex': " + e.getKey() + "=" + v);
            if (v.contains("Lattice")) {
                sawLattice = true;
            }
        }
        assertTrue(sawLattice, "Expected Italian translations to use 'Lattice'");
    }

    private static void auditPng(Path path, int expectedW, int expectedH, boolean isEmissive) throws IOException {
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Unreadable PNG: " + path);
        assertEquals(expectedW, img.getWidth(), "Unexpected PNG width for " + path.getFileName());
        assertEquals(expectedH, img.getHeight(), "Unexpected PNG height for " + path.getFileName());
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
                double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                if (lum > maxLum) {
                    maxLum = lum;
                }
            }
        }
        assertEquals(0, leaks, path.getFileName() + ": transparent RGB leaks detected");
        assertTrue(lit > 0, path.getFileName() + ": zero lit pixels");
        if (isEmissive) {
            assertTrue(maxRgb <= 232, path.getFileName() + ": Bliss anti-bloom maxRGB " + maxRgb + " > 232");
            assertTrue(maxLum <= 210.0, path.getFileName() + ": Bliss anti-bloom maxLum " + maxLum + " > 210.0");
        }
    }

    private static void assertFiniteTree(ModelPart part, String ctx) {
        assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                ctx + ": non-finite translation");
        assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                ctx + ": non-finite rotation");
    }

    private static String readNoBom(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing file: " + path);
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "Unexpected UTF-8 BOM in " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static String stripComments(String src) {
        String noBlock = src.replaceAll("(?s)/\\*.*?\\*/", " ");
        return noBlock.replaceAll("(?m)//.*$", "");
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        return JsonParser.parseString(readNoBom(path)).getAsJsonObject();
    }
}
