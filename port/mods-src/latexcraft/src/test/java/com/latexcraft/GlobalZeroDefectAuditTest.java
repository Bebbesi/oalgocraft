package com.latexcraft;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import it.unimi.dsi.fastutil.floats.FloatConsumer;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Stream;
import javax.imageio.ImageIO;
import javax.sound.sampled.AudioFormat;
import net.minecraft.client.sounds.JOrbisAudioStream;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;

/**
 * Wave v1.0.67 ("The Eternal Sovereign Masterpiece") global zero-defect asset audit across ALL
 * LatexCraft textures, LabPBR 1.3 maps, entity emissives, OGG Vorbis audio files, models, JSONs,
 * and MC 26.4 loot tables.
 */
class GlobalZeroDefectAuditTest {

    private static final double MAX_OGG_PEAK_DBFS = -0.5;
    private static final Set<String> FORBIDDEN_STRAY_EXTS = Set.of(
            ".bak", ".tmp", ".orig", ".swp", ".psd", ".xcf", ".wav", ".mp3"
    );

    private static Path resourcesRoot;
    private static Path assetsRoot;
    private static Path dataRoot;
    private static Path texturesRoot;
    private static Path soundsRoot;

    @BeforeAll
    static void locateRoots() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isDirectory(cursor.resolve("src/main/resources/assets/latexcraft"))) {
                resourcesRoot = cursor.resolve("src/main/resources");
                assetsRoot = resourcesRoot.resolve("assets/latexcraft");
                dataRoot = resourcesRoot.resolve("data/latexcraft");
                texturesRoot = assetsRoot.resolve("textures");
                soundsRoot = assetsRoot.resolve("sounds");
                break;
            }
            cursor = cursor.getParent();
        }
        assertNotNull(resourcesRoot, "Could not locate latexcraft src/main/resources root");
    }

    @Test
    void zeroTransparentRgbLeaksAcrossAllLatexCraftTextures() throws IOException {
        List<Path> pngs;
        try (Stream<Path> walk = Files.walk(texturesRoot)) {
            pngs = walk.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".png"))
                    .sorted()
                    .toList();
        }
        assertTrue(pngs.size() >= 1300, "Expected full LatexCraft texture tree (>= 1300 PNGs), got " + pngs.size());

        List<String> leaks = new ArrayList<>();
        for (Path png : pngs) {
            String name = png.getFileName().toString();
            // For _n.png (POM height) and _s.png (LabPBR emissive), alpha is data rather than cutout transparency
            if (name.endsWith("_n.png") || name.endsWith("_s.png")) {
                continue;
            }
            BufferedImage img = ImageIO.read(png.toFile());
            assertNotNull(img, "Unreadable PNG: " + png);
            int w = img.getWidth();
            int h = img.getHeight();
            assertTrue(w > 0 && h > 0, "Invalid PNG dimensions: " + png);

            int[] pixels = img.getRGB(0, 0, w, h, null, 0, w);
            int badCount = 0;
            for (int argb : pixels) {
                if (((argb >>> 24) & 0xFF) == 0 && (argb & 0x00FFFFFF) != 0) {
                    badCount++;
                }
            }
            if (badCount > 0) {
                leaks.add(relPath(texturesRoot, png) + " (" + badCount + " px)");
            }
        }
        assertEquals(List.of(), leaks, "Transparent RGB leaks detected in textures");
    }

    @Test
    void zeroFlatNoisyOrCorruptLabPbrNormalAndSpecularMaps() throws IOException {
        List<Path> pbrMaps;
        try (Stream<Path> walk = Files.walk(texturesRoot)) {
            pbrMaps = walk.filter(Files::isRegularFile)
                    .filter(p -> {
                        String n = p.getFileName().toString();
                        return n.endsWith("_n.png") || n.endsWith("_s.png");
                    })
                    .sorted()
                    .toList();
        }
        assertTrue(pbrMaps.size() >= 500, "Expected comprehensive LabPBR coverage, got " + pbrMaps.size());

        List<String> violations = new ArrayList<>();
        for (Path mapPath : pbrMaps) {
            String name = mapPath.getFileName().toString();
            String rel = relPath(texturesRoot, mapPath);
            String stem = name.substring(0, name.length() - 6);
            Path basePng = mapPath.resolveSibling(stem + ".png");
            if (!Files.isRegularFile(basePng)) {
                basePng = mapPath.resolveSibling(stem + "_base.png");
            }
            if (!Files.isRegularFile(basePng)) {
                violations.add(rel + ": orphan PBR map without matching diffuse base");
                continue;
            }

            BufferedImage mapImg = ImageIO.read(mapPath.toFile());
            BufferedImage baseImg = ImageIO.read(basePng.toFile());
            assertNotNull(mapImg, "Unreadable PBR map: " + rel);
            assertNotNull(baseImg, "Unreadable base PNG for: " + rel);

            int w = mapImg.getWidth();
            int h = mapImg.getHeight();
            if (w != baseImg.getWidth() || h != baseImg.getHeight()) {
                violations.add(rel + ": dimension mismatch " + w + "x" + h
                        + " vs " + baseImg.getWidth() + "x" + baseImg.getHeight());
                continue;
            }

            int[] px = mapImg.getRGB(0, 0, w, h, null, 0, w);
            int n = px.length;

            if (name.endsWith("_n.png")) {
                double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
                int minB = 255;
                int minA = 255;
                for (int argb : px) {
                    int a = (argb >>> 24) & 0xFF;
                    int r = (argb >>> 16) & 0xFF;
                    int g = (argb >>> 8) & 0xFF;
                    int b = argb & 0xFF;
                    sumR += r;
                    sumG += g;
                    sumR2 += (double) r * r;
                    sumG2 += (double) g * g;
                    if (b < minB) {
                        minB = b;
                    }
                    if (a < minA) {
                        minA = a;
                    }
                }
                double meanR = sumR / n;
                double meanG = sumG / n;
                double stdR = Math.sqrt(Math.max(0.0, (sumR2 / n) - (meanR * meanR)));
                double stdG = Math.sqrt(Math.max(0.0, (sumG2 / n) - (meanG * meanG)));
                if (stdR < 0.8 && stdG < 0.8) {
                    violations.add(rel + ": flat normal map std=(" + fmt(stdR) + "," + fmt(stdG) + ")");
                }
                if (stdR > 16.0 || stdG > 16.0) {
                    violations.add(rel + ": noisy normal map std=(" + fmt(stdR) + "," + fmt(stdG) + ")");
                }
                if (meanR < 118.0 || meanR > 137.0 || meanG < 118.0 || meanG > 137.0) {
                    violations.add(rel + ": drifted normal mean=(" + fmt(meanR) + "," + fmt(meanG) + ")");
                }
                if (minB < 128) {
                    violations.add(rel + ": AO B-channel < 128 (" + minB + ")");
                }
                if (minA < 1) {
                    violations.add(rel + ": zero POM alpha");
                }
            } else {
                int[] basePx = baseImg.getRGB(0, 0, w, h, null, 0, w);
                double sumR = 0, sumG = 0, sumR2 = 0, sumG2 = 0;
                int foil = 0, zeroA = 0, g255 = 0, transEmLeak = 0;
                for (int i = 0; i < n; i++) {
                    int argb = px[i];
                    int sa = (argb >>> 24) & 0xFF;
                    int sr = (argb >>> 16) & 0xFF;
                    int sg = (argb >>> 8) & 0xFF;
                    int da = (basePx[i] >>> 24) & 0xFF;
                    sumR += sr;
                    sumG += sg;
                    sumR2 += (double) sr * sr;
                    sumG2 += (double) sg * sg;
                    if (sa == 0) {
                        zeroA++;
                    }
                    if (sg == 255) {
                        g255++;
                    }
                    if (sg >= 230 && sr > 210) {
                        foil++;
                    }
                    if (da == 0 && sa < 255) {
                        transEmLeak++;
                    }
                }
                double meanR = sumR / n;
                double meanG = sumG / n;
                double stdR = Math.sqrt(Math.max(0.0, (sumR2 / n) - (meanR * meanR)));
                double stdG = Math.sqrt(Math.max(0.0, (sumG2 / n) - (meanG * meanG)));
                if (stdR < 0.5 && stdG < 0.5) {
                    violations.add(rel + ": flat specular map stdR=" + fmt(stdR) + ", stdG=" + fmt(stdG));
                }
                if (foil > 0 || zeroA > 0 || g255 > 0 || transEmLeak > 0) {
                    violations.add(rel + ": foil=" + foil + " a0=" + zeroA
                            + " g255=" + g255 + " transEmLeak=" + transEmLeak);
                }
            }
        }
        assertEquals(List.of(), violations, "LabPBR normal/specular defects detected");
    }

    @Test
    void allEntityEmissivesRespectBlissAntiBloomCapsAndZeroLeaks() throws IOException {
        Path entityTexRoot = texturesRoot.resolve("entity");
        List<Path> emissives;
        try (Stream<Path> walk = Files.walk(entityTexRoot)) {
            emissives = walk.filter(Files::isRegularFile)
                    .filter(p -> {
                        String n = p.getFileName().toString();
                        return n.endsWith("_emissive.png")
                                || n.endsWith("_eyes.png")
                                || n.endsWith("_eyes_alert.png")
                                || n.endsWith("_glow.png");
                    })
                    .sorted()
                    .toList();
        }
        assertTrue(emissives.size() >= 45, "Expected >= 45 entity emissive overlays, got " + emissives.size());

        List<String> violations = new ArrayList<>();
        for (Path p : emissives) {
            String rel = relPath(texturesRoot, p);
            BufferedImage img = ImageIO.read(p.toFile());
            assertNotNull(img, "Unreadable entity emissive: " + rel);
            int[] px = img.getRGB(0, 0, img.getWidth(), img.getHeight(), null, 0, img.getWidth());
            int lit = 0;
            int maxRgb = 0;
            double maxLum = 0.0;
            int transLeaks = 0;
            for (int argb : px) {
                int a = (argb >>> 24) & 0xFF;
                int r = (argb >>> 16) & 0xFF;
                int g = (argb >>> 8) & 0xFF;
                int b = argb & 0xFF;
                if (a == 0) {
                    if ((argb & 0x00FFFFFF) != 0) {
                        transLeaks++;
                    }
                    continue;
                }
                lit++;
                maxRgb = Math.max(maxRgb, Math.max(r, Math.max(g, b)));
                double lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
                if (lum > maxLum) {
                    maxLum = lum;
                }
            }
            if (lit == 0) {
                violations.add(rel + ": zero lit pixels");
            }
            if (transLeaks > 0) {
                violations.add(rel + ": transparent RGB leaks=" + transLeaks);
            }
            if (maxRgb > 232) {
                violations.add(rel + ": maxRGB=" + maxRgb + " > 232");
            }
            if (maxLum > 210.0) {
                violations.add(rel + ": maxLum=" + fmt(maxLum) + " > 210.0");
            }
        }
        assertEquals(List.of(), violations, "Entity emissive Bliss anti-bloom/leak violations");
    }

    @Test
    void allOggAudioFilesValidCrossReferencedAndZeroClippingPeaks() throws IOException {
        JsonObject soundsJson = parseJsonNoBom(assetsRoot.resolve("sounds.json"));
        Set<String> referencedOggs = new HashSet<>();
        List<String> audioViolations = new ArrayList<>();

        for (Map.Entry<String, JsonElement> entry : soundsJson.entrySet()) {
            JsonObject spec = entry.getValue().getAsJsonObject();
            if (!spec.has("sounds")) {
                continue;
            }
            for (JsonElement sEl : spec.getAsJsonArray("sounds")) {
                String name;
                double volume = 1.0;
                if (sEl.isJsonPrimitive()) {
                    name = sEl.getAsString();
                } else {
                    JsonObject sObj = sEl.getAsJsonObject();
                    name = sObj.get("name").getAsString();
                    if (sObj.has("volume")) {
                        volume = sObj.get("volume").getAsDouble();
                    }
                }
                if (volume > 1.0) {
                    audioViolations.add("sounds.json event " + entry.getKey() + " volume > 1.0: " + volume);
                }
                if (name.startsWith("latexcraft:")) {
                    referencedOggs.add(name.substring("latexcraft:".length()) + ".ogg");
                }
            }
        }

        List<Path> oggFiles;
        try (Stream<Path> walk = Files.walk(soundsRoot)) {
            oggFiles = walk.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".ogg"))
                    .sorted()
                    .toList();
        }
        assertTrue(oggFiles.size() >= 140, "Expected >= 140 custom OGG audio files, got " + oggFiles.size());

        Set<String> onDisk = new HashSet<>();
        for (Path ogg : oggFiles) {
            String rel = relPath(soundsRoot, ogg);
            onDisk.add(rel);
            byte[] header = new byte[4];
            try (InputStream hin = Files.newInputStream(ogg)) {
                int read = hin.read(header);
                if (read < 4 || header[0] != 'O' || header[1] != 'g' || header[2] != 'g' || header[3] != 'S') {
                    audioViolations.add(rel + ": invalid OggS magic header");
                    continue;
                }
            }
            boolean isMusic = rel.startsWith("music/");
            try (InputStream in = Files.newInputStream(ogg);
                 JOrbisAudioStream stream = new JOrbisAudioStream(in)) {
                AudioFormat format = stream.getFormat();
                if (Math.abs(format.getSampleRate() - 44100.0f) > 1.0f) {
                    audioViolations.add(rel + ": unexpected sample rate " + format.getSampleRate());
                }
                if (!isMusic && format.getChannels() != 1) {
                    audioViolations.add(rel + ": non-mono 3D SFX (" + format.getChannels() + " ch)");
                }
                float[] maxPeak = {0.0f};
                long[] samples = {0L};
                FloatConsumer consumer = sample -> {
                    float abs = Math.abs(sample);
                    if (abs > maxPeak[0]) {
                        maxPeak[0] = abs;
                    }
                    samples[0]++;
                };
                while (stream.readChunk(consumer)) {
                    // Stream decode all PCM frames
                }
                if (samples[0] == 0L) {
                    audioViolations.add(rel + ": zero decoded PCM samples");
                    continue;
                }
                if (maxPeak[0] < 0.01f) {
                    audioViolations.add(rel + ": near-silent OGG peak=" + maxPeak[0]);
                    continue;
                }
                double peakDbfs = 20.0 * Math.log10(maxPeak[0]);
                if (peakDbfs > MAX_OGG_PEAK_DBFS) {
                    audioViolations.add(rel + ": clipping peak " + fmt(peakDbfs) + " dBFS > " + MAX_OGG_PEAK_DBFS);
                }
            }
        }

        for (String rel : onDisk) {
            if (!referencedOggs.contains(rel)) {
                audioViolations.add("orphan OGG not referenced in sounds.json: " + rel);
            }
        }
        for (String ref : referencedOggs) {
            if (!onDisk.contains(ref)) {
                audioViolations.add("missing OGG referenced by sounds.json: " + ref);
            }
        }
        assertEquals(List.of(), audioViolations, "OGG audio quality / cross-reference violations");
    }

    @Test
    void zeroUtf8BomsBrokenRefsOrphanFilesOrInvalidLootTables() throws IOException {
        List<String> violations = new ArrayList<>();

        // 1. Scan all main resources for UTF-8 BOMs, invalid JSON, stray files, and orphan .mcmeta
        try (Stream<Path> walk = Files.walk(resourcesRoot)) {
            for (Path p : walk.filter(Files::isRegularFile).sorted().toList()) {
                String rel = relPath(resourcesRoot, p);
                String lowName = p.getFileName().toString().toLowerCase();
                if (rel.toLowerCase().contains("_fragment")) {
                    violations.add("misplaced fragment in src/main/resources: " + rel);
                }
                for (String badExt : FORBIDDEN_STRAY_EXTS) {
                    if (lowName.endsWith(badExt)) {
                        violations.add("stray temporary/source file in resources: " + rel);
                    }
                }
                if (lowName.endsWith(".json") || lowName.endsWith(".mcmeta")
                        || lowName.endsWith(".txt") || lowName.endsWith(".properties") || lowName.endsWith(".toml")) {
                    byte[] raw = Files.readAllBytes(p);
                    if (raw.length >= 3
                            && (raw[0] & 0xFF) == 0xEF
                            && (raw[1] & 0xFF) == 0xBB
                            && (raw[2] & 0xFF) == 0xBF) {
                        violations.add("UTF-8 BOM detected: " + rel);
                    }
                    if (lowName.endsWith(".json") || lowName.endsWith(".mcmeta")) {
                        try {
                            JsonParser.parseString(new String(raw, StandardCharsets.UTF_8));
                        } catch (Exception e) {
                            violations.add("invalid JSON: " + rel + " (" + e.getMessage() + ")");
                        }
                    }
                }
                if (lowName.endsWith(".mcmeta")) {
                    String baseName = p.getFileName().toString();
                    Path targetPng = p.resolveSibling(baseName.substring(0, baseName.length() - ".mcmeta".length()));
                    if (!Files.isRegularFile(targetPng)) {
                        violations.add("orphan .mcmeta without PNG: " + rel);
                    }
                }
            }
        }

        // 2. Verify zero broken latexcraft: texture/parent refs across all models
        Path modelsRoot = assetsRoot.resolve("models");
        try (Stream<Path> walk = Files.walk(modelsRoot)) {
            for (Path modelPath : walk.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList()) {
                JsonObject obj = parseJsonNoBom(modelPath);
                if (obj.has("parent") && obj.get("parent").isJsonPrimitive()) {
                    String parent = obj.get("parent").getAsString();
                    if (parent.startsWith("latexcraft:")) {
                        Path target = modelsRoot.resolve(parent.substring("latexcraft:".length()) + ".json");
                        if (!Files.isRegularFile(target)) {
                            violations.add("broken parent ref in " + relPath(assetsRoot, modelPath) + " -> " + parent);
                        }
                    }
                }
                if (obj.has("textures") && obj.get("textures").isJsonObject()) {
                    for (Map.Entry<String, JsonElement> te : obj.getAsJsonObject("textures").entrySet()) {
                        if (!te.getValue().isJsonPrimitive()) {
                            continue;
                        }
                        String ref = te.getValue().getAsString();
                        if (ref.startsWith("latexcraft:")) {
                            Path target = texturesRoot.resolve(ref.substring("latexcraft:".length()) + ".png");
                            if (!Files.isRegularFile(target)) {
                                violations.add("broken texture ref in " + relPath(assetsRoot, modelPath) + " -> " + ref);
                            }
                        }
                    }
                }
            }
        }

        // 3. Verify 100% MC 26.4 strict schema across ALL loot tables (singular modifier/condition + random_sequence)
        Path lootRoot = dataRoot.resolve("loot_table");
        try (Stream<Path> walk = Files.walk(lootRoot)) {
            for (Path ltPath : walk.filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".json"))
                    .sorted()
                    .toList()) {
                String raw = Files.readString(ltPath, StandardCharsets.UTF_8);
                if (raw.contains("\"functions\"") || raw.contains("\"conditions\"")) {
                    violations.add("legacy plural loot key in " + relPath(dataRoot, ltPath));
                }
                JsonObject obj = JsonParser.parseString(raw).getAsJsonObject();
                if (!obj.has("random_sequence") || obj.get("random_sequence").getAsString().isBlank()) {
                    violations.add("missing random_sequence in " + relPath(dataRoot, ltPath));
                }
            }
        }

        assertEquals(List.of(), violations, "Global resource hygiene / reference / loot table defects detected");
    }

    private static JsonObject parseJsonNoBom(Path path) throws IOException {
        byte[] raw = Files.readAllBytes(path);
        assertFalse(raw.length >= 3
                        && (raw[0] & 0xFF) == 0xEF
                        && (raw[1] & 0xFF) == 0xBB
                        && (raw[2] & 0xFF) == 0xBF,
                "UTF-8 BOM detected in " + path);
        return JsonParser.parseString(new String(raw, StandardCharsets.UTF_8)).getAsJsonObject();
    }

    private static String relPath(Path root, Path target) {
        return root.relativize(target).toString().replace('\\', '/');
    }

    private static String fmt(double val) {
        return String.format("%.2f", val);
    }
}
