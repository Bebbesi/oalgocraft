package com.oalgocraft.client.mixin;

import com.oalgocraft.client.util.TextInputFocusGuard;
import net.minecraft.client.KeyboardHandler;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.KeyEvent;
import net.neoforged.neoforge.client.ClientHooks;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Prevents other mods' {@code ScreenEvent.KeyPressed.Pre/Post} listeners (e.g. backpack/overlay/vehicle hotkeys)
 * from hijacking plain typing keys while a text input box ({@link EditBox}, Creative Search, or JEI search bar)
 * has keyboard focus.
 */
@Mixin(KeyboardHandler.class)
public abstract class KeyboardHandlerMixin {

    @Redirect(
            method = "keyPress",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/neoforged/neoforge/client/ClientHooks;onScreenKeyPressedPre(Lnet/minecraft/client/gui/screens/Screen;Lnet/minecraft/client/input/KeyEvent;)Z"
            )
    )
    private boolean oalgocraft$guardScreenKeyPressedPre(Screen screen, KeyEvent event) {
        if (TextInputFocusGuard.isTypingKey(event)) {
            EditBox jeiSearch = TextInputFocusGuard.getFocusedJeiSearchField();
            if (jeiSearch != null) {
                // Forward editing keys (Backspace, Delete, arrows, Home/End) directly to JEI's EditBox
                // and consume the keyPress so no other mod hotkey or KeyMapping fires.
                // Printable characters arrive separately via SDL3 charTyped (SDL_EVENT_TEXT_INPUT).
                jeiSearch.keyPressed(event);
                return true;
            }
            if (screen != null && screen.getFocused() instanceof EditBox editBox && editBox.canConsumeInput()) {
                // Skip Pre hotkey listeners so screen.keyPressed(event) delivers the key to the EditBox.
                return false;
            }
        }
        return ClientHooks.onScreenKeyPressedPre(screen, event);
    }

    @Redirect(
            method = "keyPress",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/neoforged/neoforge/client/ClientHooks;onScreenKeyPressedPost(Lnet/minecraft/client/gui/screens/Screen;Lnet/minecraft/client/input/KeyEvent;)Z"
            )
    )
    private boolean oalgocraft$guardScreenKeyPressedPost(Screen screen, KeyEvent event) {
        if (TextInputFocusGuard.shouldBlockScreenHotkey(screen, event)) {
            // Return true so KeyboardHandler.keyPress returns early without firing KeyMapping.click / InputEvent.Key.
            return true;
        }
        return ClientHooks.onScreenKeyPressedPost(screen, event);
    }
}
