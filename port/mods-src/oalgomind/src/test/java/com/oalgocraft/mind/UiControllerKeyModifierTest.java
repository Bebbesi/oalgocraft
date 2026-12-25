package com.oalgocraft.mind;

import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.InputConstants;
import com.oalgocraft.mind.motor.UiController;
import java.util.Arrays;
import net.minecraft.client.input.KeyEvent;
import net.neoforged.neoforge.client.settings.KeyModifier;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/**
 * Unit tests for NeoForge {@link KeyModifier} parsing and resolution in {@link UiController}.
 */
class UiControllerKeyModifierTest {

    @Test
    void parseKeyModifierHandlesAliasesCaseAndInvalidValues() {
        assertEquals(KeyModifier.NONE, UiController.parseKeyModifier(null, null));
        assertEquals(KeyModifier.ALT, UiController.parseKeyModifier(null, KeyModifier.ALT));
        assertEquals(KeyModifier.CONTROL, UiController.parseKeyModifier("   ", KeyModifier.CONTROL));

        assertEquals(KeyModifier.NONE, UiController.parseKeyModifier("none", KeyModifier.ALT));
        assertEquals(KeyModifier.NONE, UiController.parseKeyModifier("unmodified", KeyModifier.SHIFT));
        assertEquals(KeyModifier.NONE, UiController.parseKeyModifier("false", KeyModifier.CONTROL));

        assertEquals(KeyModifier.ALT, UiController.parseKeyModifier("ALT", KeyModifier.NONE));
        assertEquals(KeyModifier.ALT, UiController.parseKeyModifier(" lalt ", KeyModifier.NONE));
        assertEquals(KeyModifier.ALT, UiController.parseKeyModifier("left-alt", KeyModifier.NONE));
        assertEquals(KeyModifier.ALT, UiController.parseKeyModifier("right alt", KeyModifier.NONE));
        assertEquals(KeyModifier.ALT, UiController.parseKeyModifier("option", KeyModifier.NONE));

        assertEquals(KeyModifier.CONTROL, UiController.parseKeyModifier("ctrl", KeyModifier.NONE));
        assertEquals(KeyModifier.CONTROL, UiController.parseKeyModifier("CONTROL", KeyModifier.NONE));
        assertEquals(KeyModifier.CONTROL, UiController.parseKeyModifier("left_control", KeyModifier.NONE));
        assertEquals(KeyModifier.CONTROL, UiController.parseKeyModifier("rctrl", KeyModifier.NONE));

        assertEquals(KeyModifier.CONTROL_OR_COMMAND,
                UiController.parseKeyModifier("CONTROL_OR_COMMAND", KeyModifier.NONE));
        assertEquals(KeyModifier.CONTROL_OR_COMMAND,
                UiController.parseKeyModifier("ctrl-or-cmd", KeyModifier.NONE));
        assertEquals(KeyModifier.CONTROL_OR_COMMAND,
                UiController.parseKeyModifier("cmd", KeyModifier.NONE));
        assertEquals(KeyModifier.CONTROL_OR_COMMAND,
                UiController.parseKeyModifier("super", KeyModifier.NONE));

        assertEquals(KeyModifier.SHIFT, UiController.parseKeyModifier("shift", KeyModifier.NONE));
        assertEquals(KeyModifier.SHIFT, UiController.parseKeyModifier("LSHIFT", KeyModifier.NONE));
        assertEquals(KeyModifier.SHIFT, UiController.parseKeyModifier("right shift", KeyModifier.NONE));

        assertNull(UiController.parseKeyModifier("bogus", KeyModifier.ALT));
        assertNull(UiController.parseKeyModifier("alt+ctrl", KeyModifier.NONE));
    }

    @Test
    void resolveKeyModifierInheritsMappingAndSupportsExplicitOverride() {
        assertEquals(KeyModifier.NONE, UiController.resolveKeyModifier(null, null));
        assertEquals(KeyModifier.ALT, UiController.resolveKeyModifier(null, KeyModifier.ALT));

        // JourneyMap ALT+J and Curios ALT+U automatically pick up mapping modifier when omitted.
        JsonObject empty = new JsonObject();
        assertEquals(KeyModifier.ALT, UiController.resolveKeyModifier(empty, KeyModifier.ALT));
        assertEquals(KeyModifier.CONTROL, UiController.resolveKeyModifier(empty, KeyModifier.CONTROL));
        assertEquals(KeyModifier.SHIFT, UiController.resolveKeyModifier(empty, KeyModifier.SHIFT));

        // Explicit modifier overrides mapping modifier.
        JsonObject explicitShift = new JsonObject();
        explicitShift.addProperty("modifier", "shift");
        assertEquals(KeyModifier.SHIFT, UiController.resolveKeyModifier(explicitShift, KeyModifier.ALT));

        JsonObject explicitNone = new JsonObject();
        explicitNone.addProperty("modifier", "NONE");
        assertEquals(KeyModifier.NONE, UiController.resolveKeyModifier(explicitNone, KeyModifier.ALT));

        // Supports keyModifier alias and lets modifier take precedence.
        JsonObject aliasOnly = new JsonObject();
        aliasOnly.addProperty("keyModifier", "ctrl");
        assertEquals(KeyModifier.CONTROL, UiController.resolveKeyModifier(aliasOnly, KeyModifier.NONE));

        JsonObject both = new JsonObject();
        both.addProperty("modifier", "alt");
        both.addProperty("keyModifier", "shift");
        assertEquals(KeyModifier.ALT, UiController.resolveKeyModifier(both, KeyModifier.NONE));

        // Invalid explicit modifier fails closed with null.
        JsonObject invalid = new JsonObject();
        invalid.addProperty("modifier", "hyper");
        assertNull(UiController.resolveKeyModifier(invalid, KeyModifier.ALT));
    }

    @Test
    void modifierKeyCodesAndMasksMatchNeoForgeDefinitions() {
        assertEquals(0, UiController.modifierKeysFor(null).length);
        assertEquals(0, UiController.modifierKeysFor(KeyModifier.NONE).length);
        assertNull(UiController.primaryModifierKeyFor(KeyModifier.NONE));
        assertEquals(0, UiController.modifierMaskFor(null));
        assertEquals(0, UiController.modifierMaskFor(KeyModifier.NONE));

        int[] altCodes = Arrays.stream(UiController.modifierKeysFor(KeyModifier.ALT))
                .mapToInt(InputConstants.Key::getValue).toArray();
        assertArrayEquals(new int[]{InputConstants.KEY_LALT, InputConstants.KEY_RALT}, altCodes);
        assertEquals(InputConstants.KEY_LALT, UiController.primaryModifierKeyFor(KeyModifier.ALT).getValue());
        assertEquals(InputConstants.MOD_ALT, UiController.modifierMaskFor(KeyModifier.ALT));

        int[] ctrlCodes = Arrays.stream(UiController.modifierKeysFor(KeyModifier.CONTROL))
                .mapToInt(InputConstants.Key::getValue).toArray();
        assertArrayEquals(new int[]{InputConstants.KEY_LCONTROL, InputConstants.KEY_RCONTROL}, ctrlCodes);
        assertEquals(InputConstants.KEY_LCONTROL, UiController.primaryModifierKeyFor(KeyModifier.CONTROL).getValue());
        assertEquals(InputConstants.MOD_CONTROL, UiController.modifierMaskFor(KeyModifier.CONTROL));

        int[] shiftCodes = Arrays.stream(UiController.modifierKeysFor(KeyModifier.SHIFT))
                .mapToInt(InputConstants.Key::getValue).toArray();
        assertArrayEquals(new int[]{InputConstants.KEY_LSHIFT, InputConstants.KEY_RSHIFT}, shiftCodes);
        assertEquals(InputConstants.KEY_LSHIFT, UiController.primaryModifierKeyFor(KeyModifier.SHIFT).getValue());
        assertEquals(InputConstants.MOD_SHIFT, UiController.modifierMaskFor(KeyModifier.SHIFT));

        InputConstants.Key cmdPrimary = UiController.primaryModifierKeyFor(KeyModifier.CONTROL_OR_COMMAND);
        assertNotNull(cmdPrimary);
        int cmdMask = UiController.modifierMaskFor(KeyModifier.CONTROL_OR_COMMAND);
        assertTrue(cmdMask == InputConstants.MOD_CONTROL || cmdMask == InputConstants.MOD_SUPER);
    }

    @Test
    void keyInputDispatchGuardAndEventConstructionMatchMc264KeyboardHandler() {
        assertTrue(UiController.shouldDispatchKeyInputEvent(InputConstants.Type.KEYBOARD, true));
        assertFalse(UiController.shouldDispatchKeyInputEvent(InputConstants.Type.KEYBOARD, false));
        assertFalse(UiController.shouldDispatchKeyInputEvent(InputConstants.Type.MOUSE, true));
        assertFalse(UiController.shouldDispatchKeyInputEvent(null, true));

        // Puffish Skills 'K' (SDL3 scancode 14) with no modifier.
        KeyEvent kEv = UiController.buildKeyEventForInputKey(InputConstants.KEY_K, KeyModifier.NONE);
        assertEquals(InputConstants.KEY_K, kEv.key());
        assertEquals('k', kEv.keycode());
        assertEquals(0, kEv.modifiers());
        assertFalse(kEv.repeat());

        // JourneyMap ALT+J (SDL3 scancode 13 + MOD_ALT).
        KeyEvent altJ = UiController.buildKeyEventForInputKey(InputConstants.KEY_J, KeyModifier.ALT);
        assertEquals(InputConstants.KEY_J, altJ.key());
        assertEquals('j', altJ.keycode());
        assertEquals(InputConstants.MOD_ALT, altJ.modifiers());
        assertFalse(altJ.repeat());
    }
}
