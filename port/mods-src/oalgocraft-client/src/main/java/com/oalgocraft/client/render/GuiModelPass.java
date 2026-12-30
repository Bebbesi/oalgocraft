package com.oalgocraft.client.render;

/**
 * Tells whether a 3D model is being drawn into a menu (Ponder scenes, JEI recipes, item icons) and not into the level.
 * Menus use an upside down projection, so their front faces and their light direction are flipped. Render thread only.
 */
public final class GuiModelPass {
    private static int depth;

    private GuiModelPass() {}

    public static void begin() {
        depth++;
    }

    public static void end() {
        depth--;
    }

    public static boolean isActive() {
        return depth > 0;
    }
}
