package com.latexcraft.v3.boss.kraken;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.nature.LatexFluidLoggable;
import com.latexcraft.v3.boss.kraken.client.AbyssalKrakenEmpressEmissiveLayer;
import com.latexcraft.v3.boss.kraken.client.AbyssalKrakenEmpressModel;
import com.latexcraft.v3.boss.kraken.client.AbyssalKrakenEmpressRenderState;
import it.unimi.dsi.fastutil.floats.FloatConsumer;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import javax.sound.sampled.AudioFormat;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.sounds.JOrbisAudioStream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive JUnit 5 verification suite for Giant Boss #3: **Abyssal Bioluminescent
 * Kraken-Empress** ({@code latexcraft:v3_abyssal_kraken_empress}).
 */
class KrakenEmpressBossV3Test {

    private static final Pattern PLACEHOLDER_RE =
            Pattern.compile("%(?:(\\d+)\\$)?[-#+ 0,(]*\\d*(?:\\.\\d+)?([a-zA-Z%])");
    private static final Pattern PLAYSOUND_VOL_RE =
            Pattern.compile("SoundSource\\.[A-Z]+\\s*,\\s*(\\d+\\.\\d+)[fF]");
    private static final Pattern FORBIDDEN_CLIENT_IMPORT_RE =
            Pattern.compile("(?m)^\\s*import\\s+(?:net\\.minecraft\\.client\\.|com\\.mojang\\.blaze3d\\.|com\\.latexcraft\\.(?:[^;]*\\.)?client\\.)");

    private static Path modRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path javaKrakenRoot;
    private static Path fragmentPath;

    @BeforeAll
    static void locateModuleRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cur != null; i++) {
            if (Files.isRegularFile(cur.resolve("build.gradle"))
                    && Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) {
                modRoot = cur;
                break;
            }
            cur = cur.getParent();
        }
        assertNotNull(modRoot, "Could not locate latexcraft module root containing build.gradle");
        assetsRoot = modRoot.resolve("src/main/resources/assets/latexcraft");
        dataRoot = modRoot.resolve("src/main/resources/data/latexcraft");
        javaKrakenRoot = modRoot.resolve("src/main/java/com/latexcraft/v3/boss/kraken");
        fragmentPath = modRoot.resolve("tools/v3_fragments/lc2_boss_kraken.json");
    }

    @Test
    void bossAttributesThreePhasesAndCombatMathAreCalibratedAndNanSafe() {
        assertEquals(960.0, KrakenEmpressMath.MAX_HEALTH, 1e-6);
        assertEquals(14.0, KrakenEmpressMath.ARMOR, 1e-6);
        assertEquals(8, KrakenEmpressMath.TENTACLE_COUNT);

        // 3-phase transitions: >65% -> P1, <=65% -> P2, <=30% -> P3
        assertEquals(1, KrakenEmpressMath.resolvePhase(1.00F));
        assertEquals(1, KrakenEmpressMath.resolvePhase(0.66F));
        assertEquals(2, KrakenEmpressMath.resolvePhase(0.65F));
        assertEquals(2, KrakenEmpressMath.resolvePhase(0.31F));
        assertEquals(3, KrakenEmpressMath.resolvePhase(0.30F));
        assertEquals(3, KrakenEmpressMath.resolvePhase(0.01F));
        assertEquals(1, KrakenEmpressMath.resolvePhase(Float.NaN));

        // Sweeping 8-Tentacle Lash scaling & falloff
        float lashP1Near = KrakenEmpressMath.computeTentacleLashDamage(1.0, 1);
        float lashP3Near = KrakenEmpressMath.computeTentacleLashDamage(1.0, 3);
        float lashP1Far = KrakenEmpressMath.computeTentacleLashDamage(10.0, 1);
        assertTrue(lashP3Near > lashP1Near && lashP1Near > lashP1Far && lashP1Far > 0.0F);
        assertEquals(0.0F, KrakenEmpressMath.computeTentacleLashDamage(12.5, 3));
        assertEquals(0.0F, KrakenEmpressMath.computeTentacleLashDamage(Double.NaN, 2));

        // Ink-Latex Blindness Wave
        assertTrue(KrakenEmpressMath.computeInkWaveDamage(2.0, 1) > KrakenEmpressMath.computeInkWaveDamage(12.0, 1));
        assertEquals(0.0F, KrakenEmpressMath.computeInkWaveDamage(16.0, 3));

        // Phase 2/3 Abyssal Whirlpool Pull & Swirl
        double pullMid = KrakenEmpressMath.computeWhirlpoolPullSpeed(9.0, 0.0, 2);
        double pullP3 = KrakenEmpressMath.computeWhirlpoolPullSpeed(9.0, 0.0, 3);
        assertTrue(pullP3 > pullMid && pullMid > 0.15);
        assertEquals(0.0, KrakenEmpressMath.computeWhirlpoolPullSpeed(1.0, 0.0, 2));
        assertTrue(KrakenEmpressMath.computeWhirlpoolSwirlSpeed(6.0, 2) > 0.0);

        // Phase 2/3 Phosphor Orb Barrage spread symmetry
        assertEquals(5, KrakenEmpressMath.computeOrbBarrageCount(2));
        assertEquals(7, KrakenEmpressMath.computeOrbBarrageCount(3));
        assertEquals(0.0, KrakenEmpressMath.computeOrbSpreadYawRad(2, 5), 1e-6);
        assertEquals(
                -KrakenEmpressMath.computeOrbSpreadYawRad(0, 5),
                KrakenEmpressMath.computeOrbSpreadYawRad(4, 5),
                1e-6
        );

        // Phase 3 Radiant Deep-Trench Tempest twin-ring damage
        float tempInner = KrakenEmpressMath.computeTempestDamage(3.0);
        float tempOuter = KrakenEmpressMath.computeTempestDamage(14.0);
        assertTrue(tempInner > tempOuter && tempOuter > 0.0F);
        assertEquals(0.0F, KrakenEmpressMath.computeTempestDamage(21.0));
        assertTrue(KrakenEmpressMath.computeTempestLaunchSpeed(4.0, 0.0) > KrakenEmpressMath.computeTempestLaunchSpeed(15.0, 0.0));

        // Altar summon guard decisions
        assertEquals(KrakenEmpressMath.SummonDecision.BLOCKED_PEACEFUL,
                KrakenEmpressMath.evaluateAltarSummon(true, false, false, -1L, 500L));
        assertEquals(KrakenEmpressMath.SummonDecision.BLOCKED_IN_FLIGHT,
                KrakenEmpressMath.evaluateAltarSummon(false, true, false, -1L, 500L));
        assertEquals(KrakenEmpressMath.SummonDecision.BLOCKED_ACTIVE_BOSS,
                KrakenEmpressMath.evaluateAltarSummon(false, false, true, -1L, 500L));
        assertEquals(KrakenEmpressMath.SummonDecision.BLOCKED_COOLDOWN,
                KrakenEmpressMath.evaluateAltarSummon(false, false, false, 100L, 500L));
        assertEquals(KrakenEmpressMath.SummonDecision.ALLOW,
                KrakenEmpressMath.evaluateAltarSummon(false, false, false, 100L, 1400L));
        assertEquals(40L, KrakenEmpressMath.computeRemainingCooldownSeconds(100L, 500L));
        assertEquals(0L, KrakenEmpressMath.computeRemainingCooldownSeconds(100L, 1400L));
    }

    @Test
    void articulated49BoneKrakenModelBakesAndAnimatesCleanlyAcrossAllThreePhases() {
        LayerDefinition layerDef = AbyssalKrakenEmpressModel.createBodyLayer();
        assertNotNull(layerDef);
        ModelPart baked = layerDef.bakeRoot();
        AbyssalKrakenEmpressModel model = new AbyssalKrakenEmpressModel(baked);

        assertEquals(8, AbyssalKrakenEmpressModel.TENTACLE_COUNT);
        assertEquals(4, AbyssalKrakenEmpressModel.TENTACLE_SEGMENTS);
        assertEquals(49, AbyssalKrakenEmpressModel.ARTICULATED_BONE_COUNT);

        assertNotNull(model.getBodyRoot());
        assertNotNull(model.getHeadCore());
        assertNotNull(model.getMantleBase());
        assertNotNull(model.getMantleDome());
        assertNotNull(model.getCrownRing());
        assertNotNull(model.getBeakUpper());
        assertNotNull(model.getBeakLower());

        for (int i = 0; i < 8; i++) {
            assertNotNull(model.getTentacleBase(i));
            assertNotNull(model.getTentacleMid(i));
            assertNotNull(model.getTentacleFore(i));
            assertNotNull(model.getTentacleTip(i));
        }

        // Exercise every combat phase, special attack, and death animation with zero NaN/Inf
        AbyssalKrakenEmpressRenderState state = new AbyssalKrakenEmpressRenderState();
        for (int phase = 1; phase <= 3; phase++) {
            state.phase = phase;
            state.ageInTicks = 42.5F * phase;
            state.inLiquid = (phase != 2);
            state.whirlpoolActive = (phase == 2);
            state.tempestActive = (phase == 3);
            state.windupProgress = 0.5F;
            state.lashProgress = 0.45F;
            state.inkWaveProgress = 0.35F;
            state.orbBarrageProgress = 0.60F;
            state.roarProgress = 0.25F;
            state.deathTime = 0.0F;
            state.biolumPulse = KrakenEmpressMath.computeBiolumPulse(state.ageInTicks, phase, state.tempestActive);
            model.setupAnim(state);

            assertEquals(AbyssalKrakenEmpressModel.TITAN_MODEL_SCALE, model.getBodyRoot().xScale, 1e-5F);
            assertTrue(Float.isFinite(model.getBodyRoot().y));
            assertTrue(Float.isFinite(model.getBeakLower().xRot));
            for (int i = 0; i < 8; i++) {
                assertTrue(Float.isFinite(model.getTentacleBase(i).xRot));
                assertTrue(Float.isFinite(model.getTentacleTip(i).yRot));
            }
            int tint = AbyssalKrakenEmpressEmissiveLayer.computePulsingCyanVioletTint(state.biolumPulse, phase, state.tempestActive);
            assertTrue(((tint >>> 24) & 0xFF) >= 160);
        }

        // Death animation check
        state.deathTime = 16.0F;
        model.setupAnim(state);
        assertTrue(Float.isFinite(model.getBodyRoot().y));
    }

    @Test
    void allKrakenTexturesMeetZeroRgbLeakBlissAntiBloomAndLabPbrStandards() throws IOException {
        Path texRoot = assetsRoot.resolve("textures");
        Path diffusePath = texRoot.resolve("entity/v3/v3_abyssal_kraken_empress.png");
        Path emissivePath = texRoot.resolve("entity/v3/v3_abyssal_kraken_empress_emissive.png");
        Path orbPath = texRoot.resolve("entity/v3/v3_kraken_phosphor_orb.png");
        Path pearlPath = texRoot.resolve("item/v3_kraken_abyssal_pearl.png");

        BufferedImage diffImg = readPng(diffusePath);
        assertEquals(128, diffImg.getWidth());
        assertEquals(128, diffImg.getHeight());
        assertZeroTransparentRgbLeaks(diffImg, "v3_abyssal_kraken_empress.png");

        BufferedImage emImg = readPng(emissivePath);
        assertEquals(128, emImg.getWidth());
        assertEquals(128, emImg.getHeight());
        assertZeroTransparentRgbLeaks(emImg, "v3_abyssal_kraken_empress_emissive.png");
        assertBlissEmissiveCaps(emImg, "v3_abyssal_kraken_empress_emissive.png");

        assertZeroTransparentRgbLeaks(readPng(orbPath), "v3_kraken_phosphor_orb.png");
        assertZeroTransparentRgbLeaks(readPng(pearlPath), "v3_kraken_abyssal_pearl.png");

        // Altar block textures + LabPBR 1.3 (_n & _s)
        for (String stem : List.of(
                "v3_kraken_summon_altar_base",
                "v3_kraken_summon_altar_top",
                "v3_kraken_summon_altar_crystal"
        )) {
            Path d = texRoot.resolve("block/" + stem + ".png");
            Path n = texRoot.resolve("block/" + stem + "_n.png");
            Path s = texRoot.resolve("block/" + stem + "_s.png");
            BufferedImage dImg = readPng(d);
            BufferedImage nImg = readPng(n);
            BufferedImage sImg = readPng(s);
            assertZeroTransparentRgbLeaks(dImg, stem + ".png");
            assertEquals(dImg.getWidth(), nImg.getWidth());
            assertEquals(dImg.getHeight(), nImg.getHeight());
            assertEquals(dImg.getWidth(), sImg.getWidth());
            assertEquals(dImg.getHeight(), sImg.getHeight());
            assertValidLabPbrNormal(nImg, stem + "_n.png");
            assertValidLabPbrSpecular(sImg, dImg, stem + "_s.png");
        }
    }

    @Test
    void allEightKrakenOggAudioFilesDecodeAt44100HzMonoWithBalancedLoudnessAndZeroClicks() throws IOException {
        Path soundsDir = assetsRoot.resolve("sounds/v3/kraken");
        assertEquals(8, ModKrakenBossV3.ALL_SOUND_IDS.size());

        for (String id : ModKrakenBossV3.ALL_SOUND_IDS) {
            Path ogg = soundsDir.resolve(id + ".ogg");
            assertTrue(Files.isRegularFile(ogg), "Missing OGG file: " + ogg);

            float[] maxPeak = {0.0F};
            int[] clipCount = {0};
            double[] sumSq = {0.0};
            long[] samples = {0L};
            float[] firstSample = {0.0F};
            float[] lastSample = {0.0F};

            try (InputStream in = Files.newInputStream(ogg);
                 JOrbisAudioStream stream = new JOrbisAudioStream(in)) {
                AudioFormat fmt = stream.getFormat();
                assertEquals(44100.0F, fmt.getSampleRate(), 1.0F, id + " must be 44.1 kHz");
                assertEquals(1, fmt.getChannels(), id + " must be mono");

                FloatConsumer consumer = sample -> {
                    if (samples[0] == 0L) {
                        firstSample[0] = sample;
                    }
                    lastSample[0] = sample;
                    samples[0]++;
                    float abs = Math.abs(sample);
                    if (abs > maxPeak[0]) {
                        maxPeak[0] = abs;
                    }
                    if (abs >= 0.985F) {
                        clipCount[0]++;
                    }
                    sumSq[0] += (double) sample * (double) sample;
                };
                while (stream.readChunk(consumer)) {
                    // Decode full stream
                }
            }

            assertTrue(samples[0] > 4410L, id + " unexpectedly short");
            double peakDb = 20.0 * Math.log10(Math.max(1e-9, maxPeak[0]));
            double rmsDb = 20.0 * Math.log10(Math.max(1e-9, Math.sqrt(sumSq[0] / samples[0])));
            float edge = Math.max(Math.abs(firstSample[0]), Math.abs(lastSample[0]));
            float seam = Math.abs(lastSample[0] - firstSample[0]);

            assertEquals(0, clipCount[0], id + " has clipping samples");
            assertTrue(peakDb <= -1.50, id + " peak " + peakDb + " dBFS > -1.50");
            assertTrue(peakDb >= -32.0, id + " peak unexpectedly silent: " + peakDb);
            assertTrue(rmsDb <= -14.50, id + " RMS " + rmsDb + " dBFS > -14.50");
            assertTrue(edge <= 0.015F && seam <= 0.015F, id + " has audible start/end click");
        }
    }

    @Test
    void sideSafetyAudioThrottleArenaUnsealFluidLoggableLootTablesAndFragmentAreZeroDefect() throws IOException {
        // 1. Common classes under com.latexcraft.v3.boss.kraken must have ZERO client imports
        try (Stream<Path> walk = Files.list(javaKrakenRoot)) {
            List<Path> commonFiles = walk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".java")).toList();
            assertTrue(commonFiles.size() >= 6, "Expected >= 6 common Kraken boss Java files");
            for (Path p : commonFiles) {
                String src = Files.readString(p, StandardCharsets.UTF_8);
                assertFalse(FORBIDDEN_CLIENT_IMPORT_RE.matcher(src).find(),
                        "Common class must not import client classes: " + p.getFileName());
            }
        }

        // 2. Boss entity contracts: LatexSoundThrottle, ambientInterval>=260, vol<=0.85F, playSound<=1.15F, ArenaSealedTrimBlock.unsealArenaBox
        String bossSrc = Files.readString(javaKrakenRoot.resolve("AbyssalKrakenEmpressEntity.java"), StandardCharsets.UTF_8);
        assertTrue(bossSrc.contains("LatexSoundThrottle.tryAcquireMobAmbientSlot(this)"));
        assertTrue(bossSrc.contains("ArenaSealedTrimBlock.unsealArenaBox("));
        assertTrue(bossSrc.contains("ModEffectsV2.applyBlackGooCoating("));
        assertTrue(bossSrc.contains("MobEffects.BLINDNESS"));
        assertTrue(bossSrc.contains("MobEffects.GLOWING"));

        Matcher itvM = Pattern.compile("getAmbientSoundInterval\\(\\)\\s*\\{\\s*return\\s+(\\d+)\\s*;").matcher(bossSrc);
        assertTrue(itvM.find() && Integer.parseInt(itvM.group(1)) >= 260, "ambientInterval must be >= 260");
        Matcher volMethodM = Pattern.compile("getSoundVolume\\(\\)\\s*\\{\\s*return\\s+(\\d+\\.\\d+)[fF]\\s*;").matcher(bossSrc);
        assertTrue(volMethodM.find() && Double.parseDouble(volMethodM.group(1)) <= 0.85, "getSoundVolume must be <= 0.85F");
        Matcher psM = PLAYSOUND_VOL_RE.matcher(bossSrc);
        while (psM.find()) {
            assertTrue(Double.parseDouble(psM.group(1)) <= 1.15, "playSound volume > 1.15F: " + psM.group(1));
        }

        // 3. Altar implements LatexFluidLoggable & ModKrakenBossV3 has ZERO natural biome spawns
        assertTrue(LatexFluidLoggable.class.isAssignableFrom(KrakenSummonAltarBlock.class));
        String modSrc = Files.readString(javaKrakenRoot.resolve("ModKrakenBossV3.java"), StandardCharsets.UTF_8);
        assertFalse(modSrc.contains("RegisterSpawnPlacementsEvent"), "Boss must NEVER register natural biome spawn placements");

        // Verify compiled common classfiles (if present) have classfile major <= 69 and zero client refs
        Path commonClassesDir = modRoot.resolve("build/classes/java/main/com/latexcraft/v3/boss/kraken");
        if (Files.isDirectory(commonClassesDir)) {
            try (Stream<Path> clsWalk = Files.list(commonClassesDir)) {
                List<Path> classFiles = clsWalk.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".class")).toList();
                assertTrue(classFiles.size() >= 6, "Expected >= 6 compiled common Kraken classes");
                for (Path cf : classFiles) {
                    byte[] bytes = Files.readAllBytes(cf);
                    int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
                    assertTrue(major <= 69, cf.getFileName() + " classfile major " + major + " > 69");
                    String latin1 = new String(bytes, StandardCharsets.ISO_8859_1);
                    assertFalse(latin1.contains("net/minecraft/client/"), cf.getFileName() + " bytecode refs net/minecraft/client/");
                    assertFalse(latin1.contains("com/mojang/blaze3d/"), cf.getFileName() + " bytecode refs com/mojang/blaze3d/");
                    assertFalse(latin1.contains("com/latexcraft/v3/boss/kraken/client/"), cf.getFileName() + " bytecode refs kraken/client/");
                }
            }
        }

        // 4. Strict MC 26.4 loot tables
        for (Path lt : List.of(
                dataRoot.resolve("loot_table/entities/v3_abyssal_kraken_empress.json"),
                dataRoot.resolve("loot_table/blocks/v3_kraken_summon_altar.json")
        )) {
            String raw = readNoBom(lt);
            assertFalse(raw.contains("\"functions\"") || raw.contains("\"conditions\""),
                    "Legacy plural loot keys forbidden in MC 26.4: " + lt.getFileName());
            JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
            assertTrue(obj.has("random_sequence") && !obj.get("random_sequence").getAsString().isBlank());
        }
        assertTrue(readNoBom(dataRoot.resolve("loot_table/entities/v3_abyssal_kraken_empress.json"))
                .contains("latexcraft:v3_kraken_abyssal_pearl"));

        // 5. Fragment lc2_boss_kraken.json compliance (100% EN/IT parity, 'Lattice', zero en==it, sounds_extra bounds)
        JsonObject frag = JsonParser.parseString(readNoBom(fragmentPath)).getAsJsonObject();
        assertEquals("lc2-boss-kraken", frag.get("worker").getAsString());

        JsonObject langEn = frag.getAsJsonObject("lang_en");
        JsonObject langIt = frag.getAsJsonObject("lang_it");
        assertEquals(langEn.keySet(), langIt.keySet(), "lang_en and lang_it must have identical keys");
        boolean italianMentionsLattice = false;
        for (String key : langEn.keySet()) {
            String en = langEn.get(key).getAsString();
            String it = langIt.get(key).getAsString();
            assertNotEquals(en, it, "lang_en must not equal lang_it for key: " + key);
            assertEquals(extractPlaceholders(en), extractPlaceholders(it), "Placeholder mismatch for key: " + key);
            assertFalse(it.toLowerCase(Locale.ROOT).contains("latex"),
                    "Italian translation must use 'Lattice', not 'Latex': " + key + " -> " + it);
            if (it.toLowerCase(Locale.ROOT).contains("lattice")) {
                italianMentionsLattice = true;
            }
        }
        assertTrue(italianMentionsLattice, "Italian translations must include 'Lattice'");

        JsonObject soundsExtra = frag.getAsJsonObject("sounds_extra");
        assertEquals(Set.copyOf(ModKrakenBossV3.ALL_SOUND_IDS), soundsExtra.keySet());
        for (Map.Entry<String, JsonElement> e : soundsExtra.entrySet()) {
            JsonObject ev = e.getValue().getAsJsonObject();
            String subtitle = ev.get("subtitle").getAsString();
            assertTrue(langEn.has(subtitle) && langIt.has(subtitle), "Missing subtitle lang for " + e.getKey());
            JsonArray arr = ev.getAsJsonArray("sounds");
            assertFalse(arr.isEmpty());
            for (JsonElement sEl : arr) {
                JsonObject sObj = sEl.getAsJsonObject();
                double vol = sObj.get("volume").getAsDouble();
                int atten = sObj.get("attenuation_distance").getAsInt();
                assertTrue(vol >= 0.15 && vol <= 0.86, e.getKey() + " volume outside [0.15, 0.86]: " + vol);
                assertTrue(atten >= 8 && atten <= 32, e.getKey() + " attenuation outside [8, 32]: " + atten);
                String ref = sObj.get("name").getAsString();
                assertTrue(ref.startsWith("latexcraft:"));
                Path ogg = assetsRoot.resolve("sounds/" + ref.substring("latexcraft:".length()) + ".ogg");
                assertTrue(Files.isRegularFile(ogg), "Referenced OGG missing: " + ogg);
            }
        }

        // Verify boss is tagged under c:entity_type/bosses and NEVER in any biome spawn
        JsonObject tags = frag.getAsJsonObject("tags");
        assertTrue(tags.has("c:entity_type/bosses"));
        assertFalse(frag.has("biome_entries"));
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static BufferedImage readPng(Path path) throws IOException {
        assertTrue(Files.isRegularFile(path), "Missing PNG: " + path);
        BufferedImage img = ImageIO.read(path.toFile());
        assertNotNull(img, "Unreadable PNG: " + path);
        return img;
    }

    private static void assertZeroTransparentRgbLeaks(BufferedImage img, String label) {
        int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
        int leaks = 0;
        for (int argb : px) {
            if (((argb >>> 24) & 0xFF) == 0 && (argb & 0x00FFFFFF) != 0) {
                leaks++;
            }
        }
        assertEquals(0, leaks, label + " has transparent RGB leaks");
    }

    private static void assertBlissEmissiveCaps(BufferedImage img, String label) {
        int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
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
        assertTrue(lit > 0, label + " has zero lit emissive pixels");
        assertTrue(maxRgb <= 232, label + " maxRGB=" + maxRgb + " > 232");
        assertTrue(maxLum <= 210.0, label + " maxLum=" + maxLum + " > 210.0");
    }

    private static void assertValidLabPbrNormal(BufferedImage img, String label) {
        int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
        double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
        int minB = 255, minA = 255;
        for (int argb : px) {
            int a = (argb >>> 24) & 0xFF;
            int r = (argb >>> 16) & 0xFF;
            int g = (argb >>> 8) & 0xFF;
            int b = argb & 0xFF;
            sumR += r;
            sumG += g;
            sumR2 += (double) r * r;
            sumG2 += (double) g * g;
            minB = Math.min(minB, b);
            minA = Math.min(minA, a);
        }
        int n = px.length;
        double meanR = sumR / n;
        double meanG = sumG / n;
        double stdR = Math.sqrt(Math.max(0.0, (sumR2 / n) - meanR * meanR));
        double stdG = Math.sqrt(Math.max(0.0, (sumG2 / n) - meanG * meanG));
        assertTrue(stdR >= 0.8 || stdG >= 0.8, label + " flat normal");
        assertTrue(stdR <= 16.0 && stdG <= 16.0, label + " noisy normal");
        assertTrue(meanR >= 118.0 && meanR <= 137.0 && meanG >= 118.0 && meanG <= 137.0, label + " drifted normal mean");
        assertTrue(minB >= 128, label + " AO B < 128");
        assertTrue(minA >= 1, label + " zero POM alpha");
    }

    private static void assertValidLabPbrSpecular(BufferedImage sImg, BufferedImage dImg, String label) {
        int[] px = sImg.getRGB(0, 0, sImg.getWidth(), sImg.getHeight(), null, 0, sImg.getWidth());
        int[] dPx = dImg.getRGB(0, 0, dImg.getWidth(), dImg.getHeight(), null, 0, dImg.getWidth());
        double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
        for (int i = 0; i < px.length; i++) {
            int sa = (px[i] >>> 24) & 0xFF;
            int sr = (px[i] >>> 16) & 0xFF;
            int sg = (px[i] >>> 8) & 0xFF;
            int da = (dPx[i] >>> 24) & 0xFF;
            sumR += sr;
            sumG += sg;
            sumR2 += (double) sr * sr;
            sumG2 += (double) sg * sg;
            assertTrue(sa > 0, label + " has alpha==0");
            assertNotEquals(255, sg, label + " has sg==255");
            assertFalse(sg >= 230 && sr > 210, label + " has foil specular");
            assertFalse(da == 0 && sa < 255, label + " has transparent emissive leak");
        }
        int n = px.length;
        double stdR = Math.sqrt(Math.max(0.0, (sumR2 / n) - (sumR / n) * (sumR / n)));
        double stdG = Math.sqrt(Math.max(0.0, (sumG2 / n) - (sumG / n) * (sumG / n)));
        assertTrue(stdR >= 0.5 || stdG >= 0.5, label + " flat specular");
    }

    private static String readNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected: " + path);
        return new String(raw, StandardCharsets.UTF_8);
    }

    private static List<String> extractPlaceholders(String value) {
        List<String> out = new ArrayList<>();
        Matcher m = PLACEHOLDER_RE.matcher(value);
        while (m.find()) {
            if (!"%".equals(m.group(2))) {
                out.add((m.group(1) != null ? m.group(1) + "$" : "") + m.group(2));
            }
        }
        return out;
    }
}
