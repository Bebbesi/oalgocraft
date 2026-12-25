package com.oalgocraft.client.gui;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class ScreenFitTest {
    private static final int CHEST_WIDTH = 478;
    private static final int CHEST_HEIGHT = 268;

    @Test
    void keepsTheScaleOfAScreenThatFits() {
        assertEquals(4, ScreenFit.fit(4, 1920, 1080, CHEST_WIDTH, CHEST_HEIGHT));
        assertEquals(3, ScreenFit.fit(3, 1280, 720, 176, 166));
    }

    @Test
    void lowersTheScaleUntilTheScreenFits() {
        assertEquals(5, ScreenFit.fit(6, 2560, 1440, CHEST_WIDTH, CHEST_HEIGHT));
        assertEquals(2, ScreenFit.fit(3, 1280, 720, CHEST_WIDTH, CHEST_HEIGHT));
    }

    @Test
    void neverGoesBelowOne() {
        assertEquals(1, ScreenFit.fit(1, 400, 200, CHEST_WIDTH, CHEST_HEIGHT));
        assertEquals(1, ScreenFit.fit(2, 400, 200, CHEST_WIDTH, CHEST_HEIGHT));
    }

    @Test
    void aScreenAsBigAsTheWindowDoesNotShrink() {
        assertEquals(3, ScreenFit.fit(3, 1280, 720, 427, 240));
    }
}
