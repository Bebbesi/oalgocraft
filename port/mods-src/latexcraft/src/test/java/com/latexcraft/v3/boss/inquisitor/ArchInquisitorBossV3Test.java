package com.latexcraft.v3.boss.inquisitor;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.boss.inquisitor.client.ArchInquisitorEmissiveLayer;
import com.latexcraft.v3.boss.inquisitor.client.ArchInquisitorModel;
import com.latexcraft.v3.boss.inquisitor.client.ArchInquisitorRenderState;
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
 * Standalone JUnit 5 verification suite for Giant Boss #2:
 * **Arch-Zealot High Inquisitor of Latex** ({@code latexcraft:v3_arch_inquisitor}).
 *
 * <p>Verifies pure-Java 3-phase combat math, towering 4.5-block stats, 34-bone articulated model
 * animation &amp; zero-allocation contract, dedicated-server side safety, {@link LatexSoundThrottle}
 * &amp; arena unseal wiring, 128x128 diffuse/emissive &amp; LabPBR altar textures, 44.1 kHz mono
 * OGG loudness/click bounds, strict MC 26.4 loot tables, and V3 fragment parity.
 */
class ArchInquisitorBossV3Test {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );
    private static final Pattern PLAY_SOUND_LITERAL_VOL =
            Pattern.compile("play(?:ClampedBoss)?Sound\\([^;]*?,\\s*(\\d+\\.\\d+)[fF]");

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !Files.isRegularFile(cur.resolve("build.gradle"))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft build.gradle by walking upward");
        moduleRoot = cur;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void combatStatsThreePhasesAttacksAndArenaUnsealBoxPassWithNaNSafety() {
        assertEquals("v3_arch_inquisitor", ArchInquisitorEntity.ENTITY_ID);
        assertEquals("v3_inquisitor_summon_altar", ArchInquisitorBossMath.SUMMON_ALTAR_ID);
        assertEquals("v3_inquisitor_seal_relic", ArchInquisitorBossMath.SEAL_RELIC_ID);
        assertEquals(860.0, ArchInquisitorBossMath.MAX_HEALTH, 1.0E-6);
        assertEquals(18.0, ArchInquisitorBossMath.ARMOR, 1.0E-6);
        assertEquals(4.50F, ArchInquisitorBossMath.HITBOX_HEIGHT, 1.0E-6F);
        assertTrue(ArchInquisitorBossMath.AMBIENT_SOUND_INTERVAL_TICKS >= 260);
        assertTrue(ArchInquisitorBossMath.BASE_SOUND_VOLUME <= 0.85F);

        // 3-phase transitions: >65% P1, <=65% P2, <=30% P3
        assertEquals(1, ArchInquisitorBossMath.computePhaseForHealthFraction(1.00F));
        assertEquals(1, ArchInquisitorBossMath.computePhaseForHealthFraction(0.66F));
        assertEquals(2, ArchInquisitorBossMath.computePhaseForHealthFraction(0.65F));
        assertEquals(2, ArchInquisitorBossMath.computePhaseForHealthFraction(0.31F));
        assertEquals(3, ArchInquisitorBossMath.computePhaseForHealthFraction(0.30F));
        assertEquals(3, ArchInquisitorBossMath.computePhaseForHealthFraction(0.05F));
        assertEquals(1, ArchInquisitorBossMath.computePhaseForHealthFraction(Float.NaN));

        // Phase 1A: Censer-Scythe Wide Cleave (165-deg arc, phase-scaled damage)
        assertTrue(ArchInquisitorBossMath.isInCenserCleaveArc(0.0, 5.0, 0.0, 1.0, 8.5));
        assertTrue(ArchInquisitorBossMath.isInCenserCleaveArc(5.2, 2.0, 0.0, 1.0, 8.5));
        assertFalse(ArchInquisitorBossMath.isInCenserCleaveArc(0.0, -5.0, 0.0, 1.0, 8.5));
        assertFalse(ArchInquisitorBossMath.isInCenserCleaveArc(0.0, 10.0, 0.0, 1.0, 8.5));
        assertFalse(ArchInquisitorBossMath.isInCenserCleaveArc(Double.NaN, 3.0, 0.0, 1.0, 8.5));
        assertTrue(ArchInquisitorBossMath.computeCleaveDamage(3)
                > ArchInquisitorBossMath.computeCleaveDamage(2));
        assertTrue(ArchInquisitorBossMath.computeCleaveDamage(2)
                > ArchInquisitorBossMath.computeCleaveDamage(1));

        // Phase 1B: Rubber-Chain Binding Stakes pull
        double pullLight = ArchInquisitorBossMath.computeChainStakeBindingPull(3.2, 0.0);
        double pullHeavy = ArchInquisitorBossMath.computeChainStakeBindingPull(3.2, 0.90);
        assertTrue(pullLight > pullHeavy && pullHeavy > 0.05);
        assertEquals(0.0, ArchInquisitorBossMath.computeChainStakeBindingPull(0.2, 0.0));
        assertEquals(0.0, ArchInquisitorBossMath.computeChainStakeBindingPull(Double.NaN, 0.0));

        // Phase 2A: Fanatic Choir Summon cap
        assertEquals(0, ArchInquisitorBossMath.computeChoirSpawnCount(1, 0));
        assertEquals(2, ArchInquisitorBossMath.computeChoirSpawnCount(2, 0));
        assertEquals(3, ArchInquisitorBossMath.computeChoirSpawnCount(3, 0));
        assertEquals(1, ArchInquisitorBossMath.computeChoirSpawnCount(3, 4));
        assertEquals(0, ArchInquisitorBossMath.computeChoirSpawnCount(3, 5));

        // Phase 2B: Crimson Ritual Nova radial falloff
        float novaInner = ArchInquisitorBossMath.computeCrimsonNovaDamage(1.0);
        float novaOuter = ArchInquisitorBossMath.computeCrimsonNovaDamage(12.0);
        assertTrue(novaInner > novaOuter && novaOuter >= ArchInquisitorBossMath.NOVA_MIN_DAMAGE);
        assertEquals(0.0F, ArchInquisitorBossMath.computeCrimsonNovaDamage(14.0));
        assertEquals(0.0F, ArchInquisitorBossMath.computeCrimsonNovaDamage(Double.NaN));

        // Phase 3: Judgment Halo Beam segment hit detection
        assertTrue(ArchInquisitorBossMath.isInsideJudgmentBeam(
                0.5, 65.5, 10.0,
                0.0, 68.0, 0.0,
                0.0, 64.0, 20.0,
                ArchInquisitorBossMath.BEAM_HALF_WIDTH));
        assertFalse(ArchInquisitorBossMath.isInsideJudgmentBeam(
                5.0, 65.5, 10.0,
                0.0, 68.0, 0.0,
                0.0, 64.0, 20.0,
                ArchInquisitorBossMath.BEAM_HALF_WIDTH));
        assertFalse(ArchInquisitorBossMath.isInsideJudgmentBeam(
                Double.NaN, 65.0, 10.0,
                0.0, 68.0, 0.0,
                0.0, 64.0, 20.0,
                ArchInquisitorBossMath.BEAM_HALF_WIDTH));

        // Arena unseal box spans full Grand Fanatic Basilica perimeter (69x32x75 -> 80x52x80)
        assertEquals(80, ArchInquisitorBossMath.arenaMaxX(0) - ArchInquisitorBossMath.arenaMinX(0));
        assertEquals(52, ArchInquisitorBossMath.arenaMaxY(0) - ArchInquisitorBossMath.arenaMinY(0));
        assertEquals(80, ArchInquisitorBossMath.arenaMaxZ(0) - ArchInquisitorBossMath.arenaMinZ(0));

        // Summon altar pure-Java decision gates
        assertEquals(ArchInquisitorBossMath.AltarSummonDecision.BLOCKED_PEACEFUL,
                ArchInquisitorBossMath.evaluateAltarSummonAttempt(true, false, false, -1L, 100L));
        assertEquals(ArchInquisitorBossMath.AltarSummonDecision.BLOCKED_IN_FLIGHT,
                ArchInquisitorBossMath.evaluateAltarSummonAttempt(false, true, false, -1L, 100L));
        assertEquals(ArchInquisitorBossMath.AltarSummonDecision.BLOCKED_ACTIVE_BOSS,
                ArchInquisitorBossMath.evaluateAltarSummonAttempt(false, false, true, -1L, 100L));
        assertEquals(ArchInquisitorBossMath.AltarSummonDecision.BLOCKED_COOLDOWN,
                ArchInquisitorBossMath.evaluateAltarSummonAttempt(false, false, false, 100L, 500L));
        assertEquals(ArchInquisitorBossMath.AltarSummonDecision.ALLOW,
                ArchInquisitorBossMath.evaluateAltarSummonAttempt(false, false, false, 100L, 1300L));
        assertEquals(40L, ArchInquisitorBossMath.computeAltarCooldownSeconds(100L, 500L));
        assertEquals(0L, ArchInquisitorBossMath.computeAltarCooldownSeconds(100L, 1300L));
    }

    @Test
    void modelBakes34ArticulatedBonesAndAnimatesAllThreePhasesWithZeroNaN() {
        assertEquals("latexcraft:v3_arch_inquisitor", ArchInquisitorModel.LAYER_LOCATION.model().toString());
        assertEquals("main", ArchInquisitorModel.LAYER_LOCATION.layer());

        ModelPart root = ArchInquisitorModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        int articulatedBones = root.getAllParts().size() - 1;
        assertEquals(ArchInquisitorModel.ARTICULATED_BONE_COUNT, articulatedBones,
                "Expected exact 34 articulated bones");

        ArchInquisitorModel model = new ArchInquisitorModel(root);
        ArchInquisitorRenderState state = new ArchInquisitorRenderState();

        float minRightArm = Float.POSITIVE_INFINITY, maxRightArm = Float.NEGATIVE_INFINITY;
        float minLeftArm = Float.POSITIVE_INFINITY, maxLeftArm = Float.NEGATIVE_INFINITY;
        float minScythe = Float.POSITIVE_INFINITY, maxScythe = Float.NEGATIVE_INFINITY;
        float maxHaloSpin = 0.0F;

        for (int tick = 0; tick < 300; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.40F;
            state.walkAnimationSpeed = (tick % 60 < 40) ? 0.85F : 0.10F;
            state.phase = (tick < 100) ? 1 : (tick < 200 ? 2 : 3);
            state.activeAttack = (tick >= 20 && tick < 36) ? ArchInquisitorBossMath.ATTACK_CLEAVE
                    : (tick >= 120 && tick < 144) ? ArchInquisitorBossMath.ATTACK_NOVA
                    : (tick >= 220 && tick < 260) ? ArchInquisitorBossMath.ATTACK_BEAM : 0;
            state.windupProgress = (tick >= 20 && tick < 36) ? (tick - 20) / 16.0F : 0.0F;
            state.cleaveProgress = (tick >= 36 && tick < 60) ? (tick - 36) / 24.0F : 0.0F;
            state.chainsProgress = (tick >= 65 && tick < 91) ? (tick - 65) / 26.0F : 0.0F;
            state.choirProgress = (tick >= 100 && tick < 128) ? (tick - 100) / 28.0F : 0.0F;
            state.novaProgress = (tick >= 144 && tick < 172) ? (tick - 144) / 28.0F : 0.0F;
            state.roarProgress = (tick >= 200 && tick < 234) ? (tick - 200) / 34.0F : 0.0F;
            state.beamActive = (tick >= 234 && tick < 270);
            state.yRot = (float) Math.sin(tick * 0.07) * 45.0F;
            state.xRot = (float) Math.cos(tick * 0.06) * 20.0F;
            state.deathTime = (tick >= 278) ? (tick - 278) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "inquisitor tick=" + tick);

            if (tick < 278) {
                minRightArm = Math.min(minRightArm, model.getArmRightUpper().xRot);
                maxRightArm = Math.max(maxRightArm, model.getArmRightUpper().xRot);
                minLeftArm = Math.min(minLeftArm, model.getArmLeftUpper().xRot);
                maxLeftArm = Math.max(maxLeftArm, model.getArmLeftUpper().xRot);
                minScythe = Math.min(minScythe, model.getCenserScythe().xRot);
                maxScythe = Math.max(maxScythe, model.getCenserScythe().xRot);
                maxHaloSpin = Math.max(maxHaloSpin, Math.abs(model.getJudgmentHalo().zRot));
            }
        }

        assertTrue((maxRightArm - minRightArm) > 2.0F, "Right scythe arm must wind up & cleave widely");
        assertTrue((maxLeftArm - minLeftArm) > 1.4F, "Left censer arm must lift for chains/choir/nova");
        assertTrue((maxScythe - minScythe) > 0.9F, "Censer-scythe must swing dynamically");
        assertTrue(maxHaloSpin > 4.0F, "Judgment halo must spin continuously");

        // NaN / Infinity resilience
        state.ageInTicks = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.windupProgress = Float.NaN;
        state.cleaveProgress = Float.NEGATIVE_INFINITY;
        state.chainsProgress = Float.NaN;
        state.choirProgress = Float.POSITIVE_INFINITY;
        state.novaProgress = Float.NaN;
        state.roarProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "inquisitor NaN resilience");
    }

    @Test
    void commonClassesEnforceServerSafetyAudioThrottleArenaUnsealAndZeroNaturalSpawns() throws Exception {
        Constructor<?> ctor = ArchInquisitorEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = ArchInquisitorEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        Path pkgDir = moduleRoot.resolve("src/main/java/com/latexcraft/v3/boss/inquisitor");
        for (String commonFile : List.of(
                "ArchInquisitorBossMath.java",
                "ArchInquisitorEntity.java",
                "InquisitorSummonAltarBlock.java",
                "InquisitorSealRelicItem.java",
                "ModArchInquisitorBossV3.java"
        )) {
            Path p = pkgDir.resolve(commonFile);
            assertNoBom(p);
            String src = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(src.contains("net.minecraft.client."), commonFile + " must have 0 client refs");
            assertFalse(src.contains("com.mojang.blaze3d."), commonFile + " must have 0 blaze3d refs");
            assertFalse(src.contains("v3.boss.inquisitor.client"), commonFile + " must not reference .client");
            assertFalse(src.contains("SoundEvents."), commonFile + " must use custom v3_inquisitor_* sounds only");
            assertFalse(src.contains("RegisterSpawnPlacementsEvent"), commonFile + " must never add boss to natural spawns");
        }

        String entitySrc = Files.readString(pkgDir.resolve("ArchInquisitorEntity.java"), StandardCharsets.UTF_8);
        assertFalse(entitySrc.contains("new Vec3("), "Zero Vec3 allocations in boss hot paths");
        assertTrue(entitySrc.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"));
        assertTrue(entitySrc.contains("LatexSoundThrottle.clampBossVolume("));
        assertTrue(entitySrc.contains("ArenaSealedTrimBlock.unsealArenaBox("));
        assertTrue(entitySrc.contains("ServerBossEvent"));
        assertTrue(entitySrc.contains("clearBossBar()"));

        Matcher intervalMatcher = Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;")
                .matcher(entitySrc);
        assertTrue(intervalMatcher.find(), "Missing getAmbientSoundInterval()");
        assertTrue(Integer.parseInt(intervalMatcher.group(1)) >= 260, "ambientInterval must be >= 260");

        Matcher volMatcher = Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]\\s*;")
                .matcher(entitySrc);
        assertTrue(volMatcher.find(), "Missing getSoundVolume()");
        assertTrue(Double.parseDouble(volMatcher.group(1)) <= 0.85, "getSoundVolume() must be <= 0.85F");

        Matcher playVol = PLAY_SOUND_LITERAL_VOL.matcher(entitySrc);
        while (playVol.find()) {
            double v = Double.parseDouble(playVol.group(1));
            assertTrue(v <= LatexSoundThrottle.MAX_BOSS_CALL_VOLUME,
                    "playSound volume " + v + "F exceeds 1.15F cap");
        }

        // Emissive layer must cache RenderTypes.eyes(...) in constructor
        Path layerPath = pkgDir.resolve("client/ArchInquisitorEmissiveLayer.java");
        assertNoBom(layerPath);
        String layerSrc = Files.readString(layerPath, StandardCharsets.UTF_8);
        int rtIdx = layerSrc.indexOf("public RenderType renderType()");
        assertTrue(rtIdx > 0);
        assertFalse(layerSrc.substring(rtIdx).contains("RenderTypes.eyes("));

        // Model setupAnim must have zero allocations
        Path modelPath = pkgDir.resolve("client/ArchInquisitorModel.java");
        assertNoBom(modelPath);
        String modelSrc = Files.readString(modelPath, StandardCharsets.UTF_8);
        int animStart = modelSrc.indexOf("public void setupAnim(");
        int animEnd = modelSrc.indexOf("public ModelPart ", animStart);
        assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(modelSrc.substring(animStart, animEnd)).find(),
                "setupAnim must have zero per-frame allocations");
    }

    @Test
    void texturesAudioLootTablesAndV3FragmentMeetAllQualityAndParityGates() throws IOException {
        // 1. 128x128 entity diffuse & emissive textures (zero transparent RGB leaks, Bliss anti-bloom)
        Path entTexDir = assetsRoot.resolve("textures/entity/v3");
        for (String suf : List.of(".png", "_emissive.png")) {
            Path p = entTexDir.resolve("v3_arch_inquisitor" + suf);
            assertTrue(Files.isRegularFile(p), "Missing texture: " + p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertEquals(128, img.getWidth());
            assertEquals(128, img.getHeight());
            int lit = 0;
            int maxRgb = 0;
            double maxLum = 0.0;
            int leaks = 0;
            for (int y = 0; y < 128; y++) {
                for (int x = 0; x < 128; x++) {
                    int argb = img.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    if (a == 0) {
                        if (r != 0 || g != 0 || b != 0) leaks++;
                    } else {
                        lit++;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                        maxLum = Math.max(maxLum, 0.2126 * r + 0.7152 * g + 0.0722 * b);
                    }
                }
            }
            assertEquals(0, leaks, "Transparent RGB leaks in " + p.getFileName());
            assertTrue(lit >= (suf.equals(".png") ? 4000 : 500), "Too few lit pixels in " + p.getFileName());
            assertTrue(maxRgb <= 232, "Bliss maxRGB cap exceeded in " + p.getFileName() + ": " + maxRgb);
            if (suf.equals("_emissive.png")) {
                assertTrue(maxLum <= 210.0, "Bliss maxLum cap exceeded in emissive: " + maxLum);
            }
        }

        // 2. Altar 32x32 diffuse + LabPBR _n/_s maps & Boss Relic 32x32 icon
        for (String stem : List.of("v3_inquisitor_altar_base", "v3_inquisitor_altar_top", "v3_inquisitor_altar_core")) {
            for (String ext : List.of(".png", "_n.png", "_s.png")) {
                Path p = assetsRoot.resolve("textures/block/" + stem + ext);
                assertTrue(Files.isRegularFile(p), "Missing altar texture: " + p);
                BufferedImage img = ImageIO.read(p.toFile());
                assertEquals(32, img.getWidth());
                assertEquals(32, img.getHeight());
            }
        }
        Path relicIcon = assetsRoot.resolve("textures/item/v3_inquisitor_seal_relic.png");
        assertTrue(Files.isRegularFile(relicIcon));
        BufferedImage relicImg = ImageIO.read(relicIcon.toFile());
        assertEquals(32, relicImg.getWidth());
        assertEquals(32, relicImg.getHeight());
        for (int y = 0; y < 32; y++) {
            for (int x = 0; x < 32; x++) {
                int argb = relicImg.getRGB(x, y);
                if (((argb >>> 24) & 0xFF) == 0) {
                    assertEquals(0, argb & 0x00FFFFFF, "Transparent RGB leak in v3_inquisitor_seal_relic.png");
                }
            }
        }

        // 3. All 7 custom OGG files: 44.1 kHz mono, peak <= -1.5 dBFS, RMS <= -14.5 dBFS, 0 clicks/clipping
        for (String snd : ArchInquisitorBossMath.ALL_SOUND_IDS) {
            Path ogg = assetsRoot.resolve("sounds/" + snd + ".ogg");
            assertTrue(Files.isRegularFile(ogg), "Missing OGG: " + ogg);
            float[] maxPeak = {0.0F};
            int[] clipCount = {0};
            double[] sumSq = {0.0};
            long[] samples = {0L};
            float[] first = {0.0F};
            float[] last = {0.0F};

            try (InputStream in = Files.newInputStream(ogg);
                 JOrbisAudioStream stream = new JOrbisAudioStream(in)) {
                AudioFormat fmt = stream.getFormat();
                assertEquals(44100.0F, fmt.getSampleRate(), 1.0F, snd + " must be 44.1 kHz");
                assertEquals(1, fmt.getChannels(), snd + " must be mono");
                FloatConsumer consumer = sample -> {
                    if (samples[0] == 0L) first[0] = sample;
                    last[0] = sample;
                    samples[0]++;
                    float abs = Math.abs(sample);
                    if (abs > maxPeak[0]) maxPeak[0] = abs;
                    if (abs >= 0.985F) clipCount[0]++;
                    sumSq[0] += (double) sample * (double) sample;
                };
                while (stream.readChunk(consumer)) {
                    // Decode complete stream
                }
            }
            assertTrue(samples[0] > 4410L, snd + " too short");
            assertEquals(0, clipCount[0], snd + " has clipping samples");
            double peakDb = 20.0 * Math.log10(Math.max(1.0e-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1.0e-9, Math.sqrt(sumSq[0] / samples[0])));
            float edgeAmp = Math.max(Math.abs(first[0]), Math.abs(last[0]));
            assertTrue(peakDb <= -1.50 && peakDb >= -38.0, snd + " peak out of range: " + peakDb);
            assertTrue(rmsDb <= -14.50, snd + " RMS exceeds -14.5 dBFS: " + rmsDb);
            assertTrue(edgeAmp <= 0.015F && Math.abs(last[0] - first[0]) <= 0.015F,
                    snd + " edge/seam click detected: " + edgeAmp);
        }

        // 4. MC 26.4 strict loot tables
        for (String relLoot : List.of("loot_table/entities/v3_arch_inquisitor.json",
                "loot_table/blocks/v3_inquisitor_summon_altar.json")) {
            Path lp = dataRoot.resolve(relLoot);
            assertTrue(Files.isRegularFile(lp), "Missing loot table: " + lp);
            assertNoBom(lp);
            String raw = Files.readString(lp, StandardCharsets.UTF_8);
            assertFalse(raw.contains("\"functions\""), "Legacy plural functions in " + relLoot);
            assertFalse(raw.contains("\"conditions\""), "Legacy plural conditions in " + relLoot);
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertTrue(obj.has("random_sequence"));
            if (relLoot.contains("v3_arch_inquisitor")) {
                assertTrue(raw.contains("latexcraft:v3_inquisitor_seal_relic"),
                        "Boss loot table must guarantee v3_inquisitor_seal_relic");
            }
        }

        // 5. V3 fragment lc2_boss_inquisitor.json parity, 'Lattice' in IT, zero en==it, sounds_extra bounds
        Path fragPath = moduleRoot.resolve("tools/v3_fragments/lc2_boss_inquisitor.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        assertNoBom(fragPath);
        JsonObject frag = JsonParser.parseString(Files.readString(fragPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "en_us / it_it key parity mismatch");

        List<String> equalLang = new ArrayList<>();
        boolean sawLatticeInIt = false;
        for (String key : langEn.keySet()) {
            String en = langEn.get(key).getAsString();
            String it = langIt.get(key).getAsString();
            if (en.equals(it)) {
                equalLang.add(key);
            }
            assertFalse(it.contains("Latex"), "Italian translation must use 'Lattice', not 'Latex': " + key);
            if (it.contains("Lattice")) {
                sawLatticeInIt = true;
            }
        }
        assertEquals(List.of(), equalLang, "Zero en==it allowed in fragment lang");
        assertTrue(sawLatticeInIt, "Italian lang entries must use 'Lattice'");

        JsonObject soundsExtra = frag.getAsJsonObject("sounds_extra");
        assertEquals(Set.copyOf(ArchInquisitorBossMath.ALL_SOUND_IDS), soundsExtra.keySet());
        for (Map.Entry<String, JsonElement> e : soundsExtra.entrySet()) {
            JsonObject spec = e.getValue().getAsJsonObject();
            String sub = spec.get("subtitle").getAsString();
            assertTrue(langEn.has(sub) && langIt.has(sub), "Missing subtitle lang for " + e.getKey());
            JsonArray arr = spec.getAsJsonArray("sounds");
            assertFalse(arr.isEmpty());
            for (JsonElement sEl : arr) {
                JsonObject sObj = sEl.getAsJsonObject();
                double vol = sObj.get("volume").getAsDouble();
                int atten = sObj.get("attenuation_distance").getAsInt();
                assertTrue(vol > 0.0 && vol <= 0.86, e.getKey() + " volume > 0.86: " + vol);
                assertTrue(atten >= 8 && atten <= 32, e.getKey() + " attenuation > 32: " + atten);
            }
        }
    }

    private static void assertAllPartsFinite(ModelPart root, String context) {
        for (ModelPart part : root.getAllParts()) {
            assertTrue(Float.isFinite(part.x) && Float.isFinite(part.y) && Float.isFinite(part.z),
                    context + ": non-finite translation");
            assertTrue(Float.isFinite(part.xRot) && Float.isFinite(part.yRot) && Float.isFinite(part.zRot),
                    context + ": non-finite rotation");
            assertTrue(Float.isFinite(part.xScale) && Float.isFinite(part.yScale) && Float.isFinite(part.zScale),
                    context + ": non-finite scale");
        }
    }

    private static void assertNoBom(Path file) throws IOException {
        byte[] bytes = Files.readAllBytes(file);
        assertFalse(bytes.length >= 3
                        && bytes[0] == (byte) 0xEF
                        && bytes[1] == (byte) 0xBB
                        && bytes[2] == (byte) 0xBF,
                "UTF-8 BOM detected in " + file);
    }
}
