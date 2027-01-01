package com.oalgocraft.client.ui;

import net.minecraft.client.gui.screens.ChatScreen;
import net.minecraft.client.gui.screens.Screen;

/**
 * Controls when FTB Quests' right-edge {@code PinnedQuestsTracker} HUD overlay should
 * yield to open GUI screens (such as inventories, containers, and JEI's right sidebar)
 * without affecting normal gameplay HUD visibility.
 */
public final class FtbPinnedQuestsGuard {
    private FtbPinnedQuestsGuard() {}

    /**
     * Returns {@code true} when an opaque/interactive GUI screen is open so pinned quests
     * do not overlap JEI's right sidebar or container widgets. Gameplay ({@code screen == null})
     * and the chat overlay ({@link ChatScreen}) keep pinned quests visible.
     */
    public static boolean shouldHideForScreen(Screen screen) {
        return screen != null && !(screen instanceof ChatScreen);
    }

    static boolean shouldHideForScreenClass(Class<?> screenClass) {
        return screenClass != null && !ChatScreen.class.isAssignableFrom(screenClass);
    }
}
