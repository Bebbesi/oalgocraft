package com.latexcraft.v3.boss.seraph;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import com.latexcraft.v3.boss.seraph.client.PrismaticSeraphModel;
import com.latexcraft.v3.boss.seraph.client.PrismaticSeraphRenderState;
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
import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.level.Level;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for Giant Boss #5:
 * <b>Prismatic Resin Seraph</b> ({@code latexcraft:v3_prismatic_seraph}).
 */
class PrismaticSeraphBossV3Test {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );
    private static final Pattern PLAYSOUND_VOL_LITERAL =
            Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(?:LatexSoundThrottle\\.clampBossVolume\\()?\\s*(\\d+\\.\\d+)[fF]");

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateRoots() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cur != null; i++) {
            if (Files.isRegularFile(cur.resolve("build.gradle"))
                    && Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
                moduleRoot = cur;
                assetsRoot = cur.resolve("src/main/resources/assets/latexcraft");
                dataRoot = cur.resolve("src/main/resources/data/latexcraft");
                break;
            }
            cur = cur.getParent();
        }
        assertNotNull(moduleRoot, "Could not locate latexcraft module root");
    }

    @Test
    void bossStatsThreePhasesAbilitiesLaserSweepSupernovaAndAltarGuardsPassWithNaNSafety() {
        assertEquals("v3_prismatic_seraph", PrismaticSeraphIds.ENTITY_ID);
        assertEquals("v3_seraph_summon_altar", PrismaticSeraphIds.SUMMON_ALTAR_ID);
        assertEquals("v3_seraph_prism_crown", PrismaticSeraphIds.PRISM_CROWN_ID);
        assertEquals(880.0, PrismaticSeraphMath.MAX_HEALTH, 1.0E-6);
        assertEquals(15.0, PrismaticSeraphMath.ARMOR, 1.0E-6);
        assertEquals(2.4F, PrismaticSeraphMath.HITBOX_WIDTH, 1.0E-6F);
        assertEquals(4.2F, PrismaticSeraphMath.HITBOX_HEIGHT, 1.0E-6F);

        // 3 phases: P1 (>65%), P2 (<=65% && >30%), P3 (<=30%)
        assertEquals(1, PrismaticSeraphMath.phaseForHealth(880.0F, 880.0F));
        assertEquals(1, PrismaticSeraphMath.phaseForHealth(573.0F, 880.0F));
        assertEquals(2, PrismaticSeraphMath.phaseForHealth(572.0F, 880.0F)); // exactly 65.0%
        assertEquals(2, PrismaticSeraphMath.phaseForHealth(265.0F, 880.0F));
        assertEquals(3, PrismaticSeraphMath.phaseForHealth(264.0F, 880.0F)); // exactly 30.0%
        assertEquals(3, PrismaticSeraphMath.phaseForHealth(1.0F, 880.0F));
        assertEquals(1, PrismaticSeraphMath.phaseForHealth(Float.NaN, 880.0F));

        // Phase 1+ Prismatic Shard Fan Barrage & Radiant Lance Dash scaling
        assertEquals(5, PrismaticSeraphMath.shardFanCount(1));
        assertEquals(7, PrismaticSeraphMath.shardFanCount(2));
        assertEquals(9, PrismaticSeraphMath.shardFanCount(3));
        assertEquals(0.0, PrismaticSeraphMath.shardFanAngleOffsetRad(1, 2), 1.0E-6);
        assertEquals(
                -PrismaticSeraphMath.shardFanAngleOffsetRad(1, 0),
                PrismaticSeraphMath.shardFanAngleOffsetRad(1, 4),
                1.0E-6
        );
        assertTrue(PrismaticSeraphMath.shardDamage(3) > PrismaticSeraphMath.shardDamage(2));
        assertTrue(PrismaticSeraphMath.lanceDashDamage(3) > PrismaticSeraphMath.lanceDashDamage(1));
        assertTrue(PrismaticSeraphMath.lanceDashSpeed(3) > PrismaticSeraphMath.lanceDashSpeed(1));

        // Phase 2+ Orbital Crystal Ring Laser Sweep (4 orthogonal spokes)
        assertTrue(PrismaticSeraphMath.isHitByOrbitalLaserSweep(8.0, 0.0, 0.2, 0.0, 4, 16.0, 1.35, 3.4));
        assertTrue(PrismaticSeraphMath.isHitByOrbitalLaserSweep(0.1, 1.0, 9.0, 0.0, 4, 16.0, 1.35, 3.4));
        assertTrue(PrismaticSeraphMath.isHitByOrbitalLaserSweep(-10.0, -1.5, 0.0, 0.0, 4, 16.0, 1.35, 3.4));
        assertFalse(PrismaticSeraphMath.isHitByOrbitalLaserSweep(7.0, 0.0, 7.0, 0.0, 4, 16.0, 1.35, 3.4));
        assertFalse(PrismaticSeraphMath.isHitByOrbitalLaserSweep(8.0, 6.0, 0.0, 0.0, 4, 16.0, 1.35, 3.4));
        assertFalse(PrismaticSeraphMath.isHitByOrbitalLaserSweep(20.0, 0.0, 0.0, 0.0, 4, 16.0, 1.35, 3.4));
        assertFalse(PrismaticSeraphMath.isHitByOrbitalLaserSweep(Double.NaN, 0.0, 5.0, 0.0, 4, 16.0, 1.35, 3.4));

        // Phase 2+ Refractive Clone Decoy ring offsets
        assertEquals(3, PrismaticSeraphMath.decoyCount(2));
        assertEquals(4, PrismaticSeraphMath.decoyCount(3));
        double d0x = PrismaticSeraphMath.decoyOffsetX(0, 4, 7.5, 0.0);
        double d2x = PrismaticSeraphMath.decoyOffsetX(2, 4, 7.5, 0.0);
        assertEquals(7.5, d0x, 1.0E-6);
        assertEquals(-7.5, d2x, 1.0E-6);

        // Phase 3 Supernova Dive-Slam twin-zone damage & knockback
        float coreDmg = PrismaticSeraphMath.computeSupernovaDamage(0.5, 0.0);
        float midDmg = PrismaticSeraphMath.computeSupernovaDamage(10.0, 1.0);
        assertTrue(coreDmg > midDmg && midDmg >= PrismaticSeraphMath.SUPERNOVA_OUTER_MIN_DAMAGE);
        assertEquals(0.0F, PrismaticSeraphMath.computeSupernovaDamage(16.0, 0.0));
        assertEquals(0.0F, PrismaticSeraphMath.computeSupernovaDamage(2.0, 8.0));
        assertEquals(0.0F, PrismaticSeraphMath.computeSupernovaDamage(Double.NaN, 0.0));
        assertTrue(PrismaticSeraphMath.computeSupernovaLaunchSpeed(2.0, 0.0)
                > PrismaticSeraphMath.computeSupernovaLaunchSpeed(2.0, 0.8));

        // Arena unseal bounds & flight altitude clamping
        PrismaticSeraphMath.ArenaBounds bounds =
                PrismaticSeraphMath.computeArenaUnsealBounds(new BlockPos(100, 70, -50), -64, 320);
        assertEquals(new BlockPos(56, 54, -94), bounds.minCorner());
        assertEquals(new BlockPos(144, 114, -6), bounds.maxCorner());

        double clampedY = PrismaticSeraphMath.clampFlightAltitude(400.0, 80.0, -64, 320, 4.5, 11.5);
        assertEquals(91.5, clampedY, 1.0E-6);

        // Summon prism altar guard decisions
        assertEquals(
                PrismaticSeraphMath.AltarSummonDecision.BLOCKED_WRONG_DIMENSION,
                PrismaticSeraphMath.evaluateAltarSummon(false, false, false, false, -1L, 500L)
        );
        assertEquals(
                PrismaticSeraphMath.AltarSummonDecision.BLOCKED_PEACEFUL,
                PrismaticSeraphMath.evaluateAltarSummon(true, true, false, false, -1L, 500L)
        );
        assertEquals(
                PrismaticSeraphMath.AltarSummonDecision.BLOCKED_ACTIVE_BOSS,
                PrismaticSeraphMath.evaluateAltarSummon(true, false, false, true, -1L, 500L)
        );
        assertEquals(
                PrismaticSeraphMath.AltarSummonDecision.BLOCKED_COOLDOWN,
                PrismaticSeraphMath.evaluateAltarSummon(true, false, false, false, 400L, 800L)
        );
        assertEquals(40L, PrismaticSeraphMath.remainingAltarCooldownSeconds(400L, 800L));
        assertEquals(
                PrismaticSeraphMath.AltarSummonDecision.ALLOW,
                PrismaticSeraphMath.evaluateAltarSummon(true, false, false, false, 400L, 1600L)
        );
    }

    @Test
    void modelBakes31ArticulatedBonesAndAnimatesSixWingsHalosLanceAndSatellitesAcross260Ticks() {
        assertEquals("latexcraft:v3_prismatic_seraph", PrismaticSeraphModel.LAYER_LOCATION.model().toString());
        assertEquals("main", PrismaticSeraphModel.LAYER_LOCATION.layer());

        ModelPart root = PrismaticSeraphModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        int articulatedBones = root.getAllParts().size() - 1;
        assertEquals(
                PrismaticSeraphModel.ARTICULATED_BONE_COUNT,
                articulatedBones,
                "Expected exact 31 articulated bones (excluding synthetic root)"
        );

        PrismaticSeraphModel model = new PrismaticSeraphModel(root);
        PrismaticSeraphRenderState state = new PrismaticSeraphRenderState();

        float[] wingMin = new float[PrismaticSeraphModel.WING_COUNT];
        float[] wingMax = new float[PrismaticSeraphModel.WING_COUNT];
        for (int i = 0; i < PrismaticSeraphModel.WING_COUNT; i++) {
            wingMin[i] = Float.POSITIVE_INFINITY;
            wingMax[i] = Float.NEGATIVE_INFINITY;
        }
        float maxOuterHalo = 0.0F;
        float maxInnerHalo = 0.0F;
        float minLance = Float.POSITIVE_INFINITY;
        float maxLance = Float.NEGATIVE_INFINITY;
        float maxSatSpan = 0.0F;

        for (int tick = 0; tick < 260; tick++) {
            state.ageInTicks = tick + 0.35F;
            state.phase = tick < 90 ? 1 : (tick < 175 ? 2 : 3);
            if (tick >= 20 && tick < 42) {
                state.actionState = PrismaticSeraphMath.ACTION_SHARD_BARRAGE;
                state.actionProgress = (tick - 20) / 22.0F;
            } else if (tick >= 50 && tick < 78) {
                state.actionState = PrismaticSeraphMath.ACTION_LANCE_DASH;
                state.actionProgress = (tick - 50) / 28.0F;
                state.lanceStrikeProgress = (tick - 50) / 28.0F;
            } else if (tick >= 100 && tick < 160) {
                state.actionState = PrismaticSeraphMath.ACTION_LASER_SWEEP;
                state.actionProgress = (tick - 100) / 60.0F;
            } else if (tick >= 180 && tick < 204) {
                state.actionState = PrismaticSeraphMath.ACTION_SUPERNOVA_ASCENT;
                state.actionProgress = (tick - 180) / 24.0F;
            } else if (tick >= 204 && tick < 228) {
                state.actionState = PrismaticSeraphMath.ACTION_SUPERNOVA_DIVE;
                state.actionProgress = (tick - 204) / 24.0F;
            } else {
                state.actionState = PrismaticSeraphMath.ACTION_IDLE;
                state.actionProgress = 0.0F;
                state.lanceStrikeProgress = 0.0F;
            }
            state.phaseShiftProgress = (tick >= 90 && tick < 124) ? (tick - 90) / 34.0F : 0.0F;
            state.supernovaImpactProgress = (tick >= 228 && tick < 244) ? (tick - 228) / 16.0F : 0.0F;
            state.bankRoll = (float) Math.sin(tick * 0.1) * 0.35F;
            state.yRot = (float) Math.sin(tick * 0.07) * 42.0F;
            state.xRot = (float) Math.cos(tick * 0.06) * 20.0F;
            state.deathTime = (tick >= 244) ? (tick - 244) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "seraph tick=" + tick);

            if (tick < 244) {
                for (int w = 0; w < PrismaticSeraphModel.WING_COUNT; w++) {
                    float wy = model.getWingRoot(w).yRot;
                    wingMin[w] = Math.min(wingMin[w], wy);
                    wingMax[w] = Math.max(wingMax[w], wy);
                }
                maxOuterHalo = Math.max(maxOuterHalo, Math.abs(model.getHaloOuter().zRot));
                maxInnerHalo = Math.max(maxInnerHalo, Math.abs(model.getHaloInner().zRot));
                float lx = model.getRadiantLance().xRot;
                minLance = Math.min(minLance, lx);
                maxLance = Math.max(maxLance, lx);
                maxSatSpan = Math.max(maxSatSpan, Math.abs(model.getOrbitPrismLeft().x));
            }
        }

        for (int w = 0; w < PrismaticSeraphModel.WING_COUNT; w++) {
            assertTrue((wingMax[w] - wingMin[w]) > 0.65F, "Wing " + w + " must animate smoothly");
        }
        assertTrue(maxOuterHalo > 4.0F, "Outer geometric halo must rotate continuously");
        assertTrue(maxInnerHalo > 6.0F, "Inner diamond halo must counter-rotate continuously");
        assertTrue((maxLance - minLance) > 1.2F, "Radiant Prism Lance must articulate across dash & dive");
        assertTrue(maxSatSpan > 18.0F, "Orbital crown satellites must widen during Laser Sweep");

        // NaN / Infinity resilience
        state.ageInTicks = Float.NaN;
        state.actionProgress = Float.POSITIVE_INFINITY;
        state.bankRoll = Float.NaN;
        state.phaseShiftProgress = Float.NEGATIVE_INFINITY;
        state.supernovaImpactProgress = Float.NaN;
        state.lanceStrikeProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.POSITIVE_INFINITY;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "seraph NaN resilience");
    }

    @Test
    void commonSafetyBossContractsZeroNaturalSpawnsThrottleAndClientCachingPass() throws Exception {
        Constructor<?> ctor = PrismaticSeraphEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = PrismaticSeraphEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        // Every common Java file in v3/boss/seraph/ must be 100% dedicated-server safe (0 client imports)
        Path seraphPkg = moduleRoot.resolve("src/main/java/com/latexcraft/v3/boss/seraph");
        try (Stream<Path> walk = Files.list(seraphPkg)) {
            for (Path javaFile : walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java")).toList()) {
                assertNoBom(javaFile);
                String src = Files.readString(javaFile, StandardCharsets.UTF_8);
                assertFalse(src.contains("net.minecraft.client."), javaFile.getFileName() + " leaked client import");
                assertFalse(src.contains("com.mojang.blaze3d."), javaFile.getFileName() + " leaked blaze3d import");
                assertFalse(src.contains("RegisterSpawnPlacementsEvent"),
                        javaFile.getFileName() + " must NEVER register natural biome spawns for Boss #5");
            }
        }

        // Boss entity hot-path, arena unseal, flight, throttle & volume invariants
        String entitySrc = Files.readString(seraphPkg.resolve("PrismaticSeraphEntity.java"), StandardCharsets.UTF_8);
        assertTrue(entitySrc.contains("FlyingMoveControl<>"), "Must use true 3D FlyingMoveControl");
        assertTrue(entitySrc.contains("FlyingPathNavigation"), "Must use FlyingPathNavigation");
        assertTrue(entitySrc.contains("BossEvent.BossBarColor.PURPLE"), "Must use violet-prismatic ServerBossEvent");
        assertTrue(entitySrc.contains("ArenaSealedTrimBlock.unsealArenaBox"), "Must unseal arena on defeat");
        assertTrue(entitySrc.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"), "Must throttle ambient sounds");
        assertTrue(PrismaticSeraphMath.AMBIENT_SOUND_INTERVAL_TICKS >= 260, "ambientInterval must be >= 260");
        assertTrue(PrismaticSeraphMath.ENTITY_SOUND_VOLUME <= 0.85F, "entity volume must be <= 0.85F");
        assertFalse(entitySrc.contains("SoundEvents."), "Boss entity must use custom v3_seraph_* SFX only");
        assertFalse(entitySrc.contains("new Vec3("), "Zero Vec3 allocations in boss hot path");
        assertFalse(entitySrc.contains(".subtract("), "Zero Vec3.subtract allocations");
        assertFalse(entitySrc.contains(".scale("), "Zero Vec3.scale allocations");

        Matcher volM = PLAYSOUND_VOL_LITERAL.matcher(entitySrc);
        while (volM.find()) {
            double vol = Double.parseDouble(volM.group(1));
            assertTrue(vol <= LatexSoundThrottle.MAX_BOSS_CALL_VOLUME,
                    "Boss playSound volume " + vol + "F exceeds 1.15F cap");
        }

        // Client emissive caching & zero-alloc setupAnim
        Path clientPkg = seraphPkg.resolve("client");
        String layerSrc = Files.readString(clientPkg.resolve("PrismaticSeraphEmissiveLayer.java"), StandardCharsets.UTF_8);
        assertNoBom(clientPkg.resolve("PrismaticSeraphEmissiveLayer.java"));
        int rtIdx = layerSrc.indexOf("public RenderType renderType()");
        assertTrue(rtIdx > 0);
        assertFalse(layerSrc.substring(rtIdx).contains("RenderTypes.eyes("),
                "RenderTypes.eyes(...) must be cached in constructor");

        String modelSrc = Files.readString(clientPkg.resolve("PrismaticSeraphModel.java"), StandardCharsets.UTF_8);
        assertNoBom(clientPkg.resolve("PrismaticSeraphModel.java"));
        int animStart = modelSrc.indexOf("public void setupAnim(");
        int animEnd = modelSrc.indexOf("public ModelPart ", animStart);
        assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(modelSrc.substring(animStart, animEnd)).find(),
                "setupAnim must have zero per-frame allocations");
    }

    @Test
    void allTexturesLabPbrAudioFragmentLootTablesAndRecipePassStrictQualityGates() throws IOException {
        // 1. 128x128 entity diffuse & Bliss-safe emissive textures
        Path entDir = assetsRoot.resolve("textures/entity/v3");
        for (String suf : List.of(".png", "_emissive.png")) {
            Path p = entDir.resolve("v3_prismatic_seraph" + suf);
            assertTrue(Files.isRegularFile(p), "Missing texture: " + p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img);
            assertEquals(128, img.getWidth());
            assertEquals(128, img.getHeight());
            verifyNoTransparentLeaksAndBliss(img, p.getFileName().toString(), suf.equals("_emissive.png"));
        }

        // 2. Boss core drop icon (32x32)
        Path crownPng = assetsRoot.resolve("textures/item/v3_seraph_prism_crown.png");
        assertTrue(Files.isRegularFile(crownPng));
        BufferedImage crownImg = ImageIO.read(crownPng.toFile());
        assertNotNull(crownImg);
        assertEquals(32, crownImg.getWidth());
        assertEquals(32, crownImg.getHeight());
        verifyNoTransparentLeaksAndBliss(crownImg, crownPng.getFileName().toString(), false);

        // 3. Summon altar diffuse + LabPBR _n / _s textures
        Path blockTexDir = assetsRoot.resolve("textures/block");
        for (String stem : List.of("v3_seraph_summon_altar_base", "v3_seraph_summon_altar_top", "v3_seraph_summon_altar_crystal")) {
            for (String ext : List.of(".png", "_n.png", "_s.png")) {
                Path p = blockTexDir.resolve(stem + ext);
                assertTrue(Files.isRegularFile(p), "Missing altar texture/PBR map: " + p);
                BufferedImage img = ImageIO.read(p.toFile());
                assertNotNull(img);
                assertEquals(64, img.getWidth());
                assertEquals(64, img.getHeight());
            }
        }

        // 4. All 8 OGG Vorbis audio assets decoded through real JOrbisAudioStream
        List<String> soundIds = List.of(
                PrismaticSeraphIds.SOUND_IDLE,
                PrismaticSeraphIds.SOUND_WING_SURGE,
                PrismaticSeraphIds.SOUND_SHARD_BARRAGE,
                PrismaticSeraphIds.SOUND_LASER_SWEEP,
                PrismaticSeraphIds.SOUND_PHASE_SHIFT,
                PrismaticSeraphIds.SOUND_SUPERNOVA,
                PrismaticSeraphIds.SOUND_HURT,
                PrismaticSeraphIds.SOUND_DEATH
        );
        Path soundsDir = assetsRoot.resolve("sounds/v3");
        for (String sid : soundIds) {
            Path ogg = soundsDir.resolve(sid + ".ogg");
            assertTrue(Files.isRegularFile(ogg), "Missing audio: " + ogg);
            float[] maxPeak = {0.0F};
            int[] clipCount = {0};
            double[] sumSq = {0.0};
            long[] samples = {0L};
            float[] firstSample = {0.0F};
            float[] lastSample = {0.0F};
            try (InputStream in = Files.newInputStream(ogg);
                 JOrbisAudioStream stream = new JOrbisAudioStream(in)) {
                AudioFormat fmt = stream.getFormat();
                assertEquals(44100.0F, fmt.getSampleRate(), 1.0F, sid + " must be 44.1 kHz");
                assertEquals(1, fmt.getChannels(), sid + " must be mono");
                FloatConsumer consumer = s -> {
                    if (samples[0] == 0L) {
                        firstSample[0] = s;
                    }
                    lastSample[0] = s;
                    samples[0]++;
                    float a = Math.abs(s);
                    if (a > maxPeak[0]) {
                        maxPeak[0] = a;
                    }
                    if (a >= 0.985F) {
                        clipCount[0]++;
                    }
                    sumSq[0] += (double) s * (double) s;
                };
                while (stream.readChunk(consumer)) {
                    // Decode full OGG stream
                }
            }
            assertTrue(samples[0] > 4000L, sid + " decoded too few samples");
            double peakDb = 20.0 * Math.log10(Math.max(1.0e-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1.0e-9, Math.sqrt(sumSq[0] / samples[0])));
            float edge = Math.max(Math.abs(firstSample[0]), Math.abs(lastSample[0]));
            assertEquals(0, clipCount[0], sid + " has clipping samples");
            assertTrue(peakDb <= -1.5, sid + " peak " + peakDb + " dBFS > -1.5");
            assertTrue(rmsDb <= -14.5, sid + " RMS " + rmsDb + " dBFS > -14.5");
            if (sid.endsWith("_idle")) {
                assertTrue(rmsDb <= -17.5, sid + " idle RMS " + rmsDb + " dBFS > -17.5");
            }
            assertTrue(edge <= 0.015F, sid + " start/end click edge=" + edge);
        }

        // 5. Fragment lc2_boss_seraph.json validation (EN/IT parity, 'Lattice', sounds_extra bounds)
        Path fragPath = moduleRoot.resolve("tools/v3_fragments/lc2_boss_seraph.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        assertNoBom(fragPath);
        JsonObject frag = JsonParser.parseString(Files.readString(fragPath, StandardCharsets.UTF_8)).getAsJsonObject();
        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "EN/IT lang keys must match 100%");
        assertTrue(langIt.get("message.latexcraft.v3_seraph_summon_altar.wrong_dimension").getAsString().contains("Lattice"),
                "Italian localization must use 'Lattice'");

        JsonObject soundsExtra = frag.getAsJsonObject("sounds_extra");
        assertEquals(soundIds.size(), soundsExtra.size(), "All 8 sounds must be declared in sounds_extra");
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
                assertTrue(vol >= 0.15 && vol <= 0.86, e.getKey() + " vol out of bounds: " + vol);
                assertTrue(atten >= 8 && atten <= 32, e.getKey() + " attenuation out of bounds: " + atten);
            }
        }

        // 6. MC 26.4 strict loot tables & recipe & item/blockstate JSONs
        Path entityLoot = dataRoot.resolve("loot_table/entities/v3_prismatic_seraph.json");
        assertNoBom(entityLoot);
        String entLootRaw = Files.readString(entityLoot, StandardCharsets.UTF_8);
        assertFalse(entLootRaw.contains("\"functions\""), "MC 26.4 forbids plural 'functions'");
        assertFalse(entLootRaw.contains("\"conditions\""), "MC 26.4 forbids plural 'conditions'");
        JsonObject entLootObj = JsonParser.parseString(entLootRaw).getAsJsonObject();
        assertEquals("latexcraft:entities/v3_prismatic_seraph", entLootObj.get("random_sequence").getAsString());
        assertTrue(entLootRaw.contains("latexcraft:v3_seraph_prism_crown"),
                "Entity loot table must drop guaranteed boss core latexcraft:v3_seraph_prism_crown");

        Path blockLoot = dataRoot.resolve("loot_table/blocks/v3_seraph_summon_altar.json");
        assertNoBom(blockLoot);
        String blkLootRaw = Files.readString(blockLoot, StandardCharsets.UTF_8);
        assertFalse(blkLootRaw.contains("\"functions\"") || blkLootRaw.contains("\"conditions\""));
        assertTrue(blkLootRaw.contains("\"random_sequence\""));

        List<Path> requiredJsons = List.of(
                assetsRoot.resolve("blockstates/v3_seraph_summon_altar.json"),
                assetsRoot.resolve("models/block/v3_seraph_summon_altar.json"),
                assetsRoot.resolve("models/item/v3_seraph_summon_altar.json"),
                assetsRoot.resolve("models/item/v3_seraph_prism_crown.json"),
                assetsRoot.resolve("models/item/v3_prismatic_seraph_spawn_egg.json"),
                assetsRoot.resolve("items/v3_seraph_summon_altar.json"),
                assetsRoot.resolve("items/v3_seraph_prism_crown.json"),
                assetsRoot.resolve("items/v3_prismatic_seraph_spawn_egg.json"),
                dataRoot.resolve("recipe/v3_seraph_summon_altar.json")
        );
        Set<Path> unique = new HashSet<>(requiredJsons);
        assertEquals(requiredJsons.size(), unique.size());
        for (Path jp : requiredJsons) {
            assertTrue(Files.isRegularFile(jp), "Missing JSON: " + jp);
            assertNoBom(jp);
            assertNotNull(JsonParser.parseString(Files.readString(jp, StandardCharsets.UTF_8)));
        }
    }

    private static void verifyNoTransparentLeaksAndBliss(BufferedImage img, String name, boolean checkEmissiveLum) {
        int lit = 0;
        int leaks = 0;
        int maxRgb = 0;
        double maxLum = 0.0;
        for (int y = 0; y < img.getHeight(); y++) {
            for (int x = 0; x < img.getWidth(); x++) {
                int argb = img.getRGB(x, y);
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                if (a == 0) {
                    if (r != 0 || g != 0 || b != 0) {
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
        }
        assertEquals(0, leaks, name + " has transparent RGB leaks");
        assertTrue(lit >= 200, name + " has too few lit pixels: " + lit);
        assertTrue(maxRgb <= 232, name + " exceeds Bliss maxRGB 232: " + maxRgb);
        if (checkEmissiveLum) {
            assertTrue(maxLum <= 210.0, name + " exceeds Bliss maxLum 210: " + maxLum);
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
        assertFalse(
                bytes.length >= 3
                        && (bytes[0] & 0xFF) == 0xEF
                        && (bytes[1] & 0xFF) == 0xBB
                        && (bytes[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + file
        );
    }
}
