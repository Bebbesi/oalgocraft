package com.latexcraft.v3.boss.goomother;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.boss.goomother.client.PrimordialGooMotherEmissiveLayer;
import com.latexcraft.v3.boss.goomother.client.PrimordialGooMotherModel;
import com.latexcraft.v3.boss.goomother.client.PrimordialGooMotherRenderState;
import it.unimi.dsi.fastutil.floats.FloatConsumer;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.io.InputStream;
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
import net.minecraft.core.BlockPos;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for Giant Boss #6 — <b>The Primordial Goo-Mother Hive</b>
 * ({@code latexcraft:v3_primordial_goomother}):
 * <ul>
 *   <li>1,080 HP / 16 armor stats, 3-phase transitions (&lt;=65%, &lt;=30%), 10-tendril eruption,
 *       gravity pull, brood minion cap, and arena unseal bounds.</li>
 *   <li>Brood Nexus summon altar guards (Peaceful, active boss, cooldown, bare-handed first wake
 *       vs. catalyst replay).</li>
 *   <li>47-bone {@link PrimordialGooMotherModel} baking, multi-jaw + 10-tendril animation, and
 *       pulsing magenta-cyan emissive layer math.</li>
 *   <li>Zero transparent RGB leaks, Bliss anti-bloom caps, and LabPBR 1.3 `_n`/`_s` compliance.</li>
 *   <li>44.1 kHz mono OGG Vorbis audio bounds (peak &lt;= -1.5 dBFS, RMS &lt;= -14.5 dBFS,
 *       idle RMS &lt;= -17.5 dBFS, 0 clicks) and {@code LatexSoundThrottle} guards.</li>
 *   <li>Strict dedicated-server side safety, MC 26.4 loot tables, zero natural biome spawns,
 *       and EN/IT ('Lattice') fragment parity.</li>
 * </ul>
 */
class GooMotherBossV3Test {

    private static final Pattern HIGH_PLAYSOUND_VOL =
            Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(\\d+\\.\\d+)[fF]");
    private static final Pattern PLACEHOLDER_RE =
            Pattern.compile("%(?:(\\d+)\\$)?[-#+ 0,(]*\\d*(?:\\.\\d+)?[a-zA-Z%]");

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path javaBossRoot;

    @BeforeAll
    static void locateProjectRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cur != null; i++) {
            if (Files.isRegularFile(cur.resolve("build.gradle"))
                    && Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
                modRoot = cur;
                break;
            }
            cur = cur.getParent();
        }
        assertNotNull(modRoot, "Could not locate latexcraft module root");
        assetsRoot = modRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");
        javaBossRoot = modRoot.resolve("src/main/java/com/latexcraft/v3/boss/goomother");
    }

    @Test
    void combatStatsAndThreePhaseThresholdsMatchSpecification() {
        assertEquals(1_080.0, GooMotherPhaseMath.MAX_HEALTH, 1e-6);
        assertEquals(16.0, GooMotherPhaseMath.ARMOR, 1e-6);
        assertEquals(4.6F, GooMotherPhaseMath.HITBOX_WIDTH, 1e-6F);
        assertEquals(5.8F, GooMotherPhaseMath.HITBOX_HEIGHT, 1e-6F);
        assertEquals(10, GooMotherPhaseMath.TENDRIL_COUNT);

        // Exact 3-phase thresholds: >65% -> P1, <=65% -> P2, <=30% -> P3
        assertEquals(1, GooMotherPhaseMath.computePhaseForHealth(1080.0F, 1080.0F));
        assertEquals(1, GooMotherPhaseMath.computePhaseForHealth(703.0F, 1080.0F));
        assertEquals(2, GooMotherPhaseMath.computePhaseForHealth(702.0F, 1080.0F)); // exact 65.0%
        assertEquals(2, GooMotherPhaseMath.computePhaseForHealth(325.0F, 1080.0F));
        assertEquals(3, GooMotherPhaseMath.computePhaseForHealth(324.0F, 1080.0F)); // exact 30.0%
        assertEquals(3, GooMotherPhaseMath.computePhaseForHealth(1.0F, 1080.0F));
        assertEquals(0.0F, GooMotherPhaseMath.computeHealthFraction(Float.NaN, 1080.0F), 1e-6F);

        // 10 evenly spaced floor eruption spokes
        for (int i = 0; i < 10; i++) {
            double[] p = GooMotherPhaseMath.computeTendrilEruptionPoint(100.0, -50.0, i, 8.0, 0.0);
            double dist = Math.hypot(p[0] - 100.0, p[1] + 50.0);
            assertEquals(8.0, dist, 1e-5, "Tendril spoke " + i + " must lie on eruption ring");
        }

        // Radial falloff & gravity pull physics
        assertTrue(GooMotherPhaseMath.computeRadialFalloffDamage(20.0F, 0.0, 11.5, 0.42) > 19.9F);
        assertEquals(0.0F, GooMotherPhaseMath.computeRadialFalloffDamage(20.0F, 11.5, 11.5, 0.42), 1e-6F);
        double normalPull = GooMotherPhaseMath.computeGravityPullStrength(10.0, 2.8, 18.0, false);
        double rampagePull = GooMotherPhaseMath.computeGravityPullStrength(10.0, 2.8, 18.0, true);
        assertTrue(normalPull > 0.05 && rampagePull > normalPull);
        assertEquals(0.0, GooMotherPhaseMath.computeGravityPullStrength(2.0, 2.8, 18.0, false), 1e-6);

        // Brood pod minion cap (<= 6)
        assertEquals(3, GooMotherPhaseMath.computeBroodPodCount(2, 0));
        assertEquals(4, GooMotherPhaseMath.computeBroodPodCount(3, 0));
        assertEquals(2, GooMotherPhaseMath.computeBroodPodCount(3, 4));
        assertEquals(0, GooMotherPhaseMath.computeBroodPodCount(3, 6));

        // Deep Cavern Brood Nexus arena unseal box (89x57x89 around altar)
        BlockPos altar = new BlockPos(100, -24, -200);
        BlockPos min = GooMotherPhaseMath.computeArenaUnsealMin(altar);
        BlockPos max = GooMotherPhaseMath.computeArenaUnsealMax(altar);
        assertEquals(new BlockPos(56, -40, -244), min);
        assertEquals(new BlockPos(144, 16, -156), max);
    }

    @Test
    void summonAltarDecisionGuardsAndCooldownMath() {
        assertEquals(
                GooMotherPhaseMath.SummonDecision.BLOCKED_PEACEFUL,
                GooMotherPhaseMath.evaluateAltarSummon(true, false, false, false, true, -1L, 1000L)
        );
        assertEquals(
                GooMotherPhaseMath.SummonDecision.BLOCKED_IN_FLIGHT,
                GooMotherPhaseMath.evaluateAltarSummon(false, true, false, false, true, -1L, 1000L)
        );
        assertEquals(
                GooMotherPhaseMath.SummonDecision.BLOCKED_ACTIVE_BOSS,
                GooMotherPhaseMath.evaluateAltarSummon(false, false, true, false, true, -1L, 1000L)
        );
        assertEquals(
                GooMotherPhaseMath.SummonDecision.BLOCKED_COOLDOWN,
                GooMotherPhaseMath.evaluateAltarSummon(false, false, false, false, true, 500L, 1200L)
        );
        // First awakening in dungeon works bare-handed
        assertEquals(
                GooMotherPhaseMath.SummonDecision.ALLOW,
                GooMotherPhaseMath.evaluateAltarSummon(false, false, false, false, false, -1L, 1000L)
        );
        // Replay requires catalyst
        assertEquals(
                GooMotherPhaseMath.SummonDecision.BLOCKED_NEEDS_CATALYST,
                GooMotherPhaseMath.evaluateAltarSummon(false, false, false, true, false, 0L, 2000L)
        );
        assertEquals(
                GooMotherPhaseMath.SummonDecision.ALLOW,
                GooMotherPhaseMath.evaluateAltarSummon(false, false, false, true, true, 0L, 2000L)
        );
        assertEquals(35L, GooMotherPhaseMath.computeRemainingCooldownSeconds(500L, 1000L));
        assertEquals(0L, GooMotherPhaseMath.computeRemainingCooldownSeconds(500L, 1700L));
    }

    @Test
    void entityModelLayerDefinitionBakesAllPartsAndAnimatesAcrossAllThreePhases() {
        ModelPart bakedRoot = PrimordialGooMotherModel.createBodyLayer().bakeRoot();
        PrimordialGooMotherModel model = new PrimordialGooMotherModel(bakedRoot);

        // Verify full bone hierarchy: carapace + 6 brood sacs + 4-jaw maw + 10x3 articulated tendrils
        ModelPart rootGroup = bakedRoot.getChild("root");
        ModelPart base = rootGroup.getChild("carapace_base");
        ModelPart dome = base.getChild("carapace_dome");
        ModelPart upper = dome.getChild("carapace_upper_dome");
        assertNotNull(upper.getChild("brood_crown"));

        ModelPart maw = dome.getChild("maw_collar");
        assertNotNull(maw.getChild("maw_gullet"));
        ModelPart jawTop = maw.getChild("maw_jaw_top");
        ModelPart jawBottom = maw.getChild("maw_jaw_bottom");
        assertNotNull(maw.getChild("maw_jaw_left"));
        assertNotNull(maw.getChild("maw_jaw_right"));

        for (int i = 0; i < PrimordialGooMotherModel.BROOD_SAC_COUNT; i++) {
            assertNotNull(dome.getChild("brood_sac_" + i), "Missing brood_sac_" + i);
        }
        for (int i = 0; i < PrimordialGooMotherModel.LOWER_TENDRIL_COUNT; i++) {
            ModelPart tb = base.getChild("tendril_" + i + "_base");
            ModelPart tm = tb.getChild("tendril_" + i + "_mid");
            assertNotNull(tm.getChild("tendril_" + i + "_tip"));
        }
        for (int k = 0; k < PrimordialGooMotherModel.UPPER_TENDRIL_COUNT; k++) {
            int idx = PrimordialGooMotherModel.LOWER_TENDRIL_COUNT + k;
            ModelPart tb = upper.getChild("tendril_" + idx + "_base");
            ModelPart tm = tb.getChild("tendril_" + idx + "_mid");
            assertNotNull(tm.getChild("tendril_" + idx + "_tip"));
        }

        // Phase 1 idle animation
        PrimordialGooMotherRenderState idleState = new PrimordialGooMotherRenderState();
        idleState.ageInTicks = 40.0F;
        idleState.phaseIndex = 1;
        model.setupAnim(idleState);
        float idleTopJawRot = jawTop.xRot;
        float idleBottomJawRot = jawBottom.xRot;
        assertTrue(Float.isFinite(idleTopJawRot) && Float.isFinite(idleBottomJawRot));

        // Phase 3 Abyssal Maw Gravity Pull + Rampage must visibly flare jaws wider!
        PrimordialGooMotherRenderState pullState = new PrimordialGooMotherRenderState();
        pullState.ageInTicks = 40.0F;
        pullState.phaseIndex = 3;
        pullState.gravityPullActive = true;
        pullState.rampageActive = true;
        pullState.eruptionProgress = 0.5F;
        model.setupAnim(pullState);
        assertTrue(jawTop.xRot < idleTopJawRot - 0.35F, "Top jaw must flare open during Gravity Pull");
        assertTrue(jawBottom.xRot > idleBottomJawRot + 0.35F, "Bottom jaw must flare open during Gravity Pull");

        // Death collapse stays finite
        PrimordialGooMotherRenderState deadState = new PrimordialGooMotherRenderState();
        deadState.ageInTicks = 80.0F;
        deadState.deathTime = 16.0F;
        model.setupAnim(deadState);
        assertTrue(Float.isFinite(dome.yScale) && dome.yScale < 0.75F);

        // Pulsing magenta-cyan emissive layer produces distinct live ARGB tints across ticks
        int argbA = PrimordialGooMotherEmissiveLayer.computePulsingEmissiveArgb(0.0F, 1, false, false);
        int argbB = PrimordialGooMotherEmissiveLayer.computePulsingEmissiveArgb(18.0F, 3, true, true);
        assertNotEquals(argbA, argbB, "Pulsing magenta-cyan emissive tint must modulate over time");
        assertTrue(((argbA >>> 24) & 0xFF) >= 140 && ((argbB >>> 24) & 0xFF) >= 200);
    }

    @Test
    void entityAltarAndCoreTexturesMeetZeroLeakBlissAndLabPbrStandards() throws IOException {
        Path entityDiff = assetsRoot.resolve("textures/entity/v3/v3_primordial_goomother.png");
        Path entityEmis = assetsRoot.resolve("textures/entity/v3/v3_primordial_goomother_emissive.png");
        Path coreIcon = assetsRoot.resolve("textures/item/v3_goomother_brood_core.png");

        assertPngDimensionsAndZeroAlphaLeaks(entityDiff, 128, 128);
        assertPngDimensionsAndZeroAlphaLeaks(entityEmis, 128, 128);
        assertPngDimensionsAndZeroAlphaLeaks(coreIcon, 32, 32);

        // Bliss anti-bloom compliance on entity emissive
        BufferedImage emImg = ImageIO.read(entityEmis.toFile());
        int[] px = emImg.getRGB(0, 0, 128, 128, null, 0, 128);
        int lit = 0;
        int maxRgb = 0;
        double maxLum = 0.0;
        for (int argb : px) {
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
        assertTrue(lit >= 600, "Expected rich emissive coverage on brood sacs/maw/tendrils, got " + lit);
        assertTrue(maxRgb <= 232, "Bliss anti-bloom cap exceeded: maxRgb=" + maxRgb);
        assertTrue(maxLum <= 210.0, "Bliss anti-bloom lum cap exceeded: maxLum=" + maxLum);

        // Altar diffuse + LabPBR 1.3 _n & _s maps
        for (String stem : List.of("v3_goomother_altar_base", "v3_goomother_altar_top", "v3_goomother_altar_sac")) {
            Path diff = assetsRoot.resolve("textures/block/" + stem + ".png");
            Path norm = assetsRoot.resolve("textures/block/" + stem + "_n.png");
            Path spec = assetsRoot.resolve("textures/block/" + stem + "_s.png");
            assertPngDimensionsAndZeroAlphaLeaks(diff, 32, 32);
            assertTrue(Files.isRegularFile(norm), "Missing normal map: " + norm);
            assertTrue(Files.isRegularFile(spec), "Missing specular map: " + spec);

            BufferedImage nImg = ImageIO.read(norm.toFile());
            BufferedImage sImg = ImageIO.read(spec.toFile());
            assertEquals(32, nImg.getWidth());
            assertEquals(32, sImg.getWidth());

            int[] nPx = nImg.getRGB(0, 0, 32, 32, null, 0, 32);
            double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
            int minB = 255;
            int minA = 255;
            for (int argb : nPx) {
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                sumR += r;
                sumG += g;
                sumR2 += (double) r * r;
                sumG2 += (double) g * g;
                minB = Math.min(minB, argb & 0xFF);
                minA = Math.min(minA, (argb >>> 24) & 0xFF);
            }
            double meanR = sumR / nPx.length;
            double meanG = sumG / nPx.length;
            double stdR = Math.sqrt(Math.max(0.0, (sumR2 / nPx.length) - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, (sumG2 / nPx.length) - meanG * meanG));
            assertTrue(meanR >= 118.0 && meanR <= 137.0, stem + "_n meanR drifted: " + meanR);
            assertTrue(meanG >= 118.0 && meanG <= 137.0, stem + "_n meanG drifted: " + meanG);
            assertTrue(stdR >= 0.8 || stdG >= 0.8, stem + "_n flat normal map");
            assertTrue(stdR <= 16.0 && stdG <= 16.0, stem + "_n noisy normal map std=(" + stdR + "," + stdG + ")");
            assertTrue(minB >= 128, stem + "_n AO blue < 128: " + minB);
            assertTrue(minA >= 1, stem + "_n POM alpha < 1");

            int[] sPx = sImg.getRGB(0, 0, 32, 32, null, 0, 32);
            double sSumR = 0.0, sSumG = 0.0, sSumR2 = 0.0, sSumG2 = 0.0;
            for (int argb : sPx) {
                int sa = (argb >>> 24) & 0xFF;
                int sr = (argb >>> 16) & 0xFF;
                int sg = (argb >>> 8) & 0xFF;
                sSumR += sr;
                sSumG += sg;
                sSumR2 += (double) sr * sr;
                sSumG2 += (double) sg * sg;
                assertTrue(sa >= 1, stem + "_s alpha == 0");
                assertTrue(sg < 255, stem + "_s g == 255");
                assertFalse(sg >= 230 && sr > 210, stem + "_s foil specular artifact");
            }
            double sStdR = Math.sqrt(Math.max(0.0, (sSumR2 / sPx.length) - Math.pow(sSumR / sPx.length, 2)));
            double sStdG = Math.sqrt(Math.max(0.0, (sSumG2 / sPx.length) - Math.pow(sSumG / sPx.length, 2)));
            assertTrue(sStdR >= 0.5 || sStdG >= 0.5, stem + "_s flat specular map");
        }
    }

    @Test
    void allSixBossOggAudioFilesMeetStrictLoudnessClickAndThrottleContracts() throws IOException {
        for (String soundId : GooMotherIds.ALL_SOUND_IDS) {
            Path ogg = assetsRoot.resolve("sounds/v3/" + soundId + ".ogg");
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
                assertEquals(44100.0F, fmt.getSampleRate(), 1.0F, soundId + " must be 44.1 kHz");
                assertEquals(1, fmt.getChannels(), soundId + " must be mono");

                FloatConsumer consumer = sample -> {
                    if (count[0] == 0L) {
                        first[0] = sample;
                    }
                    last[0] = sample;
                    count[0]++;
                    float abs = Math.abs(sample);
                    if (abs > maxPeak[0]) {
                        maxPeak[0] = abs;
                    }
                    if (abs >= 0.985F) {
                        clips[0]++;
                    }
                    sumSq[0] += (double) sample * (double) sample;
                };
                while (stream.readChunk(consumer)) {
                    // Decode full stream
                }
            }

            assertTrue(count[0] > 4410L, soundId + " too short");
            assertEquals(0, clips[0], soundId + " has clipping samples");
            double peakDb = 20.0 * Math.log10(Math.max(1e-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1e-9, Math.sqrt(sumSq[0] / count[0])));
            float edge = Math.max(Math.abs(first[0]), Math.abs(last[0]));
            float seam = Math.abs(last[0] - first[0]);

            assertTrue(peakDb <= -1.50, soundId + " peak " + peakDb + " dBFS > -1.50");
            assertTrue(peakDb >= -30.0, soundId + " peak unexpectedly quiet: " + peakDb);
            assertTrue(rmsDb <= -14.50, soundId + " RMS " + rmsDb + " dBFS > -14.50");
            if (soundId.endsWith("_idle")) {
                assertTrue(rmsDb <= -17.50, soundId + " idle RMS " + rmsDb + " dBFS > -17.50");
            }
            assertTrue(edge <= 0.015F && seam <= 0.015F, soundId + " has edge click: edge=" + edge + " seam=" + seam);
        }

        // Source-level audio & gameplay wiring checks on PrimordialGooMotherEntity
        String entitySrc = Files.readString(javaBossRoot.resolve("PrimordialGooMotherEntity.java"), StandardCharsets.UTF_8);
        assertTrue(entitySrc.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"));
        assertTrue(entitySrc.contains("LatexSoundThrottle.clampBossVolume("));
        assertTrue(entitySrc.contains("ArenaSealedTrimBlock.unsealArenaBox("));
        assertTrue(entitySrc.contains("ModEffectsV2.applyBlackGooCoating("));

        Matcher itv = Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;").matcher(entitySrc);
        assertTrue(itv.find(), "Missing getAmbientSoundInterval()");
        assertTrue(Integer.parseInt(itv.group(1)) >= 260, "ambientInterval must be >= 260");

        Matcher soundVol = Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]\\s*;").matcher(entitySrc);
        assertTrue(soundVol.find(), "Missing getSoundVolume()");
        assertTrue(Double.parseDouble(soundVol.group(1)) <= 0.85, "getSoundVolume() must be <= 0.85F");

        Matcher playVol = HIGH_PLAYSOUND_VOL.matcher(entitySrc);
        while (playVol.find()) {
            assertTrue(Double.parseDouble(playVol.group(1)) <= 1.15, "playSound volume > 1.15F");
        }
    }

    @Test
    void dedicatedServerSideSafetyFragmentLootModelsAndZeroBiomeSpawns() throws IOException {
        // 1. Common Java files under goomother/ (excluding client/) MUST have zero client references in executable code
        try (Stream<Path> walk = Files.list(javaBossRoot)) {
            for (Path p : walk.filter(Files::isRegularFile).filter(f -> f.toString().endsWith(".java")).toList()) {
                String src = stripComments(Files.readString(p, StandardCharsets.UTF_8));
                assertFalse(src.contains("net.minecraft.client."), "Client import in common file: " + p.getFileName());
                assertFalse(src.contains("com.mojang.blaze3d."), "Blaze3D import in common file: " + p.getFileName());
                assertFalse(src.contains("v3.boss.goomother.client."), "Client package ref in common file: " + p.getFileName());
                assertFalse(src.contains("RegisterSpawnPlacementsEvent"), "Boss must NEVER register natural spawn placement");
            }
        }

        // 2. Fragment hygiene, EN/IT parity ('Lattice'), sound calibration
        Path fragPath = modRoot.resolve("tools/v3_fragments/lc2_boss_goomother.json");
        JsonObject frag = parseNoBom(fragPath);
        assertEquals("lc2-boss-goomother", frag.get("worker").getAsString());

        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "100% EN/IT key parity required");
        boolean foundLatticeIt = false;
        for (String key : langEn.keySet()) {
            String enVal = langEn.get(key).getAsString();
            String itVal = langIt.get(key).getAsString();
            assertEquals(extractPlaceholders(enVal), extractPlaceholders(itVal), "Placeholder mismatch on " + key);
            assertFalse(itVal.toLowerCase().contains("latice"), "Italian must use 'Lattice', never 'Latice': " + key);
            if (itVal.contains("Lattice")) {
                foundLatticeIt = true;
            }
        }
        assertTrue(foundLatticeIt, "Italian localization must reference 'Lattice'");

        JsonObject soundsExtra = frag.getAsJsonObject("sounds_extra");
        assertEquals(Set.copyOf(GooMotherIds.ALL_SOUND_IDS), soundsExtra.keySet());
        for (String sid : GooMotherIds.ALL_SOUND_IDS) {
            JsonObject ev = soundsExtra.getAsJsonObject(sid);
            String sub = ev.get("subtitle").getAsString();
            assertEquals("subtitles.latexcraft." + sid, sub);
            assertTrue(langEn.has(sub) && langIt.has(sub), "Missing subtitle lang key: " + sub);
            JsonArray arr = ev.getAsJsonArray("sounds");
            for (JsonElement el : arr) {
                JsonObject so = el.getAsJsonObject();
                double vol = so.get("volume").getAsDouble();
                int atten = so.get("attenuation_distance").getAsInt();
                assertTrue(vol >= 0.15 && vol <= 0.86, sid + " sounds_extra vol out of [0.15, 0.86]: " + vol);
                assertTrue(atten >= 8 && atten <= 32, sid + " sounds_extra atten out of [8, 32]: " + atten);
            }
        }

        // 3. Strict MC 26.4 entity & block loot tables
        for (String rel : List.of(
                "loot_table/entities/v3_primordial_goomother.json",
                "loot_table/blocks/v3_goomother_summon_altar.json"
        )) {
            Path p = dataRoot.resolve(rel);
            String raw = Files.readString(p, StandardCharsets.UTF_8);
            assertFalse(raw.startsWith("\uFEFF"), "BOM in " + rel);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""), "Legacy plural key in " + rel);
            JsonObject lt = JsonParser.parseString(raw).getAsJsonObject();
            assertTrue(lt.has("random_sequence"), "Missing random_sequence in " + rel);
            if (rel.contains("entities")) {
                assertTrue(raw.contains("latexcraft:v3_goomother_brood_core"), "Boss loot must drop v3_goomother_brood_core");
            }
        }

        // 4. Blockstates, models, and items/*.json exist with zero broken texture refs
        for (String rel : List.of(
                "blockstates/v3_goomother_summon_altar.json",
                "models/block/v3_goomother_summon_altar.json",
                "models/block/v3_goomother_summon_altar_activated.json",
                "models/item/v3_goomother_summon_altar.json",
                "models/item/v3_goomother_brood_core.json",
                "models/item/v3_primordial_goomother_spawn_egg.json",
                "items/v3_goomother_summon_altar.json",
                "items/v3_goomother_brood_core.json",
                "items/v3_primordial_goomother_spawn_egg.json"
        )) {
            JsonObject obj = parseNoBom(assetsRoot.resolve(rel));
            if (obj.has("textures")) {
                for (Map.Entry<String, JsonElement> te : obj.getAsJsonObject("textures").entrySet()) {
                    String ref = te.getValue().getAsString();
                    if (ref.startsWith("latexcraft:")) {
                        Path tex = assetsRoot.resolve("textures/" + ref.substring("latexcraft:".length()) + ".png");
                        assertTrue(Files.isRegularFile(tex), "Broken texture ref in " + rel + " -> " + ref);
                    }
                }
            }
        }

        // 5. Boss MUST NEVER appear in any natural biome spawner JSON!
        Path biomeDir = dataRoot.resolve("worldgen/biome");
        try (Stream<Path> walk = Files.list(biomeDir)) {
            for (Path b : walk.filter(Files::isRegularFile).filter(f -> f.toString().endsWith(".json")).toList()) {
                String content = Files.readString(b, StandardCharsets.UTF_8);
                assertFalse(content.contains("v3_primordial_goomother"),
                        "Boss must NEVER be in natural biome spawns: " + b.getFileName());
            }
        }
    }

    private static void assertPngDimensionsAndZeroAlphaLeaks(Path png, int expectedW, int expectedH) throws IOException {
        assertTrue(Files.isRegularFile(png), "Missing PNG: " + png);
        BufferedImage img = ImageIO.read(png.toFile());
        assertNotNull(img, "Unreadable PNG: " + png);
        assertEquals(expectedW, img.getWidth(), "Width mismatch for " + png.getFileName());
        assertEquals(expectedH, img.getHeight(), "Height mismatch for " + png.getFileName());
        int[] px = img.getRGB(0, 0, expectedW, expectedH, null, 0, expectedW);
        int leaks = 0;
        for (int argb : px) {
            if (((argb >>> 24) & 0xFF) == 0 && (argb & 0x00FFFFFF) != 0) {
                leaks++;
            }
        }
        assertEquals(0, leaks, "Transparent RGB leak in " + png.getFileName());
    }

    private static JsonObject parseNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3 && (raw[0] & 0xFF) == 0xEF && (raw[1] & 0xFF) == 0xBB && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static String stripComments(String src) {
        return src.replaceAll("(?s)/\\*.*?\\*/", " ").replaceAll("(?m)//.*$", "");
    }

    private static List<String> extractPlaceholders(String value) {
        List<String> out = new ArrayList<>();
        Matcher m = PLACEHOLDER_RE.matcher(value);
        while (m.find()) {
            String tok = m.group();
            if (!"%%".equals(tok)) {
                out.add(tok);
            }
        }
        return out;
    }
}
