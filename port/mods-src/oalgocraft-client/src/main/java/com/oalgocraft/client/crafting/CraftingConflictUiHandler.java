package com.oalgocraft.client.crafting;

import com.mojang.blaze3d.platform.cursor.CursorTypes;
import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.crafting.CraftingConflictLayout.CyclerPlacement;
import com.oalgocraft.client.ui.ContainerUiLayoutGuard;
import com.oalgocraft.client.ui.UiRect;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.components.inventory.SlotGroup;
import net.minecraft.client.gui.components.inventory.SlotWidget;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.network.chat.Component;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.inventory.Slot;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ScreenEvent;
import org.jspecify.annotations.Nullable;

/**
 * Renders and handles clicks/scroll on the compact OalgoCraft-styled {@code < 1/N >}
 * crafting recipe conflict cycler widget anchored dynamically to each container
 * screen's active {@link ResultSlot}.
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class CraftingConflictUiHandler {
    // OalgoCraft warm-gold & dark-obsidian palette matching TitleScreenEvents.
    private static final int BG_COLOR = 0xEA161311;
    private static final int BORDER_COLOR = 0xFF8A6F3A;
    private static final int BORDER_HOVER_COLOR = 0xFFE9C77A;
    private static final int DIVIDER_COLOR = 0x808A6F3A;
    private static final int ARROW_HOVER_FILL = 0x45E9C77A;
    private static final int TEXT_GOLD = 0xFFE9C77A;
    private static final int TEXT_COUNTER = 0xFFF4EDE0;

    private static @Nullable WeakReference<Screen> cachedScreenRef;
    private static int cachedLayoutHash;
    private static @Nullable CyclerPlacement cachedPlacement;

    private CraftingConflictUiHandler() {}

    @SubscribeEvent
    public static void onScreenInitPost(ScreenEvent.Init.Post event) {
        invalidateCache();
    }

    @SubscribeEvent
    public static void onScreenClosing(ScreenEvent.Closing event) {
        invalidateCache();
    }

    @SubscribeEvent
    public static void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        invalidateCache();
    }

    @SubscribeEvent
    public static void onScreenRenderForeground(ScreenEvent.Render.Foreground event) {
        if (!(event.getScreen() instanceof AbstractContainerScreen<?> screen) || screen.getMenu() == null) {
            invalidateCache();
            return;
        }
        int containerId = screen.getMenu().containerId;
        if (!CraftingConflictBridge.hasConflict(containerId)) {
            return;
        }
        int totalCount = CraftingConflictBridge.totalCount(containerId);
        if (totalCount <= 1) {
            return;
        }
        int selectedIndex = CraftingConflictBridge.selectedIndex(containerId);
        String counterText = CraftingConflictLayout.formatCounter(selectedIndex, totalCount);

        Minecraft mc = Minecraft.getInstance();
        Font font = mc.font;
        CyclerPlacement placement = resolvePlacement(screen, font, counterText);
        if (placement == null) {
            return;
        }

        GuiGraphicsExtractor graphics = event.getGuiGraphics();
        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();
        UiRect box = placement.widgetRect();
        UiRect prev = placement.prevButtonRect();
        UiRect next = placement.nextButtonRect();
        UiRect label = placement.labelRect();

        boolean hovered = box.contains(mouseX, mouseY);
        boolean hoverPrev = prev.contains(mouseX, mouseY);
        boolean hoverNext = next.contains(mouseX, mouseY);

        // Background + crisp gold border.
        graphics.fill(box.x(), box.y(), box.right(), box.bottom(), BG_COLOR);
        graphics.outline(box.x(), box.y(), box.width(), box.height(), hovered ? BORDER_HOVER_COLOR : BORDER_COLOR);

        // Subtle inner button dividers and arrow hover highlights.
        if (hoverPrev) {
            graphics.fill(prev.x() + 1, prev.y() + 1, prev.right(), prev.bottom() - 1, ARROW_HOVER_FILL);
        }
        if (hoverNext) {
            graphics.fill(next.x(), next.y() + 1, next.right() - 1, next.bottom() - 1, ARROW_HOVER_FILL);
        }
        graphics.verticalLine(prev.right(), box.y() + 1, box.bottom() - 2, DIVIDER_COLOR);
        graphics.verticalLine(next.x(), box.y() + 1, box.bottom() - 2, DIVIDER_COLOR);

        // Crisp centered arrows and counter label.
        int textY = box.y() + (box.height() - font.lineHeight) / 2 + 1;
        graphics.centeredText(font, "<", prev.centerX(), textY, hoverPrev ? BORDER_HOVER_COLOR : TEXT_GOLD);
        graphics.centeredText(font, counterText, label.centerX(), textY, TEXT_COUNTER);
        graphics.centeredText(font, ">", next.centerX(), textY, hoverNext ? BORDER_HOVER_COLOR : TEXT_GOLD);

        if (hovered) {
            graphics.requestCursor(CursorTypes.POINTING_HAND);
            String outputLabel = CraftingConflictBridge.outputLabel(containerId);
            String modName = CraftingConflictBridge.modName(containerId);
            List<String> lines = CraftingConflictLayout.formatTooltipLines(
                    selectedIndex, totalCount, outputLabel, modName);
            List<Component> tooltip = List.of(
                    Component.literal(lines.get(0)).withStyle(ChatFormatting.GOLD),
                    Component.literal(lines.get(1)).withStyle(ChatFormatting.GRAY));
            // Drawn in ScreenEvent.Render.Foreground (before extractCarriedItem and extractDeferredElements),
            // so carried items and all item/button tooltips draw above the cycler and this tooltip flushes normally.
            graphics.setTooltipForNextFrame(font, tooltip, Optional.empty(), mouseX, mouseY);
        }
    }

    @SubscribeEvent
    public static void onMouseButtonPressedPre(ScreenEvent.MouseButtonPressed.Pre event) {
        if (!(event.getScreen() instanceof AbstractContainerScreen<?> screen) || screen.getMenu() == null) {
            return;
        }
        boolean leftClick = event.getMouseButtonEvent().isLeftMouse();
        boolean rightClick = event.getMouseButtonEvent().isRightMouse();
        if (!leftClick && !rightClick) {
            return;
        }
        int containerId = screen.getMenu().containerId;
        if (!CraftingConflictBridge.hasConflict(containerId)) {
            return;
        }
        int totalCount = CraftingConflictBridge.totalCount(containerId);
        if (totalCount <= 1) {
            return;
        }
        int selectedIndex = CraftingConflictBridge.selectedIndex(containerId);
        String counterText = CraftingConflictLayout.formatCounter(selectedIndex, totalCount);
        CyclerPlacement placement = resolvePlacement(screen, Minecraft.getInstance().font, counterText);
        if (placement == null) {
            return;
        }
        int delta = placement.deltaForClick(event.getMouseX(), event.getMouseY(), rightClick);
        if (delta == 0) {
            return;
        }
        playClickSound();
        CraftingConflictBridge.requestCycle(containerId, delta);
        event.setCanceled(true);
    }

    @SubscribeEvent
    public static void onMouseScrolledPre(ScreenEvent.MouseScrolled.Pre event) {
        if (!(event.getScreen() instanceof AbstractContainerScreen<?> screen) || screen.getMenu() == null) {
            return;
        }
        int containerId = screen.getMenu().containerId;
        if (!CraftingConflictBridge.hasConflict(containerId)) {
            return;
        }
        int totalCount = CraftingConflictBridge.totalCount(containerId);
        if (totalCount <= 1) {
            return;
        }
        int selectedIndex = CraftingConflictBridge.selectedIndex(containerId);
        String counterText = CraftingConflictLayout.formatCounter(selectedIndex, totalCount);
        CyclerPlacement placement = resolvePlacement(screen, Minecraft.getInstance().font, counterText);
        if (placement == null) {
            return;
        }
        int delta = placement.deltaForScroll(event.getMouseX(), event.getMouseY(), event.getScrollDeltaY());
        if (delta == 0) {
            return;
        }
        playClickSound();
        CraftingConflictBridge.requestCycle(containerId, delta);
        event.setCanceled(true);
    }

    private static @Nullable CyclerPlacement resolvePlacement(
            AbstractContainerScreen<?> screen, Font font, String counterText) {
        int leftPos = screen.getLeftPos();
        int topPos = screen.getTopPos();
        ResultSlot resultSlot = findActiveResultSlot(screen);
        if (resultSlot == null) {
            invalidateCache();
            return null;
        }
        int widgetWidth = CraftingConflictLayout.computeWidgetWidth(font.width(counterText));
        List<UiRect> slotBoxes = ContainerUiLayoutGuard.collectSlotBoxes(screen, leftPos, topPos);
        List<UiRect> widgetBoxes = collectWidgetBoxes(screen);
        int hash = computeLayoutHash(
                screen.width, screen.height, leftPos, topPos, resultSlot.x, resultSlot.y,
                widgetWidth, slotBoxes, widgetBoxes);

        Screen cached = cachedScreenRef != null ? cachedScreenRef.get() : null;
        if (cached == screen && cachedLayoutHash == hash && cachedPlacement != null) {
            return cachedPlacement;
        }

        UiRect resultBox = new UiRect(leftPos + resultSlot.x, topPos + resultSlot.y, 16, 16);
        UiRect panelBox = new UiRect(leftPos, topPos, screen.getImageWidth(), screen.getImageHeight());
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultBox, panelBox, screen.width, screen.height, widgetWidth, slotBoxes, widgetBoxes);
        cachedScreenRef = new WeakReference<>(screen);
        cachedLayoutHash = hash;
        cachedPlacement = placement;
        return placement;
    }

    private static @Nullable ResultSlot findActiveResultSlot(AbstractContainerScreen<?> screen) {
        if (screen.getMenu() == null || screen.getMenu().slots == null) {
            return null;
        }
        for (Slot slot : screen.getMenu().slots) {
            if (slot instanceof ResultSlot rs && rs.isActive()) {
                return rs;
            }
        }
        return null;
    }

    private static List<UiRect> collectWidgetBoxes(AbstractContainerScreen<?> screen) {
        List<UiRect> boxes = new ArrayList<>();
        for (GuiEventListener child : screen.children()) {
            if (!(child instanceof AbstractWidget widget)) {
                continue;
            }
            if (!widget.isVisible() || !widget.active) {
                continue;
            }
            if (widget instanceof SlotGroup || widget instanceof SlotWidget) {
                continue;
            }
            int w = widget.getWidth();
            int h = widget.getHeight();
            if (w <= 0 || h <= 0) {
                continue;
            }
            boxes.add(new UiRect(widget.getX(), widget.getY(), w, h));
        }
        return boxes;
    }

    private static int computeLayoutHash(
            int screenW,
            int screenH,
            int leftPos,
            int topPos,
            int resultX,
            int resultY,
            int widgetW,
            List<UiRect> slots,
            List<UiRect> widgets) {
        int h = 17;
        h = 31 * h + screenW;
        h = 31 * h + screenH;
        h = 31 * h + leftPos;
        h = 31 * h + topPos;
        h = 31 * h + resultX;
        h = 31 * h + resultY;
        h = 31 * h + widgetW;
        h = 31 * h + slots.hashCode();
        h = 31 * h + widgets.hashCode();
        return h;
    }

    private static void playClickSound() {
        Minecraft.getInstance().getSoundManager().play(SimpleSoundInstance.forUI(SoundEvents.UI_BUTTON_CLICK));
    }

    private static void invalidateCache() {
        cachedScreenRef = null;
        cachedPlacement = null;
        cachedLayoutHash = 0;
    }
}
