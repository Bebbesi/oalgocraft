package com.latexcraft.v2.weapon.bolas.client;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.v2.weapon.bolas.BolasCageMath;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import net.minecraft.util.LightCoordsUtil;
import org.junit.jupiter.api.Test;

/**
 * Permanent regression guard for {@link RubberCageRenderer} (v1.0.58 Bug #6):
 * verifies ZERO translucent wall pass (so Iris/Bliss Vulkan never renders an opaque box hiding
 * the trapped mob), exclusively {@code RenderTypes.entitySolid}, valid outward CCW normals on all
 * boxes and diagonal corner cross-tension straps, wide open central sightline windows, and crisp
 * fullbright cyan/violet lock-bolt indicators.
 */
class RubberCageOpenBarTest {

    private static final Path PROJECT_ROOT = findProjectRoot();
    private static final Path RENDERER_SOURCE = PROJECT_ROOT.resolve(Path.of(
            "src", "main", "java", "com", "latexcraft", "v2", "weapon", "bolas", "client",
            "RubberCageRenderer.java"));
    private static final Path RENDERER_CLASS = PROJECT_ROOT.resolve(Path.of(
            "build", "classes", "java", "main", "com", "latexcraft", "v2", "weapon", "bolas",
            "client", "RubberCageRenderer.class"));

    @Test
    void sourceAndBytecodeHaveZeroTranslucentWallsAndUseEntitySolidOnly() throws IOException {
        assertTrue(Files.isRegularFile(RENDERER_SOURCE), "Missing RubberCageRenderer.java");
        String source = Files.readString(RENDERER_SOURCE, StandardCharsets.UTF_8);

        assertFalse(source.contains("emitTranslucentSheenWalls"),
                "RubberCageRenderer must never contain emitTranslucentSheenWalls");
        assertFalse(source.contains("entityTranslucent"),
                "RubberCageRenderer must never use RenderTypes.entityTranslucent");
        assertFalse(source.contains("GOO_ORB"),
                "RubberCageRenderer must never bind ProceduralLatexTextures.GOO_ORB");
        assertTrue(source.contains("RenderTypes.entitySolid(ProceduralLatexTextures.CORD_BASE)"),
                "RubberCageRenderer must render vulcanized rubber bars with RenderTypes.entitySolid(CORD_BASE)");
        assertTrue(source.contains("RenderTypes.entitySolid(ProceduralLatexTextures.HARDWARE_STEEL)"),
                "RubberCageRenderer must render brushed-steel hardware with RenderTypes.entitySolid(HARDWARE_STEEL)");

        assertTrue(Files.isRegularFile(RENDERER_CLASS), "Missing compiled RubberCageRenderer.class");
        Set<String> cpUtf8 = readConstantPoolUtf8(RENDERER_CLASS);
        for (String entry : cpUtf8) {
            assertFalse(entry.contains("emitTranslucentSheenWalls"),
                    "Compiled bytecode still references emitTranslucentSheenWalls: " + entry);
            assertFalse(entry.contains("entityTranslucent"),
                    "Compiled bytecode must not reference entityTranslucent: " + entry);
            assertFalse(entry.contains("GOO_ORB"),
                    "Compiled bytecode must not reference GOO_ORB: " + entry);
            assertFalse(entry.contains("org/lwjgl/opengl/"),
                    "Compiled bytecode must not reference legacy OpenGL: " + entry);
        }
        assertTrue(cpUtf8.contains("entitySolid"),
                "Compiled bytecode must invoke RenderTypes.entitySolid");
    }

    @Test
    void geometryHasValidOutwardNormalsDiagonalStrapsCyanVioletIndicatorsAndZeroWallPanels() {
        float[] testWidths = {BolasCageMath.MIN_CAGE_WIDTH, 1.10f, 1.85f, BolasCageMath.MAX_CAGE_WIDTH};
        float[] testHeights = {BolasCageMath.MIN_CAGE_HEIGHT, 2.15f, 3.20f, BolasCageMath.MAX_CAGE_HEIGHT};

        for (int i = 0; i < testWidths.length; i++) {
            float cageWidth = testWidths[i];
            float cageHeight = testHeights[i];
            float halfW = cageWidth * 0.5f;
            float postHalf = RubberCageRenderer.computePostHalf(cageWidth);
            float barHalf = RubberCageRenderer.computeBarHalf(postHalf);
            float ringThick = RubberCageRenderer.computeRingThick(cageHeight);

            PoseStack poseStack = new PoseStack();
            RecordingVertexConsumer rubber = new RecordingVertexConsumer();
            RubberCageRenderer.emitRubberCageFrame(
                    poseStack.last(), rubber, halfW, cageHeight, postHalf, barHalf, ringThick,
                    24, 26, 34, 0x00F00080
            );

            RecordingVertexConsumer steel = new RecordingVertexConsumer();
            RubberCageRenderer.emitSteelHardware(
                    poseStack.last(), steel, halfW, cageHeight, postHalf, ringThick,
                    184, 192, 206, 0.25f, false, 0x00F00080
            );

            assertTrue(rubber.vertices.size() >= 400 && rubber.vertices.size() % 4 == 0,
                    "Rubber pass must emit complete quads (got " + rubber.vertices.size() + " verts)");
            assertTrue(steel.vertices.size() >= 600 && steel.vertices.size() % 4 == 0,
                    "Steel pass must emit complete quads (got " + steel.vertices.size() + " verts)");

            float faceArea = cageWidth * cageHeight;
            int diagonalQuads = validatePass(rubber, faceArea, "rubber[" + i + "]");
            assertTrue(diagonalQuads >= 32 * 4,
                    "Expected thin diagonal rubber corner cross-tension straps (got " + diagonalQuads + " diagonal quads)");

            validatePass(steel, faceArea, "steel[" + i + "]");

            // Verify crisp fullbright cyan and violet lock-bolt indicators in the steel pass
            int cyanFullBrightVerts = 0;
            int violetFullBrightVerts = 0;
            for (RecordedVertex v : steel.vertices) {
                if (v.light == LightCoordsUtil.FULL_BRIGHT) {
                    if (v.g >= 170 && v.b >= 230 && v.r <= 150) {
                        cyanFullBrightVerts++;
                    }
                    if (v.r >= 170 && v.b >= 230 && v.g <= 130) {
                        violetFullBrightVerts++;
                    }
                }
            }
            assertTrue(cyanFullBrightVerts >= 4 * 24,
                    "Expected fullbright cyan lock-bolt indicators on all 4 mid-ring clasps");
            assertTrue(violetFullBrightVerts >= 8 * 24,
                    "Expected fullbright violet tension-lock pips on all 4 mid-ring clasps");
        }
    }

    @Test
    void centralSightlineWindowRemainsWideOpenThroughAllFourFaces() {
        float cageWidth = 1.10f;
        float cageHeight = 2.15f;
        float halfW = cageWidth * 0.5f;
        float postHalf = RubberCageRenderer.computePostHalf(cageWidth);
        float barHalf = RubberCageRenderer.computeBarHalf(postHalf);
        float ringThick = RubberCageRenderer.computeRingThick(cageHeight);

        PoseStack poseStack = new PoseStack();
        RecordingVertexConsumer all = new RecordingVertexConsumer();
        RubberCageRenderer.emitRubberCageFrame(
                poseStack.last(), all, halfW, cageHeight, postHalf, barHalf, ringThick,
                24, 26, 34, 0x00F000F0
        );
        RubberCageRenderer.emitSteelHardware(
                poseStack.last(), all, halfW, cageHeight, postHalf, ringThick,
                184, 192, 206, 0.0f, false, 0x00F000F0
        );

        // Cast a 24x32 ray grid through the South (+Z) front face strictly inside the corner posts
        // and top/bottom rings to confirm the trapped mob is clearly visible (>70% open air).
        float xMin = -halfW + postHalf * 2.1f;
        float xMax = halfW - postHalf * 2.1f;
        float yMin = ringThick * 1.1f;
        float yMax = cageHeight - ringThick * 1.1f;

        int samplesX = 24;
        int samplesY = 32;
        int totalRays = samplesX * samplesY;
        int openRays = 0;

        for (int ix = 0; ix < samplesX; ix++) {
            float rx = xMin + (xMax - xMin) * ((ix + 0.5f) / samplesX);
            for (int iy = 0; iy < samplesY; iy++) {
                float ry = yMin + (yMax - yMin) * ((iy + 0.5f) / samplesY);
                if (!isFrontFaceOccludedAt(all.vertices, rx, ry, halfW * 0.25f)) {
                    openRays++;
                }
            }
        }

        double openRatio = (double) openRays / totalRays;
        assertTrue(openRatio >= 0.70,
                "Open-bar confinement cage must preserve >=70% unobstructed sightlines on the front face (was "
                        + String.format("%.1f%%", openRatio * 100.0) + ")");
    }

    @Test
    void hurtFlashShiftsLockIndicatorsAndFrameCleanlyWithoutNaNs() {
        PoseStack poseStack = new PoseStack();
        RecordingVertexConsumer steel = new RecordingVertexConsumer();
        RubberCageRenderer.emitSteelHardware(
                poseStack.last(), steel, 0.55f, 2.15f,
                RubberCageRenderer.computePostHalf(1.10f),
                RubberCageRenderer.computeRingThick(2.15f),
                238, 162, 174, 0.80f, true, 0x00F00080
        );
        validatePass(steel, 1.10f * 2.15f, "steel-hurtFlash");
        boolean hasWarmWarning = steel.vertices.stream()
                .anyMatch(v -> v.light == LightCoordsUtil.FULL_BRIGHT && v.r >= 240 && v.b <= 150);
        assertTrue(hasWarmWarning, "Hurt flash should shift lock-bolt indicators to warm alert tint");
    }

    private static int validatePass(RecordingVertexConsumer pass, float faceArea, String label) {
        int diagonalQuads = 0;
        for (int q = 0; q < pass.vertices.size(); q += 4) {
            RecordedVertex v0 = pass.vertices.get(q);
            RecordedVertex v1 = pass.vertices.get(q + 1);
            RecordedVertex v2 = pass.vertices.get(q + 2);
            RecordedVertex v3 = pass.vertices.get(q + 3);

            // Every vertex must be fully opaque (alpha == 255) and finite
            for (int k = 0; k < 4; k++) {
                RecordedVertex v = pass.vertices.get(q + k);
                assertEquals(255, v.a, label + " emitted non-opaque alpha=" + v.a);
                assertTrue(Float.isFinite(v.x) && Float.isFinite(v.y) && Float.isFinite(v.z),
                        label + " emitted non-finite vertex position");
                assertTrue(Float.isFinite(v.nx) && Float.isFinite(v.ny) && Float.isFinite(v.nz),
                        label + " emitted non-finite normal");
                float nLen = (float) Math.sqrt(v.nx * v.nx + v.ny * v.ny + v.nz * v.nz);
                assertEquals(1.0f, nLen, 1.0e-3f, label + " emitted non-unit normal");
            }

            // Geometric winding check: (v1 - v0) x (v3 - v0) must match outward normal
            float e1x = v1.x - v0.x, e1y = v1.y - v0.y, e1z = v1.z - v0.z;
            float e2x = v3.x - v0.x, e2y = v3.y - v0.y, e2z = v3.z - v0.z;
            float cx = e1y * e2z - e1z * e2y;
            float cy = e1z * e2x - e1x * e2z;
            float cz = e1x * e2y - e1y * e2x;
            float area = (float) Math.sqrt(cx * cx + cy * cy + cz * cz);
            assertTrue(area > 1.0e-7f, label + " emitted degenerate zero-area quad");
            assertTrue(area < faceArea * 0.25f,
                    label + " emitted wall-sized quad (area=" + area + " vs faceArea=" + faceArea + ")");

            float dot = (cx * v0.nx + cy * v0.ny + cz * v0.nz) / area;
            assertTrue(dot > 0.99f,
                    label + " quad winding disagrees with outward normal (dot=" + dot + ")");

            // Detect non-axis-aligned diagonal strut quads (edge with significant dx/dz AND dy)
            boolean hasDiagEdge = (Math.abs(e1y) > 0.02f && (Math.abs(e1x) > 0.02f || Math.abs(e1z) > 0.02f))
                    || (Math.abs(e2y) > 0.02f && (Math.abs(e2x) > 0.02f || Math.abs(e2z) > 0.02f));
            if (hasDiagEdge) {
                diagonalQuads++;
            }
        }
        return diagonalQuads;
    }

    private static boolean isFrontFaceOccludedAt(List<RecordedVertex> verts, float rx, float ry, float minZ) {
        for (int q = 0; q < verts.size(); q += 4) {
            RecordedVertex v0 = verts.get(q);
            RecordedVertex v1 = verts.get(q + 1);
            RecordedVertex v2 = verts.get(q + 2);
            RecordedVertex v3 = verts.get(q + 3);
            if (v0.z < minZ && v1.z < minZ && v2.z < minZ && v3.z < minZ) {
                continue;
            }
            if (pointInTriangle2D(rx, ry, v0.x, v0.y, v1.x, v1.y, v2.x, v2.y)
                    || pointInTriangle2D(rx, ry, v0.x, v0.y, v2.x, v2.y, v3.x, v3.y)) {
                return true;
            }
        }
        return false;
    }

    private static boolean pointInTriangle2D(
            float px, float py,
            float ax, float ay,
            float bx, float by,
            float cx, float cy
    ) {
        float d1 = sign2D(px, py, ax, ay, bx, by);
        float d2 = sign2D(px, py, bx, by, cx, cy);
        float d3 = sign2D(px, py, cx, cy, ax, ay);
        boolean hasNeg = (d1 < 0f) || (d2 < 0f) || (d3 < 0f);
        boolean hasPos = (d1 > 0f) || (d2 > 0f) || (d3 > 0f);
        return !(hasNeg && hasPos) && (Math.abs(sign2D(ax, ay, bx, by, cx, cy)) > 1.0e-7f);
    }

    private static float sign2D(float p1x, float p1y, float p2x, float p2y, float p3x, float p3y) {
        return (p1x - p3x) * (p2y - p3y) - (p2x - p3x) * (p1y - p3y);
    }

    private static Path findProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve(Path.of("src", "main", "java")))) {
                return cursor;
            }
            cursor = cursor.getParent();
        }
        throw new IllegalStateException("Could not locate latexcraft project root");
    }

    private static Set<String> readConstantPoolUtf8(Path classFile) throws IOException {
        Set<String> utf8s = new LinkedHashSet<>();
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(Files.newInputStream(classFile)))) {
            int magic = in.readInt();
            if (magic != 0xCAFEBABE) {
                throw new IOException("Invalid classfile magic in " + classFile);
            }
            in.readUnsignedShort();
            in.readUnsignedShort();
            int cpCount = in.readUnsignedShort();
            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8s.add(in.readUTF());
                    case 3, 4, 9, 10, 11, 12, 17, 18 -> skipFully(in, 4);
                    case 5, 6 -> {
                        skipFully(in, 8);
                        i++;
                    }
                    case 7, 8, 16, 19, 20 -> skipFully(in, 2);
                    case 15 -> skipFully(in, 3);
                    default -> throw new IOException("Unknown constant-pool tag " + tag);
                }
            }
        }
        return utf8s;
    }

    private static void skipFully(DataInputStream in, int bytes) throws IOException {
        int remaining = bytes;
        while (remaining > 0) {
            int skipped = in.skipBytes(remaining);
            if (skipped <= 0) {
                in.readByte();
                remaining--;
            } else {
                remaining -= skipped;
            }
        }
    }

    private static final class RecordedVertex {
        float x, y, z;
        int r, g, b, a;
        int light;
        float nx, ny, nz;
    }

    private static final class RecordingVertexConsumer implements VertexConsumer {
        final List<RecordedVertex> vertices = new ArrayList<>();
        private RecordedVertex current;

        @Override
        public VertexConsumer addVertex(float x, float y, float z) {
            current = new RecordedVertex();
            current.x = x;
            current.y = y;
            current.z = z;
            vertices.add(current);
            return this;
        }

        @Override
        public VertexConsumer setColor(int r, int g, int b, int a) {
            current.r = r;
            current.g = g;
            current.b = b;
            current.a = a;
            return this;
        }

        @Override
        public VertexConsumer setColor(int color) {
            current.a = (color >>> 24) & 0xFF;
            current.r = (color >>> 16) & 0xFF;
            current.g = (color >>> 8) & 0xFF;
            current.b = color & 0xFF;
            return this;
        }

        @Override
        public VertexConsumer setUv(float u, float v) {
            return this;
        }

        @Override
        public VertexConsumer setUv1(int u, int v) {
            return this;
        }

        @Override
        public VertexConsumer setUv2(int u, int v) {
            current.light = (u & 0xFFFF) | ((v & 0xFFFF) << 16);
            return this;
        }

        @Override
        public VertexConsumer setUv3(float u, float v) {
            return this;
        }

        @Override
        public VertexConsumer setLight(int packedLight) {
            current.light = packedLight;
            return this;
        }

        @Override
        public VertexConsumer setNormal(float nx, float ny, float nz) {
            current.nx = nx;
            current.ny = ny;
            current.nz = nz;
            return this;
        }

        @Override
        public VertexConsumer setLineWidth(float width) {
            return this;
        }
    }
}
