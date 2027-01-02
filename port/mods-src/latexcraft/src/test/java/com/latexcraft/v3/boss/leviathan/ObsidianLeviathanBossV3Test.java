package com.latexcraft.v3.boss.leviathan;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.boss.leviathan.client.ObsidianLatexLeviathanEmissiveLayer;
import com.latexcraft.v3.boss.leviathan.client.ObsidianLatexLeviathanModel;
import com.latexcraft.v3.boss.leviathan.client.ObsidianLatexLeviathanRenderState;
import it.unimi.dsi.fastutil.floats.FloatConsumer;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.io.InputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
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
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for Giant Boss #1:
 * <b>The Obsidian Latex Leviathan</b> ({@code latexcraft:v3_obsidian_leviathan}).
 */
class ObsidianLeviathanBossV3Test {

    private static final Pattern HIGH_PLAYSOUND_VOL =
            Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(\\d+\\.\\d+)[fF]");
    private static final Pattern FORBIDDEN_CLIENT_IMPORT =
            Pattern.compile("(?m)^\\s*import\\s+(?:net\\.minecraft\\.client\\.|com\\.mojang\\.blaze3d\\.|com\\.latexcraft\\.(?:[^;]*\\.)?client\\.)");
    private static final Pattern FORMAT_SPEC =
            Pattern.compile("%(?:\\d+\\$)?[-#+ 0,(]*(?:\\d+)?(?:\\.\\d+)?[a-zA-Z%]");
    private static final Pattern ENGLISH_STOPWORD_IN_IT =
            Pattern.compile("\\b(the|with|from|into|when|your|that|through|right-click|left-click|crafted|wearing|summoned|defeat|discover|visit|predators|structures|biomes|holding|sneak|latex)\\b", Pattern.CASE_INSENSITIVE);

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path fragmentPath;

    @BeforeAll
    static void locateModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isRegularFile(cur.resolve("build.gradle"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root containing build.gradle");
        assertTrue(Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft")),
                "Located build.gradle directory missing assets/latexcraft: " + cur);
        moduleRoot = cur;
        assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
        dataRoot = cur.resolve("src/main/resources/data/latexcraft");
        fragmentPath = cur.resolve("tools/v3_fragments/lc2_boss_leviathan.json");
    }

    @Test
    void combatStatsThreePhasesAttackGeometriesAltarGuardsAndNaNSafetyPass() {
        assertEquals("v3_obsidian_leviathan", ObsidianLeviathanIds.ENTITY_ID);
        assertEquals("v3_leviathan_summon_altar", ObsidianLeviathanIds.SUMMON_ALTAR_ID);
        assertEquals("v3_obsidian_leviathan_heart", ObsidianLeviathanIds.HEART_ITEM_ID);
        assertEquals("v3_obsidian_leviathan_spawn_egg", ObsidianLeviathanIds.SPAWN_EGG_ID);

        assertEquals(920.0, ObsidianLeviathanMath.MAX_HEALTH, 1.0E-6);
        assertEquals(16.0, ObsidianLeviathanMath.ARMOR, 1.0E-6);
        assertEquals(3.2, ObsidianLeviathanMath.ENTITY_SCALE, 1.0E-6);
        assertTrue(ObsidianLeviathanMath.AMBIENT_SOUND_INTERVAL >= 260);
        assertTrue(ObsidianLeviathanMath.BASE_SOUND_VOLUME <= 0.85F);
        assertTrue(ObsidianLeviathanMath.MAX_PLAYSOUND_VOLUME <= 1.15F);

        // 3-phase threshold boundaries (100%..65.1% -> P1, <=65%..30.1% -> P2, <=30% -> P3)
        assertEquals(ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL, ObsidianLeviathanMath.resolvePhase(1.0F));
        assertEquals(ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL, ObsidianLeviathanMath.resolvePhase(0.66F));
        assertEquals(ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH, ObsidianLeviathanMath.resolvePhase(0.65F));
        assertEquals(ObsidianLeviathanMath.PHASE_2_PRESSURIZED_BREATH, ObsidianLeviathanMath.resolvePhase(0.31F));
        assertEquals(ObsidianLeviathanMath.PHASE_3_CALDERA_FURY, ObsidianLeviathanMath.resolvePhase(0.30F));
        assertEquals(ObsidianLeviathanMath.PHASE_3_CALDERA_FURY, ObsidianLeviathanMath.resolvePhase(0.05F));
        assertEquals(ObsidianLeviathanMath.PHASE_1_MOLTEN_COIL, ObsidianLeviathanMath.resolvePhase(Float.NaN));

        // Phase 1: Molten Geyser Slam + Magma Coil Sweep
        float slamCenter = ObsidianLeviathanMath.computeGeyserSlamDamage(0.5, 1);
        float slamEdge = ObsidianLeviathanMath.computeGeyserSlamDamage(5.0, 1);
        assertTrue(slamCenter > slamEdge && slamEdge > 0.0F);
        assertEquals(0.0F, ObsidianLeviathanMath.computeGeyserSlamDamage(7.0, 1));
        assertEquals(0.0F, ObsidianLeviathanMath.computeGeyserSlamDamage(Double.NaN, 1));
        assertTrue(ObsidianLeviathanMath.computeGeyserSlamDamage(1.0, 3)
                > ObsidianLeviathanMath.computeGeyserSlamDamage(1.0, 1));

        assertTrue(ObsidianLeviathanMath.isInCoilSweepArc(0.0, 6.0, 0.0, 1.0, 10.5));
        assertTrue(ObsidianLeviathanMath.isInCoilSweepArc(6.0, 0.0, 0.0, 1.0, 10.5));
        assertFalse(ObsidianLeviathanMath.isInCoilSweepArc(0.0, -7.0, 0.0, 1.0, 10.5));
        assertFalse(ObsidianLeviathanMath.isInCoilSweepArc(0.0, 12.0, 0.0, 1.0, 10.5));
        assertFalse(ObsidianLeviathanMath.isInCoilSweepArc(Double.NaN, 3.0, 0.0, 1.0, 10.5));
        assertTrue(ObsidianLeviathanMath.computeCoilSweepDamage(3)
                > ObsidianLeviathanMath.computeCoilSweepDamage(1));

        // Phase 2: Pressurized Molten-Latex Breath Wave + Obsidian Shard Ring
        assertTrue(ObsidianLeviathanMath.isInBreathWaveCone(0.0, 0.5, 10.0, 0.0, 1.0, 16.0));
        assertTrue(ObsidianLeviathanMath.isInBreathWaveCone(3.0, 1.0, 10.0, 0.0, 1.0, 16.0));
        assertFalse(ObsidianLeviathanMath.isInBreathWaveCone(8.0, 0.0, 4.0, 0.0, 1.0, 16.0));
        assertFalse(ObsidianLeviathanMath.isInBreathWaveCone(0.0, 8.0, 8.0, 0.0, 1.0, 16.0));
        assertFalse(ObsidianLeviathanMath.isInBreathWaveCone(0.0, 0.0, 18.0, 0.0, 1.0, 16.0));
        assertTrue(ObsidianLeviathanMath.computeBreathTickDamage(3)
                > ObsidianLeviathanMath.computeBreathTickDamage(2));

        float ringHit = ObsidianLeviathanMath.computeShardRingDamage(6.2, 6.2, 2.3, 2);
        assertTrue(ringHit > 10.0F);
        assertEquals(0.0F, ObsidianLeviathanMath.computeShardRingDamage(1.5, 6.2, 2.3, 2));
        assertEquals(0.0F, ObsidianLeviathanMath.computeShardRingDamage(12.0, 6.2, 2.3, 2));

        // Phase 3: Caldera Eruption Fury plume waves & arena Y clamp
        float erupCore = ObsidianLeviathanMath.computeCalderaEruptionDamage(0.2);
        float erupRim = ObsidianLeviathanMath.computeCalderaEruptionDamage(3.4);
        assertTrue(erupCore > erupRim && erupRim >= ObsidianLeviathanMath.ERUPTION_MIN_DAMAGE);
        assertEquals(0.0F, ObsidianLeviathanMath.computeCalderaEruptionDamage(4.5));
        assertEquals(ObsidianLeviathanMath.ERUPTION_WAVE_COUNT, ObsidianLeviathanMath.ERUPTION_PLUME_OFFSET_X.length);
        assertEquals(ObsidianLeviathanMath.ERUPTION_WAVE_COUNT, ObsidianLeviathanMath.ERUPTION_PLUME_OFFSET_Z.length);
        assertEquals(-64, ObsidianLeviathanMath.clampWorldY(-90, -64, 319));
        assertEquals(319, ObsidianLeviathanMath.clampWorldY(400, -64, 319));

        // Summon Altar pure-Java guard matrix (bootstrap-free)
        assertEquals(ObsidianLeviathanMath.AltarSummonDecision.BLOCKED_WRONG_DIMENSION,
                ObsidianLeviathanMath.evaluateAltarSummon(false, false, false, false, -1L, 100L));
        assertEquals(ObsidianLeviathanMath.AltarSummonDecision.BLOCKED_PEACEFUL,
                ObsidianLeviathanMath.evaluateAltarSummon(true, true, false, false, -1L, 100L));
        assertEquals(ObsidianLeviathanMath.AltarSummonDecision.BLOCKED_IN_FLIGHT,
                ObsidianLeviathanMath.evaluateAltarSummon(true, false, true, false, -1L, 100L));
        assertEquals(ObsidianLeviathanMath.AltarSummonDecision.BLOCKED_ACTIVE_BOSS,
                ObsidianLeviathanMath.evaluateAltarSummon(true, false, false, true, -1L, 100L));
        assertEquals(ObsidianLeviathanMath.AltarSummonDecision.BLOCKED_COOLDOWN,
                ObsidianLeviathanMath.evaluateAltarSummon(true, false, false, false, 100L, 500L));
        assertEquals(ObsidianLeviathanMath.AltarSummonDecision.ALLOW,
                ObsidianLeviathanMath.evaluateAltarSummon(true, false, false, false, 100L, 1400L));
        assertEquals(40L, ObsidianLeviathanMath.computeAltarCooldownSeconds(100L, 500L));
        assertEquals(0L, ObsidianLeviathanMath.computeAltarCooldownSeconds(100L, 1400L));
    }

    @Test
    void modelBakes38ArticulatedBonesAcross12SegmentsAndAnimatesCleanlyAcross300Ticks() {
        assertEquals("latexcraft:v3_obsidian_leviathan",
                ObsidianLatexLeviathanModel.LAYER_LOCATION.model().toString());
        assertEquals("main", ObsidianLatexLeviathanModel.LAYER_LOCATION.layer());
        assertEquals(12, ObsidianLatexLeviathanModel.SEGMENT_COUNT);
        assertEquals(38, ObsidianLatexLeviathanModel.ARTICULATED_BONE_COUNT);

        ModelPart root = ObsidianLatexLeviathanModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        assertEquals(ObsidianLatexLeviathanModel.ARTICULATED_BONE_COUNT, root.getAllParts().size() - 1,
                "Expected exact 38 articulated bones (excluding synthetic root)");

        ObsidianLatexLeviathanModel model = new ObsidianLatexLeviathanModel(root);
        ObsidianLatexLeviathanRenderState state = new ObsidianLatexLeviathanRenderState();

        float minJaw = Float.POSITIVE_INFINITY, maxJaw = Float.NEGATIVE_INFINITY;
        float minHood = Float.POSITIVE_INFINITY, maxHood = Float.NEGATIVE_INFINITY;
        float minTail = Float.POSITIVE_INFINITY, maxTail = Float.NEGATIVE_INFINITY;
        float[] segMin = new float[ObsidianLatexLeviathanModel.SEGMENT_COUNT];
        float[] segMax = new float[ObsidianLatexLeviathanModel.SEGMENT_COUNT];
        for (int i = 0; i < segMin.length; i++) {
            segMin[i] = Float.POSITIVE_INFINITY;
            segMax[i] = Float.NEGATIVE_INFINITY;
        }

        for (int tick = 0; tick < 300; tick++) {
            state.ageInTicks = tick + 0.35F;
            state.walkAnimationPos = tick * 0.45F;
            state.walkAnimationSpeed = (tick % 70 < 45) ? 0.92F : 0.18F;
            state.bossPhase = tick < 90 ? 1 : (tick < 190 ? 2 : 3);
            state.windupProgress = (tick >= 20 && tick < 42) ? (tick - 20) / 22.0F : 0.0F;
            state.geyserSlamProgress = (tick >= 42 && tick < 68) ? (tick - 42) / 26.0F : 0.0F;
            state.coilSweepProgress = (tick >= 70 && tick < 94) ? (tick - 70) / 24.0F : 0.0F;
            state.breathActive = (tick >= 105 && tick < 141);
            state.breathWaveProgress = (tick >= 105 && tick < 143) ? (tick - 105) / 38.0F : 0.0F;
            state.shardRingProgress = (tick >= 150 && tick < 178) ? (tick - 150) / 28.0F : 0.0F;
            state.roarProgress = (tick >= 190 && tick < 224) ? (tick - 190) / 34.0F : 0.0F;
            state.eruptionProgress = (tick >= 225 && tick < 275) ? (tick - 225) / 50.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.07) * 42.0F;
            state.xRot = (float) Math.cos(tick * 0.06) * 20.0F;
            state.deathTime = (tick >= 278) ? (tick - 278) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "leviathan tick=" + tick);

            if (tick < 278) {
                minJaw = Math.min(minJaw, model.getJawLower().xRot);
                maxJaw = Math.max(maxJaw, model.getJawLower().xRot);
                minHood = Math.min(minHood, model.getCobraHoodLeft().yRot);
                maxHood = Math.max(maxHood, model.getCobraHoodLeft().yRot);
                minTail = Math.min(minTail, model.getTailStinger().yRot);
                maxTail = Math.max(maxTail, model.getTailStinger().yRot);
                for (int i = 0; i < ObsidianLatexLeviathanModel.SEGMENT_COUNT; i++) {
                    float yr = model.getSegment(i).yRot;
                    segMin[i] = Math.min(segMin[i], yr);
                    segMax[i] = Math.max(segMax[i], yr);
                }
            }
        }

        assertTrue((maxJaw - minJaw) > 0.70F, "Molten jaw must articulate widely during breath & roars");
        assertTrue((maxHood - minHood) > 0.55F, "Cobra hood ribs must flare dramatically");
        assertTrue((maxTail - minTail) > 1.20F, "Tail stinger must whip widely during coil sweep");
        for (int i = 0; i < ObsidianLatexLeviathanModel.SEGMENT_COUNT; i++) {
            assertTrue((segMax[i] - segMin[i]) > 0.45F, "Segment " + (i + 1) + " must slither smoothly");
        }

        // NaN / Infinity safety check
        state.ageInTicks = Float.NaN;
        state.walkAnimationPos = Float.POSITIVE_INFINITY;
        state.walkAnimationSpeed = Float.NEGATIVE_INFINITY;
        state.windupProgress = Float.NaN;
        state.geyserSlamProgress = Float.POSITIVE_INFINITY;
        state.coilSweepProgress = Float.NaN;
        state.breathWaveProgress = Float.NaN;
        state.shardRingProgress = Float.NaN;
        state.eruptionProgress = Float.NEGATIVE_INFINITY;
        state.roarProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "leviathan NaN resilience");
    }

    @Test
    void commonClassesAreServerSafeEnforceImmunitiesArenaUnsealThrottleAndZeroWildSpawns() throws Exception {
        Constructor<?> ctor = ObsidianLatexLeviathanEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = ObsidianLatexLeviathanEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        // Scan ALL common Java files in com.latexcraft.v3.boss.leviathan (excluding .client)
        Path pkgRoot = moduleRoot.resolve("src/main/java/com/latexcraft/v3/boss/leviathan");
        List<Path> commonFiles;
        try (Stream<Path> list = Files.list(pkgRoot)) {
            commonFiles = list.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java"))
                    .sorted()
                    .toList();
        }
        assertTrue(commonFiles.size() >= 6, "Expected >= 6 common Leviathan Java files, found " + commonFiles.size());
        for (Path javaFile : commonFiles) {
            String src = readUtf8NoBom(javaFile);
            assertFalse(FORBIDDEN_CLIENT_IMPORT.matcher(src).find(),
                    "Common file must have ZERO client imports: " + javaFile.getFileName());
            Matcher vm = HIGH_PLAYSOUND_VOL.matcher(src);
            while (vm.find()) {
                double vol = Double.parseDouble(vm.group(1));
                assertTrue(vol <= 1.15, javaFile.getFileName() + ": playSound vol " + vol + " > 1.15F");
            }
        }

        // Entity invariants: fire/molten immunity, 3.2x scale, ArenaSealedTrimBlock.unsealArenaBox, LatexSoundThrottle
        String entitySrc = readUtf8NoBom(pkgRoot.resolve("ObsidianLatexLeviathanEntity.java"));
        assertTrue(entitySrc.contains("Attributes.SCALE"));
        assertTrue(entitySrc.contains("fireImmune()"));
        assertTrue(entitySrc.contains("ModMoltenFluidV3.isMoltenLatexFluid"));
        assertTrue(entitySrc.contains("ArenaSealedTrimBlock.unsealArenaBox"));
        assertTrue(entitySrc.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"));
        assertTrue(entitySrc.contains("LatexSoundThrottle.tryAcquireEntityCooldown("));
        assertTrue(entitySrc.contains("clearBossBar()"));
        assertFalse(entitySrc.contains("SoundEvents."), "Boss entity must use dedicated V3 sound events");
        assertFalse(entitySrc.contains("new Vec3("), "Zero Vec3 allocations in boss hot paths");

        // Mod registration must NEVER register wild spawn placements
        String modSrc = readUtf8NoBom(pkgRoot.resolve("ModObsidianLeviathanV3.java"));
        assertFalse(modSrc.contains("RegisterSpawnPlacementsEvent"),
                "Boss must NEVER register natural wild spawn placements");
        assertTrue(modSrc.contains("EntityAttributeCreationEvent"));
        assertTrue(modSrc.contains(".fireImmune()"));

        // Verify zero biome modifiers reference v3_obsidian_leviathan
        Path bmDir = dataRoot.resolve("neoforge/biome_modifier");
        if (Files.isDirectory(bmDir)) {
            try (Stream<Path> walk = Files.walk(bmDir)) {
                for (Path bm : walk.filter(Files::isRegularFile).toList()) {
                    String raw = Files.readString(bm, StandardCharsets.UTF_8);
                    assertFalse(raw.contains(ObsidianLeviathanIds.ENTITY_ID),
                            "Boss must NEVER appear in natural biome modifier: " + bm.getFileName());
                }
            }
        }

        // Verify cached RenderType in emissive layer
        String emisSrc = readUtf8NoBom(pkgRoot.resolve("client/ObsidianLatexLeviathanEmissiveLayer.java"));
        assertTrue(emisSrc.contains("RenderTypes.eyes(EMISSIVE_TEXTURE)"));
    }

    @Test
    void texturesLootTablesRecipeAndFragmentMeetStrictQualityAndLocalizationContracts() throws IOException {
        // 1. 128x128 entity diffuse & emissive (zero transparent RGB leaks, Bliss anti-bloom caps)
        Path diffPath = assetsRoot.resolve("textures/entity/v3/v3_obsidian_leviathan.png");
        Path emisPath = assetsRoot.resolve("textures/entity/v3/v3_obsidian_leviathan_emissive.png");
        assertTrue(Files.isRegularFile(diffPath), "Missing entity diffuse texture");
        assertTrue(Files.isRegularFile(emisPath), "Missing entity emissive texture");
        assertEquals("latexcraft:textures/entity/v3/v3_obsidian_leviathan_emissive.png",
                ObsidianLatexLeviathanEmissiveLayer.EMISSIVE_TEXTURE.toString());

        BufferedImage diffImg = ImageIO.read(diffPath.toFile());
        BufferedImage emisImg = ImageIO.read(emisPath.toFile());
        assertEquals(128, diffImg.getWidth());
        assertEquals(128, diffImg.getHeight());
        assertEquals(128, emisImg.getWidth());
        assertEquals(128, emisImg.getHeight());
        assertZeroTransparentRgbLeaks(diffImg, "v3_obsidian_leviathan.png");
        assertZeroTransparentRgbLeaks(emisImg, "v3_obsidian_leviathan_emissive.png");

        int lit = 0;
        int maxRgb = 0;
        double maxLum = 0.0;
        for (int argb : emisImg.getRGB(0, 0, 128, 128, null, 0, 128)) {
            int a = (argb >>> 24) & 0xFF;
            if (a == 0) {
                continue;
            }
            lit++;
            int r = (argb >>> 16) & 0xFF;
            int g = (argb >>> 8) & 0xFF;
            int b = argb & 0xFF;
            maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
            maxLum = Math.max(maxLum, 0.2126 * r + 0.7152 * g + 0.0722 * b);
        }
        assertTrue(lit >= 200, "Expected rich glowing crimson-magma emissive detail, got " + lit + " px");
        assertTrue(maxRgb <= 232, "Emissive maxRGB exceeded Bliss cap: " + maxRgb);
        assertTrue(maxLum <= 210.0, "Emissive maxLum exceeded Bliss cap: " + maxLum);

        // 2. Boss heart icon + altar block textures + matching LabPBR _n/_s maps
        Path heartTex = assetsRoot.resolve("textures/item/v3_obsidian_leviathan_heart.png");
        assertTrue(Files.isRegularFile(heartTex));
        BufferedImage heartImg = ImageIO.read(heartTex.toFile());
        assertEquals(32, heartImg.getWidth());
        assertEquals(32, heartImg.getHeight());
        assertZeroTransparentRgbLeaks(heartImg, "v3_obsidian_leviathan_heart.png");

        for (String stem : List.of("v3_leviathan_summon_altar_base", "v3_leviathan_summon_altar_top", "v3_leviathan_summon_altar_core")) {
            Path bTex = assetsRoot.resolve("textures/block/" + stem + ".png");
            Path nTex = assetsRoot.resolve("textures/block/" + stem + "_n.png");
            Path sTex = assetsRoot.resolve("textures/block/" + stem + "_s.png");
            assertTrue(Files.isRegularFile(bTex), "Missing altar diffuse: " + stem);
            assertTrue(Files.isRegularFile(nTex), "Missing altar LabPBR _n: " + stem);
            assertTrue(Files.isRegularFile(sTex), "Missing altar LabPBR _s: " + stem);
        }

        // 3. Blockstate, block/item models, MC 26.4 items/*.json
        for (String rel : List.of(
                "blockstates/v3_leviathan_summon_altar.json",
                "models/block/v3_leviathan_summon_altar.json",
                "models/item/v3_leviathan_summon_altar.json",
                "items/v3_leviathan_summon_altar.json",
                "models/item/v3_obsidian_leviathan_heart.json",
                "items/v3_obsidian_leviathan_heart.json",
                "models/item/v3_obsidian_leviathan_spawn_egg.json",
                "items/v3_obsidian_leviathan_spawn_egg.json"
        )) {
            parseJsonNoBom(assetsRoot.resolve(rel));
        }

        // 4. MC 26.4 strict loot tables (singular condition/modifier + random_sequence) & recipe
        for (String rel : List.of(
                "loot_table/entities/v3_obsidian_leviathan.json",
                "loot_table/blocks/v3_leviathan_summon_altar.json"
        )) {
            Path lp = dataRoot.resolve(rel);
            String raw = readUtf8NoBom(lp);
            assertFalse(raw.contains("\"conditions\""), rel + " must use singular 'condition'");
            assertFalse(raw.contains("\"functions\""), rel + " must use singular 'modifier'");
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertTrue(obj.has("random_sequence") && !obj.get("random_sequence").getAsString().isBlank());
        }
        String bossLootRaw = readUtf8NoBom(dataRoot.resolve("loot_table/entities/v3_obsidian_leviathan.json"));
        assertTrue(bossLootRaw.contains("latexcraft:v3_obsidian_leviathan_heart"));
        assertTrue(bossLootRaw.contains("\"condition\""));
        parseJsonNoBom(dataRoot.resolve("recipe/v3_leviathan_summon_altar.json"));

        // 5. Fragment validation: EN/IT parity, 'Lattice' in IT, zero en==it, calibrated sounds_extra, singular tags
        JsonObject frag = parseJsonNoBom(fragmentPath);
        JsonObject en = frag.getAsJsonObject("lang_en");
        JsonObject it = frag.getAsJsonObject("lang_it");
        assertEquals(en.keySet(), it.keySet(), "lang_en and lang_it key sets must match 100%");
        for (String key : en.keySet()) {
            String enVal = en.get(key).getAsString();
            String itVal = it.get(key).getAsString();
            assertNotEquals(enVal, itVal, "EN and IT values must differ for key: " + key);
            assertEquals(extractPlaceholders(enVal), extractPlaceholders(itVal),
                    "Placeholder mismatch for key: " + key);
            assertFalse(ENGLISH_STOPWORD_IN_IT.matcher(itVal).find(),
                    "Italian string must use 'Lattice' and contain zero English stopwords (" + key + "): " + itVal);
        }
        assertTrue(it.get("entity.latexcraft.v3_obsidian_leviathan").getAsString().contains("Lattice"));

        JsonObject soundsExtra = frag.getAsJsonObject("sounds_extra");
        assertEquals(Set.copyOf(ObsidianLeviathanIds.ALL_SOUND_IDS), soundsExtra.keySet());
        for (String soundId : ObsidianLeviathanIds.ALL_SOUND_IDS) {
            JsonObject spec = soundsExtra.getAsJsonObject(soundId);
            assertEquals("subtitles.latexcraft." + soundId, spec.get("subtitle").getAsString());
            assertTrue(en.has("subtitles.latexcraft." + soundId), "Missing EN subtitle for " + soundId);
            JsonArray arr = spec.getAsJsonArray("sounds");
            assertFalse(arr.isEmpty());
            for (JsonElement el : arr) {
                JsonObject so = el.getAsJsonObject();
                double vol = so.get("volume").getAsDouble();
                int atten = so.get("attenuation_distance").getAsInt();
                assertTrue(vol >= 0.15 && vol <= 0.86, soundId + " volume out of bounds: " + vol);
                assertTrue(atten >= 8 && atten <= 32, soundId + " attenuation out of bounds: " + atten);
            }
        }
    }

    @Test
    void allSevenBossOggAudioAssetsPass44100HzMonoLoudnessAndZeroClickChecks() throws IOException {
        List<String> violations = new ArrayList<>();
        for (String soundId : ObsidianLeviathanIds.ALL_SOUND_IDS) {
            Path ogg = assetsRoot.resolve("sounds/v3/" + soundId + ".ogg");
            assertTrue(Files.isRegularFile(ogg), "Missing OGG audio asset: " + ogg);

            float[] maxPeak = {0.0F};
            int[] clips = {0};
            double[] sumSq = {0.0};
            long[] samples = {0L};
            float[] first = {0.0F};
            float[] last = {0.0F};

            try (InputStream in = Files.newInputStream(ogg);
                 JOrbisAudioStream stream = new JOrbisAudioStream(in)) {
                AudioFormat fmt = stream.getFormat();
                if (Math.abs(fmt.getSampleRate() - 44100.0F) > 1.0F) {
                    violations.add(soundId + ": non-44.1kHz rate " + fmt.getSampleRate());
                }
                if (fmt.getChannels() != 1) {
                    violations.add(soundId + ": non-mono channels=" + fmt.getChannels());
                }
                FloatConsumer consumer = s -> {
                    if (samples[0] == 0L) {
                        first[0] = s;
                    }
                    last[0] = s;
                    samples[0]++;
                    float a = Math.abs(s);
                    if (a > maxPeak[0]) {
                        maxPeak[0] = a;
                    }
                    if (a >= 0.985F) {
                        clips[0]++;
                    }
                    sumSq[0] += (double) s * (double) s;
                };
                while (stream.readChunk(consumer)) {
                    // Decode entire stream
                }
            }

            double peakDb = 20.0 * Math.log10(Math.max(1.0E-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1.0E-9, Math.sqrt(sumSq[0] / Math.max(1L, samples[0]))));
            float edge = Math.max(Math.abs(first[0]), Math.abs(last[0]));
            float seam = Math.abs(last[0] - first[0]);

            if (clips[0] > 0) {
                violations.add(soundId + ": clips=" + clips[0]);
            }
            if (peakDb > -1.50) {
                violations.add(soundId + ": peak " + peakDb + " > -1.50 dBFS");
            }
            if (rmsDb > -14.50) {
                violations.add(soundId + ": RMS " + rmsDb + " > -14.50 dBFS");
            }
            if (ObsidianLeviathanIds.SOUND_AMBIENT.equals(soundId) && rmsDb > -17.50) {
                violations.add(soundId + ": ambient RMS " + rmsDb + " > -17.50 dBFS");
            }
            if (edge > 0.015F || seam > 0.015F) {
                violations.add(soundId + ": audible edge/seam click edge=" + edge + " seam=" + seam);
            }
        }
        assertEquals(List.of(), violations, "Leviathan OGG audio violations");
        assertTrue(LatexSoundThrottle.MAX_BOSS_CALL_VOLUME <= 1.15F);
    }

    private static void assertAllPartsFinite(ModelPart root, String context) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    context + ": non-finite translation");
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    context + ": non-finite rotation");
        }
    }

    private static void assertZeroTransparentRgbLeaks(BufferedImage img, String label) {
        int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
        int leaks = 0;
        for (int argb : px) {
            if (((argb >>> 24) & 0xFF) == 0 && (argb & 0x00FFFFFF) != 0) {
                leaks++;
            }
        }
        assertEquals(0, leaks, label + ": transparent RGB leaks found");
    }

    private static List<String> extractPlaceholders(String value) {
        List<String> out = new ArrayList<>();
        Matcher m = FORMAT_SPEC.matcher(value);
        while (m.find()) {
            if (!"%%".equals(m.group())) {
                out.add(m.group());
            }
        }
        return out;
    }

    private static String readUtf8NoBom(Path path) throws IOException {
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
