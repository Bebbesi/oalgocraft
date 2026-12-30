package com.latexcraft.v2;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v2.client.fx.NightGooRainFx;
import com.latexcraft.v2.client.sky.LatexDimensionSkyRenderer;
import com.latexcraft.v2.client.sky.LatexSkyMath;
import java.io.ByteArrayInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import net.minecraft.server.level.ParticleStatus;
import org.junit.jupiter.api.Test;

/**
 * Wave 5/5 permanent lock-in suite for the Latex Dimension skybox renderer, nighttime falling
 * goo-orb rain FX, Iris/Bliss zero-double-skybox coexistence, and OalgoCraft-Bliss-Vulkan shader
 * pack integrity ({@code shaders/block.properties} + {@code shaders/world0_Latex_Dimension/}).
 */
class LatexDimensionFxAndShadersTest {

    private static final Pattern INCLUDE_PATTERN = Pattern.compile("^\\s*#include\\s+\"([^\"]+)\"", Pattern.MULTILINE);
    private static final Pattern RT_PATTERN = Pattern.compile("/\\*\\s*(DRAWBUFFERS|RENDERTARGETS)\\s*:[^*]+\\*/");
    private static final Pattern BLOCK_COMMENT = Pattern.compile("/\\*.*?\\*/", Pattern.DOTALL);
    private static final Pattern LINE_COMMENT = Pattern.compile("//.*");
    private static final Pattern PREPROC_IF = Pattern.compile("^#\\s*(if|ifdef|ifndef)\\b");
    private static final Pattern PREPROC_ENDIF = Pattern.compile("^#\\s*endif\\b");
    private static final Pattern NEG_BASE_POW = Pattern.compile("pow\\([^)]*-\\s*0\\.[0-9]+");

    private static final List<String> REQUIRED_TRANSLUCENT_LATEX_BLOCKS = List.of(
            "latexcraft:containment_glass",
            "latexcraft:liquid_latex_block",
            "latexcraft:black_liquid_latex_block",
            "latexcraft:white_liquid_latex_block",
            "latexcraft:liquid_goo_block",
            "latexcraft:latex_portal"
    );

    private static final List<String> CUSTOM_LATEX_SHADERS = List.of(
            "deferred.vsh",
            "deferred.fsh",
            "composite2.fsh",
            "latex_celestials.glsl",
            "latex_particles.vsh",
            "latex_particles.fsh",
            "latex_translucent.fsh",
            "latex_composite4.vsh",
            "latex_composite4.fsh"
    );

    @Test
    void twilightRainIntensityCurveIsC1SmoothAndSymmetricAcross24000Ticks() {
        assertEquals(48, NightGooRainFx.MAX_ORBS);
        assertEquals(24, NightGooRainFx.MAX_SPLASH_RINGS);
        assertEquals(3, NightGooRainFx.SPLASH_RING_STAGES);

        // Daytime must remain completely clear
        assertEquals(0.0f, NightGooRainFx.twilightRainIntensity(0L), 1e-5f);
        assertEquals(0.0f, NightGooRainFx.twilightRainIntensity(6000L), 1e-5f);
        assertEquals(0.0f, NightGooRainFx.twilightRainIntensity(NightGooRainFx.DUSK_ONSET_START_TICK), 1e-5f);
        assertEquals(0.0f, NightGooRainFx.twilightRainIntensity(NightGooRainFx.DAWN_TAPER_END_TICK), 1e-5f);

        // Dusk & dawn midpoints must be smooth and symmetric
        float duskMid = NightGooRainFx.twilightRainIntensity(13000L);
        float dawnMid = NightGooRainFx.twilightRainIntensity(23000L);
        assertTrue(duskMid > 0.30f && duskMid < 0.42f, "duskMid=" + duskMid);
        assertEquals(duskMid, dawnMid, 1e-4f, "Dusk and pre-dawn ramps must be symmetric");

        // Midnight crest and negative clock wraparound
        assertEquals(1.0f, NightGooRainFx.twilightRainIntensity(NightGooRainFx.MIDNIGHT_PEAK_TICK), 1e-4f);
        assertEquals(1.0f, NightGooRainFx.twilightRainIntensity(-6000L), 1e-4f);
        assertEquals(0.72f, NightGooRainFx.twilightRainIntensity(NightGooRainFx.DUSK_ONSET_END_TICK), 1e-4f);
        assertEquals(0.72f, NightGooRainFx.twilightRainIntensity(NightGooRainFx.DAWN_TAPER_START_TICK), 1e-4f);

        // Step full 24,000-tick cycle verifying C1 continuity with zero abrupt snaps
        float prev = NightGooRainFx.twilightRainIntensity(0L);
        float maxDelta = 0.0f;
        for (long t = 50L; t <= LatexSkyMath.DAY_CYCLE_TICKS; t += 50L) {
            float cur = NightGooRainFx.twilightRainIntensity(t);
            assertTrue(Float.isFinite(cur) && cur >= 0.0f && cur <= 1.0f, "Out-of-bounds intensity at t=" + t);
            maxDelta = Math.max(maxDelta, Math.abs(cur - prev));
            prev = cur;
        }
        assertTrue(maxDelta < 0.06f, "Abrupt jump in twilightRainIntensity: maxDelta=" + maxDelta);

        // Splash-ring expansion stages, palette buckets, and reset hygiene
        double r0 = NightGooRainFx.ringRadiusForStage(0);
        double r1 = NightGooRainFx.ringRadiusForStage(1);
        double r2 = NightGooRainFx.ringRadiusForStage(2);
        assertTrue(r0 > 0.0 && r1 > r0 && r2 > r1, "Splash-ring radii must strictly expand");
        assertEquals((byte) 0, NightGooRainFx.chooseColorIndex(0.10f));
        assertEquals((byte) 1, NightGooRainFx.chooseColorIndex(0.60f));
        assertEquals((byte) 2, NightGooRainFx.chooseColorIndex(0.95f));

        NightGooRainFx.reset();
        assertEquals(0, NightGooRainFx.activeOrbCount());
        assertEquals(0, NightGooRainFx.activeSplashRingCount());
    }

    @Test
    void nightGooRainRespectsAllThreeParticleStatusFpsBudgetsAndSoundIds() {
        assertEquals(36, NightGooRainFx.maxTargetOrbsFor(ParticleStatus.ALL));
        assertEquals(18, NightGooRainFx.maxTargetOrbsFor(ParticleStatus.DECREASED));
        assertEquals(6, NightGooRainFx.maxTargetOrbsFor(ParticleStatus.MINIMAL));

        assertTrue(NightGooRainFx.shouldEmitExtraTrails(ParticleStatus.ALL));
        assertTrue(NightGooRainFx.shouldEmitExtraTrails(ParticleStatus.DECREASED));
        assertFalse(NightGooRainFx.shouldEmitExtraTrails(ParticleStatus.MINIMAL));

        assertTrue(NightGooRainFx.shouldAnimateSplashRings(ParticleStatus.ALL));
        assertTrue(NightGooRainFx.shouldAnimateSplashRings(ParticleStatus.DECREASED));
        assertFalse(NightGooRainFx.shouldAnimateSplashRings(ParticleStatus.MINIMAL));

        assertEquals("latexcraft:goo_rain_splash", NightGooRainFx.GOO_RAIN_SPLASH_ID.toString());
        assertEquals("latexcraft:goo_rain_whistle", NightGooRainFx.GOO_RAIN_WHISTLE_ID.toString());
        assertTrue(ModSoundsV2.V56_NEW_SOUND_IDS.contains(ModIdsV2.GOO_RAIN_SPLASH));
        assertTrue(ModSoundsV2.V56_NEW_SOUND_IDS.contains(ModIdsV2.GOO_RAIN_WHISTLE));
    }

    @Test
    void skyboxRendererSmoothCurvesAndZeroHardIrisOrOpenGlBytecodeRefs() throws Exception {
        // Iris coexistence probe & cached fast-path must safely return false when Iris is absent
        assertFalse(LatexDimensionSkyRenderer.isIrisShaderPackActive());
        assertFalse(LatexDimensionSkyRenderer.isIrisShaderPackActive());

        // C1 smooth sun/star/twilight curves across 360 degrees with strict 0.0 midnight sun floor
        assertEquals(0.0f, LatexDimensionSkyRenderer.smoothHermite(-0.18f, 0.16f, -1.0f), 1e-6f);
        assertEquals(1.0f, LatexDimensionSkyRenderer.smoothHermite(-0.18f, 0.16f, 1.0f), 1e-6f);
        float prevSun = LatexDimensionSkyRenderer.smoothHermite(-0.18f, 0.16f, 1.0f);
        float maxSunDelta = 0.0f;
        for (int deg = 1; deg <= 360; deg++) {
            float h = (float) Math.cos(Math.toRadians(deg));
            float sunA = LatexDimensionSkyRenderer.smoothHermite(-0.18f, 0.16f, h);
            float starA = LatexDimensionSkyRenderer.smoothHermite(0.18f, -0.22f, h);
            float twi = LatexDimensionSkyRenderer.smoothTwilightBell(h);
            assertTrue(Float.isFinite(sunA) && sunA >= 0.0f && sunA <= 1.0f);
            assertTrue(Float.isFinite(starA) && starA >= 0.0f && starA <= 1.0f);
            assertTrue(Float.isFinite(twi) && twi >= 0.0f && twi <= 1.0f);
            maxSunDelta = Math.max(maxSunDelta, Math.abs(sunA - prevSun));
            prevSun = sunA;
        }
        assertTrue(maxSunDelta < 0.09f, "Abrupt jump in skybox sun curve: " + maxSunDelta);

        // Parse compiled LatexDimensionSkyRenderer.class constant pool: ZERO hard Iris or OpenGL class refs
        byte[] classBytes = loadClassBytes(LatexDimensionSkyRenderer.class);
        Set<String> referencedClasses = parseConstantPoolClassNames(classBytes);
        assertFalse(referencedClasses.isEmpty(), "Constant pool class list must not be empty");
        for (String cls : referencedClasses) {
            assertFalse(
                    cls.startsWith("net/irisshaders/") || cls.startsWith("net/coderbot/iris/"),
                    "Hard Iris bytecode class dependency found in LatexDimensionSkyRenderer: " + cls
            );
            assertFalse(
                    cls.startsWith("org/lwjgl/opengl/"),
                    "Forbidden legacy OpenGL class dependency found in LatexDimensionSkyRenderer: " + cls
            );
        }
    }

    @Test
    void blissBlockPropertiesHasZeroDuplicatesValidLatexcraftBlockstatesAndUnconditionalTranslucentLiquids()
            throws IOException {
        Path shadersDir = findShadersDir();
        Path blockProps = shadersDir.resolve("block.properties");
        assertTrue(Files.isRegularFile(blockProps), "Missing shaders/block.properties at " + blockProps);

        byte[] rawBytes = Files.readAllBytes(blockProps);
        assertFalse(hasUtf8Bom(rawBytes), "BOM found in shaders/block.properties");
        List<String> lines = new String(rawBytes, StandardCharsets.UTF_8).lines().toList();

        // Preprocessor balance check
        int preprocDepth = 0;
        for (int i = 0; i < lines.size(); i++) {
            String s = lines.get(i).trim();
            if (PREPROC_IF.matcher(s).find()) {
                preprocDepth++;
            } else if (PREPROC_ENDIF.matcher(s).find()) {
                preprocDepth--;
                assertTrue(preprocDepth >= 0, "Negative #endif at block.properties:" + (i + 1));
            }
        }
        assertEquals(0, preprocDepth, "Unbalanced #if/#endif in shaders/block.properties");

        Path blockstatesDir = findModResourcesDir().resolve("assets/latexcraft/blockstates");
        assertTrue(Files.isDirectory(blockstatesDir), "Missing blockstates dir: " + blockstatesDir);

        for (boolean defineFlag : new boolean[]{false, true}) {
            Deque<Boolean> active = new ArrayDeque<>();
            active.push(Boolean.TRUE);
            Map<String, String> seenLatexTokens = new HashMap<>();
            Set<String> latexBuckets = new HashSet<>();
            int translucentCount = 0;

            String curKey = null;
            List<String> curTokens = new ArrayList<>();

            for (String rawLine : lines) {
                String s = rawLine.trim();
                if (s.startsWith("#ifdef ")) {
                    active.push(active.peek() && defineFlag);
                    continue;
                }
                if (s.startsWith("#else")) {
                    boolean cur = active.pop();
                    boolean parent = active.isEmpty() || active.peek();
                    active.push(parent && !cur);
                    continue;
                }
                if (s.startsWith("#endif")) {
                    active.pop();
                    continue;
                }
                if (!active.peek()) {
                    continue;
                }
                if (s.isEmpty() || s.startsWith("#")) {
                    if (curKey != null && s.isEmpty()) {
                        translucentCount += validateBlockPropsEntry(
                                curKey, curTokens, seenLatexTokens, latexBuckets, blockstatesDir, defineFlag);
                        curKey = null;
                        curTokens.clear();
                    }
                    continue;
                }

                boolean continued = s.endsWith("\\");
                String body = continued ? s.substring(0, s.length() - 1).trim() : s;
                if (body.contains("=") && (body.startsWith("block.") || body.startsWith("layer."))) {
                    if (curKey != null) {
                        translucentCount += validateBlockPropsEntry(
                                curKey, curTokens, seenLatexTokens, latexBuckets, blockstatesDir, defineFlag);
                        curTokens.clear();
                    }
                    int eq = body.indexOf('=');
                    curKey = body.substring(0, eq).trim();
                    addWhitespaceTokens(body.substring(eq + 1), curTokens);
                } else if (curKey != null) {
                    addWhitespaceTokens(body, curTokens);
                }
                if (!continued && curKey != null) {
                    translucentCount += validateBlockPropsEntry(
                            curKey, curTokens, seenLatexTokens, latexBuckets, blockstatesDir, defineFlag);
                    curKey = null;
                    curTokens.clear();
                }
            }
            if (curKey != null) {
                translucentCount += validateBlockPropsEntry(
                        curKey, curTokens, seenLatexTokens, latexBuckets, blockstatesDir, defineFlag);
            }

            assertEquals(1, translucentCount, "Expected exactly 1 active layer.translucent for flag=" + defineFlag);
            assertTrue(
                    seenLatexTokens.size() >= 45,
                    "Expected >= 45 latexcraft:* entries in block.properties, got " + seenLatexTokens.size()
            );
            assertTrue(
                    latexBuckets.size() >= 20,
                    "Expected >= 20 distinct block.* buckets for latexcraft:*, got " + latexBuckets.size()
            );
        }
    }

    @Test
    void blissWorld0LatexDimensionPassesHaveFullParityValidIncludesZeroBomAndZeroNegativePowUb()
            throws IOException {
        Path shadersDir = findShadersDir();
        Path dimProps = shadersDir.resolve("dimension.properties");
        assertTrue(Files.isRegularFile(dimProps), "Missing shaders/dimension.properties");
        String dimPropsText = Files.readString(dimProps, StandardCharsets.UTF_8);
        assertTrue(
                dimPropsText.contains("dimension.world0_Latex_Dimension = latexcraft:latex_dimension"),
                "dimension.properties must map world0_Latex_Dimension to latexcraft:latex_dimension"
        );

        Path w0 = shadersDir.resolve("world0");
        Path wl = shadersDir.resolve("world0_Latex_Dimension");
        assertTrue(Files.isDirectory(w0), "Missing shaders/world0");
        assertTrue(Files.isDirectory(wl), "Missing shaders/world0_Latex_Dimension");

        List<String> w0Files = listFileNames(w0);
        List<String> wlFiles = listFileNames(wl);
        assertTrue(w0Files.size() >= 90, "Unexpected world0 file count: " + w0Files.size());
        assertTrue(wlFiles.size() >= 96, "Unexpected world0_Latex_Dimension file count: " + wlFiles.size());

        for (String passName : w0Files) {
            assertTrue(Files.isRegularFile(wl.resolve(passName)), "Missing world0 pass in Latex Dimension: " + passName);
        }

        for (String fileName : wlFiles) {
            Path shaderFile = wl.resolve(fileName);
            byte[] raw = Files.readAllBytes(shaderFile);
            assertFalse(hasUtf8Bom(raw), "UTF-8 BOM in " + fileName);
            String text = new String(raw, StandardCharsets.UTF_8);

            // Check direct #includes resolve
            Matcher incMatcher = INCLUDE_PATTERN.matcher(text);
            while (incMatcher.find()) {
                Path target = resolveInclude(shadersDir, shaderFile, incMatcher.group(1));
                assertTrue(Files.isRegularFile(target), "Broken #include " + incMatcher.group(1) + " in " + fileName);
            }

            // Strip comments and check preprocessor + delimiter balance
            String stripped = LINE_COMMENT.matcher(BLOCK_COMMENT.matcher(text).replaceAll("")).replaceAll("");
            int ifDepth = 0;
            for (String line : stripped.lines().toList()) {
                String trimmed = line.trim();
                if (PREPROC_IF.matcher(trimmed).find()) {
                    ifDepth++;
                } else if (PREPROC_ENDIF.matcher(trimmed).find()) {
                    ifDepth--;
                    assertTrue(ifDepth >= 0, "Negative #endif depth in " + fileName);
                }
            }
            assertEquals(0, ifDepth, "Unbalanced #if/#endif in " + fileName);
            assertEquals(countChar(stripped, '{'), countChar(stripped, '}'), "Unbalanced {} in " + fileName);
            assertEquals(countChar(stripped, '('), countChar(stripped, ')'), "Unbalanced () in " + fileName);

            // Verify zero Vulkan SPIR-V negative-base pow() UB traps in our custom dimension shaders
            if (CUSTOM_LATEX_SHADERS.contains(fileName)) {
                Matcher negPow = NEG_BASE_POW.matcher(stripped);
                if (negPow.find()) {
                    fail("Potential Vulkan SPIR-V negative-base pow() UB in " + fileName + ": " + negPow.group());
                }
            }

            // Check #version parity & expanded DRAWBUFFERS/RENDERTARGETS parity against world0
            Path w0Counterpart = w0.resolve(fileName);
            if (Files.isRegularFile(w0Counterpart)) {
                String w0FirstLine = Files.readString(w0Counterpart, StandardCharsets.UTF_8)
                        .lines().findFirst().orElse("");
                String wlFirstLine = text.lines().findFirst().orElse("");
                assertEquals(w0FirstLine, wlFirstLine, "#version header mismatch in " + fileName);

                List<String> w0Rts = extractRenderTargets(expandIncludes(shadersDir, w0Counterpart, 0));
                List<String> wlRts = extractRenderTargets(expandIncludes(shadersDir, shaderFile, 0));
                if (fileName.equals("gbuffers_textured.fsh") || fileName.equals("gbuffers_textured_lit.fsh")) {
                    assertEquals(List.of("/* RENDERTARGETS:2,9,11 */"), wlRts, "Particle RT mismatch in " + fileName);
                } else {
                    assertEquals(w0Rts, wlRts, "Expanded DRAWBUFFERS/RENDERTARGETS mismatch in " + fileName);
                }
            }
        }
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static int validateBlockPropsEntry(
            String key,
            List<String> tokens,
            Map<String, String> seenLatexTokens,
            Set<String> latexBuckets,
            Path blockstatesDir,
            boolean defineFlag
    ) throws IOException {
        if ("layer.translucent".equals(key)) {
            for (String required : REQUIRED_TRANSLUCENT_LATEX_BLOCKS) {
                assertTrue(
                        tokens.contains(required),
                        "layer.translucent missing " + required + " under defineFlag=" + defineFlag
                );
            }
            return 1;
        }
        if (!key.startsWith("block.")) {
            return 0;
        }
        for (String token : tokens) {
            if (!token.startsWith("latexcraft:")) {
                continue;
            }
            String existing = seenLatexTokens.putIfAbsent(token, key);
            assertEquals(
                    null,
                    existing,
                    "Duplicate latexcraft token " + token + " in " + existing + " and " + key + " (flag=" + defineFlag + ")"
            );
            latexBuckets.add(key);

            String[] parts = token.split(":");
            assertTrue(parts.length >= 2, "Malformed token: " + token);
            String blockPath = parts[1];
            Path bsFile = blockstatesDir.resolve(blockPath + ".json");
            assertTrue(Files.isRegularFile(bsFile), "Missing blockstate JSON for " + token + " at " + bsFile);

            if (parts.length > 2) {
                JsonObject root = JsonParser.parseString(Files.readString(bsFile, StandardCharsets.UTF_8))
                        .getAsJsonObject();
                JsonObject variants = root.getAsJsonObject("variants");
                assertNotNull(variants, "Blockstate has no variants map: " + bsFile.getFileName());
                for (int i = 2; i < parts.length; i++) {
                    String propKv = parts[i];
                    boolean found = false;
                    for (String variantKey : variants.keySet()) {
                        for (String segment : variantKey.split(",")) {
                            if (segment.equals(propKv)) {
                                found = true;
                                break;
                            }
                        }
                        if (found) {
                            break;
                        }
                    }
                    assertTrue(found, "Blockstate property " + propKv + " not found in " + bsFile.getFileName());
                }
            }
        }
        return 0;
    }

    private static void addWhitespaceTokens(String text, List<String> dest) {
        for (String tok : text.trim().split("\\s+")) {
            if (!tok.isEmpty()) {
                dest.add(tok);
            }
        }
    }

    private static Path findShadersDir() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 6 && cur != null; i++) {
            Path candidate = cur.resolve("shaders");
            if (Files.isRegularFile(candidate.resolve("block.properties"))) {
                return candidate;
            }
            cur = cur.getParent();
        }
        fail("Could not locate repo shaders/ directory from " + Path.of("").toAbsolutePath());
        return Path.of("shaders");
    }

    private static Path findModResourcesDir() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 5 && cur != null; i++) {
            Path direct = cur.resolve("src/main/resources");
            if (Files.isDirectory(direct.resolve("assets/latexcraft"))) {
                return direct;
            }
            Path nested = cur.resolve("port/mods-src/latexcraft/src/main/resources");
            if (Files.isDirectory(nested.resolve("assets/latexcraft"))) {
                return nested;
            }
            cur = cur.getParent();
        }
        fail("Could not locate latexcraft src/main/resources directory");
        return Path.of("src/main/resources");
    }

    private static List<String> listFileNames(Path dir) throws IOException {
        try (Stream<Path> s = Files.list(dir)) {
            return s.filter(Files::isRegularFile)
                    .map(p -> p.getFileName().toString())
                    .sorted()
                    .toList();
        }
    }

    private static Path resolveInclude(Path shadersDir, Path currentFile, String includePath) {
        if (includePath.startsWith("/")) {
            return shadersDir.resolve(includePath.substring(1));
        }
        return currentFile.getParent().resolve(includePath);
    }

    private static String expandIncludes(Path shadersDir, Path file, int depth) throws IOException {
        assertTrue(depth < 20, "Shader #include cycle detected at " + file);
        StringBuilder sb = new StringBuilder();
        for (String line : Files.readAllLines(file, StandardCharsets.UTF_8)) {
            Matcher m = INCLUDE_PATTERN.matcher(line);
            if (m.find()) {
                Path target = resolveInclude(shadersDir, file, m.group(1));
                assertTrue(Files.isRegularFile(target), "Missing nested #include " + m.group(1) + " from " + file);
                sb.append(expandIncludes(shadersDir, target, depth + 1)).append('\n');
            } else {
                sb.append(line).append('\n');
            }
        }
        return sb.toString();
    }

    private static List<String> extractRenderTargets(String glsl) {
        List<String> rts = new ArrayList<>();
        Matcher m = RT_PATTERN.matcher(glsl);
        while (m.find()) {
            rts.add(m.group());
        }
        return rts;
    }

    private static int countChar(String s, char target) {
        int count = 0;
        for (int i = 0; i < s.length(); i++) {
            if (s.charAt(i) == target) {
                count++;
            }
        }
        return count;
    }

    private static boolean hasUtf8Bom(byte[] bytes) {
        return bytes.length >= 3
                && (bytes[0] & 0xFF) == 0xEF
                && (bytes[1] & 0xFF) == 0xBB
                && (bytes[2] & 0xFF) == 0xBF;
    }

    private static byte[] loadClassBytes(Class<?> clazz) throws IOException {
        String resourcePath = clazz.getName().replace('.', '/') + ".class";
        try (InputStream in = clazz.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, "Unable to read bytecode for " + resourcePath);
            return in.readAllBytes();
        }
    }

    /** Parses JVMS constant-pool {@code CONSTANT_Class} entries from raw {@code .class} bytes. */
    private static Set<String> parseConstantPoolClassNames(byte[] classBytes) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            int magic = in.readInt();
            assertEquals(0xCAFEBABE, magic, "Invalid Java classfile magic");
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();

            String[] utf8 = new String[cpCount];
            List<Integer> classNameIndices = new ArrayList<>();

            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8[i] = in.readUTF(); // CONSTANT_Utf8
                    case 3, 4 -> in.skipBytes(4); // Integer, Float
                    case 5, 6 -> {
                        in.skipBytes(8); // Long, Double occupy 2 slots
                        i++;
                    }
                    case 7 -> classNameIndices.add(in.readUnsignedShort()); // CONSTANT_Class
                    case 8, 16, 19, 20 -> in.skipBytes(2); // String, MethodType, Module, Package
                    case 9, 10, 11, 12, 17, 18 -> in.skipBytes(4); // Fieldref..InvokeDynamic
                    case 15 -> in.skipBytes(3); // MethodHandle
                    default -> fail("Unsupported constant pool tag " + tag + " at index " + i);
                }
            }

            Set<String> classNames = new HashSet<>();
            for (int idx : classNameIndices) {
                if (idx > 0 && idx < cpCount && utf8[idx] != null) {
                    classNames.add(utf8[idx]);
                }
            }
            return classNames;
        }
    }
}
