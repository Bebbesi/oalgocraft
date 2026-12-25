package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.UiSnapshot;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.ArrayList;
import java.util.Collection;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.components.AbstractButton;
import net.minecraft.client.gui.components.AbstractCycleButton;
import net.minecraft.client.gui.components.AbstractScrollArea;
import net.minecraft.client.gui.components.AbstractSelectionList;
import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.client.gui.components.AbstractStringWidget;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.Checkbox;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.components.MultiLineEditBox;
import net.minecraft.client.gui.components.Renderable;
import net.minecraft.client.gui.components.Tooltip;
import net.minecraft.client.gui.components.WidgetTooltipHolder;
import net.minecraft.client.gui.components.events.ContainerEventHandler;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.components.inventory.SlotWidget;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.Container;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.CraftingContainer;
import net.minecraft.world.inventory.DataSlot;
import net.minecraft.world.inventory.MenuType;
import net.minecraft.world.inventory.ResultContainer;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Universal deep Screen and AbstractContainerMenu introspector for vanilla and modded MC 26.4 GUIs.
 * Walks Screen.children() and Screen.renderables (cycle-safe, max depth 8), extracts typed and
 * custom reflected widgets, builds a complete slot table, attaches optional ModUiAdapters state,
 * and exposes ui.inspect, ui.widgets, ui.slots, and ui.summary RPCs.
 */
public final class UiIntrospector {
    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.ui");

    public static final int MAX_DEPTH = 8;
    public static final int MAX_WIDGETS = 1024;
    private static final int MAX_TOOLTIP_LINES = 40;
    private static final int MAX_TOOLTIP_LINE_LEN = 300;
    private static final int MAX_CUSTOM_CACHE = 512;
    private static final int MAX_SUMMARY_WIDGETS = 100;
    private static final int MAX_SUMMARY_SLOTS = 120;
    private static final int MAX_SUMMARY_EXTRAS_LEN = 1200;
    private static final long MAIN_THREAD_TIMEOUT_MS = 3000L;

    private static final String MOD_UI_ADAPTERS_CLASS = "com.oalgocraft.mind.perception.ModUiAdapters";
    private static final String[] ADAPTER_METHOD_NAMES = {
            "inspect", "inspectScreen", "collect", "collectExtras", "extract", "adapt", "getModExtras", "readExtras"
    };

    private static final Field WIDGET_TOOLTIP_FIELD = findField(AbstractWidget.class, "tooltip");
    private static final Field TOOLTIP_TITLE_FIELD = findField(Tooltip.class, "title");
    private static final Field TOOLTIP_MESSAGES_FIELD = findField(Tooltip.class, "messages");
    private static final Field EDITBOX_MAXLEN_FIELD = findField(EditBox.class, "maxLength");
    private static final Field EDITBOX_EDITABLE_FIELD = findField(EditBox.class, "isEditable");
    private static final Field EDITBOX_HINT_FIELD = findField(EditBox.class, "hint");
    private static final Field MLE_PLACEHOLDER_FIELD = findField(MultiLineEditBox.class, "placeholder");
    private static final Field SLIDER_VALUE_FIELD = findField(AbstractSliderButton.class, "value");
    private static final Field CYCLE_INDEX_FIELD = findField(AbstractCycleButton.class, "index");
    private static final Field MENU_DATA_SLOTS_FIELD = findField(AbstractContainerMenu.class, "dataSlots");
    private static final Method CONTAINER_HOVERED_WIDGET_METHOD =
            findZeroArgMethod(AbstractContainerScreen.class, "getHoveredSlot");

    private static final Map<Class<?>, CustomProbe> CUSTOM_PROBE_CACHE = new ConcurrentHashMap<>();

    private volatile Class<?> cachedAdapterClass;
    private volatile boolean adapterLookupFailed;
    private volatile Method cachedAdapterMethod;
    private volatile Class<?> cachedAdapterMethodOwner;
    private volatile int cachedAdapterArity;

    public UiIntrospector() {
    }

    /**
     * Registers this service and all ui.* introspection RPCs in {@link MindContext}.
     */
    public void register() {
        MindContext ctx = MindContext.get();
        ctx.registerService(UiIntrospector.class, this);
        ctx.registerRpc("ui.inspect", this::rpcInspect);
        ctx.registerRpc("ui.widgets", this::rpcWidgets);
        ctx.registerRpc("ui.slots", this::rpcSlots);
        ctx.registerRpc("ui.summary", this::rpcSummary);
        LOG.debug("[oalgomind] UiIntrospector registered RPCs: ui.inspect, ui.widgets, ui.slots, ui.summary");
    }

    public static UiIntrospector install() {
        UiIntrospector introspector = new UiIntrospector();
        introspector.register();
        return introspector;
    }

    // ---- RPC handlers ----

    private JsonObject rpcInspect(JsonObject params) throws Exception {
        boolean includeTooltips = JsonUtil.getBool(params, "includeTooltips", false);
        boolean includeHidden = JsonUtil.getBool(params, "includeHidden", false);
        UiSnapshot snapshot = runOnClientThread(() -> captureSnapshot(includeTooltips, includeHidden));

        JsonObject out = JsonUtil.ok();
        JsonObject snapJson = snapshot.toJson();
        for (Map.Entry<String, JsonElement> entry : snapJson.entrySet()) {
            out.add(entry.getKey(), entry.getValue());
        }
        out.addProperty("widgetCount", snapshot.widgets().size());
        out.addProperty("slotCount", snapshot.slots().size());
        out.addProperty("filledSlotCount", countFilledSlots(snapshot.slots()));
        return out;
    }

    private JsonObject rpcWidgets(JsonObject params) throws Exception {
        boolean includeHidden = JsonUtil.getBool(params, "includeHidden", false);
        boolean includeTooltips = JsonUtil.getBool(params, "includeTooltips", false);
        String kindFilter = normalizeFilter(JsonUtil.getString(params, "kind", ""));
        String textFilter = normalizeFilter(JsonUtil.getString(params, "textContains", ""));
        String classFilter = normalizeFilter(JsonUtil.getString(params, "classContains", ""));

        UiSnapshot snapshot = runOnClientThread(() -> captureSnapshot(includeTooltips, includeHidden));
        JsonArray filtered = new JsonArray();
        for (JsonObject w : snapshot.widgets()) {
            if (!matchesWidgetFilter(w, kindFilter, textFilter, classFilter)) {
                continue;
            }
            filtered.add(w);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("open", snapshot.open());
        out.addProperty("screenClass", snapshot.screenClass());
        out.addProperty("title", snapshot.title());
        out.addProperty("totalWidgets", snapshot.widgets().size());
        out.addProperty("count", filtered.size());
        out.add("widgets", filtered);
        return out;
    }

    private JsonObject rpcSlots(JsonObject params) throws Exception {
        boolean includeTooltips = JsonUtil.getBool(params, "includeTooltips", false);
        boolean includeEmpty = JsonUtil.getBool(params, "includeEmpty", true);
        String sectionFilter = normalizeFilter(JsonUtil.getString(params, "section", ""));
        String itemFilter = normalizeFilter(JsonUtil.getString(params, "itemContains", ""));

        UiSnapshot snapshot = runOnClientThread(() -> captureSnapshot(includeTooltips, false));
        JsonArray filtered = new JsonArray();
        int filledCount = 0;
        for (JsonObject s : snapshot.slots()) {
            boolean empty = JsonUtil.getBool(s, "empty", true);
            if (!empty) {
                filledCount++;
            }
            if (!includeEmpty && empty) {
                continue;
            }
            if (!matchesSlotFilter(s, sectionFilter, itemFilter)) {
                continue;
            }
            filtered.add(s);
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("open", snapshot.open());
        out.addProperty("screenClass", snapshot.screenClass());
        out.addProperty("title", snapshot.title());
        out.addProperty("isContainer", snapshot.isContainer());
        out.addProperty("containerId", snapshot.containerId());
        out.addProperty("menuClass", snapshot.menuClass());
        out.addProperty("guiLeft", snapshot.guiLeft());
        out.addProperty("guiTop", snapshot.guiTop());
        out.addProperty("imageWidth", snapshot.imageWidth());
        out.addProperty("imageHeight", snapshot.imageHeight());
        out.add("carriedItem", snapshot.carriedItem().deepCopy());
        out.addProperty("totalSlots", snapshot.slots().size());
        out.addProperty("filledCount", filledCount);
        out.addProperty("count", filtered.size());
        out.add("slots", filtered);
        return out;
    }

    private JsonObject rpcSummary(JsonObject params) throws Exception {
        boolean includeTooltips = JsonUtil.getBool(params, "includeTooltips", false);
        boolean includeHidden = JsonUtil.getBool(params, "includeHidden", false);
        boolean includeEmpty = JsonUtil.getBool(params, "includeEmpty", false);

        UiSnapshot snapshot = runOnClientThread(() -> captureSnapshot(includeTooltips, includeHidden));
        String summary = formatSummary(snapshot, includeEmpty);

        JsonObject out = JsonUtil.ok();
        out.addProperty("open", snapshot.open());
        out.addProperty("screenClass", snapshot.screenClass());
        out.addProperty("title", snapshot.title());
        out.addProperty("isContainer", snapshot.isContainer());
        out.addProperty("widgetCount", snapshot.widgets().size());
        out.addProperty("slotCount", snapshot.slots().size());
        out.addProperty("filledSlotCount", countFilledSlots(snapshot.slots()));
        out.addProperty("summary", summary);
        out.addProperty("chars", summary.length());
        return out;
    }

    // ---- Core capture ----

    /**
     * Captures a full {@link UiSnapshot} from the currently active screen on the calling thread.
     * Safe to invoke when Minecraft or the active screen is null.
     */
    public UiSnapshot captureSnapshot(boolean includeTooltips, boolean includeHidden) {
        Minecraft mc = getMinecraftSafe();
        if (mc == null || mc.gui == null) {
            return UiSnapshot.closed();
        }
        Screen screen;
        try {
            screen = mc.gui.screen();
        } catch (Throwable t) {
            return UiSnapshot.closed();
        }
        if (screen == null) {
            return UiSnapshot.closed();
        }

        String screenClass = screen.getClass().getName();
        String title = safeComponentText(safeGetTitle(screen));
        int screenWidth = screen.width;
        int screenHeight = screen.height;

        List<JsonObject> widgets = collectWidgets(screen, includeTooltips, includeHidden);

        boolean isContainer = false;
        int containerId = -1;
        String menuClass = "";
        int guiLeft = 0;
        int guiTop = 0;
        int imageWidth = 0;
        int imageHeight = 0;
        JsonObject carriedItem = emptyItemJson();
        List<JsonObject> slots = new ArrayList<>();
        AbstractContainerMenu menu = null;
        int hoveredSlotIndex = -1;

        if (screen instanceof AbstractContainerScreen<?> cs) {
            isContainer = true;
            guiLeft = readLeftPos(cs);
            guiTop = readTopPos(cs);
            imageWidth = readImageWidth(cs);
            imageHeight = readImageHeight(cs);
            try {
                menu = cs.getMenu();
            } catch (Throwable ignored) {
                menu = null;
            }
            Slot hovered = readHoveredSlot(cs);
            if (hovered != null) {
                hoveredSlotIndex = hovered.index;
            }
            if (menu != null) {
                containerId = menu.containerId;
                menuClass = menu.getClass().getName();
                try {
                    carriedItem = serializeItemStack(menu.getCarried(), mc, includeTooltips);
                } catch (Throwable ignored) {
                    carriedItem = emptyItemJson();
                }
                slots = collectSlots(menu, guiLeft, guiTop, hoveredSlotIndex, mc, includeTooltips);
            }
        }

        JsonObject modExtras = collectModExtras(screen, menu, hoveredSlotIndex);

        return new UiSnapshot(
                true,
                screenClass,
                title,
                screenWidth,
                screenHeight,
                isContainer,
                containerId,
                menuClass,
                guiLeft,
                guiTop,
                imageWidth,
                imageHeight,
                carriedItem,
                widgets,
                slots,
                modExtras
        );
    }

    // ---- Widget traversal ----

    private List<JsonObject> collectWidgets(Screen screen, boolean includeTooltips, boolean includeHidden) {
        List<JsonObject> out = new ArrayList<>();
        IdentityHashMap<Object, JsonObject> visited = new IdentityHashMap<>();

        List<? extends GuiEventListener> children = safeChildren(screen);
        for (GuiEventListener child : children) {
            walkNode(child, 0, "children", includeTooltips, includeHidden, visited, out);
            if (out.size() >= MAX_WIDGETS) {
                break;
            }
        }

        if (out.size() < MAX_WIDGETS && screen.renderables != null) {
            List<Renderable> renderablesCopy = safeCopy(screen.renderables);
            for (Renderable renderable : renderablesCopy) {
                JsonObject existing = visited.get(renderable);
                if (existing != null) {
                    if ("children".equals(JsonUtil.getString(existing, "source", ""))) {
                        existing.addProperty("source", "children+renderable");
                    }
                    continue;
                }
                walkNode(renderable, 0, "renderable", includeTooltips, includeHidden, visited, out);
                if (out.size() >= MAX_WIDGETS) {
                    break;
                }
            }
        }

        return out;
    }

    private void walkNode(Object node,
                          int depth,
                          String source,
                          boolean includeTooltips,
                          boolean includeHidden,
                          IdentityHashMap<Object, JsonObject> visited,
                          List<JsonObject> out) {
        if (node == null || depth > MAX_DEPTH || out.size() >= MAX_WIDGETS) {
            return;
        }
        if (visited.containsKey(node)) {
            return;
        }

        // Reserve entry immediately to guarantee cycle safety even if nested traversal points back.
        JsonObject placeholder = null;
        visited.put(node, placeholder);

        boolean recurseChildren = true;
        if (node instanceof AbstractWidget widget) {
            boolean visible = safeBool(() -> widget.isVisible(), true);
            if (!includeHidden && !visible) {
                return;
            }
            JsonObject entry = describeAbstractWidget(widget, out.size(), depth, source, visible, includeTooltips);
            out.add(entry);
            visited.put(node, entry);
        } else {
            CustomResult custom = describeCustomWidget(node, out.size(), depth, source, includeTooltips, includeHidden);
            if (custom.hidden) {
                recurseChildren = false;
            } else if (custom.json != null) {
                out.add(custom.json);
                visited.put(node, custom.json);
            }
        }

        if (!recurseChildren || depth >= MAX_DEPTH || out.size() >= MAX_WIDGETS) {
            return;
        }

        for (Object child : extractChildObjects(node)) {
            walkNode(child, depth + 1, "nested", includeTooltips, includeHidden, visited, out);
            if (out.size() >= MAX_WIDGETS) {
                break;
            }
        }
    }

    private JsonObject describeAbstractWidget(AbstractWidget w,
                                              int index,
                                              int depth,
                                              String source,
                                              boolean visible,
                                              boolean includeTooltips) {
        JsonObject o = new JsonObject();
        int x = w.getX();
        int y = w.getY();
        int width = w.getWidth();
        int height = w.getHeight();
        String message = safeComponentText(w.getMessage());

        o.addProperty("index", index);
        o.addProperty("depth", depth);
        o.addProperty("source", source);
        o.addProperty("kind", classifyAbstractWidget(w));
        o.addProperty("class", w.getClass().getName());
        o.addProperty("simpleClass", w.getClass().getSimpleName());
        o.addProperty("x", x);
        o.addProperty("y", y);
        o.addProperty("width", width);
        o.addProperty("height", height);
        o.addProperty("centerX", x + width / 2);
        o.addProperty("centerY", y + height / 2);
        o.addProperty("message", message);
        o.addProperty("active", safeBool(w::isActive, true));
        o.addProperty("visible", visible);
        o.addProperty("focused", safeBool(w::isFocused, false));
        o.addProperty("hovered", safeBool(w::isHovered, false));
        o.addProperty("custom", false);

        if (w instanceof SlotWidget sw) {
            Slot slot = null;
            try {
                slot = sw.slot();
            } catch (Throwable ignored) {
            }
            if (slot != null) {
                o.addProperty("slotIndex", slot.index);
                ItemStack stack = safeGetSlotItem(slot);
                o.addProperty("hasItem", !stack.isEmpty());
                if (!stack.isEmpty()) {
                    o.addProperty("itemId", itemIdOf(stack));
                    o.addProperty("count", stack.getCount());
                }
            }
        } else if (w instanceof EditBox box) {
            o.addProperty("value", safeString(box::getValue));
            o.addProperty("canConsumeInput", safeBool(box::canConsumeInput, false));
            o.addProperty("bordered", safeBool(box::isBordered, true));
            Integer maxLen = readIntField(box, EDITBOX_MAXLEN_FIELD);
            if (maxLen != null) {
                o.addProperty("maxLength", maxLen);
            }
            Boolean editable = readBoolField(box, EDITBOX_EDITABLE_FIELD);
            if (editable != null) {
                o.addProperty("editable", editable);
            }
            Component hint = readComponentField(box, EDITBOX_HINT_FIELD);
            if (hint != null) {
                String hintText = safeComponentText(hint);
                if (!hintText.isEmpty()) {
                    o.addProperty("hint", hintText);
                }
            }
        } else if (w instanceof MultiLineEditBox mle) {
            o.addProperty("value", safeString(mle::getValue));
            Component placeholder = readComponentField(mle, MLE_PLACEHOLDER_FIELD);
            if (placeholder != null) {
                String phText = safeComponentText(placeholder);
                if (!phText.isEmpty()) {
                    o.addProperty("hint", phText);
                }
            }
        } else if (w instanceof Checkbox cb) {
            o.addProperty("selected", safeBool(cb::selected, false));
        } else if (w instanceof AbstractCycleButton<?> cycle) {
            Object val = null;
            try {
                val = cycle.getValue();
            } catch (Throwable ignored) {
            }
            if (val != null) {
                o.addProperty("value", String.valueOf(val));
            }
            Integer cycleIdx = readIntField(cycle, CYCLE_INDEX_FIELD);
            if (cycleIdx != null) {
                o.addProperty("cycleIndex", cycleIdx);
            }
        } else if (w instanceof AbstractSliderButton slider) {
            Double sliderVal = readDoubleField(slider, SLIDER_VALUE_FIELD);
            if (sliderVal != null && Double.isFinite(sliderVal)) {
                o.addProperty("value", sliderVal);
            }
        } else if (w instanceof AbstractSelectionList<?> list) {
            o.addProperty("scrollAmount", safeDouble(list::scrollAmount, 0.0));
            o.addProperty("maxScrollAmount", safeInt(list::maxScrollAmount, 0));
            o.addProperty("rowWidth", safeInt(list::getRowWidth, 0));
            int childCount = 0;
            try {
                List<?> rows = list.children();
                childCount = rows != null ? rows.size() : 0;
            } catch (Throwable ignored) {
            }
            o.addProperty("childCount", childCount);
            Object sel = null;
            try {
                sel = list.getSelected();
            } catch (Throwable ignored) {
            }
            o.addProperty("hasSelection", sel != null);
        } else if (w instanceof AbstractScrollArea scroll) {
            o.addProperty("scrollAmount", safeDouble(scroll::scrollAmount, 0.0));
            o.addProperty("maxScrollAmount", safeInt(scroll::maxScrollAmount, 0));
            o.addProperty("scrollbarWidth", safeInt(scroll::scrollbarWidth, 0));
        }

        if (includeTooltips) {
            JsonArray tip = extractAbstractWidgetTooltip(w);
            if (!tip.isEmpty()) {
                o.add("tooltip", tip);
            }
        }
        return o;
    }

    private static String classifyAbstractWidget(AbstractWidget w) {
        if (w instanceof SlotWidget) return "slot_widget";
        if (w instanceof EditBox) return "edit_box";
        if (w instanceof MultiLineEditBox) return "multiline_edit_box";
        if (w instanceof Checkbox) return "checkbox";
        if (w instanceof AbstractCycleButton<?>) return "cycle_button";
        if (w instanceof AbstractSliderButton) return "slider";
        if (w instanceof AbstractSelectionList<?>) return "list";
        if (w instanceof AbstractScrollArea) return "scroll_area";
        if (w instanceof AbstractStringWidget) return "label";
        if (w instanceof AbstractButton) return "button";
        return "widget";
    }

    private record CustomResult(JsonObject json, boolean hidden) {
    }

    private CustomResult describeCustomWidget(Object obj,
                                              int index,
                                              int depth,
                                              String source,
                                              boolean includeTooltips,
                                              boolean includeHidden) {
        CustomProbe probe = getCustomProbe(obj.getClass());
        Boolean visible = probe.readBool(obj, probe.visibleField, probe.visibleMethod);
        if (visible != null && !visible && !includeHidden) {
            return new CustomResult(null, true);
        }

        Integer x = probe.readInt(obj, probe.xField, probe.xMethod);
        Integer y = probe.readInt(obj, probe.yField, probe.yMethod);
        Integer w = probe.readInt(obj, probe.widthField, probe.widthMethod);
        Integer h = probe.readInt(obj, probe.heightField, probe.heightMethod);
        boolean hasBounds = isValidBounds(x, y, w, h);

        String message = probe.readText(obj, probe.messageField, probe.messageMethod);
        String value = probe.readValue(obj, probe.valueField, probe.valueMethod);
        Boolean selected = probe.readBool(obj, probe.selectedField, probe.selectedMethod);
        JsonArray tooltip = includeTooltips ? probe.readTooltip(obj) : new JsonArray();

        boolean hasSignal = hasBounds
                || (message != null && !message.isEmpty())
                || (value != null && !value.isEmpty())
                || selected != null
                || !tooltip.isEmpty();
        if (!hasSignal) {
            return new CustomResult(null, false);
        }

        JsonObject o = new JsonObject();
        o.addProperty("index", index);
        o.addProperty("depth", depth);
        o.addProperty("source", source);
        o.addProperty("kind", inferCustomKind(obj.getClass()));
        o.addProperty("class", obj.getClass().getName());
        o.addProperty("simpleClass", obj.getClass().getSimpleName());
        if (hasBounds) {
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("width", w);
            o.addProperty("height", h);
            o.addProperty("centerX", x + w / 2);
            o.addProperty("centerY", y + h / 2);
        } else {
            if (x != null && Math.abs(x) <= 100000) o.addProperty("x", x);
            if (y != null && Math.abs(y) <= 100000) o.addProperty("y", y);
            if (w != null && w >= 0 && w <= 10000) o.addProperty("width", w);
            if (h != null && h >= 0 && h <= 10000) o.addProperty("height", h);
        }
        o.addProperty("message", message != null ? message : "");
        if (value != null && !value.isEmpty()) {
            o.addProperty("value", value);
        }
        if (selected != null) {
            o.addProperty("selected", selected);
        }
        Boolean active = probe.readBool(obj, probe.activeField, probe.activeMethod);
        o.addProperty("active", active == null || active);
        o.addProperty("visible", visible == null || visible);
        Boolean focused = probe.readBool(obj, probe.focusedField, probe.focusedMethod);
        o.addProperty("focused", Boolean.TRUE.equals(focused));
        Boolean hovered = probe.readBool(obj, probe.hoveredField, probe.hoveredMethod);
        o.addProperty("hovered", Boolean.TRUE.equals(hovered));
        o.addProperty("custom", true);
        if (!tooltip.isEmpty()) {
            o.add("tooltip", tooltip);
        }
        return new CustomResult(o, false);
    }

    private static List<Object> extractChildObjects(Object node) {
        if (node instanceof ContainerEventHandler ceh) {
            try {
                List<? extends GuiEventListener> kids = ceh.children();
                if (kids != null && !kids.isEmpty()) {
                    return new ArrayList<>(safeCopy(kids));
                }
            } catch (Throwable ignored) {
            }
        }
        CustomProbe probe = getCustomProbe(node.getClass());
        if (probe.childrenMethod != null) {
            try {
                Object res = probe.childrenMethod.invoke(node);
                if (res instanceof Collection<?> col && !col.isEmpty()) {
                    return new ArrayList<>(col);
                }
            } catch (Throwable ignored) {
            }
        }
        if (probe.childrenField != null) {
            try {
                Object res = probe.childrenField.get(node);
                if (res instanceof Collection<?> col && !col.isEmpty()) {
                    return new ArrayList<>(col);
                }
            } catch (Throwable ignored) {
            }
        }
        return List.of();
    }

    // ---- Slot table ----

    private List<JsonObject> collectSlots(AbstractContainerMenu menu,
                                          int guiLeft,
                                          int guiTop,
                                          int hoveredSlotIndex,
                                          Minecraft mc,
                                          boolean includeTooltips) {
        List<JsonObject> result = new ArrayList<>();
        if (menu == null || menu.slots == null) {
            return result;
        }
        List<Slot> slotList = safeCopy(menu.slots);
        for (int i = 0; i < slotList.size(); i++) {
            Slot slot = slotList.get(i);
            if (slot == null) {
                continue;
            }
            ItemStack stack = safeGetSlotItem(slot);
            boolean empty = stack.isEmpty();

            JsonObject s = new JsonObject();
            int idx = slot.index;
            int sx = guiLeft + slot.x;
            int sy = guiTop + slot.y;
            s.addProperty("index", idx);
            s.addProperty("containerSlot", safeInt(slot::getContainerSlot, -1));
            s.addProperty("x", slot.x);
            s.addProperty("y", slot.y);
            s.addProperty("screenX", sx);
            s.addProperty("screenY", sy);
            s.addProperty("centerX", sx + 8);
            s.addProperty("centerY", sy + 8);
            s.addProperty("active", safeBool(slot::isActive, true));
            s.addProperty("fake", safeBool(slot::isFake, false));
            s.addProperty("hovered", idx == hoveredSlotIndex && hoveredSlotIndex >= 0);
            s.addProperty("containerSection", inferContainerSection(slot));
            s.addProperty("empty", empty);

            if (empty) {
                s.addProperty("itemId", "");
                s.addProperty("count", 0);
                s.addProperty("maxStackSize", 0);
                s.addProperty("damage", 0);
                s.addProperty("maxDamage", 0);
                s.addProperty("displayName", "");
            } else {
                JsonObject itemJson = serializeItemStack(stack, mc, includeTooltips);
                s.addProperty("itemId", JsonUtil.getString(itemJson, "itemId", ""));
                s.addProperty("count", JsonUtil.getInt(itemJson, "count", 0));
                s.addProperty("maxStackSize", JsonUtil.getInt(itemJson, "maxStackSize", 0));
                s.addProperty("damage", JsonUtil.getInt(itemJson, "damage", 0));
                s.addProperty("maxDamage", JsonUtil.getInt(itemJson, "maxDamage", 0));
                s.addProperty("damaged", JsonUtil.getBool(itemJson, "damaged", false));
                s.addProperty("enchanted", JsonUtil.getBool(itemJson, "enchanted", false));
                s.addProperty("displayName", JsonUtil.getString(itemJson, "displayName", ""));
                if (itemJson.has("customName")) {
                    s.addProperty("customName", JsonUtil.getString(itemJson, "customName", ""));
                }
                if (includeTooltips && itemJson.has("tooltipLines")) {
                    s.add("tooltipLines", itemJson.get("tooltipLines"));
                }
            }
            result.add(s);
        }
        return result;
    }

    private static String inferContainerSection(Slot slot) {
        try {
            Slot.Section section = slot.getSection();
            if (section != null) {
                return section.name().toLowerCase(Locale.ROOT);
            }
        } catch (Throwable ignored) {
        }
        Container c = slot.container;
        if (c instanceof Inventory) {
            int cs = safeInt(slot::getContainerSlot, -1);
            if (cs >= 0 && cs < Inventory.SELECTION_SIZE) return "hotbar";
            if (cs >= Inventory.SELECTION_SIZE && cs < Inventory.INVENTORY_SIZE) return "inventory";
            if (cs == Inventory.SLOT_OFFHAND) return "offhand";
            if (cs >= 36 && cs <= 39) return "equipment";
            return "inventory";
        }
        if (c instanceof CraftingContainer) return "crafting_grid";
        if (c instanceof ResultContainer) return "result";
        if (c != null) {
            String name = c.getClass().getSimpleName().toLowerCase(Locale.ROOT);
            if (name.contains("result") || name.contains("output")) return "result";
            if (name.contains("fuel")) return "fuel";
            if (name.contains("input") || name.contains("ingredient")) return "input";
            if (name.contains("craft")) return "crafting_grid";
            if (name.contains("armor") || name.contains("equip")) return "equipment";
        }
        return "container";
    }

    private JsonObject serializeItemStack(ItemStack stack, Minecraft mc, boolean includeTooltips) {
        if (stack == null || stack.isEmpty()) {
            return emptyItemJson();
        }
        JsonObject o = new JsonObject();
        o.addProperty("empty", false);
        o.addProperty("itemId", itemIdOf(stack));
        o.addProperty("count", stack.getCount());
        o.addProperty("maxStackSize", safeInt(stack::getMaxStackSize, 64));
        o.addProperty("damage", safeInt(stack::getDamageValue, 0));
        o.addProperty("maxDamage", safeInt(stack::getMaxDamage, 0));
        o.addProperty("damaged", safeBool(stack::isDamaged, false));
        o.addProperty("enchanted", safeBool(stack::isEnchanted, false));
        o.addProperty("displayName", safeComponentText(safeHoverName(stack)));
        try {
            Component custom = stack.getCustomName();
            if (custom != null) {
                o.addProperty("customName", safeComponentText(custom));
            }
        } catch (Throwable ignored) {
        }
        if (includeTooltips) {
            JsonArray lines = extractItemTooltipLines(stack, mc);
            if (!lines.isEmpty()) {
                o.add("tooltipLines", lines);
            }
        }
        return o;
    }

    private static JsonObject emptyItemJson() {
        JsonObject o = new JsonObject();
        o.addProperty("empty", true);
        o.addProperty("itemId", "");
        o.addProperty("count", 0);
        return o;
    }

    private static JsonArray extractItemTooltipLines(ItemStack stack, Minecraft mc) {
        JsonArray lines = new JsonArray();
        List<Component> raw = null;
        if (mc != null) {
            try {
                raw = Screen.getTooltipFromItem(mc, stack);
            } catch (Throwable ignored) {
                raw = null;
            }
        }
        if (raw == null) {
            try {
                Item.TooltipContext ctx = (mc != null && mc.level != null)
                        ? Item.TooltipContext.of(mc.level)
                        : Item.TooltipContext.EMPTY;
                raw = stack.getTooltipLines(ctx, mc != null ? mc.player : null, TooltipFlag.NORMAL);
            } catch (Throwable ignored) {
                raw = null;
            }
        }
        if (raw == null) {
            return lines;
        }
        int limit = Math.min(raw.size(), MAX_TOOLTIP_LINES);
        for (int i = 0; i < limit; i++) {
            String text = truncate(safeComponentText(raw.get(i)), MAX_TOOLTIP_LINE_LEN);
            lines.add(text);
        }
        return lines;
    }

    // ---- Optional ModUiAdapters bridge ----

    private JsonObject collectModExtras(Screen screen, AbstractContainerMenu menu, int hoveredSlotIndex) {
        JsonObject extras = invokeModUiAdapters(screen, menu);
        if (extras == null) {
            extras = new JsonObject();
        }
        if (hoveredSlotIndex >= 0 && !extras.has("hoveredSlotIndex")) {
            extras.addProperty("hoveredSlotIndex", hoveredSlotIndex);
        }
        if (menu != null) {
            if (!extras.has("menuTypeId")) {
                String menuTypeId = safeMenuTypeId(menu);
                if (!menuTypeId.isEmpty()) {
                    extras.addProperty("menuTypeId", menuTypeId);
                }
            }
            if (!extras.has("dataSlots") && !extras.has("genericDataSlots")) {
                JsonArray ds = readMenuDataSlots(menu);
                if (!ds.isEmpty()) {
                    extras.add("dataSlots", ds);
                }
            }
        }
        return extras;
    }

    private JsonObject invokeModUiAdapters(Screen screen, AbstractContainerMenu menu) {
        try {
            Class<?> cls = resolveModUiAdaptersClass();
            if (cls == null) {
                return null;
            }
            Optional<?> serviceOpt = MindContext.get().findService(cls);
            if (serviceOpt.isEmpty()) {
                return null;
            }
            Object adapter = serviceOpt.get();
            Method method = resolveAdapterMethod(adapter.getClass());
            if (method == null) {
                return null;
            }
            Object raw = cachedAdapterArity == 2
                    ? method.invoke(adapter, screen, menu)
                    : method.invoke(adapter, screen);
            if (raw instanceof JsonObject jo) {
                return jo.deepCopy();
            }
        } catch (Throwable t) {
            LOG.debug("[oalgomind] ModUiAdapters invocation skipped: {}", t.toString());
        }
        return null;
    }

    private Class<?> resolveModUiAdaptersClass() {
        Class<?> cached = cachedAdapterClass;
        if (cached != null) {
            return cached;
        }
        if (adapterLookupFailed) {
            return null;
        }
        try {
            cached = Class.forName(MOD_UI_ADAPTERS_CLASS, false, UiIntrospector.class.getClassLoader());
            cachedAdapterClass = cached;
            return cached;
        } catch (ClassNotFoundException ignored) {
            adapterLookupFailed = true;
            return null;
        } catch (Throwable t) {
            adapterLookupFailed = true;
            return null;
        }
    }

    private Method resolveAdapterMethod(Class<?> owner) {
        if (cachedAdapterMethod != null && cachedAdapterMethodOwner == owner) {
            return cachedAdapterMethod;
        }
        // Prefer 2-arg (Screen, AbstractContainerMenu), then 1-arg (Screen)
        for (String name : ADAPTER_METHOD_NAMES) {
            for (Method m : owner.getMethods()) {
                if (!m.getName().equals(name) || !JsonObject.class.isAssignableFrom(m.getReturnType())) {
                    continue;
                }
                Class<?>[] p = m.getParameterTypes();
                if (p.length == 2
                        && p[0].isAssignableFrom(Screen.class)
                        && p[1].isAssignableFrom(AbstractContainerMenu.class)) {
                    cachedAdapterMethod = m;
                    cachedAdapterMethodOwner = owner;
                    cachedAdapterArity = 2;
                    return m;
                }
            }
        }
        for (String name : ADAPTER_METHOD_NAMES) {
            for (Method m : owner.getMethods()) {
                if (!m.getName().equals(name) || !JsonObject.class.isAssignableFrom(m.getReturnType())) {
                    continue;
                }
                Class<?>[] p = m.getParameterTypes();
                if (p.length == 1 && p[0].isAssignableFrom(Screen.class)) {
                    cachedAdapterMethod = m;
                    cachedAdapterMethodOwner = owner;
                    cachedAdapterArity = 1;
                    return m;
                }
            }
        }
        return null;
    }

    @SuppressWarnings("unchecked")
    private static JsonArray readMenuDataSlots(AbstractContainerMenu menu) {
        JsonArray arr = new JsonArray();
        if (MENU_DATA_SLOTS_FIELD == null) {
            return arr;
        }
        try {
            Object raw = MENU_DATA_SLOTS_FIELD.get(menu);
            if (raw instanceof List<?> list) {
                int limit = Math.min(list.size(), 64);
                for (int i = 0; i < limit; i++) {
                    Object elem = list.get(i);
                    if (elem instanceof DataSlot ds) {
                        arr.add(ds.get());
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return arr;
    }

    // ---- Compact LLM summary formatter ----

    /**
     * Formats a {@link UiSnapshot} into a compact, token-efficient outline for LLMs.
     * Pure static helper safe to unit test without booting Minecraft.
     */
    public static String formatSummary(UiSnapshot snap, boolean includeEmptySlots) {
        if (snap == null || !snap.open()) {
            return "SCREEN: CLOSED";
        }
        StringBuilder sb = new StringBuilder(512);
        String simpleScreen = simpleName(snap.screenClass());
        sb.append("SCREEN: ").append(simpleScreen);
        if (snap.title() != null && !snap.title().isEmpty()) {
            sb.append(" \"").append(singleLine(snap.title())).append('"');
        }
        sb.append(" (").append(snap.screenWidth()).append('x').append(snap.screenHeight()).append(')');

        if (snap.isContainer()) {
            sb.append('\n').append("CONTAINER: id=").append(snap.containerId())
                    .append(" menu=").append(simpleName(snap.menuClass()))
                    .append(" gui=(").append(snap.guiLeft()).append(',').append(snap.guiTop())
                    .append(' ').append(snap.imageWidth()).append('x').append(snap.imageHeight()).append(')');
            if (snap.modExtras() != null && snap.modExtras().has("hoveredSlotIndex")) {
                sb.append(" hovered=#").append(JsonUtil.getInt(snap.modExtras(), "hoveredSlotIndex", -1));
            }
            JsonObject carried = snap.carriedItem();
            if (carried != null && !JsonUtil.getBool(carried, "empty", true)) {
                sb.append(" carried=").append(JsonUtil.getString(carried, "itemId", "?"))
                        .append('x').append(JsonUtil.getInt(carried, "count", 0));
            } else {
                sb.append(" carried=none");
            }
        }

        List<JsonObject> widgets = snap.widgets() != null ? snap.widgets() : List.of();
        sb.append('\n').append("WIDGETS (").append(widgets.size()).append("):");
        int wShown = Math.min(widgets.size(), MAX_SUMMARY_WIDGETS);
        for (int i = 0; i < wShown; i++) {
            JsonObject w = widgets.get(i);
            sb.append("\n  [").append(JsonUtil.getInt(w, "index", i)).append("] ")
                    .append(JsonUtil.getString(w, "kind", "widget"));
            String msg = singleLine(JsonUtil.getString(w, "message", ""));
            if (!msg.isEmpty()) {
                sb.append(" \"").append(truncate(msg, 48)).append('"');
            }
            if (w.has("value")) {
                sb.append(" val=\"").append(truncate(singleLine(w.get("value").toString()), 40)).append('"');
            }
            if (w.has("selected")) {
                sb.append(JsonUtil.getBool(w, "selected", false) ? " [ON]" : " [OFF]");
            }
            if (w.has("x") && w.has("y")) {
                sb.append(" @(").append(JsonUtil.getInt(w, "x", 0)).append(',').append(JsonUtil.getInt(w, "y", 0));
                if (w.has("width") && w.has("height")) {
                    sb.append(' ').append(JsonUtil.getInt(w, "width", 0)).append('x').append(JsonUtil.getInt(w, "height", 0));
                }
                sb.append(')');
            }
            List<String> flags = new ArrayList<>(4);
            if (!JsonUtil.getBool(w, "active", true)) flags.add("disabled");
            if (!JsonUtil.getBool(w, "visible", true)) flags.add("hidden");
            if (JsonUtil.getBool(w, "focused", false)) flags.add("focused");
            if (JsonUtil.getBool(w, "hovered", false)) flags.add("hovered");
            if (JsonUtil.getBool(w, "custom", false)) flags.add("custom");
            if (!flags.isEmpty()) {
                sb.append(" [").append(String.join(",", flags)).append(']');
            }
        }
        if (widgets.size() > wShown) {
            sb.append("\n  ... (+").append(widgets.size() - wShown).append(" more widgets)");
        }

        if (snap.isContainer()) {
            List<JsonObject> slots = snap.slots() != null ? snap.slots() : List.of();
            int filled = countFilledSlots(slots);
            sb.append('\n').append("SLOTS (").append(slots.size()).append(" total, ").append(filled).append(" filled):");
            int shown = 0;
            int skippedRemaining = 0;
            for (JsonObject s : slots) {
                boolean empty = JsonUtil.getBool(s, "empty", true);
                if (empty && !includeEmptySlots) {
                    continue;
                }
                if (shown >= MAX_SUMMARY_SLOTS) {
                    skippedRemaining++;
                    continue;
                }
                shown++;
                sb.append("\n  #").append(JsonUtil.getInt(s, "index", -1))
                        .append(" [").append(JsonUtil.getString(s, "containerSection", "container")).append(']')
                        .append(" @(").append(JsonUtil.getInt(s, "screenX", 0))
                        .append(',').append(JsonUtil.getInt(s, "screenY", 0)).append(')');
                if (empty) {
                    sb.append(" empty");
                } else {
                    sb.append(' ').append(JsonUtil.getString(s, "itemId", "?"))
                            .append('x').append(JsonUtil.getInt(s, "count", 0));
                    int maxDmg = JsonUtil.getInt(s, "maxDamage", 0);
                    int dmg = JsonUtil.getInt(s, "damage", 0);
                    if (maxDmg > 0 && dmg > 0) {
                        sb.append(" dmg=").append(dmg).append('/').append(maxDmg);
                    }
                    String dName = singleLine(JsonUtil.getString(s, "displayName", ""));
                    if (!dName.isEmpty()) {
                        sb.append(" \"").append(truncate(dName, 40)).append('"');
                    }
                }
                if (!JsonUtil.getBool(s, "active", true)) {
                    sb.append(" [inactive]");
                }
                if (JsonUtil.getBool(s, "hovered", false)) {
                    sb.append(" [hovered]");
                }
            }
            if (skippedRemaining > 0) {
                sb.append("\n  ... (+").append(skippedRemaining).append(" more slots)");
            }
        }

        if (snap.modExtras() != null && !snap.modExtras().isEmpty()) {
            String extrasStr = snap.modExtras().toString();
            if (!extrasStr.equals("{}")) {
                sb.append('\n').append("MOD_EXTRAS: ").append(truncate(extrasStr, MAX_SUMMARY_EXTRAS_LEN));
            }
        }

        return sb.toString();
    }

    // ---- Filtering helpers ----

    private static boolean matchesWidgetFilter(JsonObject w, String kindFilter, String textFilter, String classFilter) {
        if (!kindFilter.isEmpty()) {
            String kind = JsonUtil.getString(w, "kind", "").toLowerCase(Locale.ROOT);
            if (!kind.equals(kindFilter) && !kind.contains(kindFilter)) {
                return false;
            }
        }
        if (!classFilter.isEmpty()) {
            String cls = JsonUtil.getString(w, "class", "").toLowerCase(Locale.ROOT);
            if (!cls.contains(classFilter)) {
                return false;
            }
        }
        if (!textFilter.isEmpty()) {
            String msg = JsonUtil.getString(w, "message", "").toLowerCase(Locale.ROOT);
            String val = w.has("value") ? w.get("value").toString().toLowerCase(Locale.ROOT) : "";
            String hint = JsonUtil.getString(w, "hint", "").toLowerCase(Locale.ROOT);
            boolean hit = msg.contains(textFilter) || val.contains(textFilter) || hint.contains(textFilter);
            if (!hit && w.has("tooltip") && w.get("tooltip").isJsonArray()) {
                for (JsonElement el : w.getAsJsonArray("tooltip")) {
                    if (el != null && el.getAsString().toLowerCase(Locale.ROOT).contains(textFilter)) {
                        hit = true;
                        break;
                    }
                }
            }
            if (!hit) {
                return false;
            }
        }
        return true;
    }

    private static boolean matchesSlotFilter(JsonObject s, String sectionFilter, String itemFilter) {
        if (!sectionFilter.isEmpty()) {
            String sec = JsonUtil.getString(s, "containerSection", "").toLowerCase(Locale.ROOT);
            if (!sec.equals(sectionFilter) && !sec.contains(sectionFilter)) {
                return false;
            }
        }
        if (!itemFilter.isEmpty()) {
            String id = JsonUtil.getString(s, "itemId", "").toLowerCase(Locale.ROOT);
            String name = JsonUtil.getString(s, "displayName", "").toLowerCase(Locale.ROOT);
            if (!id.contains(itemFilter) && !name.contains(itemFilter)) {
                return false;
            }
        }
        return true;
    }

    // ---- Main-thread dispatch ----

    private static <T> T runOnClientThread(Callable<T> task) throws Exception {
        Minecraft mc = getMinecraftSafe();
        if (mc == null) {
            return task.call();
        }
        boolean sameThread;
        try {
            sameThread = mc.isSameThread();
        } catch (Throwable ignored) {
            return task.call();
        }
        if (sameThread) {
            return task.call();
        }

        CompletableFuture<T> future = new CompletableFuture<>();
        mc.submit(() -> {
            try {
                future.complete(task.call());
            } catch (Throwable t) {
                future.completeExceptionally(t);
            }
        });
        try {
            return future.get(MAIN_THREAD_TIMEOUT_MS, TimeUnit.MILLISECONDS);
        } catch (TimeoutException te) {
            throw new IllegalStateException("Timed out waiting for Minecraft client thread to inspect UI");
        } catch (java.util.concurrent.ExecutionException ee) {
            Throwable cause = ee.getCause();
            if (cause instanceof Exception ex) {
                throw ex;
            }
            throw new RuntimeException(cause);
        }
    }

    private static Minecraft getMinecraftSafe() {
        try {
            return Minecraft.getInstance();
        } catch (Throwable ignored) {
            return null;
        }
    }

    // ---- Tooltip & safe Minecraft accessors ----

    private static JsonArray extractAbstractWidgetTooltip(AbstractWidget w) {
        JsonArray arr = new JsonArray();
        if (WIDGET_TOOLTIP_FIELD == null) {
            return arr;
        }
        try {
            Object holderObj = WIDGET_TOOLTIP_FIELD.get(w);
            if (holderObj instanceof WidgetTooltipHolder holder) {
                Tooltip tip = holder.get();
                if (tip != null) {
                    appendTooltipObject(tip, arr);
                }
            }
        } catch (Throwable ignored) {
        }
        return arr;
    }

    private static void appendTooltipObject(Tooltip tip, JsonArray arr) {
        if (TOOLTIP_TITLE_FIELD != null) {
            Component title = readComponentField(tip, TOOLTIP_TITLE_FIELD);
            if (title != null) {
                String t = truncate(safeComponentText(title), MAX_TOOLTIP_LINE_LEN);
                if (!t.isEmpty()) {
                    arr.add(t);
                }
            }
        }
        if (TOOLTIP_MESSAGES_FIELD != null) {
            try {
                Object msgs = TOOLTIP_MESSAGES_FIELD.get(tip);
                if (msgs instanceof List<?> list) {
                    for (Object line : list) {
                        if (arr.size() >= MAX_TOOLTIP_LINES) {
                            break;
                        }
                        if (line instanceof Component c) {
                            String t = truncate(safeComponentText(c), MAX_TOOLTIP_LINE_LEN);
                            if (!t.isEmpty()) {
                                arr.add(t);
                            }
                        }
                    }
                }
            } catch (Throwable ignored) {
            }
        }
    }

    private static Component safeGetTitle(Screen screen) {
        try {
            return screen.getTitle();
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static List<? extends GuiEventListener> safeChildren(Screen screen) {
        try {
            List<? extends GuiEventListener> kids = screen.children();
            return kids != null ? safeCopy(kids) : List.of();
        } catch (Throwable ignored) {
            return List.of();
        }
    }

    private static int readLeftPos(AbstractContainerScreen<?> cs) {
        try {
            return cs.getLeftPos();
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static int readTopPos(AbstractContainerScreen<?> cs) {
        try {
            return cs.getTopPos();
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static int readImageWidth(AbstractContainerScreen<?> cs) {
        try {
            return cs.getImageWidth();
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static int readImageHeight(AbstractContainerScreen<?> cs) {
        try {
            return cs.getImageHeight();
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static Slot readHoveredSlot(AbstractContainerScreen<?> cs) {
        try {
            return cs.getRawHoveredSlot();
        } catch (Throwable ignored) {
        }
        if (CONTAINER_HOVERED_WIDGET_METHOD != null) {
            try {
                Object sw = CONTAINER_HOVERED_WIDGET_METHOD.invoke(cs);
                if (sw instanceof SlotWidget slotWidget) {
                    return slotWidget.slot();
                }
            } catch (Throwable ignored) {
            }
        }
        return null;
    }

    private static ItemStack safeGetSlotItem(Slot slot) {
        try {
            ItemStack st = slot.getItem();
            return st != null ? st : ItemStack.EMPTY;
        } catch (Throwable ignored) {
            return ItemStack.EMPTY;
        }
    }

    private static String itemIdOf(ItemStack stack) {
        try {
            Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
            if (id != null) {
                return id.toString();
            }
        } catch (Throwable ignored) {
        }
        try {
            return stack.getItem().getClass().getSimpleName();
        } catch (Throwable ignored) {
            return "";
        }
    }

    private static Component safeHoverName(ItemStack stack) {
        try {
            return stack.getHoverName();
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static String safeMenuTypeId(AbstractContainerMenu menu) {
        try {
            MenuType<?> type = menu.getType();
            if (type != null) {
                Identifier id = BuiltInRegistries.MENU.getKey(type);
                return id != null ? id.toString() : "";
            }
        } catch (Throwable ignored) {
        }
        return "";
    }

    private static String safeComponentText(Component c) {
        if (c == null) {
            return "";
        }
        try {
            String s = c.getString();
            return s != null ? s : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    // ---- Custom widget reflection cache ----

    private static CustomProbe getCustomProbe(Class<?> cls) {
        CustomProbe existing = CUSTOM_PROBE_CACHE.get(cls);
        if (existing != null) {
            return existing;
        }
        CustomProbe built = CustomProbe.build(cls);
        if (CUSTOM_PROBE_CACHE.size() < MAX_CUSTOM_CACHE) {
            CUSTOM_PROBE_CACHE.putIfAbsent(cls, built);
        }
        return built;
    }

    private static final class CustomProbe {
        Field xField, yField, widthField, heightField;
        Field messageField, valueField, tooltipField;
        Field activeField, visibleField, focusedField, hoveredField, selectedField;
        Field childrenField;

        Method xMethod, yMethod, widthMethod, heightMethod;
        Method messageMethod, valueMethod, tooltipMethod;
        Method activeMethod, visibleMethod, focusedMethod, hoveredMethod, selectedMethod;
        Method childrenMethod;

        static CustomProbe build(Class<?> cls) {
            CustomProbe p = new CustomProbe();
            p.xField = findAnyField(cls, "x", "left", "posX", "xPos", "leftPos");
            p.yField = findAnyField(cls, "y", "top", "posY", "yPos", "topPos");
            p.widthField = findAnyField(cls, "width", "w", "sizeX", "xSize");
            p.heightField = findAnyField(cls, "height", "h", "sizeY", "ySize");
            p.messageField = findAnyField(cls, "message", "text", "label", "title", "caption");
            p.valueField = findAnyField(cls, "value", "currentValue", "searchText", "query");
            p.tooltipField = findAnyField(cls, "tooltip", "toolTip", "tooltipLines", "tooltips");
            p.activeField = findAnyField(cls, "active", "enabled");
            p.visibleField = findAnyField(cls, "visible", "shown");
            p.focusedField = findAnyField(cls, "focused", "isFocused");
            p.hoveredField = findAnyField(cls, "hovered", "isHovered");
            p.selectedField = findAnyField(cls, "selected", "checked", "toggled");
            p.childrenField = findAnyField(cls, "children", "widgets");

            p.xMethod = findAnyZeroArgMethod(cls, "getX", "x", "getLeft");
            p.yMethod = findAnyZeroArgMethod(cls, "getY", "y", "getTop");
            p.widthMethod = findAnyZeroArgMethod(cls, "getWidth", "width");
            p.heightMethod = findAnyZeroArgMethod(cls, "getHeight", "height");
            p.messageMethod = findAnyZeroArgMethod(cls, "getMessage", "getText", "getTitle", "getLabel");
            p.valueMethod = findAnyZeroArgMethod(cls, "getValue", "getSearchText", "getQuery");
            p.tooltipMethod = findAnyZeroArgMethod(cls, "getTooltip", "getTooltips", "getTooltipLines");
            p.activeMethod = findAnyZeroArgMethod(cls, "isActive", "isEnabled");
            p.visibleMethod = findAnyZeroArgMethod(cls, "isVisible");
            p.focusedMethod = findAnyZeroArgMethod(cls, "isFocused");
            p.hoveredMethod = findAnyZeroArgMethod(cls, "isHovered", "isMouseOver");
            p.selectedMethod = findAnyZeroArgMethod(cls, "isSelected", "selected", "isChecked", "isToggled");
            p.childrenMethod = findAnyZeroArgMethod(cls, "children", "getChildren", "widgets", "getWidgets");
            return p;
        }

        Integer readInt(Object obj, Field f, Method m) {
            if (m != null) {
                try {
                    Object v = m.invoke(obj);
                    if (v instanceof Number n) return n.intValue();
                } catch (Throwable ignored) {
                }
            }
            if (f != null) {
                try {
                    Object v = f.get(obj);
                    if (v instanceof Number n) return n.intValue();
                } catch (Throwable ignored) {
                }
            }
            return null;
        }

        Boolean readBool(Object obj, Field f, Method m) {
            if (m != null) {
                try {
                    Object v = m.invoke(obj);
                    if (v instanceof Boolean b) return b;
                } catch (Throwable ignored) {
                }
            }
            if (f != null) {
                try {
                    Object v = f.get(obj);
                    if (v instanceof Boolean b) return b;
                } catch (Throwable ignored) {
                }
            }
            return null;
        }

        String readText(Object obj, Field f, Method m) {
            Object raw = null;
            if (m != null) {
                try {
                    raw = m.invoke(obj);
                } catch (Throwable ignored) {
                }
            }
            if (raw == null && f != null) {
                try {
                    raw = f.get(obj);
                } catch (Throwable ignored) {
                }
            }
            return stringifyTextObject(raw);
        }

        String readValue(Object obj, Field f, Method m) {
            Object raw = null;
            if (m != null) {
                try {
                    raw = m.invoke(obj);
                } catch (Throwable ignored) {
                }
            }
            if (raw == null && f != null) {
                try {
                    raw = f.get(obj);
                } catch (Throwable ignored) {
                }
            }
            if (raw == null) {
                return null;
            }
            if (raw instanceof String || raw instanceof Number || raw instanceof Boolean || raw instanceof Enum<?>) {
                return truncate(String.valueOf(raw), MAX_TOOLTIP_LINE_LEN);
            }
            if (raw instanceof Component c) {
                return truncate(safeComponentText(c), MAX_TOOLTIP_LINE_LEN);
            }
            return null;
        }

        JsonArray readTooltip(Object obj) {
            JsonArray arr = new JsonArray();
            Object raw = null;
            if (tooltipMethod != null) {
                try {
                    raw = tooltipMethod.invoke(obj);
                } catch (Throwable ignored) {
                }
            }
            if (raw == null && tooltipField != null) {
                try {
                    raw = tooltipField.get(obj);
                } catch (Throwable ignored) {
                }
            }
            if (raw == null) {
                return arr;
            }
            if (raw instanceof Tooltip tip) {
                appendTooltipObject(tip, arr);
            } else if (raw instanceof WidgetTooltipHolder holder) {
                Tooltip tip = holder.get();
                if (tip != null) {
                    appendTooltipObject(tip, arr);
                }
            } else if (raw instanceof Component c) {
                String t = truncate(safeComponentText(c), MAX_TOOLTIP_LINE_LEN);
                if (!t.isEmpty()) arr.add(t);
            } else if (raw instanceof String s) {
                if (!s.isEmpty()) arr.add(truncate(s, MAX_TOOLTIP_LINE_LEN));
            } else if (raw instanceof Collection<?> col) {
                for (Object el : col) {
                    if (arr.size() >= MAX_TOOLTIP_LINES) break;
                    String t = stringifyTextObject(el);
                    if (t != null && !t.isEmpty()) {
                        arr.add(truncate(t, MAX_TOOLTIP_LINE_LEN));
                    }
                }
            }
            return arr;
        }
    }

    private static String stringifyTextObject(Object raw) {
        if (raw == null) return null;
        if (raw instanceof String s) return s;
        if (raw instanceof Component c) return safeComponentText(c);
        return null;
    }

    private static String inferCustomKind(Class<?> cls) {
        String name = cls.getSimpleName().toLowerCase(Locale.ROOT);
        if (name.contains("search") || name.contains("textbox") || name.contains("editbox") || name.contains("input")
                || name.contains("textfield")) return "custom_edit_box";
        if (name.contains("checkbox") || name.contains("toggle")) return "custom_checkbox";
        if (name.contains("slider")) return "custom_slider";
        if (name.contains("button") || name.contains("btn")) return "custom_button";
        if (name.contains("scrollbar") || name.contains("scroll")) return "custom_scroll_area";
        if (name.contains("list")) return "custom_list";
        if (name.contains("tab")) return "custom_tab";
        if (name.contains("panel") || name.contains("window") || name.contains("frame")) return "custom_panel";
        if (name.contains("gauge") || name.contains("bar") || name.contains("meter") || name.contains("tank"))
            return "custom_gauge";
        if (name.contains("label") || name.contains("text")) return "custom_label";
        if (name.contains("slot")) return "custom_slot";
        return "custom_widget";
    }

    private static boolean isValidBounds(Integer x, Integer y, Integer w, Integer h) {
        return x != null && y != null && w != null && h != null
                && w > 0 && h > 0 && w <= 10000 && h <= 10000
                && Math.abs(x) <= 100000 && Math.abs(y) <= 100000;
    }

    // ---- Reflection utilities ----

    private static Field findField(Class<?> cls, String name) {
        Class<?> cur = cls;
        while (cur != null && cur != Object.class) {
            try {
                Field f = cur.getDeclaredField(name);
                if (!Modifier.isStatic(f.getModifiers())) {
                    f.setAccessible(true);
                    return f;
                }
            } catch (NoSuchFieldException ignored) {
            } catch (Throwable ignored) {
                return null;
            }
            cur = cur.getSuperclass();
        }
        return null;
    }

    private static Field findAnyField(Class<?> cls, String... names) {
        for (String name : names) {
            Field f = findField(cls, name);
            if (f != null) {
                return f;
            }
        }
        return null;
    }

    private static Method findZeroArgMethod(Class<?> cls, String name) {
        Class<?> cur = cls;
        while (cur != null && cur != Object.class) {
            try {
                Method m = cur.getDeclaredMethod(name);
                if (!Modifier.isStatic(m.getModifiers())) {
                    m.setAccessible(true);
                    return m;
                }
            } catch (NoSuchMethodException ignored) {
            } catch (Throwable ignored) {
                return null;
            }
            cur = cur.getSuperclass();
        }
        return null;
    }

    private static Method findAnyZeroArgMethod(Class<?> cls, String... names) {
        for (String name : names) {
            Method m = findZeroArgMethod(cls, name);
            if (m != null) {
                return m;
            }
        }
        return null;
    }

    private static Integer readIntField(Object target, Field field) {
        if (field == null) return null;
        try {
            return field.getInt(target);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Double readDoubleField(Object target, Field field) {
        if (field == null) return null;
        try {
            return field.getDouble(target);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Boolean readBoolField(Object target, Field field) {
        if (field == null) return null;
        try {
            return field.getBoolean(target);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Component readComponentField(Object target, Field field) {
        if (field == null) return null;
        try {
            Object val = field.get(target);
            return val instanceof Component c ? c : null;
        } catch (Throwable ignored) {
            return null;
        }
    }

    // ---- Small utility helpers ----

    private static int countFilledSlots(List<JsonObject> slots) {
        if (slots == null) return 0;
        int n = 0;
        for (JsonObject s : slots) {
            if (!JsonUtil.getBool(s, "empty", true)) n++;
        }
        return n;
    }

    private static String normalizeFilter(String s) {
        return s == null ? "" : s.trim().toLowerCase(Locale.ROOT);
    }

    private static String simpleName(String fqcn) {
        if (fqcn == null || fqcn.isEmpty()) return "";
        int dot = fqcn.lastIndexOf('.');
        int dollar = fqcn.lastIndexOf('$');
        int cut = Math.max(dot, dollar);
        return cut >= 0 && cut + 1 < fqcn.length() ? fqcn.substring(cut + 1) : fqcn;
    }

    private static String singleLine(String s) {
        if (s == null) return "";
        return s.replace('\r', ' ').replace('\n', ' ').trim();
    }

    private static String truncate(String s, int max) {
        if (s == null) return "";
        return s.length() <= max ? s : s.substring(0, max) + "...";
    }

    private static <T> List<T> safeCopy(List<T> list) {
        try {
            return new ArrayList<>(list);
        } catch (Throwable ignored) {
            return List.of();
        }
    }

    private static boolean safeBool(BooleanSupplierSafe fn, boolean fallback) {
        try {
            return fn.get();
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static int safeInt(IntSupplierSafe fn, int fallback) {
        try {
            return fn.get();
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static double safeDouble(DoubleSupplierSafe fn, double fallback) {
        try {
            return fn.get();
        } catch (Throwable ignored) {
            return fallback;
        }
    }

    private static String safeString(StringSupplierSafe fn) {
        try {
            String s = fn.get();
            return s != null ? s : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    @FunctionalInterface
    private interface BooleanSupplierSafe {
        boolean get();
    }

    @FunctionalInterface
    private interface IntSupplierSafe {
        int get();
    }

    @FunctionalInterface
    private interface DoubleSupplierSafe {
        double get();
    }

    @FunctionalInterface
    private interface StringSupplierSafe {
        String get();
    }
}
