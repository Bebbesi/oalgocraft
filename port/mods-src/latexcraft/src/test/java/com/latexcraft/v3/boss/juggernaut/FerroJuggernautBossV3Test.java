package com.latexcraft.v3.boss.juggernaut;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.boss.juggernaut.FerroJuggernautMath.SummonDecision;
import com.latexcraft.v3.boss.juggernaut.client.FerroPolymerJuggernautModel;
import com.latexcraft.v3.boss.juggernaut.client.FerroPolymerJuggernautRenderState;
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
 * Standalone JUnit 5 verification suite for Giant Boss #4: Ferro-Polymer Juggernaut
 * ({@code latexcraft:v3_ferro_juggernaut}).
 */
class FerroJuggernautBossV3Test {

    private static final Pattern FORBIDDEN_ANIM_ALLOC = Pattern.compile(
            "\\bnew\\s+[A-Z]|\\.stream\\s*\\(|\\bList\\.of\\s*\\(|\\bString\\.format\\s*\\(|\\bIdentifier\\."
    );
    private static final Pattern PLAYSOUND_VOL_LITERAL = Pattern.compile(
            "playCalibratedSound\\s*\\([^,]+,[^,]+,\\s*(\\d+\\.\\d+)[fF]"
    );

    private static Path moduleRoot;
    private static Path assetsRoot;
    private static Path dataRoot;

    @BeforeAll
    static void locateModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        while (cur != null && !(Files.isRegularFile(cur.resolve("build.gradle"))
                && Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft")))) {
            cur = cur.getParent();
        }
        assertNotNull(cur, "Could not locate latexcraft module root containing build.gradle");
        moduleRoot = cur;
        assetsRoot = moduleRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = moduleRoot.resolve("src/main/resources/data/latexcraft");
    }

    @Test
    void combatStatsThreePhasesAllFiveAbilitiesShieldMitigationAndAltarGuardsPassWithNaNSafety() {
        assertEquals("v3_ferro_juggernaut", FerroJuggernautMath.ENTITY_ID);
        assertEquals("v3_juggernaut_reactor_core", FerroJuggernautMath.CORE_DROP_ID);
        assertEquals("v3_juggernaut_summon_altar", FerroJuggernautMath.SUMMON_ALTAR_ID);
        assertEquals(1_020.0, FerroJuggernautMath.MAX_HEALTH, 1.0E-6);
        assertEquals(22.0, FerroJuggernautMath.ARMOR, 1.0E-6);
        assertEquals(0.95, FerroJuggernautMath.KNOCKBACK_RESISTANCE, 1.0E-6);
        assertEquals(3.2F, FerroJuggernautMath.HITBOX_WIDTH, 1.0E-6F);
        assertEquals(5.5F, FerroJuggernautMath.HITBOX_HEIGHT, 1.0E-6F);

        // 3-Phase thresholds (>65% P1, <=65% P2, <=30% P3)
        assertEquals(1, FerroJuggernautMath.computePhase(1.00F));
        assertEquals(1, FerroJuggernautMath.computePhase(0.66F));
        assertEquals(2, FerroJuggernautMath.computePhase(0.65F));
        assertEquals(2, FerroJuggernautMath.computePhase(0.31F));
        assertEquals(3, FerroJuggernautMath.computePhase(0.30F));
        assertEquals(3, FerroJuggernautMath.computePhase(0.05F));
        assertEquals(1, FerroJuggernautMath.computePhase(Float.NaN));

        // Phase 1A: Hydraulic Seismic Stomp expanding shockwave rings & jump dodge scaling
        double r0 = FerroJuggernautMath.computeStompRingRadius(0);
        double r3 = FerroJuggernautMath.computeStompRingRadius(3);
        assertTrue(r3 > r0 && r3 == FerroJuggernautMath.STOMP_MAX_RADIUS);
        assertTrue(FerroJuggernautMath.isInShockwaveRing(7.0, 7.0, 2.1));
        assertFalse(FerroJuggernautMath.isInShockwaveRing(12.5, 7.0, 2.1));
        assertFalse(FerroJuggernautMath.isInShockwaveRing(Double.NaN, 7.0, 2.1));
        float groundedStomp = FerroJuggernautMath.computeStompDamage(2, 2, 0.0);
        float jumpedStomp = FerroJuggernautMath.computeStompDamage(2, 2, 2.0);
        assertTrue(groundedStomp > jumpedStomp && jumpedStomp >= 4.0F);

        // Phase 1B: Pilebunker Charge forward impact envelope & overdrive acceleration
        assertTrue(FerroJuggernautMath.computeChargeSpeed(3) > FerroJuggernautMath.computeChargeSpeed(1));
        assertTrue(FerroJuggernautMath.computeChargeDamage(3) > FerroJuggernautMath.computeChargeDamage(1));
        assertTrue(FerroJuggernautMath.isInPilebunkerHitbox(0.0, 1.0, 3.5, 0.0, 1.0));
        assertFalse(FerroJuggernautMath.isInPilebunkerHitbox(0.0, 1.0, -3.5, 0.0, 1.0));
        assertFalse(FerroJuggernautMath.isInPilebunkerHitbox(4.5, 1.0, 2.0, 0.0, 1.0));
        assertFalse(FerroJuggernautMath.isInPilebunkerHitbox(Double.NaN, 1.0, 2.0, 0.0, 1.0));

        // Phase 2A: Twin Pressurized Latex Cannon Volley radial splash
        float cannonDirect = FerroJuggernautMath.computeCannonSplashDamage(0.2, 2);
        float cannonOuter = FerroJuggernautMath.computeCannonSplashDamage(3.0, 2);
        assertTrue(cannonDirect > cannonOuter && cannonOuter >= FerroJuggernautMath.CANNON_MIN_DAMAGE);
        assertTrue(FerroJuggernautMath.computeCannonSplashDamage(0.5, 3)
                > FerroJuggernautMath.computeCannonSplashDamage(0.5, 2));
        assertEquals(0.0F, FerroJuggernautMath.computeCannonSplashDamage(4.5, 2));
        assertEquals(0.0F, FerroJuggernautMath.computeCannonSplashDamage(Double.NaN, 2));

        // Phase 2B: Industrial Shielding Stance 65% reduction + bypasses-invulnerability pass-through
        assertEquals(7.0F, FerroJuggernautMath.computeShieldedDamage(20.0F, true, false), 1.0E-5F);
        assertEquals(20.0F, FerroJuggernautMath.computeShieldedDamage(20.0F, true, true), 1.0E-5F);
        assertEquals(20.0F, FerroJuggernautMath.computeShieldedDamage(20.0F, false, false), 1.0E-5F);
        assertEquals(0.0F, FerroJuggernautMath.computeShieldedDamage(Float.NaN, true, false), 1.0E-5F);

        // Phase 3: Reactor Overdrive Steam-Vent Fury 6-jet radial check & damage
        assertTrue(FerroJuggernautMath.isInSteamVentJet(8.0, 0.0, 0.0, 6, 11.5));
        assertFalse(FerroJuggernautMath.isInSteamVentJet(7.0, 4.0, 0.0, 6, 11.5)); // between 0 and pi/3 (~0.52 rad)
        assertTrue(FerroJuggernautMath.isInSteamVentJet(2.0, 1.0, 0.0, 6, 11.5));  // core blast zone
        assertFalse(FerroJuggernautMath.isInSteamVentJet(14.0, 0.0, 0.0, 6, 11.5));
        assertTrue(FerroJuggernautMath.computeOverdriveVentDamage(1.0)
                > FerroJuggernautMath.computeOverdriveVentDamage(10.0));
        assertEquals(0.0F, FerroJuggernautMath.computeOverdriveVentDamage(12.5));

        // Summon console pure-Java decision guards (zero Minecraft bootstrap required)
        assertEquals(SummonDecision.BLOCKED_PEACEFUL,
                FerroJuggernautMath.evaluateSummonAttempt(true, false, false, -1L, 100L));
        assertEquals(SummonDecision.BLOCKED_IN_FLIGHT,
                FerroJuggernautMath.evaluateSummonAttempt(false, true, false, -1L, 100L));
        assertEquals(SummonDecision.BLOCKED_ACTIVE_BOSS,
                FerroJuggernautMath.evaluateSummonAttempt(false, false, true, -1L, 100L));
        assertEquals(SummonDecision.BLOCKED_COOLDOWN,
                FerroJuggernautMath.evaluateSummonAttempt(false, false, false, 100L, 600L));
        assertEquals(SummonDecision.ALLOW,
                FerroJuggernautMath.evaluateSummonAttempt(false, false, false, 100L, 1_300L));
        assertEquals(35L, FerroJuggernautMath.computeRemainingCooldownSeconds(100L, 600L));
        assertEquals(0L, FerroJuggernautMath.computeRemainingCooldownSeconds(100L, 1_300L));
    }

    @Test
    void modelBakes35ArticulatedBonesAndAnimatesPistonsTurbinesCannonsShuttersAndPilebunkers() {
        assertEquals("latexcraft:v3_ferro_juggernaut", FerroPolymerJuggernautModel.LAYER_LOCATION.model().toString());
        assertEquals("main", FerroPolymerJuggernautModel.LAYER_LOCATION.layer());
        assertEquals(35, FerroPolymerJuggernautModel.ARTICULATED_BONE_COUNT);

        ModelPart root = FerroPolymerJuggernautModel.createBodyLayer().bakeRoot();
        assertNotNull(root);
        assertEquals(FerroPolymerJuggernautModel.ARTICULATED_BONE_COUNT, root.getAllParts().size() - 1,
                "Expected exact 35 articulated mech bones (excluding synthetic root)");

        FerroPolymerJuggernautModel model = new FerroPolymerJuggernautModel(root);
        FerroPolymerJuggernautRenderState state = new FerroPolymerJuggernautRenderState();

        float minPistonY = Float.POSITIVE_INFINITY, maxPistonY = Float.NEGATIVE_INFINITY;
        float minShutterY = Float.POSITIVE_INFINITY, maxShutterY = Float.NEGATIVE_INFINITY;
        float minCannonZ = Float.POSITIVE_INFINITY, maxCannonZ = Float.NEGATIVE_INFINITY;
        float minPilebunkerZ = Float.POSITIVE_INFINITY, maxPilebunkerZ = Float.NEGATIVE_INFINITY;
        float maxRotorSpin = 0.0F;
        float minArmX = Float.POSITIVE_INFINITY, maxArmX = Float.NEGATIVE_INFINITY;

        for (int tick = 0; tick < 240; tick++) {
            state.ageInTicks = tick + 0.25F;
            state.walkAnimationPos = tick * 0.40F;
            state.walkAnimationSpeed = (tick % 60 < 35) ? 0.90F : 0.15F;
            state.bossPhase = (tick < 80) ? 1 : (tick < 160 ? 2 : 3);
            state.shieldingStance = (tick >= 100 && tick < 130);
            state.pilebunkerCharging = (tick >= 40 && tick < 62);
            state.overdriveVenting = (tick >= 175 && tick < 210);
            state.windupProgress = (tick >= 15 && tick < 30) ? (tick - 15) / 15.0F : 0.0F;
            state.stompProgress = (tick >= 30 && tick < 54) ? (tick - 30) / 24.0F : 0.0F;
            state.chargeProgress = (tick >= 40 && tick < 66) ? (tick - 40) / 26.0F : 0.0F;
            state.cannonProgress = (tick >= 82 && tick < 106) ? (tick - 82) / 24.0F : 0.0F;
            state.overdriveProgress = (tick >= 175 && tick < 211) ? (tick - 175) / 36.0F : 0.0F;
            state.phaseRoarProgress = (tick >= 160 && tick < 194) ? (tick - 160) / 34.0F : 0.0F;
            state.yRot = (float) Math.sin(tick * 0.08) * 35.0F;
            state.xRot = (float) Math.cos(tick * 0.06) * 15.0F;
            state.deathTime = (tick >= 220) ? (tick - 220) : 0.0F;

            model.setupAnim(state);
            assertAllPartsFinite(root, "juggernaut tick=" + tick);

            if (tick < 220) {
                minPistonY = Math.min(minPistonY, model.getPistonDorsalLeft().y);
                maxPistonY = Math.max(maxPistonY, model.getPistonDorsalLeft().y);
                minShutterY = Math.min(minShutterY, model.getReactorShutterTop().y);
                maxShutterY = Math.max(maxShutterY, model.getReactorShutterTop().y);
                minCannonZ = Math.min(minCannonZ, model.getCannonLeft().z);
                maxCannonZ = Math.max(maxCannonZ, model.getCannonLeft().z);
                minPilebunkerZ = Math.min(minPilebunkerZ, model.getPilebunkerLeft().z);
                maxPilebunkerZ = Math.max(maxPilebunkerZ, model.getPilebunkerLeft().z);
                maxRotorSpin = Math.max(maxRotorSpin, Math.abs(model.getTurbineLeftRotor().zRot));
                minArmX = Math.min(minArmX, model.getArmLeftUpper().xRot);
                maxArmX = Math.max(maxArmX, model.getArmLeftUpper().xRot);
            }
        }

        assertTrue((maxPistonY - minPistonY) > 3.0F, "Dorsal hydraulic pistons must pump dynamically");
        assertTrue((maxShutterY - minShutterY) > 3.5F, "Reactor shutters must close in shield & open in overdrive");
        assertTrue((maxCannonZ - minCannonZ) > 2.5F, "Twin pressurized cannons must recoil on volley fire");
        assertTrue((maxPilebunkerZ - minPilebunkerZ) > 3.5F, "Pilebunker rams must thrust forward during charge");
        assertTrue(maxRotorSpin > 20.0F, "Shoulder steam turbine rotors must spin continuously");
        assertTrue((maxArmX - minArmX) > 1.8F, "Armored arms must animate stomp, charge & shielding stance");

        // NaN / Infinity safety
        state.ageInTicks = Float.NaN;
        state.walkAnimationSpeed = Float.POSITIVE_INFINITY;
        state.windupProgress = Float.NaN;
        state.stompProgress = Float.NEGATIVE_INFINITY;
        state.chargeProgress = Float.NaN;
        state.cannonProgress = Float.POSITIVE_INFINITY;
        state.overdriveProgress = Float.NaN;
        state.phaseRoarProgress = Float.NaN;
        state.yRot = Float.NaN;
        state.xRot = Float.NaN;
        state.deathTime = Float.NaN;
        model.setupAnim(state);
        assertAllPartsFinite(root, "juggernaut NaN resilience");
    }

    @Test
    void sideSafetyAudioThrottleArenaUnsealZeroWildSpawnsAndZeroGcInvariantsHold() throws Exception {
        Constructor<?> ctor = FerroPolymerJuggernautEntity.class.getConstructor(EntityType.class, Level.class);
        assertTrue(Modifier.isPublic(ctor.getModifiers()));
        Method createAttrs = FerroPolymerJuggernautEntity.class.getMethod("createAttributes");
        assertTrue(Modifier.isPublic(createAttrs.getModifiers()) && Modifier.isStatic(createAttrs.getModifiers()));
        assertEquals(AttributeSupplier.Builder.class, createAttrs.getReturnType());

        Path pkgDir = moduleRoot.resolve("src/main/java/com/latexcraft/v3/boss/juggernaut");
        try (Stream<Path> walk = Files.list(pkgDir)) {
            for (Path javaFile : walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java")).toList()) {
                assertNoBom(javaFile);
                String src = Files.readString(javaFile, StandardCharsets.UTF_8);
                assertFalse(src.contains("net.minecraft.client."),
                        "Common boss file must not reference net.minecraft.client: " + javaFile.getFileName());
                assertFalse(src.contains("com.mojang.blaze3d."),
                        "Common boss file must not reference Blaze3D: " + javaFile.getFileName());
                assertFalse(src.contains(".boss.juggernaut.client."),
                        "Common boss file must not import client subpackage: " + javaFile.getFileName());
            }
        }

        // Entity invariants
        String entitySrc = Files.readString(pkgDir.resolve("FerroPolymerJuggernautEntity.java"), StandardCharsets.UTF_8);
        assertFalse(entitySrc.contains("SoundEvents."), "Boss must use bespoke v3_juggernaut_* SFX only");
        assertFalse(entitySrc.contains("new Vec3("), "Zero Vec3 allocations in hot paths");
        assertTrue(entitySrc.contains("ArenaSealedTrimBlock.unsealArenaBox("), "Must unseal Titan Foundry arena on defeat");
        assertTrue(entitySrc.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"), "Must enforce spatial ambient throttle");
        assertTrue(entitySrc.contains("LatexSoundThrottle.clampBossVolume("), "Must clamp boss playSound volume");
        assertTrue(entitySrc.contains("clearBossBar()"));
        assertTrue(entitySrc.contains("public void startSeenByPlayer(ServerPlayer"));
        assertTrue(entitySrc.contains("public void stopSeenByPlayer(ServerPlayer"));
        assertTrue(entitySrc.contains("public void die(DamageSource"));
        assertTrue(entitySrc.contains("public void remove(Entity.RemovalReason"));

        Matcher itvM = Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;").matcher(entitySrc);
        assertTrue(itvM.find() && Integer.parseInt(itvM.group(1)) >= 260,
                "getAmbientSoundInterval() must be >= 260 ticks");
        Matcher volM = Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]\\s*;").matcher(entitySrc);
        assertTrue(volM.find() && Float.parseFloat(volM.group(1)) <= 0.85F,
                "getSoundVolume() must be <= 0.85F");

        Matcher playVolM = PLAYSOUND_VOL_LITERAL.matcher(entitySrc);
        int playCalls = 0;
        while (playVolM.find()) {
            playCalls++;
            float v = Float.parseFloat(playVolM.group(1));
            assertTrue(v <= 1.15F, "Boss playSound volume must be <= 1.15F, found " + v);
        }
        assertTrue(playCalls >= 8, "Expected calibrated playCalibratedSound calls, found " + playCalls);

        // Zero natural biome spawns in ModBossJuggernautV3
        String regSrc = Files.readString(pkgDir.resolve("ModBossJuggernautV3.java"), StandardCharsets.UTF_8);
        assertFalse(regSrc.contains("RegisterSpawnPlacementsEvent"),
                "Giant Boss #4 must NEVER register natural wild spawn placements");

        // Cached emissive RenderType & zero-alloc setupAnim
        String layerSrc = Files.readString(
                pkgDir.resolve("client/FerroPolymerJuggernautEmissiveLayer.java"), StandardCharsets.UTF_8);
        int rtIdx = layerSrc.indexOf("public RenderType renderType()");
        assertTrue(rtIdx > 0 && !layerSrc.substring(rtIdx).contains("RenderTypes.eyes("));

        String modelSrc = Files.readString(
                pkgDir.resolve("client/FerroPolymerJuggernautModel.java"), StandardCharsets.UTF_8);
        int animIdx = modelSrc.indexOf("public void setupAnim(");
        int endIdx = modelSrc.indexOf("public ModelPart ", animIdx);
        assertFalse(FORBIDDEN_ANIM_ALLOC.matcher(modelSrc.substring(animIdx, endIdx)).find(),
                "setupAnim must perform zero per-frame heap allocations");
    }

    @Test
    void textures128x128EmissiveBlissCapsLabPbrConsoleMapsAndCoreIconAreZeroDefect() throws IOException {
        Path entityDir = assetsRoot.resolve("textures/entity/v3");
        for (String suf : List.of(".png", "_emissive.png")) {
            Path p = entityDir.resolve("v3_ferro_juggernaut" + suf);
            assertTrue(Files.isRegularFile(p), "Missing entity texture: " + p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img);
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
                        if ((argb & 0x00FFFFFF) != 0) leaks++;
                    } else {
                        lit++;
                        maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                        double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                        if (lum > maxLum) maxLum = lum;
                    }
                }
            }
            assertEquals(0, leaks, "Transparent RGB leaks in " + p.getFileName());
            if (suf.equals(".png")) {
                assertTrue(lit >= 8000, "Expected rich 128x128 boss texture, got lit=" + lit);
            } else {
                assertTrue(lit >= 380, "Expected rich emissive vents/reactor layer, got lit=" + lit);
                assertTrue(maxRgb <= 232, "Emissive maxRGB > 232: " + maxRgb);
                assertTrue(maxLum <= 210.0, "Emissive maxLum > 210.0: " + maxLum);
            }
        }

        // Boss core drop icon 32x32 with zero leaks
        Path iconPath = assetsRoot.resolve("textures/item/v3_juggernaut_reactor_core.png");
        assertTrue(Files.isRegularFile(iconPath));
        BufferedImage icon = ImageIO.read(iconPath.toFile());
        assertEquals(32, icon.getWidth());
        assertEquals(32, icon.getHeight());
        for (int y = 0; y < 32; y++) {
            for (int x = 0; x < 32; x++) {
                int argb = icon.getRGB(x, y);
                if (((argb >>> 24) & 0xFF) == 0) {
                    assertEquals(0, argb & 0x00FFFFFF, "Transparent RGB leak in reactor core icon");
                }
            }
        }

        // Summon console 3 block texture triplets (diffuse + _n.png + _s.png)
        Path blockDir = assetsRoot.resolve("textures/block");
        for (String stem : List.of(
                "v3_juggernaut_summon_altar_base",
                "v3_juggernaut_summon_altar_top",
                "v3_juggernaut_summon_altar_reactor")) {
            BufferedImage diff = ImageIO.read(blockDir.resolve(stem + ".png").toFile());
            BufferedImage norm = ImageIO.read(blockDir.resolve(stem + "_n.png").toFile());
            BufferedImage spec = ImageIO.read(blockDir.resolve(stem + "_s.png").toFile());
            assertNotNull(diff, "Missing diffuse " + stem);
            assertNotNull(norm, "Missing _n " + stem);
            assertNotNull(spec, "Missing _s " + stem);
            assertEquals(32, diff.getWidth());
            assertEquals(32, norm.getWidth());
            assertEquals(32, spec.getWidth());
            for (int y = 0; y < 32; y++) {
                for (int x = 0; x < 32; x++) {
                    int nArgb = norm.getRGB(x, y);
                    int nB = nArgb & 0xFF;
                    int nA = (nArgb >>> 24) & 0xFF;
                    assertTrue(nB >= 128 && nA >= 1, "Invalid LabPBR _n pixel on " + stem);
                    int sArgb = spec.getRGB(x, y);
                    int sG = (sArgb >>> 8) & 0xFF;
                    int sA = (sArgb >>> 24) & 0xFF;
                    assertTrue(sA >= 1 && sG < 255, "Invalid LabPBR _s pixel on " + stem);
                }
            }
        }
    }

    @Test
    void allEightBossOggAudioFilesMeet441kHzMonoPeakRmsAndZeroClickBounds() throws IOException {
        Path soundsDir = assetsRoot.resolve("sounds");
        for (String id : JuggernautBossIds.ALL_SOUND_IDS) {
            Path ogg = soundsDir.resolve(id + ".ogg");
            assertTrue(Files.isRegularFile(ogg), "Missing OGG: " + ogg);

            float[] maxPeak = {0.0F};
            int[] clips = {0};
            double[] sumSq = {0.0};
            long[] count = {0L};
            float[] first = {0.0F};
            float[] last = {0.0F};

            try (InputStream in = Files.newInputStream(ogg);
                 JOrbisAudioStream stream = new JOrbisAudioStream(in)) {
                AudioFormat fmt = stream.getFormat();
                assertEquals(44100.0F, fmt.getSampleRate(), 1.0F, id + " must be 44.1kHz");
                assertEquals(1, fmt.getChannels(), id + " must be mono");
                FloatConsumer consumer = sample -> {
                    if (count[0] == 0L) first[0] = sample;
                    last[0] = sample;
                    count[0]++;
                    float abs = Math.abs(sample);
                    if (abs > maxPeak[0]) maxPeak[0] = abs;
                    if (abs >= 0.985F) clips[0]++;
                    sumSq[0] += (double) sample * sample;
                };
                while (stream.readChunk(consumer)) {
                    // Decode complete Vorbis stream
                }
            }

            assertTrue(count[0] >= 4410L, id + " too short");
            double peakDb = 20.0 * Math.log10(Math.max(1.0E-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1.0E-9, Math.sqrt(sumSq[0] / count[0])));
            float edge = Math.max(Math.abs(first[0]), Math.abs(last[0]));
            float seam = Math.abs(last[0] - first[0]);

            assertEquals(0, clips[0], id + " clipping samples detected");
            assertTrue(peakDb <= -1.50 && peakDb >= -38.0, id + " peak out of bounds: " + peakDb);
            assertTrue(rmsDb <= -14.50, id + " RMS > -14.50 dBFS: " + rmsDb);
            if (id.endsWith("_idle")) {
                assertTrue(rmsDb <= -17.50, id + " idle RMS > -17.50 dBFS: " + rmsDb);
            }
            assertTrue(edge <= 0.015F && seam <= 0.015F, id + " click detected edge=" + edge + " seam=" + seam);
        }
    }

    @Test
    void lootTablesAssetsAndFragmentEnItLatticeParityAndSoundCalibrationAreStrictMc264() throws IOException {
        // 1. Entity & Block MC 26.4 strict loot tables
        Path entityLoot = dataRoot.resolve("loot_table/entities/v3_ferro_juggernaut.json");
        Path blockLoot = dataRoot.resolve("loot_table/blocks/v3_juggernaut_summon_altar.json");
        for (Path lt : List.of(entityLoot, blockLoot)) {
            assertNoBom(lt);
            String raw = Files.readString(lt, StandardCharsets.UTF_8);
            assertFalse(raw.contains("\"functions\""), "Legacy plural 'functions' forbidden in " + lt);
            assertFalse(raw.contains("\"conditions\""), "Legacy plural 'conditions' forbidden in " + lt);
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertTrue(obj.has("random_sequence") && !obj.get("random_sequence").getAsString().isBlank());
        }
        String entityLootRaw = Files.readString(entityLoot, StandardCharsets.UTF_8);
        assertTrue(entityLootRaw.contains("\"latexcraft:v3_juggernaut_reactor_core\""),
                "Boss loot table must drop latexcraft:v3_juggernaut_reactor_core");

        // 2. Blockstate, block/item models, and MC 26.4 client item definitions
        for (String rel : List.of(
                "blockstates/v3_juggernaut_summon_altar.json",
                "models/block/v3_juggernaut_summon_altar.json",
                "models/item/v3_juggernaut_summon_altar.json",
                "models/item/v3_juggernaut_reactor_core.json",
                "models/item/v3_ferro_juggernaut_spawn_egg.json",
                "items/v3_juggernaut_summon_altar.json",
                "items/v3_juggernaut_reactor_core.json",
                "items/v3_ferro_juggernaut_spawn_egg.json")) {
            Path p = assetsRoot.resolve(rel);
            assertTrue(Files.isRegularFile(p), "Missing asset JSON: " + rel);
            assertNoBom(p);
            JsonParser.parseString(Files.readString(p, StandardCharsets.UTF_8));
        }

        // 3. Fragment tools/v3_fragments/lc2_boss_juggernaut.json
        Path fragPath = moduleRoot.resolve("tools/v3_fragments/lc2_boss_juggernaut.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        assertNoBom(fragPath);
        JsonObject frag = JsonParser.parseString(Files.readString(fragPath, StandardCharsets.UTF_8)).getAsJsonObject();
        assertFalse(frag.has("biome_entries"), "Boss fragment must NEVER add biome spawn entries");

        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "100% lang_en <-> lang_it key parity required");
        boolean italianUsesLattice = false;
        for (String key : langEn.keySet()) {
            String en = langEn.get(key).getAsString();
            String it = langIt.get(key).getAsString();
            assertNotEquals(en, it, "Zero untranslated en==it strings allowed (key=" + key + ")");
            assertFalse(it.contains("Latex"), "Italian localization must use 'Lattice', not 'Latex' (key=" + key + ")");
            if (it.contains("Lattice")) {
                italianUsesLattice = true;
            }
        }
        assertTrue(italianUsesLattice, "Italian localization must use 'Lattice'");

        // 4. sounds_extra calibration (vol <= 0.86, idle <= 0.65, atten <= 32, exact subtitle key)
        JsonObject soundsExtra = frag.getAsJsonObject("sounds_extra");
        assertEquals(Set.copyOf(JuggernautBossIds.ALL_SOUND_IDS), soundsExtra.keySet());
        for (Map.Entry<String, JsonElement> e : soundsExtra.entrySet()) {
            String ev = e.getKey();
            JsonObject spec = e.getValue().getAsJsonObject();
            String expectedSub = "subtitles.latexcraft." + ev;
            assertEquals(expectedSub, spec.get("subtitle").getAsString());
            assertTrue(langEn.has(expectedSub) && langIt.has(expectedSub));
            JsonArray arr = spec.getAsJsonArray("sounds");
            assertFalse(arr.isEmpty());
            for (JsonElement sEl : arr) {
                JsonObject sObj = sEl.getAsJsonObject();
                double vol = sObj.get("volume").getAsDouble();
                int atten = sObj.get("attenuation_distance").getAsInt();
                assertTrue(vol >= 0.15 && vol <= 0.86, ev + " volume > 0.86: " + vol);
                if (ev.endsWith("_idle")) {
                    assertTrue(vol <= 0.65, ev + " idle volume > 0.65: " + vol);
                }
                assertTrue(atten >= 8 && atten <= 32, ev + " attenuation > 32: " + atten);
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
