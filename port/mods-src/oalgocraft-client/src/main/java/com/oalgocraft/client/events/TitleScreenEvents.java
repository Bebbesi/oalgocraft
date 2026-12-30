package com.oalgocraft.client.events;

import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.render.OalgoLoadingScreenStyle;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.GuiPipeline;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.screens.LoadingOverlay;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.renderer.texture.TextureManager;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.resources.Identifier;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.ScreenEvent;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;

@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class TitleScreenEvents {
    private static final AtomicBoolean STARTUP_SOUND_PLAYED = new AtomicBoolean(false);
    private static final Identifier SKY = Identifier.fromNamespaceAndPath(
            OalgoCraftClient.MOD_ID, "textures/gui/title/sky.png");
    private static final Identifier FAR = Identifier.fromNamespaceAndPath(
            OalgoCraftClient.MOD_ID, "textures/gui/title/far.png");
    private static final Identifier NEAR = Identifier.fromNamespaceAndPath(
            OalgoCraftClient.MOD_ID, "textures/gui/title/near.png");
    private static final Identifier LOGO = Identifier.fromNamespaceAndPath(
            OalgoCraftClient.MOD_ID, "textures/gui/title/logo.png");
    private static final String FANCYMENU_RENDERER_WIDGET =
            "de.keksuccino.fancymenu.util.rendering.ui.widget.RendererWidget";
    private static final String FANCYMENU_TITLE_LOGO_KEY =
            "fancymenu.widgetified_screens.title_screen.logo";
    private static final String FANCYMENU_TITLE_SPLASH_KEY =
            "fancymenu.widgetified_screens.title_screen.splash";

    private static final boolean HAS_FANCYMENU = isModLoadedSafe("fancymenu");
    private static volatile Class<?> cachedFancyMenuWidgetClass;
    private static volatile boolean pendingTitleTextureRelease;

    private TitleScreenEvents() {
    }

    private static boolean isModLoadedSafe(String modId) {
        try {
            return net.neoforged.fml.ModList.get() != null && net.neoforged.fml.ModList.get().isLoaded(modId);
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static boolean isFancyMenuWidgetClass(Class<?> cls) {
        Class<?> cached = cachedFancyMenuWidgetClass;
        if (cached != null) {
            return cls == cached;
        }
        if (FANCYMENU_RENDERER_WIDGET.equals(cls.getName())) {
            cachedFancyMenuWidgetClass = cls;
            return true;
        }
        return false;
    }

    private static boolean isFancyMenuVanillaLogoOrSplash(GuiEventListener listener) {
        if (!(listener instanceof AbstractWidget widget)) return false;
        if (!isFancyMenuWidgetClass(widget.getClass())) return false;
        if (widget.getMessage().getContents() instanceof TranslatableContents tc) {
            String key = tc.getKey();
            return FANCYMENU_TITLE_LOGO_KEY.equals(key) || FANCYMENU_TITLE_SPLASH_KEY.equals(key);
        }
        return false;
    }

    @SubscribeEvent
    public static void onLoggingIn(ClientPlayerNetworkEvent.LoggingIn event) {
        pendingTitleTextureRelease = true;
        tryReleaseTitleTextures();
    }

    @SubscribeEvent
    public static void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        pendingTitleTextureRelease = false;
    }

    @SubscribeEvent
    public static void onClientTickPost(ClientTickEvent.Post event) {
        if (pendingTitleTextureRelease) {
            tryReleaseTitleTextures();
        }
    }

    private static void tryReleaseTitleTextures() {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return;
        }
        boolean hasLevel = mc.level != null;
        boolean overlayActive = mc.gui != null && mc.gui.overlay() instanceof LoadingOverlay;
        if (!OalgoLoadingScreenStyle.shouldReleaseTitleTextures(hasLevel, overlayActive)) {
            return;
        }
        pendingTitleTextureRelease = false;
        TextureManager textures = mc.getTextureManager();
        if (textures == null) {
            return;
        }
        textures.release(SKY);
        textures.release(FAR);
        textures.release(NEAR);
        textures.release(LOGO);
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void onScreenInit(ScreenEvent.Init.Post event) {
        if (!(event.getScreen() instanceof TitleScreen)) return;
        if (HAS_FANCYMENU) {
            List<GuiEventListener> toRemove = null;
            for (GuiEventListener listener : event.getListenersList()) {
                if (isFancyMenuVanillaLogoOrSplash(listener)) {
                    AbstractWidget widget = (AbstractWidget) listener;
                    widget.setVisible(false);
                    widget.active = false;
                    if (toRemove == null) {
                        toRemove = new ArrayList<>(2);
                    }
                    toRemove.add(listener);
                }
            }
            if (toRemove != null) {
                for (GuiEventListener listener : toRemove) {
                    event.removeListener(listener);
                }
            }
        }
        if (STARTUP_SOUND_PLAYED.compareAndSet(false, true)) {
            com.mojang.logging.LogUtils.getLogger().info("[oalgocraft_client] playing startup sound oalgocraft_client:pegi18 (once per launch)");
            Minecraft.getInstance().getSoundManager().play(
                    SimpleSoundInstance.forUI(net.minecraft.core.Holder.direct(OalgoCraftClient.STARTUP_SOUND), 1.0F, 1.0F) /* pitch, volume: the 2-arg overload plays at 25% */);
        }
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void onTitleRenderPre(ScreenEvent.Render.Pre event) {
        if (!HAS_FANCYMENU || !(event.getScreen() instanceof TitleScreen screen)) return;
        for (GuiEventListener listener : screen.children()) {
            if (isFancyMenuVanillaLogoOrSplash(listener)) {
                AbstractWidget widget = (AbstractWidget) listener;
                widget.setVisible(false);
                widget.active = false;
            }
        }
    }

    @SubscribeEvent
    public static void onTitleRender(ScreenEvent.Render.Post event) {
        if (!(event.getScreen() instanceof TitleScreen screen)) return;
        GuiGraphicsExtractor graphics = event.getGuiGraphics();
        // Fit logo + tagline into the band above the first vanilla button (y = height / 4 + 48) at any GUI scale.
        int buttonsTop = screen.height / 4 + 48;
        int band = Math.max(30, buttonsTop - 6 - 12 - 4);
        // Keep clear of corner mod buttons on wide screens while keeping the logo legible on compact 720p windows.
        int maxWidth = Math.min(520, Math.min(screen.width - 24, Math.max(220, screen.width - 2 * 135)));
        int logoWidth = Math.min(maxWidth, band * 1300 / 180);
        int logoHeight = logoWidth * 180 / 1300;
        int logoY = Math.max(4, (buttonsTop - 12 - 4 - logoHeight) / 2);
        graphics.blit(GuiPipeline.TEXTURED, LOGO, (screen.width - logoWidth) / 2, logoY,
                0.0F, 0.0F, logoWidth, logoHeight, 1300, 180, 1300, 180);
        graphics.centeredText(Minecraft.getInstance().font,
                "A JOURNEY THROUGH SIXTEEN AGES", screen.width / 2, logoY + logoHeight + 3, 0xFFE9C77A);
    }
}
