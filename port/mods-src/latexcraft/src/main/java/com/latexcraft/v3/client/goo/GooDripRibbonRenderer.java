package com.latexcraft.v3.client.goo;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import java.util.ArrayList;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.util.LightCoordsUtil;
import org.jetbrains.annotations.Nullable;
import org.joml.Matrix3f;
import org.joml.Matrix4f;

/**
 * Zero-allocation 3D hanging viscous goo ribbon &amp; teardrop droplet renderer shared by both
 * vanilla {@code HumanoidModel} layers and FBXCraft {@code fbxskins} avatars.
 *
 * <p>Each anchor emits a pair of perpendicular crossed vertical ribbons extending downward in model
 * space ({@code +Y} down) with organic stretch-and-drip cycling, supporting both Vanilla Vulkan
 * ({@code QUADS}) and Bliss Vulkan / Iris ({@code TRIANGLES}) pipelines seamlessly.
 */
public final class GooDripRibbonRenderer {
    public static final int MAX_ANCHORS = 10;

    private static final ArrayList<RibbonDrawCall> CALL_POOL = new ArrayList<>(16);
    private static int poolCursor;

    private GooDripRibbonRenderer() {}

    /** Resets pooled draw-call state at the start of every render frame (zero GC churn). */
    public static void beginFrame() {
        for (int i = 0; i < poolCursor; i++) {
            CALL_POOL.get(i).clear();
        }
        poolCursor = 0;
    }

    /** Clears pool memory on disconnect / resource reload. */
    public static void clearPool() {
        CALL_POOL.clear();
        poolCursor = 0;
    }

    /**
     * Submits crossed 3D dripping goo ribbons at {@code anchorCount} model-space coordinates packed
     * into {@code anchorsXyz} ({@code 3} floats per anchor).
     */
    public static void submitRibbons(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            float[] anchorsXyz,
            int anchorCount,
            float scale,
            GooCoatingProfile profile,
            float timeSeconds,
            int packedLight,
            int overlay,
            boolean useIrisTriangles,
            @Nullable RenderType irisTranslucentRibbon,
            @Nullable RenderType irisEmissiveRibbon
    ) {
        if (profile == null || !profile.hasRibbons() || anchorCount <= 0 || anchorsXyz == null) {
            return;
        }
        int count = Math.min(anchorCount, Math.min(MAX_ANCHORS, anchorsXyz.length / 3));
        if (count <= 0) {
            return;
        }

        boolean emissive = profile.variant().isEmissive();
        int baseColor = profile.ribbonColorArgb();
        int light = emissive ? LightCoordsUtil.FULL_BRIGHT : packedLight;

        RenderType baseType;
        boolean emitTriangles;
        if (useIrisTriangles && irisTranslucentRibbon != null) {
            baseType = irisTranslucentRibbon;
            emitTriangles = true;
        } else {
            baseType = emissive
                    ? RenderTypes.entityTranslucentEmissive(GooCoatingTextures.RIBBON)
                    : RenderTypes.entityTranslucent(GooCoatingTextures.RIBBON, false);
            emitTriangles = false;
        }

        RibbonDrawCall baseCall = borrow();
        baseCall.set(anchorsXyz, count, scale, baseColor, profile.scrollSpeed(), timeSeconds, light, overlay, emitTriangles);
        collector.order(14).submitCustomGeometry(poseStack, baseType, baseCall);

        // Under Iris shaders, add a soft additive emissive pass so molten & bioluminescent drips bloom cleanly
        if (emissive && useIrisTriangles && irisEmissiveRibbon != null) {
            RibbonDrawCall emCall = borrow();
            emCall.set(
                    anchorsXyz,
                    count,
                    scale,
                    profile.emissiveColorArgb(),
                    profile.scrollSpeed(),
                    timeSeconds,
                    LightCoordsUtil.FULL_BRIGHT,
                    overlay,
                    true
            );
            collector.order(15).submitCustomGeometry(poseStack, irisEmissiveRibbon, emCall);
        }
    }

    private static RibbonDrawCall borrow() {
        if (poolCursor < CALL_POOL.size()) {
            return CALL_POOL.get(poolCursor++);
        }
        RibbonDrawCall call = new RibbonDrawCall();
        CALL_POOL.add(call);
        poolCursor++;
        return call;
    }

    private static final class RibbonDrawCall implements SubmitNodeCollector.CustomGeometryRenderer {
        private final float[] anchors = new float[MAX_ANCHORS * 3];
        private int count;
        private float scale;
        private int colorArgb;
        private float scrollSpeed;
        private float timeSeconds;
        private int light;
        private int overlay;
        private boolean triangles;

        void set(
                float[] srcAnchors,
                int count,
                float scale,
                int colorArgb,
                float scrollSpeed,
                float timeSeconds,
                int light,
                int overlay,
                boolean triangles
        ) {
            this.count = Math.min(MAX_ANCHORS, count);
            System.arraycopy(srcAnchors, 0, this.anchors, 0, this.count * 3);
            this.scale = Float.isFinite(scale) && scale > 0.1f ? scale : 1.0f;
            this.colorArgb = colorArgb;
            this.scrollSpeed = scrollSpeed;
            this.timeSeconds = timeSeconds;
            this.light = light;
            this.overlay = overlay;
            this.triangles = triangles;
        }

        void clear() {
            this.count = 0;
        }

        @Override
        public void render(PoseStack.Pose pose, VertexConsumer consumer) {
            if (count <= 0) {
                return;
            }
            Matrix4f mat = pose.pose();
            Matrix3f normMat = pose.normal();

            int baseA = (colorArgb >>> 24) & 0xFF;
            int rgb = colorArgb & 0x00FFFFFF;

            // Pre-transform two perpendicular model-space normals (+Z and +X) into view space
            float nzX = normMat.m20();
            float nzY = normMat.m21();
            float nzZ = normMat.m22();
            float nzLen = (float) Math.sqrt(nzX * nzX + nzY * nzY + nzZ * nzZ);
            if (nzLen > 1e-5f) {
                nzX /= nzLen;
                nzY /= nzLen;
                nzZ /= nzLen;
            } else {
                nzX = 0.0f;
                nzY = 0.0f;
                nzZ = 1.0f;
            }

            float nxX = normMat.m00();
            float nxY = normMat.m01();
            float nxZ = normMat.m02();
            float nxLen = (float) Math.sqrt(nxX * nxX + nxY * nxY + nxZ * nxZ);
            if (nxLen > 1e-5f) {
                nxX /= nxLen;
                nxY /= nxLen;
                nxZ /= nxLen;
            } else {
                nxX = 1.0f;
                nxY = 0.0f;
                nxZ = 0.0f;
            }

            for (int i = 0; i < count; i++) {
                float ax = anchors[i * 3];
                float ay = anchors[i * 3 + 1];
                float az = anchors[i * 3 + 2];

                float cycle = GooCoatingProfile.computeRibbonCycle(timeSeconds, i, scrollSpeed);
                // Smooth stretch-out from 0.14m -> 0.34m downward (+Y in model space), fading cleanly near reset
                float stretch = 0.62f + 0.72f * (float) Math.sin(cycle * Math.PI * 0.85);
                float fade = cycle > 0.82f ? Math.max(0.0f, (1.0f - cycle) / 0.18f) : 1.0f;
                int alpha = Math.max(0, Math.min(255, Math.round(baseA * fade)));
                if (alpha <= 6) {
                    continue;
                }
                int col = (alpha << 24) | rgb;

                float halfW = (0.044f + 0.012f * (i % 3)) * scale;
                float lenY = (0.20f + 0.055f * (i % 3)) * stretch * scale;
                float y0 = ay;
                float y1 = ay + lenY;

                // Plane 1: oriented along X (normal +Z)
                emitQuad(
                        consumer, mat,
                        ax - halfW, y0, az, 0.0f, 0.0f,
                        ax - halfW, y1, az, 0.0f, 1.0f,
                        ax + halfW, y1, az, 1.0f, 1.0f,
                        ax + halfW, y0, az, 1.0f, 0.0f,
                        col, overlay, light, nzX, nzY, nzZ, triangles
                );

                // Plane 2: perpendicular plane along Z (normal +X) for full 3D visibility from any angle
                emitQuad(
                        consumer, mat,
                        ax, y0, az - halfW, 0.0f, 0.0f,
                        ax, y1, az - halfW, 0.0f, 1.0f,
                        ax, y1, az + halfW, 1.0f, 1.0f,
                        ax, y0, az + halfW, 1.0f, 0.0f,
                        col, overlay, light, nxX, nxY, nxZ, triangles
                );
            }
        }
    }

    private static void emitQuad(
            VertexConsumer out,
            Matrix4f mat,
            float x0, float y0, float z0, float u0, float v0,
            float x1, float y1, float z1, float u1, float v1,
            float x2, float y2, float z2, float u2, float v2,
            float x3, float y3, float z3, float u3, float v3,
            int color,
            int overlay,
            int light,
            float nx, float ny, float nz,
            boolean triangles
    ) {
        if (triangles) {
            addTransformed(out, mat, x0, y0, z0, color, u0, v0, overlay, light, nx, ny, nz);
            addTransformed(out, mat, x1, y1, z1, color, u1, v1, overlay, light, nx, ny, nz);
            addTransformed(out, mat, x2, y2, z2, color, u2, v2, overlay, light, nx, ny, nz);

            addTransformed(out, mat, x0, y0, z0, color, u0, v0, overlay, light, nx, ny, nz);
            addTransformed(out, mat, x2, y2, z2, color, u2, v2, overlay, light, nx, ny, nz);
            addTransformed(out, mat, x3, y3, z3, color, u3, v3, overlay, light, nx, ny, nz);
        } else {
            addTransformed(out, mat, x0, y0, z0, color, u0, v0, overlay, light, nx, ny, nz);
            addTransformed(out, mat, x1, y1, z1, color, u1, v1, overlay, light, nx, ny, nz);
            addTransformed(out, mat, x2, y2, z2, color, u2, v2, overlay, light, nx, ny, nz);
            addTransformed(out, mat, x3, y3, z3, color, u3, v3, overlay, light, nx, ny, nz);
        }
    }

    private static void addTransformed(
            VertexConsumer out,
            Matrix4f mat,
            float x, float y, float z,
            int color,
            float u, float v,
            int overlay,
            int light,
            float nx, float ny, float nz
    ) {
        float px = mat.m00() * x + mat.m10() * y + mat.m20() * z + mat.m30();
        float py = mat.m01() * x + mat.m11() * y + mat.m21() * z + mat.m31();
        float pz = mat.m02() * x + mat.m12() * y + mat.m22() * z + mat.m32();
        out.addVertex(px, py, pz, color, u, v, overlay, light, nx, ny, nz);
    }
}
