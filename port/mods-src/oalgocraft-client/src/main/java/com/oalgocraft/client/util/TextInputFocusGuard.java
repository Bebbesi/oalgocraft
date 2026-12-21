package com.oalgocraft.client.util;

import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import org.jetbrains.annotations.Nullable;

import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.Optional;

/**
 * Guards text input boxes (vanilla {@link EditBox}, Creative Search, Anvil, AE2/RS/Create/FTB search boxes,
 * and JEI's {@code GuiTextFieldFilter}) from having plain typing keys hijacked by mod hotkeys registered on
 * {@code ScreenEvent.KeyPressed.Pre/Post} or {@code InputEvent.Key}.
 *
 * <p>Uses zero hard dependency on JEI (cached reflection against {@code mezz.jei.common.Internal}).</p>
 */
public final class TextInputFocusGuard {
    private static boolean jeiLookupDone;
    @Nullable
    private static Method jeiGetOptionalRuntime;
    @Nullable
    private static Method jeiGetIngredientListOverlay;
    @Nullable
    private static Method jeiHasKeyboardFocus;
    @Nullable
    private static Field jeiSearchField;

    private TextInputFocusGuard() {
    }

    /**
     * Returns {@code true} when this key event represents plain text typing or editing inside a focused input
     * box (i.e. NOT Escape, Tab, Enter, F1-F12, Ctrl/Alt shortcuts). Shift IS allowed so uppercase letters
     * and symbols like {@code @}, {@code #}, {@code $} remain protected.
     */
    public static boolean isTypingKey(KeyEvent event) {
        if (event == null) {
            return false;
        }
        if (event.isEscape() || event.isConfirmation() || event.isCycleFocus()) {
            return false;
        }
        if (event.hasControlDownWithQuirk() || event.hasAltDown()) {
            return false;
        }
        int key = event.key();
        // MC 26.4 SDL3 function keys F1..F12 are scancodes 58..69; also exclude F13..F24 (104..115)
        if ((key >= InputConstants.KEY_F1 && key <= InputConstants.KEY_F12)
                || (key >= 104 && key <= 115)) {
            return false;
        }
        return true;
    }

    /**
     * Returns the focused JEI {@code GuiTextFieldFilter} (as an {@link EditBox}) if JEI is loaded and its
     * search bar currently has keyboard focus, or {@code null} otherwise.
     */
    @Nullable
    public static EditBox getFocusedJeiSearchField() {
        ensureJeiReflection();
        if (jeiGetOptionalRuntime == null || jeiGetIngredientListOverlay == null || jeiHasKeyboardFocus == null) {
            return null;
        }
        try {
            Object optObj = jeiGetOptionalRuntime.invoke(null);
            if (!(optObj instanceof Optional<?> opt) || opt.isEmpty()) {
                return null;
            }
            Object runtime = opt.get();
            Object overlay = jeiGetIngredientListOverlay.invoke(runtime);
            if (overlay == null) {
                return null;
            }
            Object focusedObj = jeiHasKeyboardFocus.invoke(overlay);
            if (!(focusedObj instanceof Boolean focused) || !focused) {
                return null;
            }
            if (jeiSearchField != null) {
                Object fieldObj = jeiSearchField.get(overlay);
                if (fieldObj instanceof EditBox editBox) {
                    return editBox;
                }
            }
        } catch (Throwable ignored) {
            // Never break key handling if JEI internals change or are unavailable.
        }
        return null;
    }

    /**
     * Returns {@code true} if any vanilla/modded {@link EditBox} on {@code screen} can consume input,
     * or if JEI's search bar currently has keyboard focus.
     */
    public static boolean isTextInputFocused(@Nullable Screen screen) {
        if (screen != null && screen.getFocused() instanceof EditBox editBox && editBox.canConsumeInput()) {
            return true;
        }
        return getFocusedJeiSearchField() != null;
    }

    /**
     * Returns {@code true} if {@code event} should be shielded from mod hotkey listeners on {@code screen}.
     */
    public static boolean shouldBlockScreenHotkey(@Nullable Screen screen, KeyEvent event) {
        return isTypingKey(event) && isTextInputFocused(screen);
    }

    private static void ensureJeiReflection() {
        if (jeiLookupDone) {
            return;
        }
        jeiLookupDone = true;
        try {
            Class<?> internalCls = Class.forName("mezz.jei.common.Internal");
            jeiGetOptionalRuntime = internalCls.getMethod("getOptionalJeiRuntime");
            Class<?> runtimeCls = Class.forName("mezz.jei.api.runtime.IJeiRuntime");
            jeiGetIngredientListOverlay = runtimeCls.getMethod("getIngredientListOverlay");
            Class<?> overlayCls = Class.forName("mezz.jei.gui.overlay.IngredientListOverlay");
            jeiHasKeyboardFocus = overlayCls.getMethod("hasKeyboardFocus");
            Field sf = overlayCls.getDeclaredField("searchField");
            sf.setAccessible(true);
            jeiSearchField = sf;
        } catch (Throwable ignored) {
            // JEI not installed or API differs.
            jeiGetOptionalRuntime = null;
            jeiGetIngredientListOverlay = null;
            jeiHasKeyboardFocus = null;
            jeiSearchField = null;
        }
    }
}
