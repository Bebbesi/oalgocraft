package com.oalgocraft.client.render.gui;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.navigation.ScreenRectangle;
import net.minecraft.client.renderer.state.gui.pip.PictureInPictureRenderState;
import org.jspecify.annotations.Nullable;

/**
 * Render-thread batching scope for multi-part Create JEI 3D machine previews.
 *
 * <p>All {@code GuiGameElement} block/partial/fluid/BE parts submitted between {@link #begin} and
 * {@link #end} share a single Vulkan offscreen color+depth PiP render pass, giving true 3D hardware
 * depth occlusion between machine housings, shafts, pistons, whisks, blaze heads, and fluids while
 * reducing GPU texture &amp; render-pass count by ~5x per JEI page.
 */
public final class OalgoGuiBlockScene {
    private static final Deque<ActiveScene> STACK = new ArrayDeque<>();

    private OalgoGuiBlockScene() {}

    public record SceneConfig(float camX, float camY, OalgoGuiBlockLayout.SceneMode mode) {}

    /**
     * Resolves the scene batching and camera-tilt configuration for a Create JEI {@code Animated*}
     * drawable class name.
     */
    public static SceneConfig configForAnimatedClass(String className) {
        if (className == null) {
            return new SceneConfig(0.0f, 0.0f, OalgoGuiBlockLayout.SceneMode.BATCH_ONLY);
        }
        return switch (className) {
            case "com.simibubi.create.compat.jei.category.animations.AnimatedPress",
                    "com.simibubi.create.compat.jei.category.animations.AnimatedDeployer",
                    "com.simibubi.create.compat.jei.category.animations.AnimatedMixer" ->
                new SceneConfig(-15.5f, 22.5f, OalgoGuiBlockLayout.SceneMode.STRIP_CAM_FROM_ROTATE_BLOCK);
            case "com.simibubi.create.compat.jei.category.animations.AnimatedBlazeBurner" ->
                new SceneConfig(-15.5f, 22.5f, OalgoGuiBlockLayout.SceneMode.STRIP_CAM_UNPIVOT_OFFSET);
            case "com.simibubi.create.compat.jei.category.animations.AnimatedSaw" ->
                new SceneConfig(-15.5f, 112.5f, OalgoGuiBlockLayout.SceneMode.STRIP_CAM_FROM_ROTATE_BLOCK);
            case "com.simibubi.create.compat.jei.category.animations.AnimatedCrushingWheels" ->
                new SceneConfig(0.0f, -22.5f, OalgoGuiBlockLayout.SceneMode.STRIP_CAM_FROM_ROTATE_BLOCK);
            case "com.simibubi.create.compat.jei.category.animations.AnimatedCrafter" ->
                new SceneConfig(-12.5f, 22.5f, OalgoGuiBlockLayout.SceneMode.STRIP_CAM_FROM_ROTATE_BLOCK);
            default -> new SceneConfig(0.0f, 0.0f, OalgoGuiBlockLayout.SceneMode.BATCH_ONLY);
        };
    }

    public static void beginForAnimatedClass(String className, GuiGraphicsExtractor guiGraphics) {
        SceneConfig cfg = configForAnimatedClass(className);
        begin(guiGraphics, cfg.camX(), cfg.camY(), cfg.mode());
    }

    public static void begin(
            GuiGraphicsExtractor guiGraphics, float camX, float camY, OalgoGuiBlockLayout.SceneMode mode) {
        STACK.push(new ActiveScene(guiGraphics, camX, camY, mode));
    }

    public static void end(GuiGraphicsExtractor guiGraphics) {
        ActiveScene scene = STACK.poll();
        if (scene == null || scene.parts.isEmpty()) {
            return;
        }
        GuiGraphicsExtractor target = scene.guiGraphics != null ? scene.guiGraphics : guiGraphics;
        if (target == null) {
            return;
        }
        OalgoGuiBlockLayout.Rect rect = OalgoGuiBlockLayout.computeBatchRect(
                scene.extents, target.guiWidth(), target.guiHeight());
        if (rect == null) {
            return;
        }
        ScreenRectangle scissor = target.peekScissorStack();
        ScreenRectangle bounds = PictureInPictureRenderState.getBounds(
                rect.x0(), rect.y0(), rect.x1(), rect.y1(), scissor);
        if (bounds == null) {
            return;
        }
        target.submitPictureInPictureRenderState(new OalgoGuiBlockRenderState(
                scene.parts, rect.x0(), rect.y0(), rect.x1(), rect.y1(), scissor, bounds));
    }

    static @Nullable ActiveScene current(GuiGraphicsExtractor guiGraphics) {
        ActiveScene top = STACK.peek();
        if (top != null && top.guiGraphics == guiGraphics) {
            return top;
        }
        return null;
    }

    /** Clears any leaked scene entries (for defensive test isolation). */
    static void clearForTest() {
        STACK.clear();
    }

    static final class ActiveScene {
        final GuiGraphicsExtractor guiGraphics;
        final float camX;
        final float camY;
        final OalgoGuiBlockLayout.SceneMode mode;
        final List<OalgoGuiBlockRenderState.Part> parts = new ArrayList<>(6);
        final List<OalgoGuiBlockLayout.Rect> extents = new ArrayList<>(6);

        ActiveScene(
                GuiGraphicsExtractor guiGraphics,
                float camX,
                float camY,
                OalgoGuiBlockLayout.SceneMode mode) {
            this.guiGraphics = guiGraphics;
            this.camX = camX;
            this.camY = camY;
            this.mode = mode;
        }

        void add(OalgoGuiBlockRenderState.Part part, OalgoGuiBlockLayout.Rect extent) {
            this.parts.add(part);
            this.extents.add(extent);
        }
    }
}
