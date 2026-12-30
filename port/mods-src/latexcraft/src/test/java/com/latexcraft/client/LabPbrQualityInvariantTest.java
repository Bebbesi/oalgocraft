package com.latexcraft.client;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Studio LabPBR 1.3 quality regression guard scanning ALL block {@code *_n.png} and {@code *_s.png}
 * maps under {@code assets/latexcraft/textures/block/}.
 *
 * <p>Prevents crinkled aluminum-foil normal-map noise and harsh mirror-chrome specular static under
 * OalgoCraft-Bliss-Vulkan PBR IBL:
 * <ul>
 *   <li>Every {@code _n.png}: {@code std(R) <= 16.0}, {@code std(G) <= 16.0},
 *       {@code R,G in [90..166]}, {@code A >= 1} (valid POM height).</li>
 *   <li>Every {@code _s.png}: every metallic pixel ({@code G >= 230}) keeps controlled satin
 *       smoothness {@code R <= 210} (never harsh {@code 249} foil chrome), and {@code A >= 1}.</li>
 * </ul>
 */
class LabPbrQualityInvariantTest {

    private static final double MAX_NORMAL_CHANNEL_STD = 16.0;
    private static final int MIN_NORMAL_CHANNEL = 90;
    private static final int MAX_NORMAL_CHANNEL = 166;
    private static final int METAL_F0_THRESHOLD = 230;
    private static final int MAX_METALLIC_SMOOTHNESS = 210;

    private static Path blockTexDir;

    @BeforeAll
    static void locateBlockTextures() {
        Path candidate = Path.of("").toAbsolutePath();
        while (candidate != null && !Files.isDirectory(candidate.resolve("src/main/resources/assets/latexcraft/textures/block"))) {
            candidate = candidate.getParent();
        }
        assertNotNull(candidate, "Could not locate latexcraft block textures directory");
        blockTexDir = candidate.resolve("src/main/resources/assets/latexcraft/textures/block");
    }

    @Test
    void allBlockNormalMapsStayCalmAndFreeOfFoilNoise() throws IOException {
        List<Path> normalFiles = listMatching("_n.png");
        assertTrue(normalFiles.size() >= 120,
                "Expected full LabPBR normal suite (>=120 _n.png), found " + normalFiles.size());

        List<String> violations = new ArrayList<>();
        for (Path nPath : normalFiles) {
            String name = nPath.getFileName().toString();
            String stem = name.substring(0, name.length() - 6);
            Path diffPath = blockTexDir.resolve(stem + ".png");
            assertTrue(Files.isRegularFile(diffPath), "Orphan normal map missing diffuse PNG: " + name);

            BufferedImage norm = ImageIO.read(nPath.toFile());
            BufferedImage diff = ImageIO.read(diffPath.toFile());
            assertNotNull(norm, "Unreadable _n PNG: " + name);
            assertNotNull(diff, "Unreadable diffuse PNG: " + stem + ".png");
            assertEquals(diff.getWidth(), norm.getWidth(), name + " width mismatch vs diffuse");
            assertEquals(diff.getHeight(), norm.getHeight(), name + " height mismatch vs diffuse");

            int w = norm.getWidth();
            int h = norm.getHeight();
            int count = w * h;
            double sumR = 0.0, sumG = 0.0;
            double sumR2 = 0.0, sumG2 = 0.0;
            int minR = 255, maxR = 0, minG = 255, maxG = 0, minA = 255;

            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int argb = norm.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    sumR += r;
                    sumG += g;
                    sumR2 += (double) r * r;
                    sumG2 += (double) g * g;
                    if (r < minR) minR = r;
                    if (r > maxR) maxR = r;
                    if (g < minG) minG = g;
                    if (g > maxG) maxG = g;
                    if (a < minA) minA = a;
                }
            }

            double meanR = sumR / count;
            double meanG = sumG / count;
            double stdR = Math.sqrt(Math.max(0.0, (sumR2 / count) - meanR * meanR));
            double stdG = Math.sqrt(Math.max(0.0, (sumG2 / count) - meanG * meanG));

            if (stdR > MAX_NORMAL_CHANNEL_STD || stdG > MAX_NORMAL_CHANNEL_STD
                    || minR < MIN_NORMAL_CHANNEL || maxR > MAX_NORMAL_CHANNEL
                    || minG < MIN_NORMAL_CHANNEL || maxG > MAX_NORMAL_CHANNEL
                    || minA < 1) {
                violations.add(String.format(
                        Locale.ROOT,
                        "%s: std=(%.2f, %.2f) R=[%d,%d] G=[%d,%d] minA=%d",
                        name, stdR, stdG, minR, maxR, minG, maxG, minA
                ));
            }
        }

        assertTrue(violations.isEmpty(),
                "LabPBR _n.png foil-noise violations (" + violations.size() + "/" + normalFiles.size() + "):\n  "
                        + String.join("\n  ", violations));
    }

    @Test
    void allBlockSpecularMapsKeepControlledMetallicSmoothnessAndValidAlpha() throws IOException {
        List<Path> specFiles = listMatching("_s.png");
        assertTrue(specFiles.size() >= 120,
                "Expected full LabPBR specular suite (>=120 _s.png), found " + specFiles.size());

        List<String> violations = new ArrayList<>();
        for (Path sPath : specFiles) {
            String name = sPath.getFileName().toString();
            String stem = name.substring(0, name.length() - 6);
            Path diffPath = blockTexDir.resolve(stem + ".png");
            assertTrue(Files.isRegularFile(diffPath), "Orphan specular map missing diffuse PNG: " + name);

            BufferedImage spec = ImageIO.read(sPath.toFile());
            BufferedImage diff = ImageIO.read(diffPath.toFile());
            assertNotNull(spec, "Unreadable _s PNG: " + name);
            assertNotNull(diff, "Unreadable diffuse PNG: " + stem + ".png");
            assertEquals(diff.getWidth(), spec.getWidth(), name + " width mismatch vs diffuse");
            assertEquals(diff.getHeight(), spec.getHeight(), name + " height mismatch vs diffuse");

            int w = spec.getWidth();
            int h = spec.getHeight();
            int maxMetalR = -1;
            int harshMetalPixels = 0;
            int minA = 255;

            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    int argb = spec.getRGB(x, y);
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    if (a < minA) minA = a;
                    if (g >= METAL_F0_THRESHOLD) {
                        if (r > maxMetalR) maxMetalR = r;
                        if (r > MAX_METALLIC_SMOOTHNESS) {
                            harshMetalPixels++;
                        }
                    }
                }
            }

            if (harshMetalPixels > 0 || minA < 1) {
                violations.add(String.format(
                        Locale.ROOT,
                        "%s: maxMetalR=%d (harshMetalPx=%d, limit<=%d) minA=%d",
                        name, maxMetalR, harshMetalPixels, MAX_METALLIC_SMOOTHNESS, minA
                ));
            }
        }

        assertTrue(violations.isEmpty(),
                "LabPBR _s.png metallic/alpha violations (" + violations.size() + "/" + specFiles.size() + "):\n  "
                        + String.join("\n  ", violations));
    }

    private static List<Path> listMatching(String suffix) throws IOException {
        try (Stream<Path> walk = Files.list(blockTexDir)) {
            return walk.filter(p -> Files.isRegularFile(p) && p.getFileName().toString().endsWith(suffix))
                    .sorted(Comparator.comparing(p -> p.getFileName().toString()))
                    .toList();
        }
    }
}
