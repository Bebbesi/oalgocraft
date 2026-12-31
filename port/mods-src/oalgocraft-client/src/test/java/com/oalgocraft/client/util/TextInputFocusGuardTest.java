package com.oalgocraft.client.util;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;

final class TextInputFocusGuardTest {
    @Test
    void customTextInputHelperReturnsFalseGracefullyWhenNuggetsNotOnClasspath() {
        assertFalse(TextInputFocusGuard.isCustomTextInputActive(null));
        assertFalse(TextInputFocusGuard.isCustomTextInputActive(new Object()));
    }

    @Test
    void nullScreenIsNeverFocused() {
        assertFalse(TextInputFocusGuard.isScreenTextInputFocused(null));
    }
}
