package com.oalgocraft.client.render.gui;

import java.util.List;
import org.joml.Matrix3x2fc;
import org.joml.Matrix4f;
import org.joml.Vector2f;
import org.joml.Vector3f;
import org.jspecify.annotations.Nullable;

/**
 * Pure-Java 3D transform, rotation resolution, and PiP texture-bounds math for
 * {@link OalgoGuiBlockRenderer} and {@link OalgoGuiBlockSubmitHelper}.
 *
 * <p>Kept free of Minecraft runtime state so all alignment, rotation-axis stability, bounding-box,
 * pooling stability, and Z-compression invariants are exhaustively covered by JUnit tests.
 */
public final class OalgoGuiBlockLayout {
    /** Minimum half-extent (in GUI pixels) around a part center to avoid clipping tall partials. */
    public static final int MIN_HALF_EXTENT = 24;

    /** Maximum half-extent (in GUI pixels) for a single part (caps offscreen PiP size). */
    public static final int MAX_HALF_EXTENT = 256;

    /** Maximum width/height (in GUI pixels) for a batched multi-part scene PiP rect. */
    public static final int MAX_BATCH_EXTENT = 512;

    /**
     * Multiples (in GUI pixels) to which batched scene dimensions are quantized so oscillating
     * animations (press head, deployer pole, mixer whisk, spout nozzle) reuse the exact same
     * pooled Vulkan color+depth texture in {@code PictureInPictureRendererPool} every frame.
     */
    public static final int BATCH_SIZE_QUANTUM = 64;

    /**
     * Multiplier of {@code abs(effectiveScale)} for half-extent around the block center.
     * Create partial models like {@code MECHANICAL_MIXER_POLE} extend up to {@code y = 2.0} blocks,
     * so {@code 2.5 * scale} gives generous margin in every direction while remaining rotation-invariant.
     */
    public static final float HALF_EXTENT_SCALE_FACTOR = 2.5f;

    /**
     * Maximum safe physical pixel scale before orthographic Z-compression activates so rotated
     * blocks stay strictly inside {@code PictureInPictureRenderer}'s {@code [-1000, +1000]} Z range
     * even for giant {@code ConfigScreen} previews ({@code scale = 200}) at 4K {@code guiScale = 4}.
     */
    public static final float Z_COMPRESS_THRESHOLD_PX = 200.0f;

    private OalgoGuiBlockLayout() {}

    public enum SceneMode {
        /** Batch consecutive submits into one depth-buffered PiP pass without overriding rotations. */
        BATCH_ONLY,
        /**
         * Supply scene outer camera rotation {@code (camX, camY)} and strip the baked-in
         * {@code (camX, camY)} from {@code rotateBlock(...)} calls that did not separately call
         * {@code rotate(...)}. Recovers exact Create 1.21.1 two-stage camera + block-axis rotation.
         */
        STRIP_CAM_FROM_ROTATE_BLOCK,
        /**
         * Same as {@link #STRIP_CAM_FROM_ROTATE_BLOCK}, and for {@code AnimatedBlazeBurner}'s
         * {@code atLocal(1, y, 1).rotateBlock(-15.5, 202.5, 0)} (ported from 1.21.1
         * {@code atLocal(1, y, 1).rotate(0, 180, 0)}), restores the {@code (0, 0, 0)} pivot so the
         * blaze head &amp; rods sit dead-center inside the burner cage.
         */
        STRIP_CAM_UNPIVOT_OFFSET,
        /**
         * For {@code ProcessingViaFanCategory}: supply {@code (-12.5, 22.5)} camera rotation and
         * strip {@code (-12.5, 22.5)} ONLY from the fan inner/casing {@code rotateBlock} calls
         * (leaving subclass {@code renderAttachedBlock} local rotations like {@code FanEndingCategory}'s
         * {@code rotateBlock(0, 180, 0)} intact!).
         */
        STRIP_CAM_FROM_FAN_ONLY
    }

    public record Rect(int x0, int y0, int x1, int y1) {
        public int width() {
            return x1 - x0;
        }

        public int height() {
            return y1 - y0;
        }
    }

    public record OriginAndScale(float originX, float originY, float effectiveScale) {}

    public record ResolvedRotations(
            float camXRot,
            float camYRot,
            float camZRot,
            float blockXRot,
            float blockYRot,
            float blockZRot,
            float rotOffX,
            float rotOffY,
            float rotOffZ) {}

    /**
     * Extracts screen-space origin {@code (originX, originY)} and signed effective scale from the
     * caller's pre-{@code transformMatrix} 2D {@code Matrix3x2fc} pose plus the builder's
     * {@code (x, y, scale)}.
     */
    public static OriginAndScale extractOriginAndScale(
            Matrix3x2fc pose, float builderX, float builderY, double builderScale) {
        Vector2f origin = pose.transformPosition(builderX, builderY, new Vector2f());
        float sx = (float) Math.hypot(pose.m00(), pose.m01());
        float sy = (float) Math.hypot(pose.m10(), pose.m11());
        float parentScale = 0.5f * (sx + sy);
        if (!Float.isFinite(parentScale) || parentScale <= 0.0f) {
            parentScale = 1.0f;
        }
        float signedScale = parentScale * (float) builderScale;
        if (!Float.isFinite(signedScale)) {
            signedScale = 0.0f;
        }
        return new OriginAndScale(origin.x, origin.y, signedScale);
    }

    /**
     * Resolves outer camera rotation, inner block rotation, and 3D rotation pivot from the builder's
     * recorded {@code rotate}/{@code rotateBlock}/{@code withRotationOffset} calls and any active
     * {@link OalgoGuiBlockScene}.
     */
    public static ResolvedRotations resolveRotations(
            boolean hasOuterRot,
            float outerX,
            float outerY,
            float outerZ,
            boolean hasBlockRot,
            float blockX,
            float blockY,
            float blockZ,
            float rotOffX,
            float rotOffY,
            float xLocal,
            float zLocal,
            @Nullable SceneMode sceneMode,
            float sceneCamX,
            float sceneCamY) {
        float rotOffZ = (rotOffX != 0.0f || rotOffY != 0.0f) ? 0.5f : 0.0f;

        if (sceneMode != null && sceneMode != SceneMode.BATCH_ONLY) {
            if (hasBlockRot && !hasOuterRot) {
                boolean shouldStrip = sceneMode != SceneMode.STRIP_CAM_FROM_FAN_ONLY
                        || isFanBakedX(blockX);
                float bx = shouldStrip ? (blockX - sceneCamX) : blockX;
                float by = shouldStrip ? (blockY - sceneCamY) : blockY;
                float bz = blockZ;
                float px = rotOffX;
                float py = rotOffY;
                float pz = rotOffZ;
                if (sceneMode == SceneMode.STRIP_CAM_UNPIVOT_OFFSET
                        && Math.abs(xLocal - 1.0f) < 1e-3f
                        && Math.abs(zLocal - 1.0f) < 1e-3f) {
                    px = 0.0f;
                    py = 0.0f;
                    pz = 0.0f;
                }
                return new ResolvedRotations(sceneCamX, sceneCamY, 0.0f, bx, by, bz, px, py, pz);
            }
            if (hasOuterRot && hasBlockRot) {
                return new ResolvedRotations(
                        outerX, outerY, outerZ, blockX, blockY, blockZ, rotOffX, rotOffY, rotOffZ);
            }
            if (hasOuterRot) {
                if (rotOffX != 0.0f || rotOffY != 0.0f) {
                    return new ResolvedRotations(
                            sceneCamX, sceneCamY, 0.0f, outerX, outerY, outerZ, rotOffX, rotOffY, rotOffZ);
                }
                return new ResolvedRotations(outerX, outerY, outerZ, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
            }
            // No explicit rotation on builder (e.g., FanBlasting/Washing/Smoking/Haunting attached block):
            // inherit active scene camera tilt!
            return new ResolvedRotations(sceneCamX, sceneCamY, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
        }

        // Standalone or BATCH_ONLY mode (100% generic Catnip contract):
        if (hasBlockRot) {
            float camX = hasOuterRot ? outerX : 0.0f;
            float camY = hasOuterRot ? outerY : 0.0f;
            float camZ = hasOuterRot ? outerZ : 0.0f;
            return new ResolvedRotations(
                    camX, camY, camZ, blockX, blockY, blockZ, rotOffX, rotOffY, rotOffZ);
        }
        if (hasOuterRot) {
            if (rotOffX != 0.0f || rotOffY != 0.0f) {
                // e.g., Numismatics forwarding rotate(x,y,z).withRotationOffset(0.5, 0.5)
                return new ResolvedRotations(
                        0.0f, 0.0f, 0.0f, outerX, outerY, outerZ, rotOffX, rotOffY, rotOffZ);
            }
            return new ResolvedRotations(outerX, outerY, outerZ, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
        }
        return new ResolvedRotations(0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
    }

    private static boolean isFanBakedX(float blockX) {
        return Math.abs(blockX - (-12.5f)) < 0.5f || Math.abs(blockX - 167.5f) < 0.5f;
    }

    /**
     * Builds the exact 4x4 transform matrix (in GUI pixel coordinates relative to {@code (0, 0)})
     * matching {@link OalgoGuiBlockRenderer#applyPartPose}.
     */
    public static Matrix4f buildPartMatrix(
            float originX,
            float originY,
            float effectiveScale,
            float camXRot,
            float camYRot,
            float camZRot,
            float xLocal,
            float yLocal,
            float zLocal,
            float blockXRot,
            float blockYRot,
            float blockZRot,
            float rotOffX,
            float rotOffY,
            float rotOffZ) {
        Matrix4f m = new Matrix4f();
        m.translate(originX, originY, 0.0f);
        if (camXRot != 0.0f) m.rotateX((float) Math.toRadians(camXRot));
        if (camYRot != 0.0f) m.rotateY((float) Math.toRadians(camYRot));
        if (camZRot != 0.0f) m.rotateZ((float) Math.toRadians(camZRot));
        float absScale = Math.abs(effectiveScale);
        m.scale(absScale, absScale, absScale);
        if (effectiveScale < 0.0f) {
            m.translate(-1.0f, 0.0f, 0.0f);
        }
        if (xLocal != 0.0f || yLocal != 0.0f || zLocal != 0.0f) {
            m.translate(xLocal, yLocal, zLocal);
        }
        m.scale(1.0f, -1.0f, 1.0f);
        if (blockXRot != 0.0f || blockYRot != 0.0f || blockZRot != 0.0f) {
            boolean hasPivot = rotOffX != 0.0f || rotOffY != 0.0f || rotOffZ != 0.0f;
            if (hasPivot) m.translate(rotOffX, rotOffY, rotOffZ);
            if (blockZRot != 0.0f) m.rotateZ((float) Math.toRadians(blockZRot));
            if (blockXRot != 0.0f) m.rotateX((float) Math.toRadians(blockXRot));
            if (blockYRot != 0.0f) m.rotateY((float) Math.toRadians(blockYRot));
            if (hasPivot) m.translate(-rotOffX, -rotOffY, -rotOffZ);
        }
        return m;
    }

    /**
     * Computes the rotation-invariant screen-space center of a part's unit cube {@code (0.5, 0.5, 0.5)}
     * ignoring inner block spin so the resulting PiP box never jitters while spinning.
     */
    public static Vector3f computeRotationInvariantCenter(
            float originX,
            float originY,
            float effectiveScale,
            float camXRot,
            float camYRot,
            float camZRot,
            float xLocal,
            float yLocal,
            float zLocal) {
        Matrix4f m = buildPartMatrix(
                originX, originY, effectiveScale,
                camXRot, camYRot, camZRot,
                xLocal, yLocal, zLocal,
                0.0f, 0.0f, 0.0f,
                0.0f, 0.0f, 0.0f);
        return m.transformPosition(0.5f, 0.5f, 0.5f, new Vector3f());
    }

    /**
     * Computes the unclamped rotation-invariant bounding box around a single part's center.
     * Width and height depend solely on {@code absScale}, maximizing PiP texture pool reuse.
     */
    public static Rect computePartExtent(float centerX, float centerY, float absScale) {
        int half = Math.clamp((int) Math.ceil(HALF_EXTENT_SCALE_FACTOR * absScale), MIN_HALF_EXTENT, MAX_HALF_EXTENT);
        int cx = (int) Math.floor(centerX);
        int cy = (int) Math.floor(centerY);
        return new Rect(cx - half, cy - half, cx + half, cy + half);
    }

    /**
     * Computes a screen-clamped PiP rectangle for a single part, or {@code null} if completely offscreen.
     */
    public static @Nullable Rect computeSinglePartRect(
            float centerX, float centerY, float absScale, int guiWidth, int guiHeight) {
        if (!Float.isFinite(centerX) || !Float.isFinite(centerY) || !Float.isFinite(absScale) || absScale <= 0.0f) {
            return null;
        }
        return clampToScreen(computePartExtent(centerX, centerY, absScale), guiWidth, guiHeight);
    }

    /**
     * Computes a frame-stable, screen-clamped PiP rectangle enclosing all parts in a batched scene.
     * Dimensions are quantized upward to {@link #BATCH_SIZE_QUANTUM} multiples so oscillating parts
     * reuse pooled Vulkan textures across frames without reallocation churn.
     */
    public static @Nullable Rect computeBatchRect(List<Rect> partExtents, int guiWidth, int guiHeight) {
        if (partExtents == null || partExtents.isEmpty() || guiWidth <= 0 || guiHeight <= 0) {
            return null;
        }
        int minX = Integer.MAX_VALUE;
        int minY = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE;
        int maxY = Integer.MIN_VALUE;
        int maxPartW = 0;
        int maxPartH = 0;
        for (int i = 0, n = partExtents.size(); i < n; i++) {
            Rect r = partExtents.get(i);
            if (r.x0() < minX) minX = r.x0();
            if (r.y0() < minY) minY = r.y0();
            if (r.x1() > maxX) maxX = r.x1();
            if (r.y1() > maxY) maxY = r.y1();
            if (r.width() > maxPartW) maxPartW = r.width();
            if (r.height() > maxPartH) maxPartH = r.height();
        }
        // Reserve 1.5x single-part span before quantizing upward so oscillating parts (press head,
        // deployer pole, mixer whisk, spout nozzle) never cross a quantum boundary mid-animation.
        int rawW = Math.max(Math.max(1, maxX - minX), maxPartW + (maxPartW / 2));
        int rawH = Math.max(Math.max(1, maxY - minY), maxPartH + (maxPartH / 2));
        int qW = Math.min(MAX_BATCH_EXTENT, quantizeUp(rawW, BATCH_SIZE_QUANTUM));
        int qH = Math.min(MAX_BATCH_EXTENT, quantizeUp(rawH, BATCH_SIZE_QUANTUM));
        int cx = (minX + maxX) / 2;
        int cy = (minY + maxY) / 2;
        int x0 = cx - qW / 2;
        int y0 = cy - qH / 2;
        return clampToScreen(new Rect(x0, y0, x0 + qW, y0 + qH), guiWidth, guiHeight);
    }

    public static @Nullable Rect clampToScreen(Rect rect, int guiWidth, int guiHeight) {
        if (rect == null || guiWidth <= 0 || guiHeight <= 0) {
            return null;
        }
        int x0 = Math.max(0, rect.x0());
        int y0 = Math.max(0, rect.y0());
        int x1 = Math.min(guiWidth, rect.x1());
        int y1 = Math.min(guiHeight, rect.y1());
        if (x1 <= x0 || y1 <= y0) {
            return null;
        }
        return new Rect(x0, y0, x1, y1);
    }

    public static int quantizeUp(int value, int quantum) {
        if (value <= 0) return quantum;
        return ((value + quantum - 1) / quantum) * quantum;
    }

    /**
     * Computes orthographic Z-compression factor applied strictly to the position matrix (never the
     * normal matrix) so very large scales (e.g. {@code ConfigScreen} {@code scale = 200} at
     * {@code guiScale = 4}) stay safely within {@code PictureInPictureRenderer}'s
     * {@code [-1000, +1000]} clip planes while normal JEI scales keep {@code 1.0f}.
     */
    public static float computeZCompression(float maxAbsScale, int guiScale) {
        float pxScale = Math.abs(maxAbsScale) * Math.max(1, guiScale);
        if (pxScale <= Z_COMPRESS_THRESHOLD_PX) {
            return 1.0f;
        }
        return Z_COMPRESS_THRESHOLD_PX / pxScale;
    }
}
