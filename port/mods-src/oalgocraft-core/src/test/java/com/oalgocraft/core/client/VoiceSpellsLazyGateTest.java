package com.oalgocraft.core.client;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

final class VoiceSpellsLazyGateTest {
    @Test
    void diagnosticOverrideAlwaysAllowsCapture() {
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(true, false, "HOLD_ITEM", false, false));
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(true, false, "HOLD_KEY", false, false));
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(true, false, "HOLD_KEY_AND_ITEM", false, false));
    }

    @Test
    void alwaysOnAndUnknownModesFailOpen() {
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(false, false, "ALWAYS_ON", false, false));
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(false, false, null, false, false));
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(false, false, "FUTURE_MODE", false, false));
    }

    @Test
    void holdItemAndHoldKeyAndItemGateOnFocus() {
        assertFalse(VoiceSpellsLazyGate.shouldAllowCapture(false, false, "HOLD_ITEM", false, false));
        assertFalse(VoiceSpellsLazyGate.shouldAllowCapture(false, true, "HOLD_ITEM", false, true));
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(false, false, "HOLD_ITEM", true, false));

        assertFalse(VoiceSpellsLazyGate.shouldAllowCapture(false, false, "HOLD_KEY_AND_ITEM", false, true));
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(false, false, "HOLD_KEY_AND_ITEM", true, false));
    }

    @Test
    void holdKeyWaitsForFirstPushToTalkThenStaysWarm() {
        assertFalse(VoiceSpellsLazyGate.shouldAllowCapture(false, false, "HOLD_KEY", false, false));
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(false, false, "HOLD_KEY", false, true));
        assertTrue(VoiceSpellsLazyGate.shouldAllowCapture(false, true, "HOLD_KEY", false, false));
    }
}
