package com.oalgocraft.client.crafting;

import com.mojang.blaze3d.platform.cursor.CursorTypes;
import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.crafting.CraftingConflictLayout.CyclerPlacement;
import com.oalgocraft.client.mixin.AbstractRecipeBookScreenAccessor;
import com.oalgocraft.client.ui.ContainerUiLayoutGuard;
import com.oalgocraft.client.ui.UiRect;
import java.lang.ref.WeakReference;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collection;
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
import net.minecraft.client.gui.screens.inventory.InventoryScreen;
import net.minecraft.client.gui.screens.recipebook.RecipeBookComponent;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.RecipeCraftingHolder;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.ResultSlot;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.ItemStack;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ScreenEvent;
import org.jspecify.annotations.Nullable;

/**
 * Renders and handles clicks/scroll on the compact OalgoCraft-styled {@code < 1/N >}
 * crafting recipe conflict cycler widget anchored dynamically to each container
 * screen's active crafting output slot (vanilla {@link ResultSlot}, AE2
 * {@link RecipeCraftingHolder}, Tinkers' {@code LazyResultSlot}, and other modded
 * crafting result slots).
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class CraftingConflictUiHandler {
    // OalgoCraft warm-gold & dark-obsidian palette matching TitleScreenEvents.
    private static final int BG_COLOR = 0xEA161311;
    private static final int BORDER_COLOR = 0xFF8A6F3A;
    private static final int BORDER_HOVER_COLOR = 0xFFE9C77A;
    private static final int DIVIDER_COLOR = 0x808A6F3A;
    private static final int ARROW_HOVER_FILL = 0x45E9C77A;
    private static final int LABEL_HOVER_FILL = 0x24E9C77A;
    private static final int TEXT_GOLD = 0xFFE9C77A;
    private static final int TEXT_COUNTER = 0xFFF4EDE0;

    static final int RESULT_TIER_NONE = 0;
    static final int RESULT_TIER_VANILLA = 1;
    static final int RESULT_TIER_HOLDER_OR_CONTAINER = 2;
    static final int RESULT_TIER_NAMED_MODDED = 3;

    private static final String CURIOS_SCREEN_CLASS = "top.theillusivec4.curios.client.screen.CuriosScreen";
    private static volatile int ipnLoadedState = -1; // -1=unknown, 0=absent, 1=loaded

    private static @Nullable WeakReference<Screen> cachedScreenRef;
    private static int cachedLayoutHash;
    private static @Nullable CyclerPlacement cachedPlacement;
    private static @Nullable WeakReference<Screen> lastRenderedScreenRef;
    private static int lastRenderedContainerId = Integer.MIN_VALUE;
    private static @Nullable CyclerPlacement lastRenderedPlacement;
    private static int cachedCounterSelected = -1;
    private static int cachedCounterTotal = -1;
    private static String cachedCounterText = "";
    private static int cachedCounterWidth = -1;
    private static @Nullable Font cachedCounterFont;
    private static int cachedTooltipSelected = -1;
    private static int cachedTooltipTotal = -1;
    private static String cachedTooltipOutput = "";
    private static String cachedTooltipMod = "";
    private static @Nullable List<Component> cachedTooltipLines;

    private CraftingConflictUiHandler() {}

    public record ResultSlotSnapshot(int index, int x, int y, String itemId, int count) {}

    public record ConflictDiagnostic(
            boolean bridgeAvailable,
            int containerId,
            boolean hasConflict,
            int selectedIndex,
            int totalCount,
            String recipeId,
            String outputLabel,
            String modName,
            boolean suppressedByRecipeBook,
            boolean suppressedByNativeSelector,
            @Nullable ResultSlotSnapshot resultSlot,
            @Nullable CyclerPlacement placement) {}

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

    /**
     * Returns {@code true} when OalgoCraft's {@code < 1/N >} cycler is actively handling a
     * crafting conflict on {@code screen} so Polymorph's floating selector stays hidden and
     * cannot overlap or fight over clicks.
     */
    public static boolean shouldSuppressPolymorph(@Nullable Screen screen) {
        if (!(screen instanceof AbstractContainerScreen<?> containerScreen) || containerScreen.getMenu() == null) {
            return false;
        }
        int containerId = containerScreen.getMenu().containerId;
        if (!CraftingConflictBridge.hasConflict(containerId)
                || CraftingConflictBridge.totalCount(containerId) <= 1) {
            return false;
        }
        return !isCoveredByNarrowRecipeBook(containerScreen)
                && !hasNativeSophisticatedSelector(containerScreen);
    }

    /**
     * Produces a diagnostic snapshot of the crafting conflict UI state for {@code screen}
     * (used by the opt-in {@code ctl} socket for automated live QA).
     */
    public static ConflictDiagnostic describeActiveConflict(AbstractContainerScreen<?> screen) {
        boolean available = CraftingConflictBridge.isAvailable();
        AbstractContainerMenu menu = screen.getMenu();
        int containerId = menu != null ? menu.containerId : -1;
        boolean hasConflict = menu != null && CraftingConflictBridge.hasConflict(containerId);
        int totalCount = menu != null ? CraftingConflictBridge.totalCount(containerId) : 0;
        int selectedIndex = menu != null ? CraftingConflictBridge.selectedIndex(containerId) : 0;
        String recipeId = menu != null ? CraftingConflictBridge.recipeId(containerId) : "";
        String outputLabel = menu != null ? CraftingConflictBridge.outputLabel(containerId) : "";
        String modName = menu != null ? CraftingConflictBridge.modName(containerId) : "";
        boolean narrowBook = isCoveredByNarrowRecipeBook(screen);
        boolean nativeSoph = hasNativeSophisticatedSelector(screen);

        ResultSlotSnapshot slotSnap = null;
        if (menu != null && menu.slots != null) {
            int leftPos = screen.getLeftPos();
            int topPos = screen.getTopPos();
            Slot resultSlot = findActiveResultSlot(screen, leftPos, topPos);
            if (resultSlot != null) {
                ItemStack stack = resultSlot.getItem();
                String itemId = stack.isEmpty() ? "" : BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
                slotSnap = new ResultSlotSnapshot(
                        resultSlot.index, leftPos + resultSlot.x, topPos + resultSlot.y, itemId, stack.getCount());
            }
        }

        CyclerPlacement placement = null;
        if (hasConflict && totalCount > 1 && !narrowBook && !nativeSoph) {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null && mc.font != null) {
                cachedCounterText(selectedIndex, totalCount, mc.font);
                placement = resolvePlacementForInput(screen, containerId, cachedCounterWidth);
            }
        }

        return new ConflictDiagnostic(
                available,
                containerId,
                hasConflict && totalCount > 1,
                selectedIndex,
                totalCount,
                recipeId,
                outputLabel,
                modName,
                narrowBook,
                nativeSoph,
                slotSnap,
                placement);
    }

    @SubscribeEvent
    public static void onScreenRenderForeground(ScreenEvent.Render.Foreground event) {
        if (!(event.getScreen() instanceof AbstractContainerScreen<?> screen) || screen.getMenu() == null) {
            invalidateCache();
            return;
        }
        int containerId = screen.getMenu().containerId;
        if (!CraftingConflictBridge.hasConflict(containerId)) {
            clearLastRendered();
            return;
        }
        int totalCount = CraftingConflictBridge.totalCount(containerId);
        if (totalCount <= 1) {
            clearLastRendered();
            return;
        }
        if (isCoveredByNarrowRecipeBook(screen) || hasNativeSophisticatedSelector(screen)) {
            clearLastRendered();
            return;
        }

        int selectedIndex = CraftingConflictBridge.selectedIndex(containerId);
        Minecraft mc = Minecraft.getInstance();
        Font font = mc.font;
        String counterText = cachedCounterText(selectedIndex, totalCount, font);
        CyclerPlacement placement = resolvePlacement(screen, cachedCounterWidth);
        if (placement == null) {
            clearLastRendered();
            return;
        }
        recordLastRendered(screen, containerId, placement);

        GuiGraphicsExtractor graphics = event.getGuiGraphics();
        // Isolate the cycler on its own stratum above container slots/labels/mod foregrounds
        // (AbstractContainerScreen does not call nextStratum before ScreenEvent.Render.Foreground),
        // while extractCarriedItem() calls nextStratum() afterward so carried items & tooltips stay above.
        graphics.nextStratum();

        int mouseX = graphics.mouseX();
        int mouseY = graphics.mouseY();
        UiRect box = placement.widgetRect();
        UiRect prev = placement.prevButtonRect();
        UiRect next = placement.nextButtonRect();
        UiRect label = placement.labelRect();

        boolean hovered = box.contains(mouseX, mouseY);
        boolean hoverPrev = prev.contains(mouseX, mouseY);
        boolean hoverNext = next.contains(mouseX, mouseY);
        boolean hoverLabel = label.contains(mouseX, mouseY);

        // Background + crisp gold border.
        graphics.fill(box.x(), box.y(), box.right(), box.bottom(), BG_COLOR);
        graphics.outline(box.x(), box.y(), box.width(), box.height(), hovered ? BORDER_HOVER_COLOR : BORDER_COLOR);

        // Subtle inner hover highlights + full-height inner button dividers (avoids verticalLine's minY+1 gap).
        if (hoverPrev) {
            graphics.fill(prev.x() + 1, prev.y() + 1, prev.right(), prev.bottom() - 1, ARROW_HOVER_FILL);
        } else if (hoverLabel) {
            graphics.fill(prev.right() + 1, label.y() + 1, next.x() - 1, label.bottom() - 1, LABEL_HOVER_FILL);
        } else if (hoverNext) {
            graphics.fill(next.x(), next.y() + 1, next.right() - 1, next.bottom() - 1, ARROW_HOVER_FILL);
        }
        graphics.fill(prev.right(), box.y() + 1, prev.right() + 1, box.bottom() - 1, DIVIDER_COLOR);
        graphics.fill(next.x() - 1, box.y() + 1, next.x(), box.bottom() - 1, DIVIDER_COLOR);

        // Crisp centered arrows and counter label (shift '>' 1px inward so its drop shadow clears the right border).
        int textY = box.y() + (box.height() - font.lineHeight) / 2 + 1;
        graphics.centeredText(font, "<", prev.centerX(), textY, hoverPrev ? BORDER_HOVER_COLOR : TEXT_GOLD);
        graphics.centeredText(font, counterText, label.centerX(), textY, TEXT_COUNTER);
        graphics.centeredText(font, ">", next.centerX() - 1, textY, hoverNext ? BORDER_HOVER_COLOR : TEXT_GOLD);

        if (hovered) {
            graphics.requestCursor(CursorTypes.POINTING_HAND);
            String outputLabel = CraftingConflictBridge.outputLabel(containerId);
            String modName = CraftingConflictBridge.modName(containerId);
            List<Component> tooltip = cachedTooltip(selectedIndex, totalCount, outputLabel, modName);
            // Drawn in ScreenEvent.Render.Foreground (before extractCarriedItem and extractDeferredElements),
            // so carried items and all item/button tooltips draw above the cycler and this tooltip flushes normally.
            graphics.setTooltipForNextFrame(font, tooltip, Optional.empty(), mouseX, mouseY);
        }
    }

    @SubscribeEvent(priority = EventPriority.HIGH)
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
        if (isCoveredByNarrowRecipeBook(screen) || hasNativeSophisticatedSelector(screen)) {
            return;
        }
        int selectedIndex = CraftingConflictBridge.selectedIndex(containerId);
        cachedCounterText(selectedIndex, totalCount, Minecraft.getInstance().font);
        CyclerPlacement placement = resolvePlacementForInput(screen, containerId, cachedCounterWidth);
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

    @SubscribeEvent(priority = EventPriority.HIGH)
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
        if (isCoveredByNarrowRecipeBook(screen) || hasNativeSophisticatedSelector(screen)) {
            return;
        }
        int selectedIndex = CraftingConflictBridge.selectedIndex(containerId);
        cachedCounterText(selectedIndex, totalCount, Minecraft.getInstance().font);
        CyclerPlacement placement = resolvePlacementForInput(screen, containerId, cachedCounterWidth);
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

    private static String cachedCounterText(int selectedIndex, int totalCount, Font font) {
        if (selectedIndex != cachedCounterSelected || totalCount != cachedCounterTotal) {
            cachedCounterSelected = selectedIndex;
            cachedCounterTotal = totalCount;
            cachedCounterText = CraftingConflictLayout.formatCounter(selectedIndex, totalCount);
            cachedCounterFont = font;
            cachedCounterWidth = CraftingConflictLayout.computeWidgetWidth(font.width(cachedCounterText));
        } else if (font != cachedCounterFont || cachedCounterWidth < 0) {
            cachedCounterFont = font;
            cachedCounterWidth = CraftingConflictLayout.computeWidgetWidth(font.width(cachedCounterText));
        }
        return cachedCounterText;
    }

    private static List<Component> cachedTooltip(
            int selectedIndex, int totalCount, String outputLabel, String modName) {
        String safeOut = outputLabel != null ? outputLabel : "";
        String safeMod = modName != null ? modName : "";
        if (cachedTooltipLines != null
                && selectedIndex == cachedTooltipSelected
                && totalCount == cachedTooltipTotal
                && safeOut.equals(cachedTooltipOutput)
                && safeMod.equals(cachedTooltipMod)) {
            return cachedTooltipLines;
        }
        List<String> lines = CraftingConflictLayout.formatTooltipLines(
                selectedIndex, totalCount, safeOut, safeMod);
        List<Component> built = List.of(
                Component.literal(lines.get(0)).withStyle(ChatFormatting.GOLD),
                Component.literal(lines.get(1)).withStyle(ChatFormatting.GRAY));
        cachedTooltipSelected = selectedIndex;
        cachedTooltipTotal = totalCount;
        cachedTooltipOutput = safeOut;
        cachedTooltipMod = safeMod;
        cachedTooltipLines = built;
        return built;
    }

    /**
     * Prefers the exact {@link CyclerPlacement} rendered on the most recent frame for
     * {@code (screen, containerId)} so screens that temporarily swap {@code leftPos}/{@code topPos}
     * during {@code extractRenderState} (such as Tinkers' Construct {@code MultiModuleScreen})
     * remain 100% pixel-exact during click/scroll hit-testing.
     */
    private static @Nullable CyclerPlacement resolvePlacementForInput(
            AbstractContainerScreen<?> screen, int containerId, int widgetWidth) {
        Screen rendered = lastRenderedScreenRef != null ? lastRenderedScreenRef.get() : null;
        if (rendered == screen
                && lastRenderedContainerId == containerId
                && lastRenderedPlacement != null
                && lastRenderedPlacement.widgetRect().width() == widgetWidth) {
            return lastRenderedPlacement;
        }
        return resolvePlacement(screen, widgetWidth);
    }

    private static @Nullable CyclerPlacement resolvePlacement(
            AbstractContainerScreen<?> screen, int widgetWidth) {
        int leftPos = screen.getLeftPos();
        int topPos = screen.getTopPos();
        Slot resultSlot = findActiveResultSlot(screen, leftPos, topPos);
        if (resultSlot == null) {
            invalidateCache();
            return null;
        }
        int imageWidth = screen.getImageWidth();
        int imageHeight = screen.getImageHeight();
        int containerId = screen.getMenu() != null ? screen.getMenu().containerId : -1;
        boolean recipeBookVisible = isRecipeBookVisible(screen);
        int hash = computeLayoutHashZeroAlloc(
                screen, containerId, recipeBookVisible, leftPos, topPos, imageWidth, imageHeight,
                resultSlot.x, resultSlot.y, widgetWidth);

        Screen cached = cachedScreenRef != null ? cachedScreenRef.get() : null;
        if (cached == screen && cachedLayoutHash == hash && cachedPlacement != null) {
            return cachedPlacement;
        }

        List<UiRect> slotBoxes = ContainerUiLayoutGuard.collectSlotBoxes(screen, leftPos, topPos);
        List<UiRect> widgetBoxes = collectWidgetBoxes(screen, leftPos, topPos);
        UiRect resultBox = new UiRect(leftPos + resultSlot.x, topPos + resultSlot.y, 16, 16);
        UiRect panelBox = new UiRect(leftPos, topPos, imageWidth, imageHeight);
        CyclerPlacement placement = CraftingConflictLayout.placeCycler(
                resultBox, panelBox, screen.width, screen.height, widgetWidth, slotBoxes, widgetBoxes);
        cachedScreenRef = new WeakReference<>(screen);
        cachedLayoutHash = hash;
        cachedPlacement = placement;
        return placement;
    }

    private static @Nullable Slot findActiveResultSlot(
            AbstractContainerScreen<?> screen, int leftPos, int topPos) {
        if (screen.getMenu() == null || screen.getMenu().slots == null) {
            return null;
        }
        List<Slot> slots = screen.getMenu().slots;
        Slot best = null;
        int bestTier = Integer.MAX_VALUE;
        boolean bestHasItem = false;

        for (int i = 0, n = slots.size(); i < n; i++) {
            Slot slot = slots.get(i);
            if (slot == null || !slot.isActive()) {
                continue;
            }
            if (!isSlotOnScreen(leftPos + slot.x, topPos + slot.y, screen.width, screen.height)) {
                continue;
            }
            int tier = classifyResultSlotTier(
                    slot.getClass(),
                    slot instanceof ResultSlot,
                    slot instanceof RecipeCraftingHolder
                            || slot.container instanceof ResultContainer
                            || slot.container instanceof RecipeCraftingHolder);
            if (tier == RESULT_TIER_NONE) {
                continue;
            }
            boolean hasItem = !slot.getItem().isEmpty();
            if (best == null || tier < bestTier || (tier == bestTier && hasItem && !bestHasItem)) {
                best = slot;
                bestTier = tier;
                bestHasItem = hasItem;
                if (bestTier == RESULT_TIER_VANILLA && bestHasItem) {
                    return best;
                }
            }
        }
        return best;
    }

    static int classifyResultSlotTier(
            @Nullable Class<?> slotClass,
            boolean isVanillaResultSlot,
            boolean isRecipeHolderOrResultContainer) {
        if (isVanillaResultSlot) {
            return RESULT_TIER_VANILLA;
        }
        if (isRecipeHolderOrResultContainer) {
            return RESULT_TIER_HOLDER_OR_CONTAINER;
        }
        if (slotClass != null && hasResultOrOutputSlotClassName(slotClass)) {
            return RESULT_TIER_NAMED_MODDED;
        }
        return RESULT_TIER_NONE;
    }

    static boolean hasResultOrOutputSlotClassName(@Nullable Class<?> slotClass) {
        for (Class<?> cur = slotClass; cur != null && cur != Object.class; cur = cur.getSuperclass()) {
            if (isResultOrOutputClassName(cur.getSimpleName())) {
                return true;
            }
        }
        return false;
    }

    static boolean isResultOrOutputClassName(@Nullable String simpleName) {
        if (simpleName == null || simpleName.isEmpty()) {
            return false;
        }
        return simpleName.endsWith("ResultSlot") || simpleName.endsWith("OutputSlot");
    }

    static boolean isSlotOnScreen(int absX, int absY, int screenWidth, int screenHeight) {
        if (screenWidth <= 0 || screenHeight <= 0) {
            return absX > -512 && absY > -512;
        }
        return absX + 16 > 0 && absX < screenWidth && absY + 16 > 0 && absY < screenHeight;
    }

    private static boolean isRecipeBookVisible(AbstractContainerScreen<?> screen) {
        if (screen instanceof AbstractRecipeBookScreenAccessor accessor) {
            RecipeBookComponent<?> book = accessor.oalgocraft$getRecipeBookComponent();
            return book != null && book.isVisible();
        }
        return false;
    }

    private static boolean isCoveredByNarrowRecipeBook(AbstractContainerScreen<?> screen) {
        if (screen instanceof AbstractRecipeBookScreenAccessor accessor) {
            RecipeBookComponent<?> book = accessor.oalgocraft$getRecipeBookComponent();
            return book != null && book.isVisible() && book.isWidthTooNarrow();
        }
        return false;
    }

    private static boolean hasNativeSophisticatedSelector(AbstractContainerScreen<?> screen) {
        return SophisticatedNativeSelectorProbe.isActiveOn(screen);
    }

    private static List<UiRect> collectWidgetBoxes(AbstractContainerScreen<?> screen, int leftPos, int topPos) {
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
        addKnownNonWidgetObstacles(screen, leftPos, topPos, boxes);
        return boxes;
    }

    /**
     * Adds known screen-drawn labels and mod overlay buttons that are NOT vanilla
     * {@link AbstractWidget} children of {@code screen} (notably localized 2x2 "Crafting"/
     * "Fabbricazione" titles and InventoryProfilesNext's Continuous Crafting / Sort overlays
     * on {@link InventoryScreen}).
     */
    private static void addKnownNonWidgetObstacles(
            AbstractContainerScreen<?> screen, int leftPos, int topPos, List<UiRect> out) {
        boolean isInv = screen instanceof InventoryScreen;
        boolean isCurios = !isInv && CURIOS_SCREEN_CLASS.equals(screen.getClass().getName());
        if (!isInv && !isCurios) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        int titleWidth = (mc != null && mc.font != null && screen.getTitle() != null)
                ? Math.max(44, mc.font.width(screen.getTitle()))
                : 72;
        int titleHeight = (mc != null && mc.font != null) ? mc.font.lineHeight + 3 : 12;
        out.addAll(buildInventoryOverlayObstacles(leftPos, topPos, titleWidth, titleHeight, isInv && isIpnLoaded()));
    }

    static List<UiRect> buildInventoryOverlayObstacles(
            int leftPos, int topPos, int titleWidth, int titleHeight, boolean includeIpnOverlays) {
        List<UiRect> obstacles = new ArrayList<>(includeIpnOverlays ? 4 : 1);
        // Protect "Crafting" / "Fabbricazione" header at (leftPos + 97, topPos + 8).
        obstacles.add(new UiRect(leftPos + 97, topPos + 6, Math.max(40, titleWidth), Math.max(10, titleHeight)));
        if (includeIpnOverlays) {
            // IPN Continuous Crafting [check] button rendered via overlay at (135..145, 43..53).
            obstacles.add(new UiRect(leftPos + 134, topPos + 43, 12, 11));
            // IPN Move-to-container [up] button at (159..169, 58..68).
            obstacles.add(new UiRect(leftPos + 158, topPos + 57, 13, 13));
            // IPN Sort row [Z][||][=] at (135..169, 71..81).
            obstacles.add(new UiRect(leftPos + 134, topPos + 70, 38, 13));
        }
        return obstacles;
    }

    private static boolean isIpnLoaded() {
        int state = ipnLoadedState;
        if (state >= 0) {
            return state == 1;
        }
        try {
            ModList list = ModList.get();
            if (list == null) {
                return false;
            }
            boolean loaded = list.isLoaded("inventoryprofilesnext");
            ipnLoadedState = loaded ? 1 : 0;
            return loaded;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static int computeLayoutHashZeroAlloc(
            AbstractContainerScreen<?> screen,
            int containerId,
            boolean recipeBookVisible,
            int leftPos,
            int topPos,
            int imageWidth,
            int imageHeight,
            int resultX,
            int resultY,
            int widgetW) {
        int h = 17;
        h = 31 * h + containerId;
        h = 31 * h + (recipeBookVisible ? 1 : 0);
        h = 31 * h + screen.width;
        h = 31 * h + screen.height;
        h = 31 * h + leftPos;
        h = 31 * h + topPos;
        h = 31 * h + imageWidth;
        h = 31 * h + imageHeight;
        h = 31 * h + resultX;
        h = 31 * h + resultY;
        h = 31 * h + widgetW;

        int slotHash = 1;
        if (screen.getMenu() != null && screen.getMenu().slots != null) {
            List<Slot> slots = screen.getMenu().slots;
            for (int i = 0, n = slots.size(); i < n; i++) {
                Slot slot = slots.get(i);
                if (!slot.isActive()) {
                    continue;
                }
                slotHash = 31 * slotHash + (leftPos + slot.x);
                slotHash = 31 * slotHash + (topPos + slot.y);
            }
        }
        h = 31 * h + slotHash;

        int widgetHash = 1;
        List<? extends GuiEventListener> children = screen.children();
        for (int i = 0, n = children.size(); i < n; i++) {
            GuiEventListener child = children.get(i);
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
            int ht = widget.getHeight();
            if (w <= 0 || ht <= 0) {
                continue;
            }
            widgetHash = 31 * widgetHash + widget.getX();
            widgetHash = 31 * widgetHash + widget.getY();
            widgetHash = 31 * widgetHash + w;
            widgetHash = 31 * widgetHash + ht;
        }
        h = 31 * h + widgetHash;
        return h;
    }

    private static void recordLastRendered(
            AbstractContainerScreen<?> screen, int containerId, CyclerPlacement placement) {
        Screen existing = lastRenderedScreenRef != null ? lastRenderedScreenRef.get() : null;
        if (existing != screen) {
            lastRenderedScreenRef = new WeakReference<>(screen);
        }
        lastRenderedContainerId = containerId;
        lastRenderedPlacement = placement;
    }

    private static void clearLastRendered() {
        lastRenderedScreenRef = null;
        lastRenderedContainerId = Integer.MIN_VALUE;
        lastRenderedPlacement = null;
    }

    private static void playClickSound() {
        Minecraft.getInstance().getSoundManager().play(SimpleSoundInstance.forUI(SoundEvents.UI_BUTTON_CLICK));
    }

    private static void invalidateCache() {
        clearLastRendered();
        if (cachedScreenRef == null
                && cachedPlacement == null
                && cachedLayoutHash == 0
                && cachedCounterTotal == -1
                && cachedTooltipLines == null) {
            return;
        }
        cachedScreenRef = null;
        cachedPlacement = null;
        cachedLayoutHash = 0;
        cachedCounterSelected = -1;
        cachedCounterTotal = -1;
        cachedCounterText = "";
        cachedCounterWidth = -1;
        cachedCounterFont = null;
        cachedTooltipSelected = -1;
        cachedTooltipTotal = -1;
        cachedTooltipOutput = "";
        cachedTooltipMod = "";
        cachedTooltipLines = null;
    }

    /**
     * Zero-dependency reflective probe detecting whether Sophisticated Core's native
     * {@code CraftingUpgradeTab} result selector is actively displaying multiple outputs
     * on the current {@code StorageScreenBase}, avoiding duplicate overlapping selectors.
     */
    private static final class SophisticatedNativeSelectorProbe {
        private static final Handles EMPTY = new Handles(null, null, null, null);
        private static volatile Handles cached;

        private record Handles(
                @Nullable Class<?> storageMenuClass,
                @Nullable Method getOpenContainer,
                @Nullable Class<?> craftingUpgradeClass,
                @Nullable Method getMatchedCraftingResults) {}

        private static Handles resolve() {
            Handles h = cached;
            if (h != null) {
                return h;
            }
            Handles resolved;
            try {
                ClassLoader cl = CraftingConflictUiHandler.class.getClassLoader();
                Class<?> menuCls = Class.forName(
                        "net.p3pp3rf1y.sophisticatedcore.common.gui.StorageContainerMenuBase", false, cl);
                Method getOpen = menuCls.getMethod("getOpenContainer");
                Class<?> upgradeCls = Class.forName(
                        "net.p3pp3rf1y.sophisticatedcore.upgrades.crafting.CraftingUpgradeContainer", false, cl);
                Method getMatched = upgradeCls.getMethod("getMatchedCraftingResults");
                resolved = new Handles(menuCls, getOpen, upgradeCls, getMatched);
            } catch (Throwable ignored) {
                resolved = EMPTY;
            }
            cached = resolved;
            return resolved;
        }

        static boolean isActiveOn(AbstractContainerScreen<?> screen) {
            Handles h = resolve();
            if (h.storageMenuClass() == null || screen.getMenu() == null) {
                return false;
            }
            if (!h.storageMenuClass().isInstance(screen.getMenu())) {
                return false;
            }
            try {
                Object openOpt = h.getOpenContainer().invoke(screen.getMenu());
                if (!(openOpt instanceof Optional<?> opt) || opt.isEmpty()) {
                    return false;
                }
                Object upgrade = opt.get();
                if (!h.craftingUpgradeClass().isInstance(upgrade)) {
                    return false;
                }
                Object matched = h.getMatchedCraftingResults().invoke(upgrade);
                return matched instanceof Collection<?> col && col.size() > 1;
            } catch (Throwable ignored) {
                return false;
            }
        }
    }
}
