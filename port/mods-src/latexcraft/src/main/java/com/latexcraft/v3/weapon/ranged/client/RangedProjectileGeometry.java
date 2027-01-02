package com.latexcraft.v3.weapon.ranged.client;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import net.minecraft.client.renderer.texture.OverlayTexture;
import org.joml.Matrix4f;

/**
 * Shared zero-GC 3D geometry vertex emitter for all 5 V3 Ranged Weapon projectile renderers.
 *
 * <p>Strictly isolated inside {@code .client} for dedicated-server side safety.
 */
final class RangedProjectileGeometry {

    private RangedProjectileGeometry() {}

    /** Emits an axis-aligned 6-face textured box in the current {@link PoseStack.Pose}. */
    static void emitBox(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            int r, int g, int b, int a,
            int light
    ) {
        Matrix4f mat = pose.pose();
        emitQuad(mat, pose, consumer, x0, y1, z0, x0, y1, z1, x1, y1, z1, x1, y1, z0, 0, 1, 0, r, g, b, a, light);
        emitQuad(mat, pose, consumer, x0, y0, z1, x0, y0, z0, x1, y0, z0, x1, y0, z1, 0, -1, 0, r, g, b, a, light);
        emitQuad(mat, pose, consumer, x0, y0, z1, x1, y0, z1, x1, y1, z1, x0, y1, z1, 0, 0, 1, r, g, b, a, light);
        emitQuad(mat, pose, consumer, x1, y0, z0, x0, y0, z0, x0, y1, z0, x1, y1, z0, 0, 0, -1, r, g, b, a, light);
        emitQuad(mat, pose, consumer, x1, y0, z1, x1, y0, z0, x1, y1, z0, x1, y1, z1, 1, 0, 0, r, g, b, a, light);
        emitQuad(mat, pose, consumer, x0, y0, z0, x0, y0, z1, x0, y1, z1, x0, y1, z0, -1, 0, 0, r, g, b, a, light);
    }

    /** Convenience overload for fully opaque ({@code alpha = 255}) boxes. */
    static void emitSolidBox(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            int r, int g, int b,
            int light
    ) {
        emitBox(pose, consumer, x0, y0, z0, x1, y1, z1, r, g, b, 255, light);
    }

    /**
     * Emits a 4-sided 3D elastic tether tube connecting local origin {@code (0, 0, 0)} to
     * {@code (endX, endY, endZ)} with subtle catenary sag so harpoon cables and grapple tendrils
     * remain visibly thick and glossy from every camera angle.
     */
    static void emitTetherTube(
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float startX, float startY, float startZ,
            float endX, float endY, float endZ,
            float radius,
            float sag,
            int segments,
            int r, int g, int b, int a,
            int light
    ) {
        float dx = endX - startX;
        float dy = endY - startY;
        float dz = endZ - startZ;
        float len = (float) Math.sqrt(dx * dx + dy * dy + dz * dz);
        if (len < 0.08f) {
            return;
        }
        float dirX = dx / len;
        float dirY = dy / len;
        float dirZ = dz / len;

        // Orthonormal cross-section basis (side, up)
        float refX = Math.abs(dirY) > 0.92f ? 1.0f : 0.0f;
        float refY = Math.abs(dirY) > 0.92f ? 0.0f : 1.0f;
        float refZ = 0.0f;

        float sideX = dirY * refZ - dirZ * refY;
        float sideY = dirZ * refX - dirX * refZ;
        float sideZ = dirX * refY - dirY * refX;
        float sideLen = (float) Math.sqrt(sideX * sideX + sideY * sideY + sideZ * sideZ);
        if (sideLen < 1.0e-5f) {
            return;
        }
        sideX = (sideX / sideLen) * radius;
        sideY = (sideY / sideLen) * radius;
        sideZ = (sideZ / sideLen) * radius;

        float upX = (sideY * dirZ - sideZ * dirY);
        float upY = (sideZ * dirX - sideX * dirZ);
        float upZ = (sideX * dirY - sideY * dirX);

        Matrix4f mat = pose.pose();
        int safeSegs = Math.clamp(segments, 2, 16);

        float prevX = startX;
        float prevY = startY;
        float prevZ = startZ;

        for (int i = 1; i <= safeSegs; i++) {
            float t = (float) i / safeSegs;
            float arch = -sag * 4.0f * t * (1.0f - t);
            float curX = startX + dx * t;
            float curY = startY + dy * t + arch;
            float curZ = startZ + dz * t;

            // 4 ribbon faces forming a solid square tube
            emitQuad(mat, pose, consumer,
                    prevX - sideX + upX, prevY - sideY + upY, prevZ - sideZ + upZ,
                    curX - sideX + upX, curY - sideY + upY, curZ - sideZ + upZ,
                    curX + sideX + upX, curY + sideY + upY, curZ + sideZ + upZ,
                    prevX + sideX + upX, prevY + sideY + upY, prevZ + sideZ + upZ,
                    0, 1, 0, r, g, b, a, light);
            emitQuad(mat, pose, consumer,
                    prevX + sideX - upX, prevY + sideY - upY, prevZ + sideZ - upZ,
                    curX + sideX - upX, curY + sideY - upY, curZ + sideZ - upZ,
                    curX - sideX - upX, curY - sideY - upY, curZ - sideZ - upZ,
                    prevX - sideX - upX, prevY - sideY - upY, prevZ - sideZ - upZ,
                    0, -1, 0, r, g, b, a, light);
            emitQuad(mat, pose, consumer,
                    prevX + sideX + upX, prevY + sideY + upY, prevZ + sideZ + upZ,
                    curX + sideX + upX, curY + sideY + upY, curZ + sideZ + upZ,
                    curX + sideX - upX, curY + sideY - upY, curZ + sideZ - upZ,
                    prevX + sideX - upX, prevY + sideY - upY, prevZ + sideZ - upZ,
                    1, 0, 0, r, g, b, a, light);
            emitQuad(mat, pose, consumer,
                    prevX - sideX - upX, prevY - sideY - upY, prevZ - sideZ - upZ,
                    curX - sideX - upX, curY - sideY - upY, curZ - sideZ - upZ,
                    curX - sideX + upX, curY - sideY + upY, curZ - sideZ + upZ,
                    prevX - sideX + upX, prevY - sideY + upY, prevZ - sideZ + upZ,
                    -1, 0, 0, r, g, b, a, light);

            prevX = curX;
            prevY = curY;
            prevZ = curZ;
        }
    }

    static void emitQuad(
            Matrix4f mat,
            PoseStack.Pose pose,
            VertexConsumer consumer,
            float x0, float y0, float z0,
            float x1, float y1, float z1,
            float x2, float y2, float z2,
            float x3, float y3, float z3,
            float nx, float ny, float nz,
            int r, int g, int b, int a,
            int light
    ) {
        consumer.addVertex(mat, x0, y0, z0).setColor(r, g, b, a).setUv(0f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x1, y1, z1).setColor(r, g, b, a).setUv(1f, 0f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x2, y2, z2).setColor(r, g, b, a).setUv(1f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
        consumer.addVertex(mat, x3, y3, z3).setColor(r, g, b, a).setUv(0f, 1f)
                .setOverlay(OverlayTexture.NO_OVERLAY).setLight(light).setNormal(pose, nx, ny, nz);
    }
}
