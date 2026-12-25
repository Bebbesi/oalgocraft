package com.oalgocraft.client.util;

import java.util.Arrays;

/**
 * Translates between the key codes of Minecraft 26.4 (SDL scancodes) and those of older versions (GLFW).
 *
 * <p>Some ported mods still compare a key with a GLFW code: Enter is 257 there and 40 now.
 */
public final class LegacyKeys {
    /** GLFW code at even places, scancode after it. Letters, digits and F1 to F12 are computed. */
    private static final int[] PAIRS = {
            32, 44, 39, 52, 44, 54, 45, 45, 46, 55, 47, 56, 48, 39, 59, 51, 61, 46, 91, 47, 92, 49, 93, 48, 96, 53,
            256, 41, 257, 40, 258, 43, 259, 42, 260, 73, 261, 76, 262, 79, 263, 80, 264, 81, 265, 82, 266, 75, 267, 78,
            268, 74, 269, 77, 280, 57, 281, 71, 282, 83, 283, 70, 284, 72,
            320, 98, 330, 99, 331, 84, 332, 85, 333, 86, 334, 87, 335, 88, 336, 103,
            340, 225, 341, 224, 342, 226, 343, 227, 344, 229, 345, 228, 346, 230, 347, 231, 348, 101};
    private static final int[] TO_GLFW = new int[256];
    private static final int[] TO_SDL = new int[349];

    static {
        Arrays.fill(TO_GLFW, -1);
        for (int i = 0; i < PAIRS.length; i += 2) put(PAIRS[i], PAIRS[i + 1]);
        for (int i = 0; i < 26; i++) put('A' + i, 4 + i);
        for (int i = 0; i < 9; i++) put('1' + i, 30 + i);
        for (int i = 0; i < 12; i++) put(290 + i, 58 + i);
        for (int i = 0; i < 9; i++) put(321 + i, 89 + i);
    }

    private LegacyKeys() {}

    private static void put(int glfw, int sdl) {
        TO_GLFW[sdl] = glfw;
        TO_SDL[glfw] = sdl;
    }

    /** {@return the GLFW code of a scancode, or -1 (unknown)} */
    public static int toGlfw(int sdl) {
        return sdl >= 0 && sdl < TO_GLFW.length ? TO_GLFW[sdl] : -1;
    }

    /** {@return the scancode of a GLFW code, or 0 (unknown)} */
    public static int toSdl(int glfw) {
        return glfw >= 0 && glfw < TO_SDL.length ? TO_SDL[glfw] : 0;
    }
}
