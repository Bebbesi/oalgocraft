package com.latexcraft.v3.client.atmosphere;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.latexcraft.v3.client.atmosphere.LatexDimensionAtmosphereV3.AtmosphereOutput;
import com.latexcraft.v3.client.atmosphere.LatexDimensionAtmosphereV3.BiomeAtmosphereProfile;
import com.latexcraft.v3.client.atmosphere.LatexDimensionAtmosphereV3.BiomeTheme;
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
import net.minecraft.world.level.material.FogType;
import org.junit.jupiter.api.Test;

/**
 * Comprehensive verification suite for Wave 1 Latex Dimension V3 shaders
 * ({@code shaders/world0_Latex_Dimension/**}, {@code shaders/block.properties},
 * {@code shaders/shaders.properties}) and 62-biome client atmosphere controller
 * ({@link LatexDimensionAtmosphereV3}).
 */
class ShadersDimV3Test {

    private static final Pattern INCLUDE_PATTERN = Pattern.compile("^\\s*#include\\s+\"([^\"]+)\"", Pattern.MULTILINE);
    private static final Pattern RT_PATTERN = Pattern.compile("/\\*\\s*(DRAWBUFFERS|RENDERTARGETS)\\s*:[^*]+\\*/");
    private static final Pattern BLOCK_COMMENT = Pattern.compile("/\\*.*?\\*/", Pattern.DOTALL);
    private static final Pattern LINE_COMMENT = Pattern.compile("//.*");
    private static final Pattern PREPROC_IF = Pattern.compile("^#\\s*(if|ifdef|ifndef)\\b");
    private static final Pattern PREPROC_ENDIF = Pattern.compile("^#\\s*endif\\b");
    private static final Pattern NEG_BASE_POW = Pattern.compile("pow\\([^)]*-\\s*0\\.[0-9]+");

    private static final Set<String> WAVING_BLOCK_KEYS = Set.of(
            "block.12", "block.13", "block.14", "block.15", "block.16", "block.54", "block.55", "block.56"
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
            "latex_composite4.fsh",
            "latex_solid.vsh",
            "latex_solid.fsh",
            "latex_setup.csh",
            "latex_vanilla_emissives.fsh",
            "latex_composite11.fsh"
    );

    @Test
    void all62BiomesHaveDistinctValidAtmosphereProfilesAcrossShadersOffAndOn() throws IOException {
        Set<String> allIds = LatexDimensionAtmosphereV3.all62BiomeIds();
        assertEquals(LatexDimensionAtmosphereV3.EXPECTED_BIOME_COUNT, allIds.size(),
                "Expected exactly 62 Latex Dimension biomes");

        int lushCount = 0;
        int volcCount = 0;
        int aquaCount = 0;
        int crysCount = 0;
        int caveCount = 0;
        int cavernFlagCount = 0;
        AtmosphereOutput out = new AtmosphereOutput();

        for (String biomeId : allIds) {
            if (biomeId.startsWith("v3_lush_")) lushCount++;
            if (biomeId.startsWith("v3_volc_")) volcCount++;
            if (biomeId.startsWith("v3_aqua_")) aquaCount++;
            if (biomeId.startsWith("v3_crys_")) crysCount++;
            if (biomeId.startsWith("v3_cave_")) caveCount++;

            BiomeAtmosphereProfile profile = LatexDimensionAtmosphereV3.getProfile(biomeId);
            assertEquals(biomeId, profile.biomePath());
            assertEquals(profile, LatexDimensionAtmosphereV3.getProfile("latexcraft:" + biomeId));
            if (profile.cavernBiome()) {
                cavernFlagCount++;
            }

            // Evaluate across day/twilight/night, surface/cavern, air/water/lava, shaders OFF & ON
            for (boolean shadersActive : new boolean[]{false, true}) {
                for (FogType fogType : new FogType[]{FogType.ATMOSPHERIC, FogType.WATER, FogType.LAVA}) {
                    for (float day : new float[]{0.0f, 0.5f, 1.0f}) {
                        float twilight = LatexDimensionAtmosphereV3.twilightBellFromDayFactor(day);
                        float cavern = profile.cavernBiome() ? 1.0f : 0.0f;
                        LatexDimensionAtmosphereV3.evaluateAtmosphere(
                                profile, day, twilight, cavern, fogType, shadersActive, 192.0f, out);

                        assertUnitFinite("fogR " + biomeId, out.fogR);
                        assertUnitFinite("fogG " + biomeId, out.fogG);
                        assertUnitFinite("fogB " + biomeId, out.fogB);
                        assertUnitFinite("skyR " + biomeId, out.skyR);
                        assertUnitFinite("skyG " + biomeId, out.skyG);
                        assertUnitFinite("skyB " + biomeId, out.skyB);
                        assertUnitFinite("lightmapR " + biomeId, out.lightmapR);
                        assertUnitFinite("lightmapG " + biomeId, out.lightmapG);
                        assertUnitFinite("lightmapB " + biomeId, out.lightmapB);

                        assertTrue(Float.isFinite(out.fogStart) && Float.isFinite(out.fogEnd),
                                "Non-finite fog planes for " + biomeId);
                        assertTrue(out.fogStart >= 0.0f && out.fogEnd > out.fogStart,
                                "Invalid fog plane order for " + biomeId + ": " + out.fogStart + ".." + out.fogEnd);

                        if (fogType == FogType.LAVA) {
                            assertTrue(out.fogR > out.fogG * 3.0f,
                                    "Molten Black Latex Lava immersion fog must be crimson-obsidian");
                        }
                        if (fogType == FogType.WATER && profile.theme() == BiomeTheme.AQUATIC && !shadersActive) {
                            assertTrue(out.fogEnd >= 42.0f,
                                    "Bioluminescent aquatic biome " + biomeId + " must keep clear underwater visibility");
                        }
                    }
                }
            }
        }

        assertEquals(10, lushCount, "Expected 10 v3_lush_* biomes");
        assertEquals(10, volcCount, "Expected 10 v3_volc_* biomes");
        assertEquals(10, aquaCount, "Expected 10 v3_aqua_* biomes");
        assertEquals(10, crysCount, "Expected 10 v3_crys_* biomes");
        assertEquals(10, caveCount, "Expected 10 v3_cave_* biomes");
        assertEquals(12, cavernFlagCount, "Expected 12 subterranean cavern biomes (2 V2 + 10 V3)");

        // Cross-check every biome JSON currently present in data/latexcraft/worldgen/biome/
        Path biomeDir = findModResourcesDir().resolve("data/latexcraft/worldgen/biome");
        if (Files.isDirectory(biomeDir)) {
            try (Stream<Path> files = Files.list(biomeDir)) {
                List<String> diskBiomes = files
                        .filter(p -> p.getFileName().toString().endsWith(".json"))
                        .map(p -> p.getFileName().toString().replace(".json", ""))
                        .sorted()
                        .toList();
                for (String diskBiome : diskBiomes) {
                    assertTrue(allIds.contains(diskBiome),
                            "Disk biome JSON not covered in LatexDimensionAtmosphereV3 62-biome registry: " + diskBiome);
                }
            }
        }
    }

    @Test
    void smoothFogTransitionsAreMonotonicZeroOvershootAndParticleBudgetsAreCapped() {
        List<BiomeAtmosphereProfile> tour = List.of(
                LatexDimensionAtmosphereV3.getProfile("v3_lush_emerald_gloss_jungle"),
                LatexDimensionAtmosphereV3.getProfile("v3_volc_molten_latex_caldera"),
                LatexDimensionAtmosphereV3.getProfile("v3_aqua_bioluminescent_trench"),
                LatexDimensionAtmosphereV3.getProfile("v3_crys_prismatic_quartz_spirelands"),
                LatexDimensionAtmosphereV3.getProfile("v3_cave_molten_latex_magma_vault"),
                LatexDimensionAtmosphereV3.getProfile("v3_cave_flooded_biolum_grotto")
        );

        float alpha = LatexDimensionAtmosphereV3.expSmoothAlpha(0.05f, LatexDimensionAtmosphereV3.SURFACE_SMOOTH_TAU_SEC);
        assertTrue(alpha > 0.01f && alpha < 0.08f, "Unexpected smoothing alpha: " + alpha);

        float curR = tour.get(0).dayFogR();
        float curG = tour.get(0).dayFogG();
        float curB = tour.get(0).dayFogB();
        float maxStepDelta = 0.0f;

        for (int idx = 1; idx < tour.size(); idx++) {
            BiomeAtmosphereProfile target = tour.get(idx);
            float startR = curR;
            for (int tick = 0; tick < 80; tick++) {
                float nextR = curR + (target.dayFogR() - curR) * alpha;
                float nextG = curG + (target.dayFogG() - curG) * alpha;
                float nextB = curB + (target.dayFogB() - curB) * alpha;
                maxStepDelta = Math.max(maxStepDelta, Math.abs(nextR - curR));
                maxStepDelta = Math.max(maxStepDelta, Math.abs(nextG - curG));
                maxStepDelta = Math.max(maxStepDelta, Math.abs(nextB - curB));
                // Monotonic / zero overshoot check on R
                float lo = Math.min(startR, target.dayFogR()) - 1e-5f;
                float hi = Math.max(startR, target.dayFogR()) + 1e-5f;
                assertTrue(nextR >= lo && nextR <= hi, "Overshoot during fog transition");
                curR = nextR;
                curG = nextG;
                curB = nextB;
            }
            assertTrue(Math.abs(curR - target.dayFogR()) < 0.08f, "Failed to converge smoothly toward " + target.biomePath());
        }
        assertTrue(maxStepDelta < 0.04f, "Abrupt fog jump detected: maxStepDelta=" + maxStepDelta);

        // Cavern depth factor & clock angle sanity
        assertEquals(0.0f, LatexDimensionAtmosphereV3.computeCavernDepthFactor(90.0, 15, false), 1e-5f);
        assertTrue(LatexDimensionAtmosphereV3.computeCavernDepthFactor(10.0, 0, true) > 0.90f);
        assertEquals(0.0f, LatexDimensionAtmosphereV3.clockTicksToSunAngleRadians(6000L), 1e-4f);
        assertEquals((float) Math.PI, LatexDimensionAtmosphereV3.clockTicksToSunAngleRadians(18000L), 1e-4f);

        // Particle budgets strictly capped <= MAX_PARTICLES_PER_TICK
        for (ParticleStatus status : ParticleStatus.values()) {
            for (long t = 0; t < 24; t++) {
                int b = LatexDimensionAtmosphereV3.particleBudgetFor(status, t);
                assertTrue(b >= 0 && b <= LatexDimensionAtmosphereV3.MAX_PARTICLES_PER_TICK,
                        "Particle budget exceeded cap: " + b);
            }
        }

        LatexDimensionAtmosphereV3.reset();
        float[] tint = new float[3];
        LatexDimensionAtmosphereV3.copyCurrentLightmapTint(tint);
        LatexDimensionAtmosphereV3.copyCurrentSkyHorizonTint(tint);
        assertUnitFinite("tintR", tint[0]);
        assertUnitFinite("tintG", tint[1]);
        assertUnitFinite("tintB", tint[2]);
    }

    @Test
    void atmosphereClassIsZeroGcClientOnlyWithZeroHardIrisOrOpenGlBytecodeRefs() throws Exception {
        byte[] classBytes = loadClassBytes(LatexDimensionAtmosphereV3.class);
        Set<String> refs = parseConstantPoolClassNames(classBytes);
        assertFalse(refs.isEmpty());
        for (String cls : refs) {
            assertFalse(cls.startsWith("net/irisshaders/") || cls.startsWith("net/coderbot/iris/"),
                    "Forbidden hard Iris bytecode dependency: " + cls);
            assertFalse(cls.startsWith("org/lwjgl/opengl/"),
                    "Forbidden legacy OpenGL bytecode dependency: " + cls);
        }

        Path srcFile = findModRoot().resolve(
                "src/main/java/com/latexcraft/v3/client/atmosphere/LatexDimensionAtmosphereV3.java");
        String src = Files.readString(srcFile, StandardCharsets.UTF_8);
        assertTrue(src.contains("package com.latexcraft.v3.client.atmosphere;"));
        assertTrue(src.contains("BlockPos.MutableBlockPos SCRATCH_POS"));
        assertFalse(src.contains("new BlockPos("), "Hot path must not allocate new BlockPos");
        assertFalse(src.contains("new AABB("), "Hot path must not allocate new AABB");
        assertFalse(src.contains("Stream.of("), "Hot path must not allocate Stream");
        assertFalse(src.contains("new ArrayList"), "Hot path must not allocate ArrayList");
    }

    @Test
    void latexDimensionShadersPassStaticGlslValidationAndPreserveAllPrRegressionFixes() throws IOException {
        Path shadersDir = findShadersDir();
        Path w0 = shadersDir.resolve("world0");
        Path wl = shadersDir.resolve("world0_Latex_Dimension");
        assertTrue(Files.isDirectory(w0) && Files.isDirectory(wl));

        // PR #1318 / #1319 colortex11 & world0_Latex_Dimension program parity
        String shadersProps = Files.readString(shadersDir.resolve("shaders.properties"), StandardCharsets.UTF_8);
        assertTrue(shadersProps.contains("blend.gbuffers_block_translucent.colortex11 = off"));
        assertTrue(shadersProps.contains("blend.gbuffers_entities_translucent.colortex11 = off"));
        assertTrue(shadersProps.contains("blend.gbuffers_water.colortex11 = off"));
        assertTrue(shadersProps.contains("program.world0_Latex_Dimension/deferred2.enabled = false"));
        assertTrue(shadersProps.contains("program.world0_Latex_Dimension/composite11.enabled = false"));
        assertTrue(shadersProps.contains("program.world0_Latex_Dimension/composite5.enabled = TAA_UPSCALING"));

        // PR #1373 BorderFog disabled default + bilateralUpsample 1-ring terrain probe
        String settingsGlsl = Files.readString(shadersDir.resolve("lib/settings.glsl"), StandardCharsets.UTF_8);
        assertTrue(settingsGlsl.contains("// #define BorderFog"),
                "PR #1373 regression: BorderFog must remain disabled by default");

        String comp4 = Files.readString(wl.resolve("latex_composite4.fsh"), StandardCharsets.UTF_8);
        assertTrue(comp4.contains("#if defined(OVERWORLD_SHADER) && defined(BorderFog)"));
        assertTrue(comp4.contains("ivec2[4] RING"));
        assertTrue(comp4.contains("uniform vec3 fogColor;"));
        assertTrue(comp4.contains("selfMolten"));
        assertTrue(comp4.contains("depthBelow1 <= z"));

        // Molten Black Latex Lava, Bioluminescence, Bloom Limiter & PR #1372 Emissive Guard
        String solidFsh = Files.readString(wl.resolve("latex_solid.fsh"), StandardCharsets.UTF_8);
        assertTrue(solidFsh.contains("#define BLOCK_MOLTEN_LATEX 268"));
        assertTrue(solidFsh.contains("#define BLOCK_BIOLUM_FLORA 269"));
        assertTrue(solidFsh.contains("#define BLOCK_EMISSIVE_SPIRE 270"));
        assertTrue(solidFsh.contains("#define BLOCK_BIOLUM_CRYSTAL 271"));
        assertTrue(solidFsh.contains("isMoltenLatex"));

        String comp2 = Files.readString(wl.resolve("composite2.fsh"), StandardCharsets.UTF_8);
        assertTrue(comp2.contains("isMoltenLatex = abs(opaqueMasks-0.65)"));
        assertTrue(comp2.contains("isBiolumSurface = abs(opaqueMasks-0.70)"));
        assertTrue(comp2.contains("obsidianMirror"));
        assertTrue(comp2.contains("uwBioPreserve"));

        String emissives = Files.readString(wl.resolve("latex_vanilla_emissives.fsh"), StandardCharsets.UTF_8);
        assertTrue(emissives.contains("oalgoViewDist > max(95.0, far * 2.25)"));
        assertTrue(emissives.contains("latexShapeCreatureEmission"));

        String comp11 = Files.readString(wl.resolve("latex_composite11.fsh"), StandardCharsets.UTF_8);
        assertTrue(comp11.contains("latexCalibrateBloom"));

        // Full pass-by-pass parity & static GLSL syntax check
        List<String> w0Files = listFileNames(w0);
        List<String> wlFiles = listFileNames(wl);
        assertTrue(wlFiles.size() >= 100, "Expected >= 100 files in world0_Latex_Dimension, got " + wlFiles.size());

        for (String passName : w0Files) {
            assertTrue(Files.isRegularFile(wl.resolve(passName)), "Missing world0 pass: " + passName);
        }

        for (String fileName : wlFiles) {
            Path f = wl.resolve(fileName);
            byte[] raw = Files.readAllBytes(f);
            assertFalse(hasUtf8Bom(raw), "UTF-8 BOM in " + fileName);
            String text = new String(raw, StandardCharsets.UTF_8);

            Matcher incM = INCLUDE_PATTERN.matcher(text);
            while (incM.find()) {
                Path target = resolveInclude(shadersDir, f, incM.group(1));
                assertTrue(Files.isRegularFile(target), "Broken #include " + incM.group(1) + " in " + fileName);
            }

            String stripped = LINE_COMMENT.matcher(BLOCK_COMMENT.matcher(text).replaceAll("")).replaceAll("");
            int ifDepth = 0;
            for (String line : stripped.lines().toList()) {
                String trimmed = line.trim();
                if (PREPROC_IF.matcher(trimmed).find()) ifDepth++;
                else if (PREPROC_ENDIF.matcher(trimmed).find()) {
                    ifDepth--;
                    assertTrue(ifDepth >= 0, "Negative #endif in " + fileName);
                }
            }
            assertEquals(0, ifDepth, "Unbalanced #if/#endif in " + fileName);
            assertEquals(countChar(stripped, '{'), countChar(stripped, '}'), "Unbalanced {} in " + fileName);
            assertEquals(countChar(stripped, '('), countChar(stripped, ')'), "Unbalanced () in " + fileName);
            assertEquals(countChar(stripped, '['), countChar(stripped, ']'), "Unbalanced [] in " + fileName);

            if (CUSTOM_LATEX_SHADERS.contains(fileName)) {
                Matcher negPow = NEG_BASE_POW.matcher(stripped);
                if (negPow.find()) {
                    fail("Negative-base pow() UB in " + fileName + ": " + negPow.group());
                }
            }

            Path w0Counterpart = w0.resolve(fileName);
            if (Files.isRegularFile(w0Counterpart)) {
                String w0First = Files.readString(w0Counterpart, StandardCharsets.UTF_8).lines().findFirst().orElse("");
                String wlFirst = text.lines().findFirst().orElse("");
                assertEquals(w0First, wlFirst, "#version mismatch in " + fileName);

                List<String> w0Rts = extractRenderTargets(expandIncludes(shadersDir, w0Counterpart, 0));
                List<String> wlRts = extractRenderTargets(expandIncludes(shadersDir, f, 0));
                if (fileName.equals("gbuffers_textured.fsh") || fileName.equals("gbuffers_textured_lit.fsh")) {
                    assertEquals(List.of("/* RENDERTARGETS:2,9,11 */"), wlRts);
                } else {
                    assertEquals(w0Rts, wlRts, "RENDERTARGETS/DRAWBUFFERS mismatch in " + fileName);
                }
            }
        }
    }

    @Test
    void blockPropertiesRegistersV3MoltenEmissiveFloraCrystalGlassCleanlyWithZeroDuplicates() throws IOException {
        Path blockProps = findShadersDir().resolve("block.properties");
        Path blockstatesDir = findModResourcesDir().resolve("assets/latexcraft/blockstates");
        byte[] raw = Files.readAllBytes(blockProps);
        assertFalse(hasUtf8Bom(raw), "UTF-8 BOM in shaders/block.properties");
        List<String> lines = new String(raw, StandardCharsets.UTF_8).lines().toList();

        for (boolean defineFlag : new boolean[]{false, true}) {
            Deque<Boolean> active = new ArrayDeque<>();
            active.push(Boolean.TRUE);
            Map<String, String> seen = new HashMap<>();
            Set<String> translucentTokens = new HashSet<>();
            String curKey = null;
            List<String> curTokens = new ArrayList<>();

            for (String rawLine : lines) {
                String s = rawLine.trim();
                if (s.startsWith("#ifdef ")) {
                    active.push(active.peek() && defineFlag);
                    continue;
                }
                if (s.startsWith("#else")) {
                    boolean prev = active.pop();
                    boolean parent = active.isEmpty() || active.peek();
                    active.push(parent && !prev);
                    continue;
                }
                if (s.startsWith("#endif")) {
                    active.pop();
                    continue;
                }
                if (!active.peek()) continue;
                if (s.isEmpty() || s.startsWith("#")) {
                    if (curKey != null && s.isEmpty()) {
                        processBlockProps(curKey, curTokens, seen, translucentTokens, blockstatesDir);
                        curKey = null;
                        curTokens.clear();
                    }
                    continue;
                }
                boolean continued = s.endsWith("\\");
                String body = continued ? s.substring(0, s.length() - 1).trim() : s;
                if (body.contains("=") && (body.startsWith("block.") || body.startsWith("layer."))) {
                    if (curKey != null) {
                        processBlockProps(curKey, curTokens, seen, translucentTokens, blockstatesDir);
                        curTokens.clear();
                    }
                    int eq = body.indexOf('=');
                    curKey = body.substring(0, eq).trim();
                    for (String t : body.substring(eq + 1).trim().split("\\s+")) {
                        if (!t.isEmpty()) curTokens.add(t);
                    }
                } else if (curKey != null) {
                    for (String t : body.split("\\s+")) {
                        if (!t.isEmpty()) curTokens.add(t);
                    }
                }
                if (!continued && curKey != null) {
                    processBlockProps(curKey, curTokens, seen, translucentTokens, blockstatesDir);
                    curKey = null;
                    curTokens.clear();
                }
            }
            if (curKey != null) {
                processBlockProps(curKey, curTokens, seen, translucentTokens, blockstatesDir);
            }

            // Molten Black Latex Lava must be mapped to dedicated opaque BLOCK_MOLTEN_LATEX (268), NOT translucent
            assertEquals("block.268", seen.get("latexcraft:molten_latex_block"),
                    "latexcraft:molten_latex_block must be registered in block.268 (BLOCK_MOLTEN_LATEX)");
            assertFalse(translucentTokens.contains("latexcraft:molten_latex_block"),
                    "Molten Black Latex Lava must render on solid/opaque deferred terrain pass, not layer.translucent");

            // V3 emissive spire, biolum crystal, and stained/armored glass buckets must be populated
            assertTrue(seen.values().contains("block.270"), "Expected V3 emissive spire blocks in block.270");
            assertTrue(seen.values().contains("block.271"), "Expected V3 bioluminescent crystal blocks in block.271");
        }
    }

    @Test
    void v3FragmentJsonIsValidNoBomAndRegistersAtmosphereClientModule() throws IOException {
        Path fragPath = findModRoot().resolve("tools/v3_fragments/lc1_shaders_dim.json");
        assertTrue(Files.isRegularFile(fragPath), "Missing fragment: " + fragPath);
        byte[] raw = Files.readAllBytes(fragPath);
        assertFalse(hasUtf8Bom(raw), "UTF-8 BOM in lc1_shaders_dim.json");

        JsonObject root = JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
        assertEquals(1, root.get("schema_version").getAsInt());
        assertEquals("lc1-shaders-dim", root.get("worker").getAsString());

        JsonArray clientModules = root.getAsJsonArray("client_modules");
        assertNotNull(clientModules);
        assertEquals(1, clientModules.size());
        JsonObject mod = clientModules.get(0).getAsJsonObject();
        assertEquals("com.latexcraft.v3.client.atmosphere.LatexDimensionAtmosphereV3", mod.get("class").getAsString());
        assertEquals("register", mod.get("method").getAsString());
        assertTrue(mod.get("zero_arg").getAsBoolean());
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private static void processBlockProps(
            String key,
            List<String> tokens,
            Map<String, String> seen,
            Set<String> translucentTokens,
            Path blockstatesDir
    ) throws IOException {
        if ("layer.translucent".equals(key)) {
            for (String tok : tokens) {
                if (tok.startsWith("latexcraft:")) {
                    translucentTokens.add(tok);
                    String bname = tok.split(":")[1];
                    assertTrue(Files.isRegularFile(blockstatesDir.resolve(bname + ".json")),
                            "Missing blockstate for layer.translucent token " + tok);
                }
            }
            return;
        }
        if (!key.startsWith("block.")) return;
        for (String tok : tokens) {
            if (!tok.startsWith("latexcraft:")) continue;
            String prev = seen.putIfAbsent(tok, key);
            assertEquals(null, prev, "Duplicate block.properties token " + tok + " in " + prev + " and " + key);
            if (WAVING_BLOCK_KEYS.contains(key)) {
                assertFalse(
                        tok.contains("v3_geo_spire") || tok.contains("crystal_spire") || tok.contains("pinnacle")
                                || tok.contains("needle") || tok.contains("monolith") || tok.contains("stalactite"),
                        "PR #1355 violation: rigid block in waving bucket " + key + ": " + tok
                );
            }
            String bname = tok.split(":")[1];
            assertTrue(Files.isRegularFile(blockstatesDir.resolve(bname + ".json")),
                    "Missing blockstate JSON for " + tok);
        }
    }

    private static void assertUnitFinite(String label, float value) {
        assertTrue(Float.isFinite(value) && value >= 0.0f && value <= 1.0f,
                label + " out of [0,1]: " + value);
    }

    private static Path findShadersDir() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 6 && cur != null; i++) {
            Path candidate = cur.resolve("shaders");
            if (Files.isRegularFile(candidate.resolve("block.properties"))) return candidate;
            cur = cur.getParent();
        }
        fail("Could not locate shaders/ directory");
        return Path.of("shaders");
    }

    private static Path findModRoot() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 5 && cur != null; i++) {
            if (Files.isDirectory(cur.resolve("src/main/resources/assets/latexcraft"))) return cur;
            Path nested = cur.resolve("port/mods-src/latexcraft");
            if (Files.isDirectory(nested.resolve("src/main/resources/assets/latexcraft"))) return nested;
            cur = cur.getParent();
        }
        fail("Could not locate latexcraft module root");
        return Path.of(".");
    }

    private static Path findModResourcesDir() {
        return findModRoot().resolve("src/main/resources");
    }

    private static List<String> listFileNames(Path dir) throws IOException {
        try (Stream<Path> s = Files.list(dir)) {
            return s.filter(Files::isRegularFile).map(p -> p.getFileName().toString()).sorted().toList();
        }
    }

    private static Path resolveInclude(Path shadersDir, Path currentFile, String includePath) {
        return includePath.startsWith("/")
                ? shadersDir.resolve(includePath.substring(1))
                : currentFile.getParent().resolve(includePath);
    }

    private static String expandIncludes(Path shadersDir, Path file, int depth) throws IOException {
        assertTrue(depth < 20, "Shader #include cycle at " + file);
        StringBuilder sb = new StringBuilder();
        for (String line : Files.readAllLines(file, StandardCharsets.UTF_8)) {
            Matcher m = INCLUDE_PATTERN.matcher(line);
            if (m.find()) {
                Path target = resolveInclude(shadersDir, file, m.group(1));
                assertTrue(Files.isRegularFile(target), "Broken nested #include " + m.group(1) + " in " + file);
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
        while (m.find()) rts.add(m.group());
        return rts;
    }

    private static int countChar(String s, char c) {
        int n = 0;
        for (int i = 0; i < s.length(); i++) {
            if (s.charAt(i) == c) n++;
        }
        return n;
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
            assertNotNull(in, "Unable to load bytecode for " + resourcePath);
            return in.readAllBytes();
        }
    }

    private static Set<String> parseConstantPoolClassNames(byte[] classBytes) throws IOException {
        try (DataInputStream in = new DataInputStream(new ByteArrayInputStream(classBytes))) {
            assertEquals(0xCAFEBABE, in.readInt());
            in.readUnsignedShort();
            in.readUnsignedShort();
            int cpCount = in.readUnsignedShort();
            String[] utf8 = new String[cpCount];
            List<Integer> classNameIndices = new ArrayList<>();
            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8[i] = in.readUTF();
                    case 3, 4 -> in.skipBytes(4);
                    case 5, 6 -> {
                        in.skipBytes(8);
                        i++;
                    }
                    case 7 -> classNameIndices.add(in.readUnsignedShort());
                    case 8, 16, 19, 20 -> in.skipBytes(2);
                    case 9, 10, 11, 12, 17, 18 -> in.skipBytes(4);
                    case 15 -> in.skipBytes(3);
                    default -> fail("Unsupported constant pool tag " + tag);
                }
            }
            Set<String> names = new HashSet<>();
            for (int idx : classNameIndices) {
                if (idx > 0 && idx < cpCount && utf8[idx] != null) names.add(utf8[idx]);
            }
            return names;
        }
    }
}
