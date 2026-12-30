package com.latexcraft.book.client;

import net.minecraft.client.Minecraft;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.sounds.SoundEvents;

/**
 * Client-only entry point wired to {@link com.latexcraft.book.LatexCodexOpener} during
 * {@code Dist.CLIENT} initialization.
 */
public final class LatexCodexClient {
    private LatexCodexClient() {}

    public static void openScreen() {
        Minecraft mc = Minecraft.getInstance();
        mc.gui.setScreen(new LatexCodexScreen());
        mc.getSoundManager().play(SimpleSoundInstance.forUI(SoundEvents.BOOK_PAGE_TURN, 1.0F, 0.75F));
    }
}
