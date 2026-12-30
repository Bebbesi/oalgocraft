package com.latexcraft.client;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Full-mod seamless tiling &amp; Studio LabPBR 1.3 perfection audit covering 100% of block textures
 * under {@code assets/latexcraft/textures/block/}.
 *
 * <p>Validates:
 * <ul>
 *   <li>Exact 1:1 diffuse / {@code _n.png} / {@code _s.png} parity (and animated {@code .mcmeta}
 *       frame-lock parity) with zero orphan maps and power-of-two dimensions.</li>
 *   <li>Every full-block opaque texture discovered from {@code models/block/*.json} passes both
 *       absolute wrap-seam bounds ({@code < 8.0}) and seam-to-interior jump-ratio bounds
 *       ({@code <= 1.35x}), catching hidden wrap discontinuities even on dark/low-contrast surfaces.</li>
 *   <li>Every full-tiling opaque block keeps seamless LabPBR {@code _s.png} material boundaries
 *       ({@code < 8.0} mean 4-channel edge delta), preventing metal/dielectric boundary cliffs.</li>
 *   <li>Every {@code _n.png} maintains Studio Bliss-safe calmness, neutral mean, valid AO, valid
 *       POM height, and valid unit-hemisphere tangent-space normals.</li>
 *   <li>Every {@code _s.png} enforces LabPBR 1.3 metallic/dielectric smoothness caps, valid F0/alpha
 *       ranges, and zero emissive-on-transparent cutout halo leaks.</li>
 *   <li>Tight regression lock-ins on all 24 textures perfected during the {@code v1.0.61} audit.</li>
 * </ul>
 */
class SeamlessTilingAndLabPbrAuditTest {

    private static final double MAX_DIFFUSE_SEAM = 8.0;
    private static final double MAX_SEAM_JUMP_RATIO = 1.35;
    private static final double MAX_SPECULAR_WRAP_SEAM = 8.0;

    private static final double MAX_NORMAL_CHANNEL_STD = 16.0;
    private static final double MAX_NORMAL_MEAN_DRIFT = 4.0;
    private static final int MIN_NORMAL_CHANNEL = 90;
    private static final int MAX_NORMAL_CHANNEL = 166;
    private static final int MIN_NORMAL_AO = 128;
    private static final double MAX_NORMAL_XY_LEN_SQ = 0.99;

    private static final int METAL_F0_THRESHOLD = 230;
    private static final int MAX_METALLIC_SMOOTHNESS = 210;
    private static final int MAX_DIELECTRIC_SMOOTHNESS = 245;

    /**
     * Standard Minecraft full-block parent models whose textures tile edge-to-edge on cube faces.
     */
    private static final Set<String> FULL_CUBE_PARENTS = Set.of(
            "block/cube_all",
            "block/cube_column",
            "block/cube_column_horizontal",
            "block/cube_bottom_top",
            "block/cube_top",
            "block/cube",
            "block/orientable",
            "block/orientable_with_bottom",
            "block/slab",
            "block/slab_top",
            "block/stairs",
            "block/inner_stairs",
            "block/outer_stairs",
            "block/wall_post",
            "block/wall_side",
            "block/wall_side_tall",
            "block/wall_inventory",
            "block/carpet"
    );

    /**
     * Directional top-turf-to-bottom-soil side textures that intentionally differ top-vs-bottom
     * and tile horizontally only.
     */
    private static final Set<String> HORIZONTAL_ONLY_SIDE_CAPS = Set.of(
            "dim_rubber_grass_side",
            "glossy_obsidian_turf_side"
    );

    /**
     * Full-tiling opaque textures perfected in the v1.0.61 audit, locked to strict sub-1.5px seams.
     */
    private static final List<String> V61_PERFECTED_2D_TEXTURES = List.of(
            "padded_latex_block",
            "rubber_steel_block",
            "glossy_obsidian_turf_top",
            "glossy_obsidian_turf_bottom",
            "dim_rubber_grass_top",
            "giant_latex_mushroom_cap_top",
            "giant_rose_mushroom_cap_bottom",
            "padded_cell_wall",
            "padded_cell_wall_top",
            "quilted_obsidian_latex",
            "pearlescent_latex_shale",
            "hazard_striped_concrete_top",
            "rubber_waste_rock",
            "crimson_crystal_cluster",
            "latex_specimen_jar_core"
    );

    /**
     * Horizontal-tiling textures perfected in the v1.0.61 audit, locked to strict sub-1.5px X seams.
     */
    private static final List<String> V61_PERFECTED_1D_X_TEXTURES = List.of(
            "glossy_obsidian_turf_side",
            "dim_rubber_grass_side",
            "chrome_latex_log",
            "latex_tree_log",
            "giant_rose_mushroom_cap_side",
            "giant_rose_mushroom_stem"
    );

    private static Path assetsDir;
    private static Path blockTexDir;
    private static Path blockModelDir;

    @BeforeAll
    static void locateAssets() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null
                && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft/textures/block"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft assets directory");
        assetsDir = candidate.resolve("src/main/resources/assets/latexcraft");
        blockTexDir = assetsDir.resolve("textures/block");
        blockModelDir = assetsDir.resolve("models/block");
    }

    @Test
    void everyBlockDiffuseTextureHasMatchingLabPbrMapsAndAnimatedMcmetaParity() throws IOException {
        List<Path> diffuses = listDiffuseTextures();
        List<Path> normals = listWithSuffix("_n.png");
        List<Path> speculars = listWithSuffix("_s.png");

        assertTrue(diffuses.size() >= 190,
                "Expected full latexcraft block texture suite (>=190 diffuse PNGs), found " + diffuses.size());
        assertEquals(diffuses.size(), normals.size(),
                "Diffuse vs _n.png count mismatch: diffuse=" + diffuses.size() + ", _n=" + normals.size());
        assertEquals(diffuses.size(), speculars.size(),
                "Diffuse vs _s.png count mismatch: diffuse=" + diffuses.size() + ", _s=" + speculars.size());

        List<String> violations = new ArrayList<>();
        for (Path diffPath : diffuses) {
            String stem = stripPng(diffPath.getFileName().toString());
            Path normPath = blockTexDir.resolve(stem + "_n.png");
            Path specPath = blockTexDir.resolve(stem + "_s.png");
            if (!Files.isRegularFile(normPath)) {
                violations.add("Missing _n.png for " + stem);
                continue;
            }
            if (!Files.isRegularFile(specPath)) {
                violations.add("Missing _s.png for " + stem);
                continue;
            }

            BufferedImage diff = ImageIO.read(diffPath.toFile());
            BufferedImage norm = ImageIO.read(normPath.toFile());
            BufferedImage spec = ImageIO.read(specPath.toFile());
            if (diff == null || norm == null || spec == null) {
                violations.add("Unreadable PNG triplet for " + stem);
                continue;
            }

            int w = diff.getWidth();
            int h = diff.getHeight();
            boolean validDims = isPowerOfTwo(w) && (isPowerOfTwo(h) || (h > w && h % w == 0));
            if (!validDims) {
                violations.add(stem + ": non-PoT dimensions " + w + "x" + h);
            }
            if (norm.getWidth() != w || norm.getHeight() != h) {
                violations.add(stem + "_n.png dimension mismatch: " + norm.getWidth() + "x" + norm.getHeight()
                        + " vs " + w + "x" + h);
            }
            if (spec.getWidth() != w || spec.getHeight() != h) {
                violations.add(stem + "_s.png dimension mismatch: " + spec.getWidth() + "x" + spec.getHeight()
                        + " vs " + w + "x" + h);
            }

            Path diffMeta = blockTexDir.resolve(stem + ".png.mcmeta");
            if (Files.isRegularFile(diffMeta)) {
                Path normMeta = blockTexDir.resolve(stem + "_n.png.mcmeta");
                Path specMeta = blockTexDir.resolve(stem + "_s.png.mcmeta");
                if (!Files.isRegularFile(normMeta) || !Files.isRegularFile(specMeta)) {
                    violations.add(stem + ": missing matching _n/_s .png.mcmeta for animated texture");
                } else {
                    String baseJson = Files.readString(diffMeta, StandardCharsets.UTF_8).trim();
                    String normJson = Files.readString(normMeta, StandardCharsets.UTF_8).trim();
                    String specJson = Files.readString(specMeta, StandardCharsets.UTF_8).trim();
                    if (!baseJson.equals(normJson) || !baseJson.equals(specJson)) {
                        violations.add(stem + ": _n/_s .mcmeta animation metadata drifted from diffuse .mcmeta");
                    }
                }
            }
        }

        assertTrue(violations.isEmpty(),
                "Block texture / LabPBR parity violations (" + violations.size() + "):\n  "
                        + String.join("\n  ", violations));
    }

    @Test
    void allFullBlockOpaqueTexturesPassStrictSeamlessTilingAndJumpRatioBounds() throws IOException {
        Set<String> fullCubeStems = discoverFullCubeBlockTextures();
        List<String> auditedFullOpaque = new ArrayList<>();
        List<String> violations = new ArrayList<>();

        for (String stem : fullCubeStems) {
            Path diffPath = blockTexDir.resolve(stem + ".png");
            if (!Files.isRegularFile(diffPath)) {
                continue;
            }
            BufferedImage img = ImageIO.read(diffPath.toFile());
            assertNotNull(img, "Unreadable diffuse PNG: " + stem);
            if (!isFullyOpaque(img)) {
                continue;
            }
            auditedFullOpaque.add(stem);

            SeamMetrics m = measureSeam(img);
            boolean horizOnly = HORIZONTAL_ONLY_SIDE_CAPS.contains(stem);

            if (m.dx >= MAX_DIFFUSE_SEAM || m.jumpX > MAX_SEAM_JUMP_RATIO) {
                violations.add(String.format(
                        Locale.ROOT,
                        "%s [X]: dx=%.2f (limit<%.1f), jumpX=%.2fx (limit<=%.2fx)",
                        stem, m.dx, MAX_DIFFUSE_SEAM, m.jumpX, MAX_SEAM_JUMP_RATIO
                ));
            }
            if (!horizOnly && (m.dy >= MAX_DIFFUSE_SEAM || m.jumpY > MAX_SEAM_JUMP_RATIO)) {
                violations.add(String.format(
                        Locale.ROOT,
                        "%s [Y]: dy=%.2f (limit<%.1f), jumpY=%.2fx (limit<=%.2fx)",
                        stem, m.dy, MAX_DIFFUSE_SEAM, m.jumpY, MAX_SEAM_JUMP_RATIO
                ));
            }
        }

        assertTrue(auditedFullOpaque.size() >= 75,
                "Expected >= 75 full-block opaque textures discovered from models/block, found "
                        + auditedFullOpaque.size());
        assertTrue(violations.isEmpty(),
                "Full-block opaque seamless tiling violations (" + violations.size() + "/" + auditedFullOpaque.size()
                        + "):\n  " + String.join("\n  ", violations));
    }

    @Test
    void allFullTilingOpaqueBlocksKeepSeamlessLabPbrSpecularBoundaries() throws IOException {
        Set<String> fullCubeStems = discoverFullCubeBlockTextures();
        List<String> violations = new ArrayList<>();
        int checked = 0;

        for (String stem : fullCubeStems) {
            if (HORIZONTAL_ONLY_SIDE_CAPS.contains(stem)) {
                continue;
            }
            Path diffPath = blockTexDir.resolve(stem + ".png");
            if (!Files.isRegularFile(diffPath)) {
                continue;
            }
            BufferedImage diff = ImageIO.read(diffPath.toFile());
            if (diff == null || !isFullyOpaque(diff)) {
                continue;
            }
            BufferedImage spec = ImageIO.read(blockTexDir.resolve(stem + "_s.png").toFile());
            assertNotNull(spec, "Missing _s.png for " + stem);
            checked++;

            double[] rgbaSeam = measureRgbaEdgeSeam(spec);
            if (rgbaSeam[0] >= MAX_SPECULAR_WRAP_SEAM || rgbaSeam[1] >= MAX_SPECULAR_WRAP_SEAM) {
                violations.add(String.format(
                        Locale.ROOT,
                        "%s_s.png: wrap seam dx=%.2f, dy=%.2f (limit < %.1f)",
                        stem, rgbaSeam[0], rgbaSeam[1], MAX_SPECULAR_WRAP_SEAM
                ));
            }
        }

        assertTrue(checked >= 75, "Expected >= 75 full-tiling opaque _s maps audited, found " + checked);
        assertTrue(violations.isEmpty(),
                "LabPBR _s.png specular boundary cliff violations (" + violations.size() + "/" + checked + "):\n  "
                        + String.join("\n  ", violations));
    }

    @Test
    void allBlockNormalMapsEnforceStudioCalmnessNeutralMeanValidAoAndPomHeight() throws IOException {
        List<Path> normalFiles = listWithSuffix("_n.png");
        assertTrue(normalFiles.size() >= 190,
                "Expected full _n.png suite (>=190), found " + normalFiles.size());

        List<String> violations = new ArrayList<>();
        for (Path nPath : normalFiles) {
            String name = nPath.getFileName().toString();
            BufferedImage norm = ImageIO.read(nPath.toFile());
            assertNotNull(norm, "Unreadable _n.png: " + name);

            int w = norm.getWidth();
            int h = norm.getHeight();
            int count = w * h;
            double sumR = 0.0, sumG = 0.0, sumR2 = 0.0, sumG2 = 0.0;
            int minR = 255, maxR = 0, minG = 255, maxG = 0, minB = 255, minA = 255;
            double maxLenSq = 0.0;

            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int argb = norm.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    sumR += r;
                    sumG += g;
                    sumR2 += (double) r * r;
                    sumG2 += (double) g * g;
                    if (r < minR) minR = r;
                    if (r > maxR) maxR = r;
                    if (g < minG) minG = g;
                    if (g > maxG) maxG = g;
                    if (b < minB) minB = b;
                    if (a < minA) minA = a;
                    double nx = (r / 255.0) * 2.0 - 1.0;
                    double ny = (g / 255.0) * 2.0 - 1.0;
                    double lenSq = nx * nx + ny * ny;
                    if (lenSq > maxLenSq) maxLenSq = lenSq;
                }
            }

            double meanR = sumR / count;
            double meanG = sumG / count;
            double stdR = Math.sqrt(Math.max(0.0, (sumR2 / count) - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, (sumG2 / count) - meanG * meanG));

            if (stdR > MAX_NORMAL_CHANNEL_STD || stdG > MAX_NORMAL_CHANNEL_STD
                    || Math.abs(meanR - 127.5) > MAX_NORMAL_MEAN_DRIFT
                    || Math.abs(meanG - 127.5) > MAX_NORMAL_MEAN_DRIFT
                    || minR < MIN_NORMAL_CHANNEL || maxR > MAX_NORMAL_CHANNEL
                    || minG < MIN_NORMAL_CHANNEL || maxG > MAX_NORMAL_CHANNEL
                    || minB < MIN_NORMAL_AO || minA < 1 || maxLenSq > MAX_NORMAL_XY_LEN_SQ) {
                violations.add(String.format(
                        Locale.ROOT,
                        "%s: std=(%.2f,%.2f) mean=(%.1f,%.1f) R=[%d,%d] G=[%d,%d] minB=%d minA=%d lenSq=%.3f",
                        name, stdR, stdG, meanR, meanG, minR, maxR, minG, maxG, minB, minA, maxLenSq
                ));
            }
        }

        assertTrue(violations.isEmpty(),
                "LabPBR _n.png Studio physics violations (" + violations.size() + "/" + normalFiles.size() + "):\n  "
                        + String.join("\n  ", violations));
    }

    @Test
    void allBlockSpecularMapsEnforceLabPbr13SemanticsAndZeroTransparentEmissiveLeaks() throws IOException {
        List<Path> specFiles = listWithSuffix("_s.png");
        assertTrue(specFiles.size() >= 190,
                "Expected full _s.png suite (>=190), found " + specFiles.size());

        List<String> violations = new ArrayList<>();
        for (Path sPath : specFiles) {
            String name = sPath.getFileName().toString();
            String stem = name.substring(0, name.length() - 6);
            BufferedImage spec = ImageIO.read(sPath.toFile());
            BufferedImage diff = ImageIO.read(blockTexDir.resolve(stem + ".png").toFile());
            assertNotNull(spec, "Unreadable _s.png: " + name);
            assertNotNull(diff, "Unreadable diffuse PNG: " + stem + ".png");

            int w = spec.getWidth();
            int h = spec.getHeight();
            int harshMetal = 0;
            int harshDiel = 0;
            int g255 = 0;
            int alphaZero = 0;
            int emissiveOnTransparent = 0;

            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int sArgb = spec.getRGB(x, y);
                    int sA = (sArgb >>> 24) & 0xFF;
                    int sR = (sArgb >>> 16) & 0xFF;
                    int sG = (sArgb >>> 8) & 0xFF;
                    int dA = (diff.getRGB(x, y) >>> 24) & 0xFF;

                    if (sA == 0) alphaZero++;
                    if (sG == 255) g255++;
                    if (sG >= METAL_F0_THRESHOLD) {
                        if (sR > MAX_METALLIC_SMOOTHNESS) harshMetal++;
                    } else if (sR > MAX_DIELECTRIC_SMOOTHNESS) {
                        harshDiel++;
                    }
                    if (dA == 0 && sA < 255) {
                        emissiveOnTransparent++;
                    }
                }
            }

            if (harshMetal > 0 || harshDiel > 0 || g255 > 0 || alphaZero > 0 || emissiveOnTransparent > 0) {
                violations.add(String.format(
                        Locale.ROOT,
                        "%s: harshMetal=%d harshDiel=%d g255=%d alpha0=%d emOnTrans=%d",
                        name, harshMetal, harshDiel, g255, alphaZero, emissiveOnTransparent
                ));
            }
        }

        assertTrue(violations.isEmpty(),
                "LabPBR _s.png semantic violations (" + violations.size() + "/" + specFiles.size() + "):\n  "
                        + String.join("\n  ", violations));
    }

    @Test
    void v61PerfectedTexturesMaintainUltraTightSeamsAndCleanMaterialMaps() throws IOException {
        for (String stem : V61_PERFECTED_2D_TEXTURES) {
            BufferedImage diff = ImageIO.read(blockTexDir.resolve(stem + ".png").toFile());
            assertNotNull(diff, "Missing v61 perfected diffuse: " + stem);
            SeamMetrics m = measureSeam(diff);
            assertTrue(m.dx < 1.5 && m.dy < 1.5,
                    String.format(Locale.ROOT, "%s regressed from v61 tight seamless lock-in: dx=%.2f dy=%.2f",
                            stem, m.dx, m.dy));
        }
        for (String stem : V61_PERFECTED_1D_X_TEXTURES) {
            BufferedImage diff = ImageIO.read(blockTexDir.resolve(stem + ".png").toFile());
            assertNotNull(diff, "Missing v61 perfected horizontal diffuse: " + stem);
            SeamMetrics m = measureSeam(diff);
            assertTrue(m.dx < 1.5,
                    String.format(Locale.ROOT, "%s regressed from v61 horizontal seam lock-in: dx=%.2f", stem, m.dx));
        }

        // Lock in clean blotch-free brushed steel + rubber gasket specular map on rubber_steel_block
        BufferedImage steelSpec = ImageIO.read(blockTexDir.resolve("rubber_steel_block_s.png").toFile());
        assertNotNull(steelSpec);
        double[] steelSpecSeam = measureRgbaEdgeSeam(steelSpec);
        assertTrue(steelSpecSeam[0] < 1.5 && steelSpecSeam[1] < 1.5,
                String.format(Locale.ROOT, "rubber_steel_block_s.png specular seam regressed: dx=%.2f dy=%.2f",
                        steelSpecSeam[0], steelSpecSeam[1]));

        // Lock in clean phase-shifted crystal ridge on rose_crystal_spire
        BufferedImage roseSpire = ImageIO.read(blockTexDir.resolve("rose_crystal_spire.png").toFile());
        assertNotNull(roseSpire);
        SeamMetrics roseM = measureSeam(roseSpire);
        assertTrue(roseM.dx < 5.0 && roseM.dy < 2.5,
                String.format(Locale.ROOT, "rose_crystal_spire.png seam regressed: dx=%.2f dy=%.2f",
                        roseM.dx, roseM.dy));
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    private Set<String> discoverFullCubeBlockTextures() throws IOException {
        Map<String, Boolean> fullCubeMap = new HashMap<>();
        try (Stream<Path> walk = Files.list(blockModelDir)) {
            for (Path modelPath : walk.filter(p -> p.getFileName().toString().endsWith(".json")).toList()) {
                JsonObject obj = JsonParser.parseString(Files.readString(modelPath, StandardCharsets.UTF_8))
                        .getAsJsonObject();
                String parent = obj.has("parent") ? obj.get("parent").getAsString() : "";
                boolean isFullCube = FULL_CUBE_PARENTS.stream().anyMatch(parent::endsWith);
                if (!isFullCube || !obj.has("textures")) {
                    continue;
                }
                JsonObject textures = obj.getAsJsonObject("textures");
                for (Map.Entry<String, JsonElement> entry : textures.entrySet()) {
                    if (!entry.getValue().isJsonPrimitive()) {
                        continue;
                    }
                    String ref = entry.getValue().getAsString();
                    if (ref.startsWith("latexcraft:block/")) {
                        String stem = ref.substring("latexcraft:block/".length());
                        fullCubeMap.put(stem, Boolean.TRUE);
                    }
                }
            }
        }
        return new TreeSet<>(fullCubeMap.keySet());
    }

    private List<Path> listDiffuseTextures() throws IOException {
        try (Stream<Path> walk = Files.list(blockTexDir)) {
            return walk.filter(Files::isRegularFile)
                    .filter(p -> {
                        String n = p.getFileName().toString();
                        return n.endsWith(".png") && !n.endsWith("_n.png") && !n.endsWith("_s.png");
                    })
                    .sorted(Comparator.comparing(p -> p.getFileName().toString()))
                    .toList();
        }
    }

    private List<Path> listWithSuffix(String suffix) throws IOException {
        try (Stream<Path> walk = Files.list(blockTexDir)) {
            return walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(suffix))
                    .sorted(Comparator.comparing(p -> p.getFileName().toString()))
                    .toList();
        }
    }

    private static boolean isFullyOpaque(BufferedImage img) {
        int w = img.getWidth();
        int h = img.getHeight();
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                if (((img.getRGB(x, y) >>> 24) & 0xFF) < 255) {
                    return false;
                }
            }
        }
        return true;
    }

    private static SeamMetrics measureSeam(BufferedImage img) {
        int w = img.getWidth();
        int frameH = (img.getHeight() > w && img.getHeight() % w == 0) ? w : img.getHeight();

        double seamX = 0.0, adjX0 = 0.0, adjX1 = 0.0;
        for (int y = 0; y < frameH; y++) {
            seamX += rgbMeanAbsDiff(img.getRGB(0, y), img.getRGB(w - 1, y));
            adjX0 += rgbMeanAbsDiff(img.getRGB(0, y), img.getRGB(1, y));
            adjX1 += rgbMeanAbsDiff(img.getRGB(w - 2, y), img.getRGB(w - 1, y));
        }
        double dx = seamX / frameH;
        double jumpX = dx / (0.5 * ((adjX0 + adjX1) / frameH) + 0.5);

        double seamY = 0.0, adjY0 = 0.0, adjY1 = 0.0;
        for (int x = 0; x < w; x++) {
            seamY += rgbMeanAbsDiff(img.getRGB(x, 0), img.getRGB(x, frameH - 1));
            adjY0 += rgbMeanAbsDiff(img.getRGB(x, 0), img.getRGB(x, 1));
            adjY1 += rgbMeanAbsDiff(img.getRGB(x, frameH - 2), img.getRGB(x, frameH - 1));
        }
        double dy = seamY / w;
        double jumpY = dy / (0.5 * ((adjY0 + adjY1) / w) + 0.5);

        return new SeamMetrics(dx, dy, jumpX, jumpY);
    }

    private static double[] measureRgbaEdgeSeam(BufferedImage img) {
        int w = img.getWidth();
        int frameH = (img.getHeight() > w && img.getHeight() % w == 0) ? w : img.getHeight();
        double sx = 0.0;
        for (int y = 0; y < frameH; y++) {
            sx += rgbaMeanAbsDiff(img.getRGB(0, y), img.getRGB(w - 1, y));
        }
        double sy = 0.0;
        for (int x = 0; x < w; x++) {
            sy += rgbaMeanAbsDiff(img.getRGB(x, 0), img.getRGB(x, frameH - 1));
        }
        return new double[]{sx / frameH, sy / w};
    }

    private static double rgbMeanAbsDiff(int argb1, int argb2) {
        int r1 = (argb1 >>> 16) & 0xFF, g1 = (argb1 >>> 8) & 0xFF, b1 = argb1 & 0xFF;
        int r2 = (argb2 >>> 16) & 0xFF, g2 = (argb2 >>> 8) & 0xFF, b2 = argb2 & 0xFF;
        return (Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2)) / 3.0;
    }

    private static double rgbaMeanAbsDiff(int argb1, int argb2) {
        int a1 = (argb1 >>> 24) & 0xFF, r1 = (argb1 >>> 16) & 0xFF, g1 = (argb1 >>> 8) & 0xFF, b1 = argb1 & 0xFF;
        int a2 = (argb2 >>> 24) & 0xFF, r2 = (argb2 >>> 16) & 0xFF, g2 = (argb2 >>> 8) & 0xFF, b2 = argb2 & 0xFF;
        return (Math.abs(a1 - a2) + Math.abs(r1 - r2) + Math.abs(g1 - g2) + Math.abs(b1 - b2)) / 4.0;
    }

    private static boolean isPowerOfTwo(int v) {
        return v > 0 && (v & (v - 1)) == 0;
    }

    private static String stripPng(String fileName) {
        return fileName.substring(0, fileName.length() - 4);
    }

    private record SeamMetrics(double dx, double dy, double jumpX, double jumpY) {
    }
}
