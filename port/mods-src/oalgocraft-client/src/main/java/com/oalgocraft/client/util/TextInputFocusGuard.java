package com.oalgocraft.client.util;

import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.components.events.ContainerEventHandler;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import org.jetbrains.annotations.Nullable;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.util.Optional;

/**
 * Guards text input boxes (vanilla {@link EditBox}, Creative Search, Anvil, AE2/RS/Create/FTB search boxes,
 * and JEI's {@code GuiTextFieldFilter}) from having plain typing keys hijacked by mod hotkeys registered on
 * {@code ScreenEvent.KeyPressed.Pre/Post} or {@code InputEvent.Key}.
 *
 * <p>Uses zero hard dependency on JEI (cached {@link MethodHandle}s against {@code mezz.jei.common.Internal}).</p>
 */
public final class TextInputFocusGuard {
    private record JeiHandles(
            @Nullable MethodHandle getOptionalRuntime,
            @Nullable MethodHandle getIngredientListOverlay,
            @Nullable MethodHandle hasKeyboardFocus,
            @Nullable MethodHandle searchFieldGetter) {}

    private record CustomInputHandles(
            @Nullable Class<?> copyEditBoxClass,
            @Nullable MethodHandle canConsumeInput) {}

    private static final JeiHandles MISSING_JEI = new JeiHandles(null, null, null, null);
    private static final CustomInputHandles MISSING_CUSTOM_INPUT = new CustomInputHandles(null, null);
    private static volatile JeiHandles jeiHandles;
    private static volatile CustomInputHandles customInputHandles;

    private TextInputFocusGuard() {
    }

    /**
     * Returns {@code true} when this key event represents plain text typing or editing inside a focused input
     * box (i.e. NOT Escape, Tab, Enter, Up/Down history & completion navigation, F1-F24, Ctrl/Alt shortcuts).
     * Shift IS allowed so uppercase letters and symbols like {@code @}, {@code #}, {@code $} remain protected.
     */
    public static boolean isTypingKey(KeyEvent event) {
        if (event == null) {
            return false;
        }
        if (event.isEscape() || event.isConfirmation() || event.isCycleFocus()
                || event.isUp() || event.isDown()) {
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
        JeiHandles h = resolveJeiHandles();
        if (h.getOptionalRuntime() == null || h.getIngredientListOverlay() == null || h.hasKeyboardFocus() == null) {
            return null;
        }
        try {
            Object optObj = h.getOptionalRuntime().invokeExact();
            if (!(optObj instanceof Optional<?> opt) || opt.isEmpty()) {
                return null;
            }
            Object runtime = opt.get();
            Object overlay = h.getIngredientListOverlay().invokeExact(runtime);
            if (overlay == null) {
                return null;
            }
            if (!(boolean) h.hasKeyboardFocus().invokeExact(overlay)) {
                return null;
            }
            if (h.searchFieldGetter() != null) {
                Object fieldObj = h.searchFieldGetter().invokeExact(overlay);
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
     * Returns {@code true} if {@code screen} currently has a focused text input widget (including nested
     * {@link ContainerEventHandler}s such as {@code RecipeBookComponent}, {@code MultiLineEditBox}, custom
     * widgets via MC 26.4 {@link Screen#isInputCaptured()}, or any nested {@link EditBox}).
     */
    public static boolean isScreenTextInputFocused(@Nullable Screen screen) {
        if (screen == null) {
            return false;
        }
        if (screen.isInputCaptured()) {
            return true;
        }
        GuiEventListener cur = screen.getFocused();
        for (int depth = 0; cur != null && depth < 16; depth++) {
            if (cur instanceof EditBox editBox && editBox.canConsumeInput()) {
                return true;
            }
            if (isCustomTextInputActive(cur)) {
                return true;
            }
            if (cur instanceof ContainerEventHandler container) {
                GuiEventListener next = container.getFocused();
                if (next == cur) {
                    break;
                }
                cur = next;
            } else {
                break;
            }
        }
        return false;
    }

    /**
     * Returns {@code true} if any screen text input (vanilla/modded {@link EditBox}, {@code MultiLineEditBox},
     * nested {@code RecipeBookComponent} search box, etc.) or JEI's search bar currently has keyboard focus.
     */
    public static boolean isTextInputFocused(@Nullable Screen screen) {
        return isScreenTextInputFocused(screen) || getFocusedJeiSearchField() != null;
    }

    /**
     * Returns {@code true} if {@code event} should be shielded from mod hotkey listeners on {@code screen}.
     */
    public static boolean shouldBlockScreenHotkey(@Nullable Screen screen, KeyEvent event) {
        return isTypingKey(event) && isTextInputFocused(screen);
    }

    static boolean isCustomTextInputActive(@Nullable Object widget) {
        if (widget == null) {
            return false;
        }
        CustomInputHandles h = resolveCustomInputHandles();
        if (h.copyEditBoxClass() != null && h.canConsumeInput() != null && h.copyEditBoxClass().isInstance(widget)) {
            try {
                return (boolean) h.canConsumeInput().invokeExact(widget);
            } catch (Throwable ignored) {
                return false;
            }
        }
        return false;
    }

    private static CustomInputHandles resolveCustomInputHandles() {
        CustomInputHandles cached = customInputHandles;
        if (cached != null) {
            return cached;
        }
        CustomInputHandles resolved;
        try {
            Class<?> cls = Class.forName("com.hollingsworth.nuggets.client.gui.CopyEditBox");
            MethodHandle canConsume = MethodHandles.publicLookup()
                    .unreflect(cls.getMethod("canConsumeInput"))
                    .asType(MethodType.methodType(boolean.class, Object.class));
            resolved = new CustomInputHandles(cls, canConsume);
        } catch (Throwable ignored) {
            resolved = MISSING_CUSTOM_INPUT;
        }
        customInputHandles = resolved;
        return resolved;
    }

    private static JeiHandles resolveJeiHandles() {
        JeiHandles cached = jeiHandles;
        if (cached != null) {
            return cached;
        }
        JeiHandles resolved;
        try {
            MethodHandles.Lookup publicLookup = MethodHandles.publicLookup();
            MethodHandles.Lookup lookup = MethodHandles.lookup();
            Class<?> internalCls = Class.forName("mezz.jei.common.Internal");
            MethodHandle getOpt = publicLookup.unreflect(internalCls.getMethod("getOptionalJeiRuntime"))
                    .asType(MethodType.methodType(Object.class));
            Class<?> runtimeCls = Class.forName("mezz.jei.api.runtime.IJeiRuntime");
            MethodHandle getOverlay = publicLookup.unreflect(runtimeCls.getMethod("getIngredientListOverlay"))
                    .asType(MethodType.methodType(Object.class, Object.class));
            Class<?> overlayCls = Class.forName("mezz.jei.gui.overlay.IngredientListOverlay");
            MethodHandle hasFocus = publicLookup.unreflect(overlayCls.getMethod("hasKeyboardFocus"))
                    .asType(MethodType.methodType(boolean.class, Object.class));
            Field sf = overlayCls.getDeclaredField("searchField");
            sf.setAccessible(true);
            MethodHandle searchGetter = lookup.unreflectGetter(sf)
                    .asType(MethodType.methodType(Object.class, Object.class));
            resolved = new JeiHandles(getOpt, getOverlay, hasFocus, searchGetter);
        } catch (Throwable ignored) {
            // JEI not installed or API differs.
            resolved = MISSING_JEI;
        }
        jeiHandles = resolved;
        return resolved;
    }
}
