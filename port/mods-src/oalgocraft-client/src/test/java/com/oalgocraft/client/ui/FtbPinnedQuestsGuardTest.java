package com.oalgocraft.client.ui;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import net.minecraft.client.gui.screens.ChatScreen;
import net.minecraft.client.gui.screens.PauseScreen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import org.junit.jupiter.api.Test;

class FtbPinnedQuestsGuardTest {
    @Test
    void keepsPinnedQuestsVisibleInGameplayAndChat() {
        assertFalse(FtbPinnedQuestsGuard.shouldHideForScreen(null));
        assertFalse(FtbPinnedQuestsGuard.shouldHideForScreenClass(null));
        assertFalse(FtbPinnedQuestsGuard.shouldHideForScreenClass(ChatScreen.class));
    }

    @Test
    void hidesPinnedQuestsWhenContainerOrMenuScreenIsOpen() {
        assertTrue(FtbPinnedQuestsGuard.shouldHideForScreenClass(AbstractContainerScreen.class));
        assertTrue(FtbPinnedQuestsGuard.shouldHideForScreenClass(PauseScreen.class));
    }
}
