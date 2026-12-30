package com.latexcraft.client.render;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.util.ARGB;
import org.joml.Matrix3f;
import org.joml.Matrix4f;
import org.joml.Vector3f;

/**
 * Shared zero-allocation 4-face diamond cylindrical cord emitter used by both
 * {@link LatexLeashRenderer} and {@code RubberStakeRenderer}.
 *
 * <p>Hoists per-segment ring corner offsets and transforms each segment-face normal by
 * {@link PoseStack.Pose#normal()} once per quad instead of once per vertex (cutting
 * {@code Math.sqrt} calls by 4x and normal matrix transforms by 4x).
 */
public final class LatexCordGeometry {
    private static final float DIAG = 0.70710678f;
    private static final float[] RING_COS = {DIAG, -DIAG, -DIAG, DIAG};
    private static final float[] RING_SIN = {DIAG, DIAG, -DIAG, -DIAG};
    private static final float[] RING_U = {0.0f, 0.25f, 0.50f, 0.75f, 1.0f};
    private static final float[] FACE_N_COS = {
            (RING_COS[0] + RING_COS[1]) * 0.5f,
            (RING_COS[1] + RING_COS[2]) * 0.5f,
            (RING_COS[2] + RING_COS[3]) * 0.5f,
            (RING_COS[3] + RING_COS[0]) * 0.5f
    };
    private static final float[] FACE_N_SIN = {
            (RING_SIN[0] + RING_SIN[1]) * 0.5f,
            (RING_SIN[1] + RING_SIN[2]) * 0.5f,
            (RING_SIN[2] + RING_SIN[3]) * 0.5f,
            (RING_SIN[3] + RING_SIN[0]) * 0.5f
    };

    // Render-thread scratch arrays sized lazily to max segment count (zero steady-state alloc).
    private static float[] cornerX = new float[0];
    private static float[] cornerY = new float[0];
    private static float[] cornerZ = new float[0];
    private static final Vector3f NORMAL_SCRATCH = new Vector3f();

    private LatexCordGeometry() {}

    private static void ensureCornerCapacity(int ringCount) {
        int needed = ringCount * 4;
        if (cornerX.length < needed) {
            cornerX = new float[needed];
            cornerY = new float[needed];
            cornerZ = new float[needed];
        }
    }

    /**
     * Emits a glossy 4-sided diamond cord strip along pre-sampled curve points with orthonormal
     * frame arrays.
     */
    public static void emitDiamondCord(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            int segments,
            float radius,
            int baseArgb,
            float[] faceSpecular,
            float[] ptsX,
            float[] ptsY,
            float[] ptsZ,
            float[] sideX,
            float[] sideY,
            float[] sideZ,
            float[] upX,
            float[] upY,
            float[] upZ,
            int[] segLight
    ) {
        int rings = segments + 1;
        ensureCornerCapacity(rings);

        // Compute all 4 ring vertices once per curve sample (instead of 4x per face loop).
        for (int i = 0; i < rings; i++) {
            float px = ptsX[i];
            float py = ptsY[i];
            float pz = ptsZ[i];
            float sx = sideX[i];
            float sy = sideY[i];
            float sz = sideZ[i];
            float ux = upX[i];
            float uy = upY[i];
            float uz = upZ[i];
            int base = i * 4;
            for (int corner = 0; corner < 4; corner++) {
                float c = RING_COS[corner];
                float s = RING_SIN[corner];
                cornerX[base + corner] = px + (sx * c + ux * s) * radius;
                cornerY[base + corner] = py + (sy * c + uy * s) * radius;
                cornerZ[base + corner] = pz + (sz * c + uz * s) * radius;
            }
        }

        Matrix4f mat = pose.pose();
        Matrix3f normMat = pose.normal();

        int fr0 = ARGB.red(LatexLeashRenderer.computeCordSpecularColor(baseArgb, faceSpecular[0]));
        int fg0 = ARGB.green(LatexLeashRenderer.computeCordSpecularColor(baseArgb, faceSpecular[0]));
        int fb0 = ARGB.blue(LatexLeashRenderer.computeCordSpecularColor(baseArgb, faceSpecular[0]));
        int c1Color = LatexLeashRenderer.computeCordSpecularColor(baseArgb, faceSpecular[1]);
        int c2Color = LatexLeashRenderer.computeCordSpecularColor(baseArgb, faceSpecular[2]);
        int c3Color = LatexLeashRenderer.computeCordSpecularColor(baseArgb, faceSpecular[3]);
        int[] fR = {fr0, ARGB.red(c1Color), ARGB.red(c2Color), ARGB.red(c3Color)};
        int[] fG = {fg0, ARGB.green(c1Color), ARGB.green(c2Color), ARGB.green(c3Color)};
        int[] fB = {fb0, ARGB.blue(c1Color), ARGB.blue(c2Color), ARGB.blue(c3Color)};

        for (int face = 0; face < 4; face++) {
            int nextFace = (face + 1) & 3;
            float u0 = RING_U[face];
            float u1 = RING_U[face + 1];
            int fr = fR[face];
            int fg = fG[face];
            int fb = fB[face];
            float nCos = FACE_N_COS[face];
            float nSin = FACE_N_SIN[face];

            for (int i = 0; i < segments; i++) {
                int j = i + 1;
                int b0 = i * 4;
                int b1 = j * 4;
                float v0 = i * 0.5f;
                float v1 = j * 0.5f;

                float nx = sideX[i] * nCos + upX[i] * nSin;
                float ny = sideY[i] * nCos + upY[i] * nSin;
                float nz = sideZ[i] * nCos + upZ[i] * nSin;
                float nLenSq = nx * nx + ny * ny + nz * nz;
                if (nLenSq > 1.0e-10f) {
                    float inv = 1.0f / (float) Math.sqrt(nLenSq);
                    nx *= inv;
                    ny *= inv;
                    nz *= inv;
                } else {
                    nx = 0.0f;
                    ny = 1.0f;
                    nz = 0.0f;
                }
                normMat.transform(nx, ny, nz, NORMAL_SCRATCH);
                float tnx = NORMAL_SCRATCH.x;
                float tny = NORMAL_SCRATCH.y;
                float tnz = NORMAL_SCRATCH.z;

                int light0 = segLight[i];
                int light1 = segLight[j];

                int i0 = b0 + face;
                int i1 = b0 + nextFace;
                int j1 = b1 + nextFace;
                int j0 = b1 + face;

                consumer.addVertex(mat, cornerX[i0], cornerY[i0], cornerZ[i0])
                        .setColor(fr, fg, fb, 255)
                        .setUv(u0, v0)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light0)
                        .setNormal(tnx, tny, tnz);
                consumer.addVertex(mat, cornerX[i1], cornerY[i1], cornerZ[i1])
                        .setColor(fr, fg, fb, 255)
                        .setUv(u1, v0)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light0)
                        .setNormal(tnx, tny, tnz);
                consumer.addVertex(mat, cornerX[j1], cornerY[j1], cornerZ[j1])
                        .setColor(fr, fg, fb, 255)
                        .setUv(u1, v1)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light1)
                        .setNormal(tnx, tny, tnz);
                consumer.addVertex(mat, cornerX[j0], cornerY[j0], cornerZ[j0])
                        .setColor(fr, fg, fb, 255)
                        .setUv(u0, v1)
                        .setOverlay(OverlayTexture.NO_OVERLAY)
                        .setLight(light1)
                        .setNormal(tnx, tny, tnz);
            }
        }
    }
}
