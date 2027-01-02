package com.oalgocraft.client.ui;

import com.mojang.logging.LogUtils;
import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.ui.ContainerUiLayoutSolver.ScreenBounds;
import com.oalgocraft.client.ui.ContainerUiLayoutSolver.WidgetEntry;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.components.inventory.SlotGroup;
import net.minecraft.client.gui.components.inventory.SlotWidget;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.gui.screens.inventory.CreativeModeInventoryScreen;
import net.minecraft.world.inventory.Slot;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.ModList;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ScreenEvent;
import org.slf4j.Logger;

/**
 * Global runtime anti-overlap safety net for every {@link AbstractContainerScreen}.
 *
 * <p>Runs at {@link EventPriority#LOWEST} on {@link ScreenEvent.Init.Post} after all
 * mods have placed their buttons, and deterministically relocates any small mod button
 * that collides with an active container slot, another mod button, or the top-left
 * FTB Library sidebar.
 *
 * <p>The screens of mods keep the buttons they add in their own init. Such a screen may give its slots
 * their place only later, draw its parts relative to the window, or hang its tabs on the window's edge,
 * so a moved button ends up away from where it is drawn or where it belongs. Only buttons that other
 * mods add later, through the screen event, are moved there.
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class ContainerUiLayoutGuard {
    private static final Logger LOGGER = LogUtils.getLogger();
    private static final int SLOT_SIZE = 16;
    private static final int CREATIVE_TAB_STRIP_HEIGHT = 28;
    private static final int CREATIVE_LEFT_SIDE_TAB_WIDTH = 28;
    private static final int CREATIVE_LEFT_SIDE_TAB_HEIGHT = 135;

    private static final ClassValue<Boolean> NATIVE_SIMI_WIDGET_CACHE = new ClassValue<>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            for (Class<?> cur = type; cur != null && cur != Object.class; cur = cur.getSuperclass()) {
                String name = cur.getName();
                if (name.startsWith("net.createmod.catnip.") || name.endsWith(".AbstractSimiWidget")) {
                    return Boolean.TRUE;
                }
            }
            return Boolean.FALSE;
        }
    };

    /** The screen that is being set up now and the buttons its own init added. */
    private static WeakReference<Screen> ownButtonsScreen = new WeakReference<>(null);
    private static Set<GuiEventListener> ownButtons = Set.of();

    private ContainerUiLayoutGuard() {}

    /** Whether the screen belongs to a mod, which then has laid out its own buttons. */
    static boolean keepsOwnButtons(String screenClassName) {
        return !screenClassName.startsWith("net.minecraft.");
    }

    @SubscribeEvent(priority = EventPriority.HIGHEST)
    public static void rememberOwnButtons(ScreenEvent.Init.Post event) {
        Screen screen = event.getScreen();
        ownButtonsScreen = new WeakReference<>(screen);
        ownButtons = Set.of();
        if (screen instanceof AbstractContainerScreen<?> && keepsOwnButtons(screen.getClass().getName())) {
            Set<GuiEventListener> own = Collections.newSetFromMap(new IdentityHashMap<>());
            own.addAll(event.getListenersList());
            ownButtons = own;
        }
    }

    static boolean isNativeSimiWidgetClass(Class<?> widgetClass) {
        return widgetClass != null && NATIVE_SIMI_WIDGET_CACHE.get(widgetClass);
    }

    @SubscribeEvent(priority = EventPriority.LOWEST)
    public static void onScreenInitPost(ScreenEvent.Init.Post event) {
        if (!(event.getScreen() instanceof AbstractContainerScreen<?> screen)) {
            return;
        }
        try {
            guardScreen(screen, event.getListenersList());
        } catch (Throwable t) {
            LOGGER.warn("[oalgocraft_client] ContainerUiLayoutGuard skipped {} due to error: {}",
                    screen.getClass().getName(), t.toString());
        } finally {
            ownButtonsScreen = new WeakReference<>(null);
            ownButtons = Set.of();
        }
    }

    private static void guardScreen(AbstractContainerScreen<?> screen, List<GuiEventListener> listeners) {
        int leftPos = screen.getLeftPos();
        int topPos = screen.getTopPos();
        int imageWidth = screen.getImageWidth();
        int imageHeight = screen.getImageHeight();
        ScreenBounds bounds = new ScreenBounds(
                screen.width, screen.height, leftPos, topPos, imageWidth, imageHeight);

        List<UiRect> slotBoxes = collectSlotBoxes(screen, leftPos, topPos);
        List<UiRect> forbiddenZones = collectForbiddenZones(screen, leftPos, topPos, imageWidth, imageHeight);

        boolean isCreativeScreen = screen instanceof CreativeModeInventoryScreen;
        Set<GuiEventListener> own = ownButtonsScreen.get() == screen ? ownButtons : Set.of();
        List<AbstractWidget> widgetById = new ArrayList<>();
        List<WidgetEntry> entries = new ArrayList<>();
        for (GuiEventListener listener : listeners) {
            if (!(listener instanceof AbstractWidget widget)) {
                continue;
            }
            String className = widget.getClass().getName();
            if (ContainerUiLayoutSolver.isSelfManagedCreativeWidget(isCreativeScreen, className)) {
                continue;
            }
            int id = widgetById.size();
            widgetById.add(widget);
            boolean isEditBox = widget instanceof EditBox;
            boolean isRecipeBookButton = className.contains("RecipeBookToggleButton");
            boolean isSlotContainer = widget instanceof SlotGroup || widget instanceof SlotWidget;
            boolean isCreativeLeftRail = isCreativeScreen && widget.getX() < leftPos;
            boolean isExplicitOverlay = ContainerUiLayoutSolver.hasExcludedClassMarker(className)
                    || isCreativeLeftRail
                    || own.contains(listener)
                    || isNativeSimiWidgetClass(widget.getClass());
            UiRect rect = new UiRect(widget.getX(), widget.getY(), widget.getWidth(), widget.getHeight());
            entries.add(new WidgetEntry(
                    id,
                    rect,
                    className,
                    widget.isVisible(),
                    widget.active,
                    isEditBox,
                    isRecipeBookButton,
                    isSlotContainer,
                    isExplicitOverlay));
        }

        if (entries.isEmpty()) {
            return;
        }

        Map<Integer, UiRect> moves = ContainerUiLayoutSolver.solve(bounds, slotBoxes, forbiddenZones, entries);
        if (moves.isEmpty()) {
            return;
        }

        for (Map.Entry<Integer, UiRect> move : moves.entrySet()) {
            AbstractWidget widget = widgetById.get(move.getKey());
            UiRect target = move.getValue();
            if (LOGGER.isDebugEnabled()) {
                LOGGER.debug("[oalgocraft_client] relocated {} on {} from ({},{}) to ({},{})",
                        widget.getClass().getName(),
                        screen.getClass().getSimpleName(),
                        widget.getX(),
                        widget.getY(),
                        target.x(),
                        target.y());
            }
            widget.setPosition(target.x(), target.y());
        }
    }

    public static List<UiRect> collectSlotBoxes(AbstractContainerScreen<?> screen, int leftPos, int topPos) {
        if (screen.getMenu() == null || screen.getMenu().slots == null) {
            return List.of();
        }
        List<UiRect> slotBoxes = new ArrayList<>(screen.getMenu().slots.size());
        for (Slot slot : screen.getMenu().slots) {
            if (!slot.isActive()) {
                continue;
            }
            slotBoxes.add(new UiRect(leftPos + slot.x, topPos + slot.y, SLOT_SIZE, SLOT_SIZE));
        }
        return slotBoxes;
    }

    private static List<UiRect> collectForbiddenZones(
            AbstractContainerScreen<?> screen,
            int leftPos,
            int topPos,
            int imageWidth,
            int imageHeight) {
        List<UiRect> zones = new ArrayList<>(4);
        if (isModLoadedSafe("ftblibrary")) {
            zones.add(ContainerUiLayoutSolver.FTB_SIDEBAR_SAFE_ZONE);
        }
        if (screen instanceof CreativeModeInventoryScreen) {
            // Protect Creative top and bottom tab rows and OalgoCraft's left-edge unified sub-tabs.
            zones.add(new UiRect(leftPos, topPos - CREATIVE_TAB_STRIP_HEIGHT, imageWidth, CREATIVE_TAB_STRIP_HEIGHT));
            zones.add(new UiRect(leftPos, topPos + imageHeight, imageWidth, CREATIVE_TAB_STRIP_HEIGHT));
            zones.add(new UiRect(
                    leftPos - CREATIVE_LEFT_SIDE_TAB_WIDTH,
                    topPos,
                    CREATIVE_LEFT_SIDE_TAB_WIDTH,
                    CREATIVE_LEFT_SIDE_TAB_HEIGHT));
        }
        return zones;
    }

    private static boolean isModLoadedSafe(String modId) {
        try {
            ModList list = ModList.get();
            return list != null && list.isLoaded(modId);
        } catch (Throwable ignored) {
            return false;
        }
    }
}
