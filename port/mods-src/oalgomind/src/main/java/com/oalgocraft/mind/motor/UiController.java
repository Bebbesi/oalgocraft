package com.oalgocraft.mind.motor;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.blaze3d.platform.Window;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.core.MindMainThreadExecutor;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.IdentityHashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Consumer;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.MouseHandler;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.EditBox;
import net.minecraft.client.gui.components.Renderable;
import net.minecraft.client.gui.components.events.ContainerEventHandler;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.navigation.ScreenRectangle;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.gui.screens.inventory.InventoryScreen;
import net.minecraft.client.input.CharacterEvent;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.client.input.MouseButtonInfo;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.ContainerInput;
import net.minecraft.world.inventory.Slot;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.neoforged.neoforge.client.ClientHooks;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.settings.KeyModifier;
import net.neoforged.neoforge.common.NeoForge;
import org.lwjgl.sdl.SDLKeyboard;

/**
 * Synthetic UI, mouse, keyboard, container slot, keybind, and JEI interaction controller for MC 26.4.
 *
 * <p>Uses verified MC 26.4 SDL3-backed input APIs ({@link InputConstants}, {@link MouseButtonEvent},
 * {@link MouseButtonInfo}, {@link KeyEvent}, {@link CharacterEvent}, {@link ContainerInput}, and
 * {@code mc.gui.screen()}/{@code setScreen(Screen)}), dispatches through {@link ClientHooks} so
 * overlays such as JEI/EMI/REI intercept synthetic events identically to real input, and runs all
 * live client interactions on the Minecraft render thread via {@link MindMainThreadExecutor}.
 */
public final class UiController {
    private static final int MAX_WIDGET_WALK_DEPTH = 8;
    private static final int MAX_DRAG_STEPS = 64;
    private static final int MAX_WAIT_TICKS = 200;
    private static final int DEFAULT_JEI_WAIT_TICKS = 6;
    private static final int MAX_HOLD_TICKS = 6000;
    private static final int SDL_KEYCODE_SCANCODE_MASK = 1 << 30;
    private static final long TICK_WAIT_MARGIN_MS = 3000L;
    private static final int GLFW_TABLE_SIZE = 350;
    private static final int MAX_ITEM_ID_CACHE_SIZE = 512;

    private static final InputConstants.Key[] EMPTY_INPUT_KEYS = new InputConstants.Key[0];
    private static final ConcurrentHashMap<String, Item> ITEM_BY_ID_CACHE = new ConcurrentHashMap<>(64);

    // Zero-alloc cached SlotActionSpec singletons for all standard container inputs & buttons.
    private static final SlotActionSpec SPEC_PICKUP_LEFT = new SlotActionSpec(ContainerInput.PICKUP, 0);
    private static final SlotActionSpec SPEC_PICKUP_RIGHT = new SlotActionSpec(ContainerInput.PICKUP, 1);
    private static final SlotActionSpec SPEC_QUICK_MOVE_LEFT = new SlotActionSpec(ContainerInput.QUICK_MOVE, 0);
    private static final SlotActionSpec SPEC_QUICK_MOVE_RIGHT = new SlotActionSpec(ContainerInput.QUICK_MOVE, 1);
    private static final SlotActionSpec[] SPEC_SWAP_HOTBAR = buildSwapSpecs();
    private static final SlotActionSpec SPEC_SWAP_OFFHAND = new SlotActionSpec(ContainerInput.SWAP, 40);
    private static final SlotActionSpec SPEC_CLONE_MIDDLE = new SlotActionSpec(ContainerInput.CLONE, 2);
    private static final SlotActionSpec SPEC_THROW_ONE = new SlotActionSpec(ContainerInput.THROW, 0);
    private static final SlotActionSpec SPEC_THROW_STACK = new SlotActionSpec(ContainerInput.THROW, 1);
    private static final SlotActionSpec[] SPEC_QUICK_CRAFT = buildQuickCraftSpecs();
    private static final SlotActionSpec SPEC_PICKUP_ALL = new SlotActionSpec(ContainerInput.PICKUP_ALL, 0);
    private static final String[] CONTAINER_INPUT_LOWER_NAMES = buildContainerInputLowerNames();

    private static final Map<String, KeySpec> KEY_NAME_MAP = buildKeyNameMap();
    private static final KeySpec[] GLFW_KEY_TABLE = buildGlfwKeyTable();

    private final MindContext context;
    private final AtomicBoolean tickRegistered = new AtomicBoolean(false);
    private final AtomicBoolean registered = new AtomicBoolean(false);
    private final ConcurrentHashMap<String, HeldKeybind> heldKeybinds = new ConcurrentHashMap<>();
    private final CopyOnWriteArrayList<PendingTickWait> pendingWaits = new CopyOnWriteArrayList<>();

    private volatile MindMainThreadExecutor fallbackExecutor;
    private volatile Consumer<ClientTickEvent.Post> tickListener;

    public UiController() {
        this(MindContext.get(), true);
    }

    public UiController(MindContext context, boolean registerInContext) {
        this.context = Objects.requireNonNull(context, "context");
        if (registerInContext) {
            register();
        }
    }

    /** Convenience installer for {@code OalgoMindMod} bootstrap. */
    public static UiController install() {
        return MindContext.get()
                .findService(UiController.class)
                .orElseGet(UiController::new);
    }

    /** Registers this controller service, all {@code ui.*} RPCs, and the client tick hook. */
    public void register() {
        if (!registered.compareAndSet(false, true)) {
            return;
        }
        context.registerService(UiController.class, this);
        context.registerRpc("ui.click", this::rpcClick);
        context.registerRpc("ui.drag", this::rpcDrag);
        context.registerRpc("ui.scroll", this::rpcScroll);
        context.registerRpc("ui.hover", this::rpcHover);
        context.registerRpc("ui.type", this::rpcType);
        context.registerRpc("ui.key", this::rpcKey);
        context.registerRpc("ui.slot", this::rpcSlot);
        context.registerRpc("ui.close", this::rpcClose);
        context.registerRpc("ui.open_inventory", this::rpcOpenInventory);
        context.registerRpc("ui.list_keys", this::rpcListKeys);
        context.registerRpc("ui.press_keybind", this::rpcPressKeybind);
        context.registerRpc("ui.jei_search", this::rpcJeiSearch);
        registerTickListener();
    }

    /** Releases all held keybinds, unregisters the tick hook, and fails any waiting tick futures during client shutdown. */
    public void shutdown() {
        unregisterTickListener();
        registered.set(false);
        for (PendingTickWait wait : pendingWaits) {
            wait.future.completeExceptionally(new IllegalStateException("UiController is shutting down"));
        }
        pendingWaits.clear();

        if (!heldKeybinds.isEmpty()) {
            List<HeldKeybind> toRelease = new ArrayList<>(heldKeybinds.values());
            heldKeybinds.clear();
            try {
                executor().submit(() -> {
                    for (HeldKeybind hk : toRelease) {
                        releaseHeldKeybind(hk);
                    }
                });
            } catch (Throwable ignored) {
                for (HeldKeybind hk : toRelease) {
                    try {
                        releaseHeldKeybind(hk);
                    } catch (Throwable ignored2) {
                        // Best-effort release on shutdown.
                    }
                }
            }
        }
    }

    private void unregisterTickListener() {
        if (!tickRegistered.compareAndSet(true, false)) {
            return;
        }
        Consumer<ClientTickEvent.Post> listener = this.tickListener;
        this.tickListener = null;
        if (listener == null) {
            return;
        }
        try {
            NeoForge.EVENT_BUS.unregister(listener);
        } catch (LinkageError | RuntimeException ignored) {
            // Safe shutdown if event bus is unavailable or already torn down.
        }
    }

    private void registerTickListener() {
        if (!tickRegistered.compareAndSet(false, true)) {
            return;
        }
        try {
            Consumer<ClientTickEvent.Post> listener = this::onClientTickPost;
            this.tickListener = listener;
            NeoForge.EVENT_BUS.addListener(ClientTickEvent.Post.class, listener);
        } catch (LinkageError | RuntimeException ignored) {
            // Allows pure JVM unit tests or non-client environments to construct UiController safely.
            tickRegistered.set(false);
        }
    }

    private void onClientTickPost(ClientTickEvent.Post event) {
        if (!heldKeybinds.isEmpty()) {
            for (var it = heldKeybinds.entrySet().iterator(); it.hasNext(); ) {
                var entry = it.next();
                HeldKeybind hk = entry.getValue();
                if (hk.remainingTicks < 0) {
                    // Held indefinitely until explicit release or shutdown.
                    continue;
                }
                int next = --hk.remainingTicks;
                if (next <= 0) {
                    it.remove();
                    try {
                        releaseHeldKeybind(hk);
                    } catch (Throwable ignored) {
                        // Never break client tick loop.
                    }
                }
            }
        }

        if (!pendingWaits.isEmpty()) {
            PendingTickWait singleCompleted = null;
            List<PendingTickWait> completed = null;
            for (PendingTickWait wait : pendingWaits) {
                boolean done = wait.future.isDone();
                if (!done && --wait.remainingTicks <= 0) {
                    done = true;
                    try {
                        Minecraft mc = Minecraft.getInstance();
                        wait.future.complete(wait.callback.apply(mc));
                    } catch (Throwable t) {
                        wait.future.completeExceptionally(t);
                    }
                }
                if (done) {
                    if (singleCompleted == null && completed == null) {
                        singleCompleted = wait;
                    } else {
                        if (completed == null) {
                            completed = new ArrayList<>(4);
                            completed.add(singleCompleted);
                            singleCompleted = null;
                        }
                        completed.add(wait);
                    }
                }
            }
            if (singleCompleted != null) {
                pendingWaits.remove(singleCompleted);
            } else if (completed != null) {
                pendingWaits.removeAll(completed);
            }
        }
    }

    private MindMainThreadExecutor executor() {
        Optional<MindMainThreadExecutor> found = context.findService(MindMainThreadExecutor.class);
        if (found.isPresent()) {
            return found.get();
        }
        MindMainThreadExecutor local = fallbackExecutor;
        if (local == null) {
            synchronized (this) {
                local = fallbackExecutor;
                if (local == null) {
                    local = new MindMainThreadExecutor();
                    fallbackExecutor = local;
                }
            }
        }
        return local;
    }

    // -------------------------------------------------------------------------
    // RPC Handlers
    // -------------------------------------------------------------------------

    private JsonObject rpcClick(JsonObject params) throws Exception {
        boolean doubleClick = JsonUtil.getBool(params, "doubleClick", false);
        boolean release = JsonUtil.getBool(params, "release", true);
        int sdlButton = resolveMouseButtonFromParams(params);
        int modifiers = parseModifiers(params, 0);

        return executor().call(() -> {
            Minecraft mc = requireClient();
            Screen screen = activeScreen(mc);
            if (screen == null) {
                return JsonUtil.err("NO_SCREEN", "No active screen to click");
            }

            ResolvedPoint target = resolvePoint(mc, screen, params, false);
            if (target.error != null) {
                return JsonUtil.err("TARGET_NOT_FOUND", target.error);
            }

            updateCursorPosition(mc, target.x, target.y);
            safeMouseMoved(screen, target.x, target.y);

            MouseButtonEvent ev = new MouseButtonEvent(
                    target.x, target.y, new MouseButtonInfo(sdlButton, modifiers));
            boolean clickHandled = dispatchMouseClick(screen, ev, doubleClick);

            boolean releaseHandled = false;
            if (release && activeScreen(mc) == screen) {
                releaseHandled = dispatchMouseRelease(screen, ev);
            }
            if (activeScreen(mc) == screen) {
                safeAfterMouseAction(screen);
            }

            Screen after = activeScreen(mc);
            JsonObject out = JsonUtil.ok();
            out.addProperty("x", target.x);
            out.addProperty("y", target.y);
            out.addProperty("button", sdlToLogicalButton(sdlButton));
            out.addProperty("sdlButton", sdlButton);
            out.addProperty("modifiers", modifiers);
            out.addProperty("doubleClick", doubleClick);
            out.addProperty("handled", clickHandled);
            out.addProperty("releaseHandled", releaseHandled);
            out.addProperty("screenClassBefore", screen.getClass().getName());
            out.addProperty("screenClassAfter", after != null ? after.getClass().getName() : "");
            out.addProperty("screenChanged", after != screen);
            if (target.widget != null) {
                out.add("widget", target.widget.toJson());
            }
            return out;
        });
    }

    private JsonObject rpcDrag(JsonObject params) throws Exception {
        if (params == null || !hasNumber(params, "x1") || !hasNumber(params, "y1")
                || !hasNumber(params, "x2") || !hasNumber(params, "y2")) {
            return JsonUtil.err("INVALID_PARAMS", "ui.drag requires numeric x1, y1, x2, y2");
        }
        double x1 = JsonUtil.getDouble(params, "x1", 0.0);
        double y1 = JsonUtil.getDouble(params, "y1", 0.0);
        double x2 = JsonUtil.getDouble(params, "x2", 0.0);
        double y2 = JsonUtil.getDouble(params, "y2", 0.0);
        int steps = Math.max(1, Math.min(MAX_DRAG_STEPS, JsonUtil.getInt(params, "steps", 8)));
        boolean sendClick = JsonUtil.getBool(params, "sendClick", true);
        boolean release = JsonUtil.getBool(params, "release", true);
        int sdlButton = resolveMouseButtonFromParams(params);
        int modifiers = parseModifiers(params, 0);

        return executor().call(() -> {
            Minecraft mc = requireClient();
            Screen screen = activeScreen(mc);
            if (screen == null) {
                return JsonUtil.err("NO_SCREEN", "No active screen to drag on");
            }

            MouseButtonInfo info = new MouseButtonInfo(sdlButton, modifiers);
            updateCursorPosition(mc, x1, y1);
            safeMouseMoved(screen, x1, y1);

            boolean clickHandled = false;
            if (sendClick) {
                clickHandled = dispatchMouseClick(screen, new MouseButtonEvent(x1, y1, info), false);
            }

            int dragEvents = 0;
            boolean anyDragHandled = false;
            double prevX = x1;
            double prevY = y1;
            for (int i = 1; i <= steps; i++) {
                if (activeScreen(mc) != screen) {
                    break;
                }
                double t = (double) i / (double) steps;
                double cx = x1 + (x2 - x1) * t;
                double cy = y1 + (y2 - y1) * t;
                double dx = cx - prevX;
                double dy = cy - prevY;
                prevX = cx;
                prevY = cy;

                updateCursorPosition(mc, cx, cy);
                MouseButtonEvent dragEv = new MouseButtonEvent(cx, cy, info);
                boolean handled = dispatchMouseDrag(screen, dragEv, dx, dy);
                anyDragHandled |= handled;
                dragEvents++;
            }

            boolean releaseHandled = false;
            if (release && activeScreen(mc) == screen) {
                updateCursorPosition(mc, x2, y2);
                releaseHandled = dispatchMouseRelease(screen, new MouseButtonEvent(x2, y2, info));
            }
            if (activeScreen(mc) == screen) {
                safeAfterMouseAction(screen);
            }

            JsonObject out = JsonUtil.ok();
            out.addProperty("x1", x1);
            out.addProperty("y1", y1);
            out.addProperty("x2", x2);
            out.addProperty("y2", y2);
            out.addProperty("button", sdlToLogicalButton(sdlButton));
            out.addProperty("sdlButton", sdlButton);
            out.addProperty("steps", dragEvents);
            out.addProperty("clickHandled", clickHandled);
            out.addProperty("dragHandled", anyDragHandled);
            out.addProperty("releaseHandled", releaseHandled);
            return out;
        });
    }

    private JsonObject rpcScroll(JsonObject params) throws Exception {
        double sx = hasNumber(params, "deltaX")
                ? JsonUtil.getDouble(params, "deltaX", 0.0)
                : JsonUtil.getDouble(params, "sx", 0.0);
        double sy = hasNumber(params, "deltaY")
                ? JsonUtil.getDouble(params, "deltaY", 0.0)
                : JsonUtil.getDouble(params, "sy", 0.0);

        return executor().call(() -> {
            Minecraft mc = requireClient();
            Screen screen = activeScreen(mc);
            if (screen == null) {
                return JsonUtil.err("NO_SCREEN", "No active screen to scroll");
            }

            double x;
            double y;
            if (hasNumber(params, "x") && hasNumber(params, "y")) {
                x = JsonUtil.getDouble(params, "x", screen.width / 2.0);
                y = JsonUtil.getDouble(params, "y", screen.height / 2.0);
            } else if (hasInt(params, "widgetIndex") || !JsonUtil.getString(params, "text", "").isEmpty()
                    || !JsonUtil.getString(params, "classContains", "").isEmpty()) {
                ResolvedPoint target = resolvePoint(mc, screen, params, false);
                if (target.error != null) {
                    return JsonUtil.err("TARGET_NOT_FOUND", target.error);
                }
                x = target.x;
                y = target.y;
            } else {
                x = currentScaledMouseX(mc, screen);
                y = currentScaledMouseY(mc, screen);
            }

            updateCursorPosition(mc, x, y);
            safeMouseMoved(screen, x, y);

            boolean handled = false;
            boolean preCancelled = ClientHooks.onScreenMouseScrollPre(mc.mouseHandler, screen, sx, sy);
            if (!preCancelled) {
                handled = screen.mouseScrolled(x, y, sx, sy);
                if (!handled) {
                    ClientHooks.onScreenMouseScrollPost(mc.mouseHandler, screen, sx, sy);
                }
            } else {
                handled = true;
            }
            if (activeScreen(mc) == screen) {
                safeAfterMouseAction(screen);
            }

            JsonObject out = JsonUtil.ok();
            out.addProperty("x", x);
            out.addProperty("y", y);
            out.addProperty("scrollX", sx);
            out.addProperty("scrollY", sy);
            out.addProperty("handled", handled);
            out.addProperty("preCancelled", preCancelled);
            return out;
        });
    }

    private JsonObject rpcHover(JsonObject params) throws Exception {
        return executor().call(() -> {
            Minecraft mc = requireClient();
            Screen screen = activeScreen(mc);
            if (screen == null) {
                return JsonUtil.err("NO_SCREEN", "No active screen to hover");
            }

            ResolvedPoint target = resolvePoint(mc, screen, params, false);
            if (target.error != null) {
                return JsonUtil.err("TARGET_NOT_FOUND", target.error);
            }

            updateCursorPosition(mc, target.x, target.y);
            safeMouseMoved(screen, target.x, target.y);
            screen.afterMouseMove();

            JsonObject out = JsonUtil.ok();
            out.addProperty("x", target.x);
            out.addProperty("y", target.y);
            if (target.widget != null) {
                out.add("widget", target.widget.toJson());
            }
            if (screen instanceof AbstractContainerScreen<?> cs) {
                Slot hovered = cs.getRawHoveredSlot();
                if (hovered != null) {
                    out.add("hoveredSlot", serializeSlot(hovered));
                }
            }
            return out;
        });
    }

    private JsonObject rpcType(JsonObject params) throws Exception {
        String textToType = JsonUtil.getString(params, "text", "");
        boolean clear = JsonUtil.getBool(params, "clear", false);
        boolean submit = JsonUtil.getBool(params, "submit", JsonUtil.getBool(params, "enter", false));
        String mode = JsonUtil.getString(params, "mode", "auto").trim().toLowerCase(Locale.ROOT);
        boolean hasTarget = hasInt(params, "widgetIndex")
                || !JsonUtil.getString(params, "targetText", "").isEmpty()
                || !JsonUtil.getString(params, "widgetText", "").isEmpty()
                || !JsonUtil.getString(params, "classContains", "").isEmpty();

        return executor().call(() -> {
            Minecraft mc = requireClient();
            Screen screen = activeScreen(mc);
            if (screen == null) {
                return JsonUtil.err("NO_SCREEN", "No active screen to type into");
            }

            List<WidgetEntry> widgets = collectWidgets(screen);
            WidgetEntry targetWidget = null;
            if (hasTarget) {
                String matchText = !JsonUtil.getString(params, "targetText", "").isEmpty()
                        ? JsonUtil.getString(params, "targetText", "")
                        : JsonUtil.getString(params, "widgetText", "");
                String classContains = JsonUtil.getString(params, "classContains", "");
                Integer widgetIndex = hasInt(params, "widgetIndex") ? JsonUtil.getInt(params, "widgetIndex", -1) : null;
                targetWidget = findWidget(widgets, widgetIndex, matchText, classContains, true);
                if (targetWidget == null) {
                    return JsonUtil.err("TARGET_NOT_FOUND", "No matching input widget found on " + screen.getClass().getSimpleName());
                }
                focusWidget(mc, screen, targetWidget);
            }

            EditBox editBox = resolveEditBox(screen, widgets, targetWidget);
            String appliedMode;
            int charsTyped = 0;

            boolean useSetValue = "set".equals(mode) || ("auto".equals(mode) && editBox != null);
            if (useSetValue && editBox != null) {
                appliedMode = "set_value";
                focusGuiListener(screen, editBox);
                String nextVal = clear ? textToType : editBox.getValue() + textToType;
                editBox.setValue(nextVal);
                editBox.moveCursorToEnd(false);
                charsTyped = textToType.codePointCount(0, textToType.length());
            } else {
                appliedMode = "char_typed";
                if (editBox != null) {
                    focusGuiListener(screen, editBox);
                }
                if (clear) {
                    if (editBox != null) {
                        editBox.setValue("");
                    } else {
                        dispatchKeyPress(screen, new KeyEvent(InputConstants.KEY_A, InputConstants.KEYCODE_A, InputConstants.MOD_CONTROL, false));
                        dispatchKeyRelease(screen, new KeyEvent(InputConstants.KEY_A, InputConstants.KEYCODE_A, InputConstants.MOD_CONTROL, false));
                        dispatchKeyPress(screen, new KeyEvent(InputConstants.KEY_BACKSPACE, InputConstants.KEYCODE_BACKSPACE, 0, false));
                        dispatchKeyRelease(screen, new KeyEvent(InputConstants.KEY_BACKSPACE, InputConstants.KEYCODE_BACKSPACE, 0, false));
                    }
                }
                for (int i = 0; i < textToType.length(); ) {
                    int cp = textToType.codePointAt(i);
                    i += Character.charCount(cp);
                    CharacterEvent charEv = new CharacterEvent(cp);
                    boolean handled = dispatchCharTyped(screen, charEv);
                    if (handled || editBox != null) {
                        charsTyped++;
                    }
                }
            }

            boolean enterHandled = false;
            if (submit && activeScreen(mc) == screen) {
                KeyEvent enterEv = new KeyEvent(InputConstants.KEY_RETURN, InputConstants.KEYCODE_RETURN, 0, false);
                enterHandled = dispatchKeyPress(screen, enterEv);
                if (activeScreen(mc) == screen) {
                    dispatchKeyRelease(screen, enterEv);
                }
            }

            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", appliedMode);
            out.addProperty("typed", textToType);
            out.addProperty("charsTyped", charsTyped);
            out.addProperty("cleared", clear);
            out.addProperty("submitted", submit);
            out.addProperty("enterHandled", enterHandled);
            out.addProperty("screenClass", screen.getClass().getName());
            out.addProperty("hasEditBox", editBox != null);
            if (editBox != null) {
                out.addProperty("value", editBox.getValue());
                out.addProperty("editBoxClass", editBox.getClass().getName());
            }
            if (targetWidget != null) {
                out.add("widget", targetWidget.toJson());
            }
            return out;
        });
    }

    private JsonObject rpcKey(JsonObject params) throws Exception {
        String action = JsonUtil.getString(params, "action", "tap").trim().toLowerCase(Locale.ROOT);
        boolean repeat = JsonUtil.getBool(params, "repeat", false);
        KeySpec resolved = resolveKeyFromParams(params);
        if (resolved == null) {
            return JsonUtil.err("INVALID_PARAMS", "Unknown or missing key parameter");
        }
        int modifiers = parseModifiers(params, resolved.inferredModifiers);
        KeyEvent keyEv = new KeyEvent(resolved.scancode, resolved.keycode, modifiers, repeat);

        return executor().call(() -> {
            Minecraft mc = requireClient();
            Screen screen = activeScreen(mc);
            if (screen == null) {
                return JsonUtil.err("NO_SCREEN", "No active screen to receive key event (use ui.press_keybind for in-world keys)");
            }

            boolean pressHandled = false;
            boolean releaseHandled = false;
            switch (action) {
                case "press", "down" -> pressHandled = dispatchKeyPress(screen, keyEv);
                case "release", "up" -> releaseHandled = dispatchKeyRelease(screen, keyEv);
                case "tap", "click" -> {
                    pressHandled = dispatchKeyPress(screen, keyEv);
                    if (activeScreen(mc) == screen) {
                        releaseHandled = dispatchKeyRelease(screen, keyEv);
                    }
                }
                default -> {
                    return JsonUtil.err("INVALID_PARAMS", "Invalid key action: " + action + " (expected tap|press|release)");
                }
            }

            Screen after = activeScreen(mc);
            JsonObject out = JsonUtil.ok();
            out.addProperty("key", resolved.canonicalName);
            out.addProperty("scancode", resolved.scancode);
            out.addProperty("keycode", resolved.keycode);
            out.addProperty("modifiers", modifiers);
            out.addProperty("action", action);
            out.addProperty("repeat", repeat);
            out.addProperty("pressHandled", pressHandled);
            out.addProperty("releaseHandled", releaseHandled);
            out.addProperty("screenClassBefore", screen.getClass().getName());
            out.addProperty("screenClassAfter", after != null ? after.getClass().getName() : "");
            out.addProperty("screenChanged", after != screen);
            return out;
        });
    }

    private JsonObject rpcSlot(JsonObject params) throws Exception {
        if (params == null || !hasInt(params, "slotIndex")) {
            return JsonUtil.err("INVALID_PARAMS", "ui.slot requires integer slotIndex");
        }
        int slotIndex = JsonUtil.getInt(params, "slotIndex", -1);
        String actionName = JsonUtil.getString(params, "action", "pickup");
        int requestedButton = hasInt(params, "button") ? JsonUtil.getInt(params, "button", 0) : -1;
        int waitTicks = Math.max(0, Math.min(MAX_WAIT_TICKS, JsonUtil.getInt(params, "waitTicks", 0)));

        SlotActionSpec actionSpec = parseContainerInput(actionName, requestedButton);
        if (actionSpec == null) {
            return JsonUtil.err("INVALID_PARAMS", "Unknown slot action: " + actionName
                    + " (expected pickup|right_click|quick_move|swap|clone|throw|quick_craft|pickup_all)");
        }

        MindMainThreadExecutor exec = executor();
        // Capture caller thread before entering exec.call(...); inside the lambda isOnMainThread() is always true.
        boolean callerOnMainThread = exec.isOnMainThread();
        JsonObject immediate = exec.call(() -> {
            Minecraft mc = requireClient();
            if (mc.player == null || mc.gameMode == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Player or gameMode is not available");
            }
            AbstractContainerMenu menu = mc.player.containerMenu;
            if (menu == null) {
                return JsonUtil.err("NO_CONTAINER", "No active container menu");
            }
            if (slotIndex != -999 && (slotIndex < 0 || slotIndex >= menu.slots.size())) {
                return JsonUtil.err("INVALID_SLOT", "slotIndex out of range: " + slotIndex + " (size=" + menu.slots.size() + ")");
            }

            int containerId = menu.containerId;
            JsonObject beforeSlot = slotIndex >= 0 ? serializeSlot(menu.slots.get(slotIndex)) : null;
            JsonObject beforeCarried = serializeItemStack(menu.getCarried());

            mc.gameMode.handleContainerInput(containerId, slotIndex, actionSpec.button, actionSpec.input, mc.player);

            JsonObject res = JsonUtil.ok();
            res.addProperty("containerId", containerId);
            res.addProperty("slotIndex", slotIndex);
            res.addProperty("action", CONTAINER_INPUT_LOWER_NAMES[actionSpec.input.ordinal()]);
            res.addProperty("button", actionSpec.button);
            res.addProperty("waitTicks", waitTicks);
            if (beforeSlot != null) {
                res.add("beforeSlot", beforeSlot);
            }
            res.add("beforeCarried", beforeCarried);
            if (waitTicks == 0 || callerOnMainThread) {
                if (slotIndex >= 0 && slotIndex < menu.slots.size()) {
                    res.add("afterSlot", serializeSlot(menu.slots.get(slotIndex)));
                }
                res.add("afterCarried", serializeItemStack(menu.getCarried()));
                res.addProperty("waitedTicks", 0);
                if (waitTicks > 0) {
                    res.addProperty("note", "Skipped blocking waitTicks because caller is on main thread");
                }
            }
            return res;
        });

        if (!JsonUtil.getBool(immediate, "ok", false) || waitTicks <= 0 || callerOnMainThread) {
            return immediate;
        }

        int expectedContainerId = JsonUtil.getInt(immediate, "containerId", -1);
        CompletableFuture<JsonObject> waited = scheduleTickWait(waitTicks, mc -> {
            JsonObject after = immediate.deepCopy();
            after.addProperty("waitedTicks", waitTicks);
            if (mc.player != null && mc.player.containerMenu != null) {
                AbstractContainerMenu menu = mc.player.containerMenu;
                after.addProperty("containerStillOpen", menu.containerId == expectedContainerId);
                if (menu.containerId == expectedContainerId && slotIndex >= 0 && slotIndex < menu.slots.size()) {
                    after.add("afterSlot", serializeSlot(menu.slots.get(slotIndex)));
                }
                after.add("afterCarried", serializeItemStack(menu.getCarried()));
            } else {
                after.addProperty("containerStillOpen", false);
            }
            return after;
        });

        long timeoutMs = Math.max(exec.defaultTimeoutMs(), waitTicks * 100L + TICK_WAIT_MARGIN_MS);
        try {
            return waited.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (TimeoutException e) {
            waited.cancel(false);
            immediate.addProperty("waitedTicks", 0);
            immediate.addProperty("waitTimedOut", true);
            return immediate;
        } catch (InterruptedException e) {
            waited.cancel(false);
            Thread.currentThread().interrupt();
            immediate.addProperty("waitedTicks", 0);
            immediate.addProperty("waitInterrupted", true);
            return immediate;
        }
    }

    private JsonObject rpcClose(JsonObject params) throws Exception {
        return executor().call(() -> {
            Minecraft mc = requireClient();
            if (mc.gui == null) {
                return JsonUtil.err("NO_SCREEN", "GUI is not initialized");
            }
            Screen before = activeScreen(mc);
            boolean closedContainer = false;
            if (mc.player != null && (before instanceof AbstractContainerScreen<?>
                    || mc.player.containerMenu != mc.player.inventoryMenu)) {
                mc.player.closeContainer();
                closedContainer = true;
            }
            if (activeScreen(mc) != null) {
                mc.gui.setScreen(null);
            }
            Screen after = activeScreen(mc);
            JsonObject out = JsonUtil.ok();
            out.addProperty("wasOpen", before != null);
            out.addProperty("closedScreen", before != null ? before.getClass().getName() : "");
            out.addProperty("closedContainer", closedContainer);
            out.addProperty("isOpen", after != null);
            return out;
        });
    }

    private JsonObject rpcOpenInventory(JsonObject params) throws Exception {
        boolean useKeybind = JsonUtil.getBool(params, "useKeybind", false);
        return executor().call(() -> {
            Minecraft mc = requireClient();
            if (mc.player == null) {
                return JsonUtil.err("NOT_IN_WORLD", "Cannot open inventory without an active player");
            }
            if (mc.gui == null) {
                return JsonUtil.err("NO_SCREEN", "GUI is not initialized");
            }
            if (useKeybind) {
                if (mc.options == null || mc.options.keyInventory == null) {
                    return JsonUtil.err("KEYBIND_UNBOUND", "keyInventory is unavailable");
                }
                KeyMapping invKey = mc.options.keyInventory;
                if (invKey.isUnbound()) {
                    return JsonUtil.err("KEYBIND_UNBOUND", "keyInventory is unbound");
                }
                KeyMapping.click(invKey.getKey());
            } else {
                mc.gui.setScreen(new InventoryScreen(mc.player));
            }
            Screen after = activeScreen(mc);
            JsonObject out = JsonUtil.ok();
            out.addProperty("usedKeybind", useKeybind);
            out.addProperty("screenClass", after != null ? after.getClass().getName() : "");
            out.addProperty("isOpen", after != null);
            return out;
        });
    }

    private JsonObject rpcListKeys(JsonObject params) throws Exception {
        String categoryFilter = JsonUtil.getString(params, "category", "").trim().toLowerCase(Locale.ROOT);
        String searchFilter = JsonUtil.getString(params, "search", "").trim().toLowerCase(Locale.ROOT);

        return executor().call(() -> {
            Minecraft mc = requireClient();
            KeyMapping[] mappings = mc.options.keyMappings;
            JsonArray arr = new JsonArray();
            if (mappings != null) {
                for (KeyMapping km : mappings) {
                    if (km == null) {
                        continue;
                    }
                    String name = safeString(km.getName());
                    KeyMapping.Category cat = km.getCategory();
                    String catId = cat != null && cat.id() != null ? cat.id().toString() : "";
                    String catLabel = cat != null && cat.label() != null ? cat.label().getString() : "";
                    if (!categoryFilter.isEmpty()
                            && !catId.toLowerCase(Locale.ROOT).contains(categoryFilter)
                            && !catLabel.toLowerCase(Locale.ROOT).contains(categoryFilter)) {
                        continue;
                    }
                    InputConstants.Key key = km.getKey();
                    String keyName = key != null ? safeString(key.getName()) : "";
                    String display = km.getTranslatedKeyMessage() != null ? km.getTranslatedKeyMessage().getString() : "";
                    if (!searchFilter.isEmpty()
                            && !name.toLowerCase(Locale.ROOT).contains(searchFilter)
                            && !keyName.toLowerCase(Locale.ROOT).contains(searchFilter)
                            && !display.toLowerCase(Locale.ROOT).contains(searchFilter)) {
                        continue;
                    }
                    JsonObject entry = new JsonObject();
                    entry.addProperty("name", name);
                    entry.addProperty("category", catId);
                    entry.addProperty("categoryLabel", catLabel);
                    entry.addProperty("keyName", keyName);
                    entry.addProperty("keyValue", key != null ? key.getValue() : -1);
                    entry.addProperty("keyType", key != null && key.getType() != null ? key.getType().name() : "");
                    entry.addProperty("displayName", display);
                    entry.addProperty("modifier", km.getKeyModifier() != null ? km.getKeyModifier().name() : "NONE");
                    entry.addProperty("defaultKeyName", km.getDefaultKey() != null ? safeString(km.getDefaultKey().getName()) : "");
                    entry.addProperty("saveString", safeString(km.saveString()));
                    entry.addProperty("isDefault", km.isDefault());
                    entry.addProperty("isUnbound", km.isUnbound());
                    entry.addProperty("isDown", km.isDown());
                    arr.add(entry);
                }
            }
            JsonObject out = JsonUtil.ok();
            out.addProperty("count", arr.size());
            out.add("keys", arr);
            return out;
        });
    }

    private JsonObject rpcPressKeybind(JsonObject params) throws Exception {
        String name = JsonUtil.getString(params, "name", "").trim();
        if (name.isEmpty()) {
            return JsonUtil.err("INVALID_PARAMS", "ui.press_keybind requires name");
        }
        int holdTicks = Math.max(0, Math.min(MAX_HOLD_TICKS, JsonUtil.getInt(params, "holdTicks", 0)));
        String action = JsonUtil.getString(params, "action", holdTicks > 0 ? "hold" : "tap")
                .trim().toLowerCase(Locale.ROOT);
        String explicitModifierRaw = firstNonBlank(
                JsonUtil.getString(params, "modifier", ""),
                JsonUtil.getString(params, "keyModifier", ""));

        return executor().call(() -> {
            Minecraft mc = requireClient();
            KeyMapping km = findKeyMapping(mc.options.keyMappings, name);
            if (km == null) {
                return JsonUtil.err("KEYBIND_NOT_FOUND", "No KeyMapping matched: " + name);
            }
            if (km.isUnbound()) {
                return JsonUtil.err("KEYBIND_UNBOUND", "KeyMapping is unbound: " + km.getName());
            }

            KeyModifier mappingModifier = km.getKeyModifier() != null ? km.getKeyModifier() : KeyModifier.NONE;
            KeyModifier effectiveModifier = resolveKeyModifier(params, mappingModifier);
            if (effectiveModifier == null) {
                return JsonUtil.err("INVALID_PARAMS", "Unknown key modifier: " + explicitModifierRaw
                        + " (expected NONE|ALT|CONTROL|CONTROL_OR_COMMAND|SHIFT)");
            }

            InputConstants.Key key = km.getKey();
            String resolvedName = safeString(km.getName());
            boolean modifierApplied = false;
            boolean clickCountFallbackUsed = false;
            boolean keyInputDispatched = false;
            boolean noActiveScreen = mc.gui != null && activeScreen(mc) == null;
            switch (action) {
                case "tap", "click" -> {
                    if (holdTicks > 0) {
                        HeldKeybind prev = heldKeybinds.remove(resolvedName);
                        if (prev != null) {
                            releaseHeldKeybind(prev);
                        }
                        HeldKeybind hk = pressKeyMappingWithModifier(km, effectiveModifier, holdTicks, noActiveScreen);
                        heldKeybinds.put(resolvedName, hk);
                        modifierApplied = hk.modifierLease.active();
                        clickCountFallbackUsed = hk.clickCountFallbackUsed;
                        keyInputDispatched = hk.dispatchedKeyEvent != null;
                    } else {
                        TapResult tap = tapKeyMappingWithModifier(km, effectiveModifier, noActiveScreen);
                        modifierApplied = tap.modifierApplied();
                        clickCountFallbackUsed = tap.clickCountFallbackUsed();
                        keyInputDispatched = tap.keyInputDispatched();
                    }
                }
                case "hold" -> {
                    int ticks = Math.max(1, holdTicks);
                    HeldKeybind prev = heldKeybinds.remove(resolvedName);
                    if (prev != null) {
                        releaseHeldKeybind(prev);
                    }
                    HeldKeybind hk = pressKeyMappingWithModifier(km, effectiveModifier, ticks, noActiveScreen);
                    heldKeybinds.put(resolvedName, hk);
                    modifierApplied = hk.modifierLease.active();
                    clickCountFallbackUsed = hk.clickCountFallbackUsed;
                    keyInputDispatched = hk.dispatchedKeyEvent != null;
                }
                case "down", "press" -> {
                    HeldKeybind prev = heldKeybinds.remove(resolvedName);
                    if (prev != null) {
                        releaseHeldKeybind(prev);
                    }
                    HeldKeybind hk = pressKeyMappingWithModifier(km, effectiveModifier, -1, noActiveScreen);
                    heldKeybinds.put(resolvedName, hk);
                    modifierApplied = hk.modifierLease.active();
                    clickCountFallbackUsed = hk.clickCountFallbackUsed;
                    keyInputDispatched = hk.dispatchedKeyEvent != null;
                }
                case "up", "release" -> {
                    HeldKeybind prev = heldKeybinds.remove(resolvedName);
                    if (prev != null) {
                        releaseHeldKeybind(prev);
                        modifierApplied = prev.modifierLease.active();
                        keyInputDispatched = prev.dispatchedKeyEvent != null;
                    } else {
                        try {
                            releaseKeyMapping(km);
                        } finally {
                            releaseModifierKeyIfUnused(primaryModifierKeyFor(effectiveModifier));
                        }
                    }
                }
                default -> {
                    return JsonUtil.err("INVALID_PARAMS", "Invalid keybind action: " + action
                            + " (expected tap|hold|down|up)");
                }
            }

            JsonObject out = JsonUtil.ok();
            out.addProperty("name", resolvedName);
            out.addProperty("keyName", key != null ? safeString(key.getName()) : "");
            out.addProperty("keyValue", key != null ? key.getValue() : -1);
            out.addProperty("modifier", effectiveModifier.name());
            out.addProperty("mappingModifier", mappingModifier.name());
            out.addProperty("modifierApplied", modifierApplied);
            out.addProperty("clickCountFallback", clickCountFallbackUsed);
            out.addProperty("keyInputDispatched", keyInputDispatched);
            out.addProperty("action", action);
            out.addProperty("holdTicks", holdTicks);
            out.addProperty("isDown", km.isDown());
            return out;
        });
    }

    private JsonObject rpcJeiSearch(JsonObject params) throws Exception {
        String query = JsonUtil.getString(params, "query", "");
        boolean openInventory = JsonUtil.getBool(params, "openInventory", true);
        int maxWaitTicks = clampJeiWaitTicks(params, DEFAULT_JEI_WAIT_TICKS);

        MindMainThreadExecutor exec = executor();
        // Capture caller thread before entering exec.call(...); inside the lambda isOnMainThread() is always true.
        boolean callerOnMainThread = exec.isOnMainThread();
        CompletableFuture<JsonObject> resultFuture = new CompletableFuture<>();
        AtomicReference<CompletableFuture<JsonObject>> activeWait = new AtomicReference<>();

        JsonObject immediate = exec.call(() -> {
            Minecraft mc = requireClient();
            boolean openedInventory = false;
            Screen screen = activeScreen(mc);
            if (shouldOpenInventoryForJeiSearch(openInventory, screen != null, mc.player != null && mc.gui != null)) {
                mc.gui.setScreen(new InventoryScreen(mc.player));
                screen = activeScreen(mc);
                openedInventory = screen != null;
            }
            return attemptOrScheduleJeiSearch(
                    mc,
                    query,
                    openInventory,
                    openedInventory,
                    maxWaitTicks,
                    0,
                    callerOnMainThread,
                    resultFuture,
                    activeWait);
        });

        if (immediate != null) {
            return immediate;
        }
        if (resultFuture.isDone()) {
            return resultFuture.get();
        }

        long timeoutMs = Math.max(exec.defaultTimeoutMs(), maxWaitTicks * 150L + TICK_WAIT_MARGIN_MS);
        try {
            return resultFuture.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (TimeoutException e) {
            CompletableFuture<JsonObject> pending = activeWait.getAndSet(null);
            if (pending != null) {
                pending.cancel(false);
            }
            resultFuture.cancel(false);
            JsonObject err = JsonUtil.err("JEI_WAIT_TIMEOUT",
                    "Timed out waiting for JEI overlay readiness after " + timeoutMs + " ms");
            err.addProperty("query", query);
            err.addProperty("maxWaitTicks", maxWaitTicks);
            return err;
        } catch (InterruptedException e) {
            CompletableFuture<JsonObject> pending = activeWait.getAndSet(null);
            if (pending != null) {
                pending.cancel(false);
            }
            resultFuture.cancel(false);
            Thread.currentThread().interrupt();
            JsonObject err = JsonUtil.err("JEI_WAIT_INTERRUPTED",
                    "Interrupted while waiting for JEI overlay readiness");
            err.addProperty("query", query);
            return err;
        }
    }

    private JsonObject attemptOrScheduleJeiSearch(
            Minecraft mc,
            String query,
            boolean openInventory,
            boolean openedInventory,
            int remainingTicks,
            int waitedTicks,
            boolean onMainThread,
            CompletableFuture<JsonObject> resultFuture,
            AtomicReference<CompletableFuture<JsonObject>> activeWait) {
        if (resultFuture.isDone()) {
            return null;
        }

        Screen screen = activeScreen(mc);
        boolean opened = screen != null;
        String screenClass = opened ? screen.getClass().getName() : "";

        JeiRuntimeProbe probe = probeJeiRuntime();
        boolean runtimeReady = probe.runtime != null;
        boolean hasSearchWidget = false;
        if (opened && (!runtimeReady || Boolean.FALSE.equals(probe.overlayDisplayed))) {
            hasSearchWidget = findJeiOrSearchEditBox(collectWidgets(screen)) != null;
        }

        if (shouldWaitForJeiOverlay(
                openInventory,
                opened,
                runtimeReady,
                probe.overlayDisplayed,
                hasSearchWidget,
                remainingTicks,
                onMainThread)) {
            CompletableFuture<JsonObject> next = scheduleTickWait(1, nextMc -> {
                if (resultFuture.isDone()) {
                    return null;
                }
                try {
                    JsonObject done = attemptOrScheduleJeiSearch(
                            nextMc,
                            query,
                            openInventory,
                            openedInventory,
                            remainingTicks - 1,
                            waitedTicks + 1,
                            false,
                            resultFuture,
                            activeWait);
                    if (done != null) {
                        resultFuture.complete(done);
                    }
                    return done;
                } catch (Throwable t) {
                    resultFuture.completeExceptionally(t);
                    return null;
                }
            });
            activeWait.set(next);
            next.whenComplete((ignored, err) -> {
                if (err != null && !resultFuture.isDone()) {
                    resultFuture.completeExceptionally(err);
                }
            });
            return null;
        }

        String reflectReason = probe.reason;
        if (runtimeReady) {
            JeiReflectResult reflectResult = applyJeiFilter(probe.runtime, query);
            if (reflectResult.applied) {
                String warning = firstNonBlank(reflectResult.reason, probe.reason);
                return buildJeiSearchResult(
                        "jei_runtime",
                        query,
                        reflectResult.previousFilter,
                        opened,
                        openedInventory,
                        screenClass,
                        probe.overlayDisplayed,
                        warning.isEmpty() ? null : warning,
                        waitedTicks);
            }
            reflectReason = firstNonBlank(reflectResult.reason, probe.reason);
            if (reflectReason.isEmpty()) {
                reflectReason = null;
            }
        }

        if (opened) {
            List<WidgetEntry> widgets = collectWidgets(screen);
            WidgetEntry searchWidget = findJeiOrSearchEditBox(widgets);
            if (searchWidget != null && searchWidget.instance instanceof EditBox editBox) {
                String prev = editBox.getValue();
                focusGuiListener(screen, editBox);
                editBox.setValue(query);
                editBox.moveCursorToEnd(false);
                JsonObject out = buildJeiSearchResult(
                        "widget_editbox",
                        query,
                        prev,
                        opened,
                        openedInventory,
                        screenClass,
                        probe.overlayDisplayed,
                        reflectReason,
                        waitedTicks);
                out.addProperty("value", editBox.getValue());
                out.addProperty("widgetClass", editBox.getClass().getName());
                return out;
            }
        }

        return buildJeiSearchError(
                reflectReason != null ? reflectReason
                        : "JEI runtime not detected and no search EditBox found",
                query,
                opened,
                openedInventory,
                screenClass,
                probe.overlayDisplayed,
                waitedTicks);
    }

    // -------------------------------------------------------------------------
    // Event Dispatch Helpers (MC 26.4 / NeoForge 26.4)
    // -------------------------------------------------------------------------

    private static boolean dispatchMouseClick(Screen screen, MouseButtonEvent ev, boolean doubleClick) {
        if (ClientHooks.onScreenMouseClickedPre(screen, ev, doubleClick)) {
            return true;
        }
        boolean handled = screen.mouseClicked(ev, doubleClick);
        return ClientHooks.onScreenMouseClickedPost(screen, ev, doubleClick, handled);
    }

    private static boolean dispatchMouseRelease(Screen screen, MouseButtonEvent ev) {
        if (ClientHooks.onScreenMouseReleasedPre(screen, ev)) {
            return true;
        }
        boolean handled = screen.mouseReleased(ev);
        return ClientHooks.onScreenMouseReleasedPost(screen, ev, handled);
    }

    private static boolean dispatchMouseDrag(Screen screen, MouseButtonEvent ev, double dx, double dy) {
        if (ClientHooks.onScreenMouseDragPre(screen, ev, dx, dy)) {
            return true;
        }
        boolean handled = screen.mouseDragged(ev, dx, dy);
        ClientHooks.onScreenMouseDragPost(screen, ev, dx, dy);
        return handled;
    }

    private static boolean dispatchKeyPress(Screen screen, KeyEvent ev) {
        if (ClientHooks.onScreenKeyPressedPre(screen, ev)) {
            return true;
        }
        boolean handled = screen.keyPressed(ev);
        if (!handled) {
            handled = ClientHooks.onScreenKeyPressedPost(screen, ev);
        }
        return handled;
    }

    private static boolean dispatchKeyRelease(Screen screen, KeyEvent ev) {
        if (ClientHooks.onScreenKeyReleasedPre(screen, ev)) {
            return true;
        }
        boolean handled = screen.keyReleased(ev);
        if (!handled) {
            handled = ClientHooks.onScreenKeyReleasedPost(screen, ev);
        }
        return handled;
    }

    private static boolean dispatchCharTyped(Screen screen, CharacterEvent ev) {
        if (ClientHooks.onScreenCharTypedPre(screen, ev)) {
            return true;
        }
        boolean handled = screen.charTyped(ev);
        if (!handled) {
            ClientHooks.onScreenCharTypedPost(screen, ev);
        }
        return handled;
    }

    private static void safeMouseMoved(Screen screen, double x, double y) {
        try {
            screen.mouseMoved(x, y);
        } catch (Throwable ignored) {
            // Custom modded screens occasionally assume render state exists on hover.
        }
    }

    private static void safeAfterMouseAction(Screen screen) {
        try {
            screen.afterMouseAction();
        } catch (Throwable ignored) {
            // Safe cleanup guard.
        }
    }

    private static void updateCursorPosition(Minecraft mc, double guiX, double guiY) {
        Window window = mc.getWindow();
        MouseHandler mh = mc.mouseHandler;
        if (window == null || mh == null) {
            return;
        }
        int scaledW = Math.max(1, window.getGuiScaledWidth());
        int scaledH = Math.max(1, window.getGuiScaledHeight());
        double rawX = guiX * window.getScreenWidth() / (double) scaledW;
        double rawY = guiY * window.getScreenHeight() / (double) scaledH;
        MouseCursorReflect.set(mh, rawX, rawY);
    }

    private static double currentScaledMouseX(Minecraft mc, Screen screen) {
        Window window = mc.getWindow();
        if (window == null || mc.mouseHandler == null) {
            return screen.width / 2.0;
        }
        double x = mc.mouseHandler.getScaledXPos(window);
        return Double.isFinite(x) ? x : screen.width / 2.0;
    }

    private static double currentScaledMouseY(Minecraft mc, Screen screen) {
        Window window = mc.getWindow();
        if (window == null || mc.mouseHandler == null) {
            return screen.height / 2.0;
        }
        double y = mc.mouseHandler.getScaledYPos(window);
        return Double.isFinite(y) ? y : screen.height / 2.0;
    }

    private TapResult tapKeyMappingWithModifier(KeyMapping km, KeyModifier modifier, boolean noActiveScreen) {
        InputConstants.Key key = km.getKey();
        ModifierLease lease = pressModifierKeys(modifier);
        boolean fallbackUsed = false;
        boolean keyInputDispatched = false;
        boolean dispatchKeyInput = key != null
                && key != InputConstants.UNKNOWN
                && shouldDispatchKeyInputEvent(key.getType(), noActiveScreen);
        try {
            if (key != null && key != InputConstants.UNKNOWN) {
                if (dispatchKeyInput) {
                    KeyMapping.set(key, true);
                }
                try {
                    int before = KeyMappingClickReflect.get(km);
                    KeyMapping.click(key);
                    int after = KeyMappingClickReflect.get(km);
                    if (modifier != KeyModifier.NONE && before >= 0 && after <= before) {
                        fallbackUsed = KeyMappingClickReflect.increment(km);
                    }
                    if (dispatchKeyInput) {
                        KeyEvent pressEv = buildKeyEventForInputKey(key.getValue(), modifier);
                        keyInputDispatched = true;
                        try {
                            ClientHooks.onKeyInput(pressEv, InputConstants.PRESS);
                        } finally {
                            KeyMapping.set(key, false);
                            ClientHooks.onKeyInput(pressEv, InputConstants.RELEASE);
                        }
                    }
                } finally {
                    if (dispatchKeyInput && !keyInputDispatched) {
                        KeyMapping.set(key, false);
                    }
                }
            }
        } finally {
            releaseModifierLease(lease);
        }
        return new TapResult(lease.active(), fallbackUsed, keyInputDispatched);
    }

    private HeldKeybind pressKeyMappingWithModifier(
            KeyMapping km,
            KeyModifier modifier,
            int remainingTicks,
            boolean noActiveScreen) {
        ModifierLease lease = pressModifierKeys(modifier);
        boolean fallbackUsed = false;
        KeyEvent dispatchedKeyEvent = null;
        try {
            InputConstants.Key key = km.getKey();
            if (key != null && key != InputConstants.UNKNOWN) {
                int before = KeyMappingClickReflect.get(km);
                KeyMapping.set(key, true);
                KeyMapping.click(key);
                int after = KeyMappingClickReflect.get(km);
                if (modifier != KeyModifier.NONE && before >= 0 && after <= before) {
                    fallbackUsed = KeyMappingClickReflect.increment(km);
                }
                if (shouldDispatchKeyInputEvent(key.getType(), noActiveScreen)) {
                    dispatchedKeyEvent = buildKeyEventForInputKey(key.getValue(), modifier);
                }
            }
            km.setDown(true);
            if (dispatchedKeyEvent != null) {
                ClientHooks.onKeyInput(dispatchedKeyEvent, InputConstants.PRESS);
            }
            return new HeldKeybind(km, remainingTicks, lease, fallbackUsed, dispatchedKeyEvent);
        } catch (Throwable t) {
            try {
                releaseKeyMapping(km);
            } finally {
                if (dispatchedKeyEvent != null) {
                    try {
                        ClientHooks.onKeyInput(dispatchedKeyEvent, InputConstants.RELEASE);
                    } catch (Throwable ignored) {
                        // Preserve original exception during cleanup.
                    }
                }
                releaseModifierLease(lease);
            }
            throw t;
        }
    }

    private void releaseHeldKeybind(HeldKeybind hk) {
        try {
            releaseKeyMapping(hk.mapping);
            if (hk.dispatchedKeyEvent != null) {
                ClientHooks.onKeyInput(hk.dispatchedKeyEvent, InputConstants.RELEASE);
            }
        } finally {
            releaseModifierLease(hk.modifierLease);
        }
    }

    private ModifierLease pressModifierKeys(KeyModifier modifier) {
        InputConstants.Key modKey = primaryModifierKeyFor(modifier);
        if (modKey == null || modKey == InputConstants.UNKNOWN) {
            return ModifierLease.NONE;
        }
        int scancode = modKey.getValue();
        byte prevSdl = 0;
        boolean sdlChanged = false;
        try {
            ByteBuffer kb = SDLKeyboard.SDL_GetKeyboardState();
            if (kb != null && !kb.isReadOnly() && scancode >= 0 && scancode < kb.capacity()) {
                prevSdl = kb.get(scancode);
                if (prevSdl == 0) {
                    kb.put(scancode, (byte) 1);
                    sdlChanged = true;
                }
            }
        } catch (Throwable ignored) {
            // Fall back to KeyMapping.set + clickCount reflection when SDL state buffer is unavailable.
        }
        try {
            KeyMapping.set(modKey, true);
            return new ModifierLease(modKey, scancode, sdlChanged, prevSdl);
        } catch (Throwable t) {
            if (sdlChanged) {
                restoreSdlKeyState(scancode, prevSdl);
            }
            throw t;
        }
    }

    private void releaseModifierLease(ModifierLease lease) {
        if (lease == null || !lease.active()) {
            return;
        }
        try {
            if (lease.sdlChanged() && !isAnyHeldUsingScancode(lease.scancode())) {
                restoreSdlKeyState(lease.scancode(), lease.previousSdlState());
            }
        } finally {
            releaseModifierKeyIfUnused(lease.modifierKey());
        }
    }

    private void releaseModifierKeyIfUnused(InputConstants.Key modKey) {
        if (modKey == null || modKey == InputConstants.UNKNOWN) {
            return;
        }
        if (!isAnyHeldUsingKey(modKey)) {
            KeyMapping.set(modKey, false);
        }
    }

    private boolean isAnyHeldUsingKey(InputConstants.Key modKey) {
        for (HeldKeybind hk : heldKeybinds.values()) {
            if (modKey.equals(hk.modifierLease.modifierKey())) {
                return true;
            }
        }
        return false;
    }

    private boolean isAnyHeldUsingScancode(int scancode) {
        for (HeldKeybind hk : heldKeybinds.values()) {
            if (hk.modifierLease.sdlChanged() && hk.modifierLease.scancode() == scancode) {
                return true;
            }
        }
        return false;
    }

    private static void restoreSdlKeyState(int scancode, byte previousValue) {
        try {
            ByteBuffer kb = SDLKeyboard.SDL_GetKeyboardState();
            if (kb != null && !kb.isReadOnly() && scancode >= 0 && scancode < kb.capacity()) {
                kb.put(scancode, previousValue);
            }
        } catch (Throwable ignored) {
            // Best-effort restore inside finally.
        }
    }

    private static void releaseKeyMapping(KeyMapping km) {
        km.setDown(false);
        InputConstants.Key key = km.getKey();
        if (key != null && key != InputConstants.UNKNOWN) {
            KeyMapping.set(key, false);
        }
    }

    // -------------------------------------------------------------------------
    // Widget Discovery & Targeting
    // -------------------------------------------------------------------------

    private static ResolvedPoint resolvePoint(Minecraft mc, Screen screen, JsonObject params, boolean preferEditBox) {
        if (hasNumber(params, "x") && hasNumber(params, "y")) {
            return new ResolvedPoint(
                    JsonUtil.getDouble(params, "x", 0.0),
                    JsonUtil.getDouble(params, "y", 0.0),
                    null,
                    null);
        }

        List<WidgetEntry> widgets = collectWidgets(screen);
        Integer widgetIndex = hasInt(params, "widgetIndex") ? JsonUtil.getInt(params, "widgetIndex", -1) : null;
        String text = JsonUtil.getString(params, "text", "");
        String classContains = JsonUtil.getString(params, "classContains", "");

        if (widgetIndex == null && text.isEmpty() && classContains.isEmpty()) {
            return new ResolvedPoint(0.0, 0.0, null,
                    "Specify (x,y), widgetIndex, text, or classContains");
        }

        WidgetEntry match = findWidget(widgets, widgetIndex, text, classContains, preferEditBox);
        if (match == null) {
            return new ResolvedPoint(0.0, 0.0, null,
                    "No widget matched (widgetIndex=" + widgetIndex + ", text=" + text + ", classContains=" + classContains + ")");
        }
        return new ResolvedPoint(match.centerX(), match.centerY(), match, null);
    }

    private static List<WidgetEntry> collectWidgets(Screen screen) {
        List<WidgetEntry> out = new ArrayList<>();
        IdentityHashMap<Object, Boolean> visited = new IdentityHashMap<>();
        walkListeners(screen.children(), visited, out, 0);
        for (Renderable r : screen.renderables) {
            if (r != null && !visited.containsKey(r)) {
                visited.put(r, Boolean.TRUE);
                WidgetEntry entry = extractWidgetEntry(out.size(), r);
                if (entry != null) {
                    out.add(entry);
                }
            }
        }
        return out;
    }

    private static void walkListeners(
            List<? extends GuiEventListener> listeners,
            IdentityHashMap<Object, Boolean> visited,
            List<WidgetEntry> out,
            int depth) {
        if (listeners == null || depth > MAX_WIDGET_WALK_DEPTH) {
            return;
        }
        for (GuiEventListener child : listeners) {
            if (child == null || visited.containsKey(child)) {
                continue;
            }
            visited.put(child, Boolean.TRUE);
            WidgetEntry entry = extractWidgetEntry(out.size(), child);
            if (entry != null) {
                out.add(entry);
            }
            if (child instanceof ContainerEventHandler container) {
                walkListeners(container.children(), visited, out, depth + 1);
            }
        }
    }

    private static WidgetEntry extractWidgetEntry(int index, Object obj) {
        if (obj instanceof AbstractWidget aw) {
            String msg = aw.getMessage() != null ? aw.getMessage().getString() : "";
            String val = obj instanceof EditBox eb ? safeString(eb.getValue()) : "";
            return new WidgetEntry(index, obj, aw.getX(), aw.getY(), aw.getWidth(), aw.getHeight(),
                    msg, val, aw.isVisible(), aw.isActive(), aw.isFocused());
        }
        if (obj instanceof GuiEventListener gel) {
            ScreenRectangle rect = gel.getRectangle();
            int x = rect != null && rect.position() != null ? rect.left() : 0;
            int y = rect != null && rect.position() != null ? rect.top() : 0;
            int w = rect != null ? rect.width() : 0;
            int h = rect != null ? rect.height() : 0;
            String msg = readReflectString(obj, "getMessage", "message", "text", "label");
            if (w <= 0 || h <= 0) {
                x = readReflectInt(obj, x, "getX", "x", "left");
                y = readReflectInt(obj, y, "getY", "y", "top");
                w = readReflectInt(obj, w, "getWidth", "width", "w");
                h = readReflectInt(obj, h, "getHeight", "height", "h");
            }
            return new WidgetEntry(index, obj, x, y, w, h, msg, "", true, true, gel.isFocused());
        }
        return null;
    }

    private static WidgetEntry findWidget(
            List<WidgetEntry> widgets,
            Integer widgetIndex,
            String text,
            String classContains,
            boolean preferEditBox) {
        if (widgetIndex != null) {
            int idx = widgetIndex;
            return (idx >= 0 && idx < widgets.size()) ? widgets.get(idx) : null;
        }

        String textNeedle = text != null ? text.trim().toLowerCase(Locale.ROOT) : "";
        String classNeedle = classContains != null ? classContains.trim().toLowerCase(Locale.ROOT) : "";

        WidgetEntry best = null;
        int bestScore = Integer.MIN_VALUE;
        for (WidgetEntry w : widgets) {
            String fullClass = w.instance.getClass().getName().toLowerCase(Locale.ROOT);
            if (!classNeedle.isEmpty() && !fullClass.contains(classNeedle)) {
                continue;
            }
            String label = w.text.toLowerCase(Locale.ROOT);
            String val = w.value.toLowerCase(Locale.ROOT);
            if (!textNeedle.isEmpty() && !label.contains(textNeedle) && !val.contains(textNeedle)) {
                continue;
            }
            int score = 0;
            if (preferEditBox && w.instance instanceof EditBox) {
                score += 100;
            }
            if (w.visible) {
                score += 20;
            }
            if (w.active) {
                score += 10;
            }
            if (!textNeedle.isEmpty() && (label.equals(textNeedle) || val.equals(textNeedle))) {
                score += 50;
            }
            if (w.width > 0 && w.height > 0) {
                score += 5;
            }
            if (score > bestScore) {
                bestScore = score;
                best = w;
            }
        }
        return best;
    }

    private static void focusWidget(Minecraft mc, Screen screen, WidgetEntry target) {
        if (target.width > 0 && target.height > 0) {
            updateCursorPosition(mc, target.centerX(), target.centerY());
            MouseButtonEvent clickEv = new MouseButtonEvent(
                    target.centerX(), target.centerY(), new MouseButtonInfo(InputConstants.MOUSE_BUTTON_LEFT, 0));
            dispatchMouseClick(screen, clickEv, false);
            if (activeScreen(mc) == screen) {
                dispatchMouseRelease(screen, clickEv);
            }
        }
        if (target.instance instanceof GuiEventListener gel) {
            focusGuiListener(screen, gel);
        }
    }

    private static void focusGuiListener(Screen screen, GuiEventListener listener) {
        GuiEventListener prev = screen.getFocused();
        if (prev != null && prev != listener) {
            prev.setFocused(false);
        }
        screen.setFocused(listener);
        listener.setFocused(true);
    }

    private static EditBox resolveEditBox(Screen screen, List<WidgetEntry> widgets, WidgetEntry target) {
        if (target != null && target.instance instanceof EditBox eb) {
            return eb;
        }
        GuiEventListener focused = screen.getFocused();
        if (focused instanceof EditBox eb) {
            return eb;
        }
        EditBox nestedFocused = findFocusedEditBox(focused, 0);
        if (nestedFocused != null) {
            return nestedFocused;
        }
        for (WidgetEntry w : widgets) {
            if (w.instance instanceof EditBox eb && w.focused && w.visible) {
                return eb;
            }
        }
        for (WidgetEntry w : widgets) {
            if (w.instance instanceof EditBox eb && w.visible && w.active) {
                return eb;
            }
        }
        return null;
    }

    private static EditBox findFocusedEditBox(GuiEventListener listener, int depth) {
        if (listener == null || depth > MAX_WIDGET_WALK_DEPTH) {
            return null;
        }
        if (listener instanceof EditBox eb) {
            return eb;
        }
        if (listener instanceof ContainerEventHandler ceh) {
            return findFocusedEditBox(ceh.getFocused(), depth + 1);
        }
        return null;
    }

    private static WidgetEntry findJeiOrSearchEditBox(List<WidgetEntry> widgets) {
        WidgetEntry best = null;
        int bestScore = Integer.MIN_VALUE;
        for (WidgetEntry w : widgets) {
            if (!(w.instance instanceof EditBox)) {
                continue;
            }
            String cls = w.instance.getClass().getName().toLowerCase(Locale.ROOT);
            int score = 0;
            if (cls.contains("jei")) {
                score += 200;
            } else if (cls.contains("emi") || cls.contains("rei")) {
                score += 150;
            }
            if (cls.contains("filter") || cls.contains("search")) {
                score += 80;
            }
            if (w.visible) {
                score += 20;
            }
            if (w.active) {
                score += 10;
            }
            if (score > bestScore && score >= 80) {
                bestScore = score;
                best = w;
            }
        }
        return best;
    }

    // -------------------------------------------------------------------------
    // Soft Reflection for JEI & MouseHandler cursor coordinates
    // -------------------------------------------------------------------------

    private static final String[] JEI_RUNTIME_OWNERS = {
            "mezz.jei.common.Internal",
            "mezz.jei.library.runtime.JeiRuntime"
    };
    private static final String[] JEI_RUNTIME_GETTERS = {
            "getOptionalJeiRuntime", "getJeiRuntime", "getInstance"
    };
    private static final Map<String, Optional<MethodHandle>> JEI_RUNTIME_GETTER_CACHE = new ConcurrentHashMap<>();
    private static final ClassValue<ConcurrentHashMap<String, Optional<MethodHandle>>> NO_ARG_METHOD_CACHE =
            new ClassValue<>() {
                @Override
                protected ConcurrentHashMap<String, Optional<MethodHandle>> computeValue(Class<?> type) {
                    return new ConcurrentHashMap<>(8);
                }
            };
    private static final ClassValue<ConcurrentHashMap<String, Optional<MethodHandle>>> FIELD_GETTER_CACHE =
            new ClassValue<>() {
                @Override
                protected ConcurrentHashMap<String, Optional<MethodHandle>> computeValue(Class<?> type) {
                    return new ConcurrentHashMap<>(8);
                }
            };
    private static final ClassValue<ConcurrentHashMap<String, Optional<MethodHandle>>> STRING_ARG_METHOD_CACHE =
            new ClassValue<>() {
                @Override
                protected ConcurrentHashMap<String, Optional<MethodHandle>> computeValue(Class<?> type) {
                    return new ConcurrentHashMap<>(4);
                }
            };

    private static MethodHandle cachedNoArgHandle(Class<?> cls, String methodName) {
        return NO_ARG_METHOD_CACHE.get(cls).computeIfAbsent(methodName, name -> {
            try {
                Method m = cls.getMethod(name);
                return Optional.of(MethodHandles.publicLookup().unreflect(m));
            } catch (Throwable ignored) {
                return Optional.empty();
            }
        }).orElse(null);
    }

    private static MethodHandle cachedOneArgHandle(Class<?> cls, String methodName, Class<?> argType) {
        if (argType == String.class) {
            return STRING_ARG_METHOD_CACHE.get(cls).computeIfAbsent(methodName, name -> {
                try {
                    Method m = cls.getMethod(name, String.class);
                    return Optional.of(MethodHandles.publicLookup().unreflect(m));
                } catch (Throwable ignored) {
                    return Optional.empty();
                }
            }).orElse(null);
        }
        String key = methodName + "(" + argType.getName() + ")";
        return STRING_ARG_METHOD_CACHE.get(cls).computeIfAbsent(key, k -> {
            try {
                Method m = cls.getMethod(methodName, argType);
                return Optional.of(MethodHandles.publicLookup().unreflect(m));
            } catch (Throwable ignored) {
                return Optional.empty();
            }
        }).orElse(null);
    }

    private static MethodHandle cachedFieldGetterHandle(Class<?> cls, String fieldName) {
        return FIELD_GETTER_CACHE.get(cls).computeIfAbsent(fieldName, name -> {
            try {
                Field f = findField(cls, name);
                if (f == null) {
                    return Optional.empty();
                }
                f.setAccessible(true);
                return Optional.of(MethodHandles.lookup().unreflectGetter(f));
            } catch (Throwable ignored) {
                return Optional.empty();
            }
        }).orElse(null);
    }

    private static Optional<MethodHandle> resolveJeiRuntimeGetter(String ownerName) {
        return JEI_RUNTIME_GETTER_CACHE.computeIfAbsent(ownerName, name -> {
            try {
                Class<?> cls = Class.forName(name);
                MethodHandles.Lookup lookup = MethodHandles.publicLookup();
                for (String getter : JEI_RUNTIME_GETTERS) {
                    try {
                        Method m = cls.getMethod(getter);
                        if (!Modifier.isStatic(m.getModifiers()) || m.getParameterCount() != 0) {
                            continue;
                        }
                        return Optional.of(lookup.unreflect(m));
                    } catch (NoSuchMethodException ignored) {
                    }
                }
            } catch (Throwable ignored) {
            }
            return Optional.empty();
        });
    }

    private static JeiRuntimeProbe probeJeiRuntime() {
        String lastReason = null;
        for (String ownerName : JEI_RUNTIME_OWNERS) {
            Optional<MethodHandle> getterOpt = resolveJeiRuntimeGetter(ownerName);
            if (getterOpt.isEmpty()) {
                continue;
            }
            try {
                Object raw = getterOpt.get().invoke();
                Object runtime = raw instanceof Optional<?> opt ? opt.orElse(null) : raw;
                if (runtime == null) {
                    continue;
                }
                return probeJeiOverlay(runtime);
            } catch (Throwable t) {
                Throwable cause = unwrapCause(t);
                lastReason = "JEI reflection failed (" + ownerName + "): "
                        + cause.getClass().getSimpleName() + ": " + cause.getMessage();
            }
        }
        return new JeiRuntimeProbe(null, null, lastReason);
    }

    private static JeiRuntimeProbe probeJeiOverlay(Object runtime) {
        try {
            MethodHandle getOverlay = cachedNoArgHandle(runtime.getClass(), "getIngredientListOverlay");
            if (getOverlay == null) {
                return new JeiRuntimeProbe(runtime, null, null);
            }
            Object overlay = getOverlay.invoke(runtime);
            if (overlay == null) {
                return new JeiRuntimeProbe(runtime, Boolean.FALSE, null);
            }
            MethodHandle isDisplayed = cachedNoArgHandle(overlay.getClass(), "isListDisplayed");
            if (isDisplayed == null) {
                return new JeiRuntimeProbe(runtime, null, null);
            }
            Object displayed = isDisplayed.invoke(overlay);
            if (displayed instanceof Boolean b) {
                return new JeiRuntimeProbe(runtime, b, null);
            }
            return new JeiRuntimeProbe(runtime, null, null);
        } catch (Throwable t) {
            Throwable cause = unwrapCause(t);
            return new JeiRuntimeProbe(
                    runtime,
                    null,
                    "JEI overlay probe failed: " + cause.getClass().getSimpleName() + ": " + cause.getMessage());
        }
    }

    private static JeiReflectResult applyJeiFilter(Object runtime, String query) {
        try {
            MethodHandle getFilter = cachedNoArgHandle(runtime.getClass(), "getIngredientFilter");
            if (getFilter == null) {
                return new JeiReflectResult(false, "", "JEI getIngredientFilter() missing");
            }
            Object filter = getFilter.invoke(runtime);
            if (filter == null) {
                return new JeiReflectResult(false, "", "JEI getIngredientFilter() returned null");
            }
            String prev = "";
            String readWarning = null;
            MethodHandle getText = cachedNoArgHandle(filter.getClass(), "getFilterText");
            if (getText != null) {
                try {
                    Object val = getText.invoke(filter);
                    prev = val != null ? val.toString() : "";
                } catch (Throwable t) {
                    Throwable cause = unwrapCause(t);
                    readWarning = "JEI getFilterText failed: "
                            + cause.getClass().getSimpleName() + ": " + cause.getMessage();
                }
            }
            MethodHandle setText = cachedOneArgHandle(filter.getClass(), "setFilterText", String.class);
            if (setText == null) {
                return new JeiReflectResult(false, "", "JEI setFilterText(String) missing");
            }
            setText.invoke(filter, query);
            return new JeiReflectResult(true, prev, readWarning);
        } catch (Throwable t) {
            Throwable cause = unwrapCause(t);
            return new JeiReflectResult(
                    false,
                    "",
                    "JEI reflection failed: " + cause.getClass().getSimpleName() + ": " + cause.getMessage());
        }
    }

    private static Throwable unwrapCause(Throwable t) {
        if (t instanceof InvocationTargetException ite && ite.getCause() != null) {
            return ite.getCause();
        }
        return t;
    }

    // -------------------------------------------------------------------------
    // Keybind Lookup & Serialization
    // -------------------------------------------------------------------------

    private static KeyMapping findKeyMapping(KeyMapping[] mappings, String query) {
        if (mappings == null || query == null || query.isBlank()) {
            return null;
        }
        String qLower = query.trim().toLowerCase(Locale.ROOT);
        KeyMapping ciExact = null;
        KeyMapping subMatch = null;
        for (KeyMapping km : mappings) {
            if (km == null) {
                continue;
            }
            String name = safeString(km.getName());
            if (name.equals(query)) {
                return km;
            }
            String nameLower = name.toLowerCase(Locale.ROOT);
            if (ciExact == null && nameLower.equals(qLower)) {
                ciExact = km;
            }
            if (subMatch == null && nameLower.contains(qLower)) {
                subMatch = km;
            }
        }
        return ciExact != null ? ciExact : subMatch;
    }

    private static JsonObject serializeSlot(Slot slot) {
        JsonObject o = new JsonObject();
        o.addProperty("index", slot.index);
        o.addProperty("x", slot.x);
        o.addProperty("y", slot.y);
        o.addProperty("active", slot.isActive());
        o.add("item", serializeItemStack(slot.getItem()));
        return o;
    }

    private static JsonObject serializeItemStack(ItemStack stack) {
        JsonObject o = new JsonObject();
        if (stack == null || stack.isEmpty()) {
            o.addProperty("empty", true);
            o.addProperty("id", "minecraft:air");
            o.addProperty("count", 0);
            return o;
        }
        Identifier id = BuiltInRegistries.ITEM.getKey(stack.getItem());
        Component hover = stack.getHoverName();
        o.addProperty("empty", false);
        o.addProperty("id", id != null ? id.toString() : "minecraft:air");
        o.addProperty("count", stack.getCount());
        o.addProperty("displayName", hover != null ? hover.getString() : "");
        return o;
    }

    private CompletableFuture<JsonObject> scheduleTickWait(int ticks, java.util.function.Function<Minecraft, JsonObject> callback) {
        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        if (!tickRegistered.get()) {
            registerTickListener();
        }
        pendingWaits.add(new PendingTickWait(Math.max(1, ticks), future, callback));
        return future;
    }

    // -------------------------------------------------------------------------
    // Pure Static Parsing & Normalization Helpers (testable without MC runtime)
    // -------------------------------------------------------------------------

    /**
     * Returns true when {@code ui.jei_search} should open the player inventory screen first.
     */
    public static boolean shouldOpenInventoryForJeiSearch(
            boolean openInventoryRequested,
            boolean hasActiveScreen,
            boolean hasPlayerAndGui) {
        return openInventoryRequested && !hasActiveScreen && hasPlayerAndGui;
    }

    /**
     * Reads and clamps the optional {@code waitTicks} retry budget for {@code ui.jei_search}.
     */
    public static int clampJeiWaitTicks(JsonObject params, int defaultTicks) {
        int fallback = Math.max(0, Math.min(MAX_WAIT_TICKS, defaultTicks));
        int requested = JsonUtil.getInt(params, "waitTicks", fallback);
        return Math.max(0, Math.min(MAX_WAIT_TICKS, requested));
    }

    /**
     * Returns true when {@code ui.jei_search} should wait another client tick for JEI overlay readiness
     * before applying the filter or falling back to a search EditBox.
     */
    public static boolean shouldWaitForJeiOverlay(
            boolean openInventoryRequested,
            boolean hasActiveScreen,
            boolean runtimeReady,
            Boolean overlayDisplayed,
            boolean hasSearchWidget,
            int remainingTicks,
            boolean onMainThread) {
        if (onMainThread || remainingTicks <= 0 || !hasActiveScreen) {
            return false;
        }
        if (runtimeReady) {
            return Boolean.FALSE.equals(overlayDisplayed) && !hasSearchWidget;
        }
        return !hasSearchWidget;
    }

    /**
     * Builds a normalized success payload for {@code ui.jei_search} reflecting actual screen/overlay state.
     */
    public static JsonObject buildJeiSearchResult(
            String method,
            String query,
            String previousFilter,
            boolean opened,
            boolean openedInventory,
            String screenClass,
            Boolean overlayDisplayed,
            String reflectionWarning,
            int waitedTicks) {
        JsonObject out = JsonUtil.ok();
        out.addProperty("method", method != null ? method : "");
        out.addProperty("query", query != null ? query : "");
        out.addProperty("previousFilter", previousFilter != null ? previousFilter : "");
        out.addProperty("opened", opened);
        out.addProperty("openedInventory", openedInventory);
        out.addProperty("screenClass", screenClass != null ? screenClass : "");
        out.addProperty("waitedTicks", Math.max(0, waitedTicks));
        if (overlayDisplayed != null) {
            out.addProperty("overlayDisplayed", overlayDisplayed);
        }
        if (reflectionWarning != null && !reflectionWarning.isBlank()) {
            out.addProperty("reflectionWarning", reflectionWarning);
        }
        return out;
    }

    /**
     * Builds a normalized {@code JEI_UNAVAILABLE} error payload for {@code ui.jei_search}.
     */
    public static JsonObject buildJeiSearchError(
            String reason,
            String query,
            boolean opened,
            boolean openedInventory,
            String screenClass,
            Boolean overlayDisplayed,
            int waitedTicks) {
        JsonObject err = JsonUtil.err("JEI_UNAVAILABLE", reason);
        err.addProperty("query", query != null ? query : "");
        err.addProperty("opened", opened);
        err.addProperty("openedInventory", openedInventory);
        err.addProperty("screenClass", screenClass != null ? screenClass : "");
        err.addProperty("waitedTicks", Math.max(0, waitedTicks));
        if (overlayDisplayed != null) {
            err.addProperty("overlayDisplayed", overlayDisplayed);
        }
        return err;
    }

    /**
     * Resolves mouse button parameter into MC 26.4 SDL3 button ID
     * ({@code MOUSE_BUTTON_LEFT=1}, {@code MOUSE_BUTTON_MIDDLE=2}, {@code MOUSE_BUTTON_RIGHT=3}).
     *
     * <p>In default {@code "logical"} scheme, {@code 0}=left, {@code 1}=right, {@code 2}=middle.
     * In {@code "sdl"} scheme, {@code 1}=left, {@code 2}=middle, {@code 3}=right directly.
     */
    public static int resolveMouseButton(int buttonValue, String buttonName, String scheme) {
        if (buttonName != null) {
            int start = 0;
            int end = buttonName.length();
            while (start < end && buttonName.charAt(start) <= ' ') {
                start++;
            }
            while (end > start && buttonName.charAt(end - 1) <= ' ') {
                end--;
            }
            int len = end - start;
            if (len > 0) {
                if (equalsAsciiLower(buttonName, start, end, "left")
                        || equalsAsciiLower(buttonName, start, end, "lmb")
                        || equalsAsciiLower(buttonName, start, end, "primary")) {
                    return InputConstants.MOUSE_BUTTON_LEFT;
                }
                if (equalsAsciiLower(buttonName, start, end, "right")
                        || equalsAsciiLower(buttonName, start, end, "rmb")
                        || equalsAsciiLower(buttonName, start, end, "secondary")) {
                    return InputConstants.MOUSE_BUTTON_RIGHT;
                }
                if (equalsAsciiLower(buttonName, start, end, "middle")
                        || equalsAsciiLower(buttonName, start, end, "mmb")) {
                    return InputConstants.MOUSE_BUTTON_MIDDLE;
                }
                if (equalsAsciiLower(buttonName, start, end, "mouse4")
                        || equalsAsciiLower(buttonName, start, end, "x1")
                        || equalsAsciiLower(buttonName, start, end, "back")) {
                    return InputConstants.MOUSE_BUTTON_4;
                }
                if (equalsAsciiLower(buttonName, start, end, "mouse5")
                        || equalsAsciiLower(buttonName, start, end, "x2")
                        || equalsAsciiLower(buttonName, start, end, "forward")) {
                    return InputConstants.MOUSE_BUTTON_5;
                }
                return InputConstants.MOUSE_BUTTON_LEFT;
            }
        }
        if ("sdl".equalsIgnoreCase(scheme)) {
            return (buttonValue >= 1 && buttonValue <= 8) ? buttonValue : InputConstants.MOUSE_BUTTON_LEFT;
        }
        return switch (buttonValue) {
            case 0 -> InputConstants.MOUSE_BUTTON_LEFT;
            case 1 -> InputConstants.MOUSE_BUTTON_RIGHT;
            case 2 -> InputConstants.MOUSE_BUTTON_MIDDLE;
            case 3 -> InputConstants.MOUSE_BUTTON_RIGHT;
            case 4 -> InputConstants.MOUSE_BUTTON_4;
            case 5 -> InputConstants.MOUSE_BUTTON_5;
            default -> InputConstants.MOUSE_BUTTON_LEFT;
        };
    }

    private static int resolveMouseButtonFromParams(JsonObject params) {
        String scheme = JsonUtil.getString(params, "buttonScheme", "logical");
        if (params != null && params.has("button") && !params.get("button").isJsonNull()) {
            JsonElement el = params.get("button");
            if (el.isJsonPrimitive()) {
                JsonPrimitive p = el.getAsJsonPrimitive();
                if (p.isString()) {
                    return resolveMouseButton(0, p.getAsString(), scheme);
                }
                if (p.isNumber()) {
                    return resolveMouseButton(p.getAsInt(), null, scheme);
                }
            }
        }
        return InputConstants.MOUSE_BUTTON_LEFT;
    }

    private static int sdlToLogicalButton(int sdlButton) {
        return switch (sdlButton) {
            case InputConstants.MOUSE_BUTTON_LEFT -> 0;
            case InputConstants.MOUSE_BUTTON_RIGHT -> 1;
            case InputConstants.MOUSE_BUTTON_MIDDLE -> 2;
            default -> sdlButton;
        };
    }

    /**
     * Parses a modifier string (e.g. {@code "ALT"}, {@code "ctrl"}, {@code "SHIFT"}, {@code "NONE"})
     * into a NeoForge {@link KeyModifier}. Returns {@code fallback} (or {@link KeyModifier#NONE}) when
     * {@code raw} is null/blank, or {@code null} when {@code raw} is unrecognized.
     */
    public static KeyModifier parseKeyModifier(String raw, KeyModifier fallback) {
        if (raw == null) {
            return fallback != null ? fallback : KeyModifier.NONE;
        }
        int start = 0;
        int end = raw.length();
        while (start < end && raw.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && raw.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start == end) {
            return fallback != null ? fallback : KeyModifier.NONE;
        }
        if (equalsNormalizedMod(raw, start, end, "none")
                || equalsNormalizedMod(raw, start, end, "no")
                || equalsNormalizedMod(raw, start, end, "false")
                || equalsNormalizedMod(raw, start, end, "unmodified")) {
            return KeyModifier.NONE;
        }
        if (equalsNormalizedMod(raw, start, end, "alt")
                || equalsNormalizedMod(raw, start, end, "lalt")
                || equalsNormalizedMod(raw, start, end, "ralt")
                || equalsNormalizedMod(raw, start, end, "left_alt")
                || equalsNormalizedMod(raw, start, end, "right_alt")
                || equalsNormalizedMod(raw, start, end, "option")) {
            return KeyModifier.ALT;
        }
        if (equalsNormalizedMod(raw, start, end, "ctrl")
                || equalsNormalizedMod(raw, start, end, "control")
                || equalsNormalizedMod(raw, start, end, "lctrl")
                || equalsNormalizedMod(raw, start, end, "rctrl")
                || equalsNormalizedMod(raw, start, end, "left_control")
                || equalsNormalizedMod(raw, start, end, "right_control")) {
            return KeyModifier.CONTROL;
        }
        if (equalsNormalizedMod(raw, start, end, "control_or_command")
                || equalsNormalizedMod(raw, start, end, "ctrl_or_cmd")
                || equalsNormalizedMod(raw, start, end, "command")
                || equalsNormalizedMod(raw, start, end, "cmd")
                || equalsNormalizedMod(raw, start, end, "meta")
                || equalsNormalizedMod(raw, start, end, "super")) {
            return KeyModifier.CONTROL_OR_COMMAND;
        }
        if (equalsNormalizedMod(raw, start, end, "shift")
                || equalsNormalizedMod(raw, start, end, "lshift")
                || equalsNormalizedMod(raw, start, end, "rshift")
                || equalsNormalizedMod(raw, start, end, "left_shift")
                || equalsNormalizedMod(raw, start, end, "right_shift")) {
            return KeyModifier.SHIFT;
        }
        return null;
    }

    /**
     * Resolves the effective NeoForge {@link KeyModifier} for {@code ui.press_keybind}, checking
     * explicit {@code modifier} / {@code keyModifier} params and falling back to the mapping's own
     * {@link KeyMapping#getKeyModifier()}. Returns {@code null} if an explicit value is invalid.
     */
    public static KeyModifier resolveKeyModifier(JsonObject params, KeyModifier mappingModifier) {
        KeyModifier fallback = mappingModifier != null ? mappingModifier : KeyModifier.NONE;
        if (params == null) {
            return fallback;
        }
        String raw = firstNonBlank(
                JsonUtil.getString(params, "modifier", ""),
                JsonUtil.getString(params, "keyModifier", ""));
        return parseKeyModifier(raw, fallback);
    }

    /** Returns the platform modifier {@link InputConstants.Key} codes for a NeoForge {@link KeyModifier}. */
    public static InputConstants.Key[] modifierKeysFor(KeyModifier modifier) {
        if (modifier == null || modifier == KeyModifier.NONE) {
            return EMPTY_INPUT_KEYS;
        }
        InputConstants.Key[] codes = modifier.codes();
        return codes != null && codes.length > 0 ? codes.clone() : EMPTY_INPUT_KEYS;
    }

    /** Returns the primary (left-hand) modifier key for a NeoForge {@link KeyModifier}, or {@code null} for {@code NONE} (0 B). */
    public static InputConstants.Key primaryModifierKeyFor(KeyModifier modifier) {
        if (modifier == null || modifier == KeyModifier.NONE) {
            return null;
        }
        InputConstants.Key[] codes = modifier.codes();
        return codes != null && codes.length > 0 ? codes[0] : null;
    }

    /**
     * Returns true when {@code ui.press_keybind} should also dispatch NeoForge
     * {@link ClientHooks#onKeyInput(KeyEvent, int)} (mirroring {@code KeyboardHandler.keyPress}).
     */
    public static boolean shouldDispatchKeyInputEvent(InputConstants.Type keyType, boolean noActiveScreen) {
        return noActiveScreen && keyType == InputConstants.Type.KEYBOARD;
    }

    /**
     * Builds the MC 26.4 SDL3 {@link KeyEvent} passed to {@link ClientHooks#onKeyInput(KeyEvent, int)}
     * for a keyboard {@link KeyMapping} press/release.
     */
    public static KeyEvent buildKeyEventForInputKey(int scancode, KeyModifier modifier) {
        return new KeyEvent(scancode, scancodeToSdlKeycode(scancode), modifierMaskFor(modifier), false);
    }

    /** Returns the SDL3 modifier bitmask matching a NeoForge {@link KeyModifier}. */
    public static int modifierMaskFor(KeyModifier modifier) {
        if (modifier == null || modifier == KeyModifier.NONE) {
            return 0;
        }
        return switch (modifier) {
            case ALT -> InputConstants.MOD_ALT;
            case CONTROL -> InputConstants.MOD_CONTROL;
            case SHIFT -> InputConstants.MOD_SHIFT;
            case CONTROL_OR_COMMAND -> {
                InputConstants.Key primary = primaryModifierKeyFor(modifier);
                int val = primary != null ? primary.getValue() : InputConstants.KEY_LCONTROL;
                yield (val == InputConstants.KEY_LGUI || val == InputConstants.KEY_RGUI)
                        ? InputConstants.MOD_SUPER
                        : InputConstants.MOD_CONTROL;
            }
            case NONE -> 0;
        };
    }

    private static String firstNonBlank(String first, String second) {
        if (first != null && !first.isBlank()) {
            return first;
        }
        return second != null ? second : "";
    }

    /** Parses modifier booleans ({@code shift}, {@code ctrl}, {@code alt}, {@code super}) into MC 26.4 SDL3 flags. */
    public static int parseModifiers(JsonObject params, int baseModifiers) {
        int mods = baseModifiers;
        if (params == null) {
            return mods;
        }
        if (hasInt(params, "modifiers")) {
            mods |= JsonUtil.getInt(params, "modifiers", 0);
        }
        if (JsonUtil.getBool(params, "shift", false)) {
            mods |= InputConstants.MOD_SHIFT;
        }
        if (JsonUtil.getBool(params, "ctrl", false) || JsonUtil.getBool(params, "control", false)) {
            mods |= InputConstants.MOD_CONTROL;
        }
        if (JsonUtil.getBool(params, "alt", false)) {
            mods |= InputConstants.MOD_ALT;
        }
        if (JsonUtil.getBool(params, "super", false) || JsonUtil.getBool(params, "meta", false)) {
            mods |= InputConstants.MOD_SUPER;
        }
        return mods;
    }

    /**
     * Returns a cached immutable {@link SlotActionSpec} for standard MC 26.4 container inputs
     * with {@code 0 B} allocation (falling back to a fresh record only for exotic button codes).
     */
    public static SlotActionSpec cachedSlotAction(ContainerInput input, int button) {
        if (input == null) {
            return null;
        }
        return switch (input) {
            case PICKUP -> button == 0 ? SPEC_PICKUP_LEFT : (button == 1 ? SPEC_PICKUP_RIGHT : new SlotActionSpec(input, button));
            case QUICK_MOVE -> button == 0 ? SPEC_QUICK_MOVE_LEFT : (button == 1 ? SPEC_QUICK_MOVE_RIGHT : new SlotActionSpec(input, button));
            case SWAP -> (button >= 0 && button < SPEC_SWAP_HOTBAR.length)
                    ? SPEC_SWAP_HOTBAR[button]
                    : (button == 40 ? SPEC_SWAP_OFFHAND : new SlotActionSpec(input, button));
            case CLONE -> button == 2 ? SPEC_CLONE_MIDDLE : new SlotActionSpec(input, button);
            case THROW -> button == 0 ? SPEC_THROW_ONE : (button == 1 ? SPEC_THROW_STACK : new SlotActionSpec(input, button));
            case QUICK_CRAFT -> (button >= 0 && button < SPEC_QUICK_CRAFT.length)
                    ? SPEC_QUICK_CRAFT[button]
                    : new SlotActionSpec(input, button);
            case PICKUP_ALL -> button == 0 ? SPEC_PICKUP_ALL : new SlotActionSpec(input, button);
        };
    }

    /**
     * Parses a container slot action name into MC 26.4 {@link ContainerInput} + button number
     * using zero-allocation ASCII matching and cached {@link SlotActionSpec} singletons.
     */
    public static SlotActionSpec parseContainerInput(String action, int requestedButton) {
        if (action == null) {
            return cachedSlotAction(ContainerInput.PICKUP, requestedButton >= 0 ? requestedButton : 0);
        }
        int start = 0;
        int end = action.length();
        while (start < end && action.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && action.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start == end) {
            return null;
        }
        if (equalsAsciiLower(action, start, end, "pickup")
                || equalsAsciiLower(action, start, end, "left_click")
                || equalsAsciiLower(action, start, end, "left")
                || equalsAsciiLower(action, start, end, "click")) {
            return cachedSlotAction(ContainerInput.PICKUP, requestedButton >= 0 ? requestedButton : 0);
        }
        if (equalsAsciiLower(action, start, end, "right_click")
                || equalsAsciiLower(action, start, end, "right")
                || equalsAsciiLower(action, start, end, "half")) {
            return SPEC_PICKUP_RIGHT;
        }
        if (equalsAsciiLower(action, start, end, "quick_move")
                || equalsAsciiLower(action, start, end, "shift_click")
                || equalsAsciiLower(action, start, end, "shift_left")
                || equalsAsciiLower(action, start, end, "shift")) {
            return cachedSlotAction(ContainerInput.QUICK_MOVE, requestedButton >= 0 ? requestedButton : 0);
        }
        if (equalsAsciiLower(action, start, end, "shift_right")
                || equalsAsciiLower(action, start, end, "shift_right_click")) {
            return SPEC_QUICK_MOVE_RIGHT;
        }
        if (equalsAsciiLower(action, start, end, "swap")
                || equalsAsciiLower(action, start, end, "hotbar")) {
            return cachedSlotAction(ContainerInput.SWAP, requestedButton >= 0 ? requestedButton : 0);
        }
        if (equalsAsciiLower(action, start, end, "offhand")) {
            return SPEC_SWAP_OFFHAND;
        }
        if (equalsAsciiLower(action, start, end, "clone")
                || equalsAsciiLower(action, start, end, "middle")
                || equalsAsciiLower(action, start, end, "pick")) {
            return cachedSlotAction(ContainerInput.CLONE, requestedButton >= 0 ? requestedButton : 2);
        }
        if (equalsAsciiLower(action, start, end, "throw")
                || equalsAsciiLower(action, start, end, "drop")) {
            return cachedSlotAction(ContainerInput.THROW, requestedButton >= 0 ? requestedButton : 0);
        }
        if (equalsAsciiLower(action, start, end, "throw_stack")
                || equalsAsciiLower(action, start, end, "drop_stack")) {
            return SPEC_THROW_STACK;
        }
        if (equalsAsciiLower(action, start, end, "quick_craft")
                || equalsAsciiLower(action, start, end, "drag")) {
            return cachedSlotAction(ContainerInput.QUICK_CRAFT, requestedButton >= 0 ? requestedButton : 0);
        }
        if (equalsAsciiLower(action, start, end, "pickup_all")
                || equalsAsciiLower(action, start, end, "double_click")
                || equalsAsciiLower(action, start, end, "collect")) {
            return cachedSlotAction(ContainerInput.PICKUP_ALL, requestedButton >= 0 ? requestedButton : 0);
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // Zero-Alloc UI Slot Geometry, Lookup & Direct Interaction Helpers
    // -------------------------------------------------------------------------

    /** Returns true when {@code slotIndex} is valid for a menu of size {@code slotCount} (or outside-drop {@code -999}). */
    public static boolean isValidSlotIndex(int slotIndex, int slotCount) {
        return slotIndex == -999 || (slotIndex >= 0 && slotIndex < slotCount);
    }

    /** Exact MC 26.4 container slot hover hit test ({@code 16x16} slot with 1px hover border; 0 B). */
    public static boolean slotHitTest(int slotX, int slotY, int guiLeft, int guiTop, double mouseX, double mouseY) {
        double relX = mouseX - guiLeft;
        double relY = mouseY - guiTop;
        return relX >= (slotX - 1) && relX < (slotX + 17)
                && relY >= (slotY - 1) && relY < (slotY + 17);
    }

    /** GUI-space X center of a container slot (0 B). */
    public static double slotCenterX(int guiLeft, int slotX) {
        return guiLeft + slotX + 8.0;
    }

    /** GUI-space Y center of a container slot (0 B). */
    public static double slotCenterY(int guiTop, int slotY) {
        return guiTop + slotY + 8.0;
    }

    /** Finds the active slot index under GUI coordinates {@code (mouseX, mouseY)}, or {@code -1} (0 B). */
    public static int findSlotAtPoint(AbstractContainerMenu menu, int guiLeft, int guiTop, double mouseX, double mouseY) {
        if (menu == null || menu.slots == null) {
            return -1;
        }
        int n = menu.slots.size();
        for (int i = 0; i < n; i++) {
            Slot s = menu.slots.get(i);
            if (s != null && s.isActive() && slotHitTest(s.x, s.y, guiLeft, guiTop, mouseX, mouseY)) {
                return i;
            }
        }
        return -1;
    }

    /**
     * Zero-allocation scan for the first non-empty active slot holding {@code targetItem}
     * within {@code [startSlot, endSlotExclusive)}, returning {@code -1} if not found.
     */
    public static int findSlotByItem(
            AbstractContainerMenu menu, Item targetItem, int startSlot, int endSlotExclusive) {
        if (menu == null || menu.slots == null || targetItem == null) {
            return -1;
        }
        int size = menu.slots.size();
        int from = Math.max(0, startSlot);
        int to = Math.min(size, endSlotExclusive);
        for (int i = from; i < to; i++) {
            Slot s = menu.slots.get(i);
            if (s == null || !s.isActive()) {
                continue;
            }
            ItemStack st = s.getItem();
            if (!st.isEmpty() && st.getItem() == targetItem) {
                return i;
            }
        }
        return -1;
    }

    /**
     * Zero-allocation scan for the first non-empty active slot matching {@code targetItemId}
     * within {@code [startSlot, endSlotExclusive)}, returning {@code -1} if not found.
     */
    public static int findSlotByItemId(
            AbstractContainerMenu menu, String targetItemId, int startSlot, int endSlotExclusive) {
        if (menu == null || menu.slots == null || targetItemId == null || targetItemId.isBlank()) {
            return -1;
        }
        int size = menu.slots.size();
        int from = Math.max(0, startSlot);
        int to = Math.min(size, endSlotExclusive);
        if (from >= to) {
            return -1;
        }
        Item resolved = resolveItemForSlotQuery(targetItemId);
        if (resolved != null) {
            return findSlotByItem(menu, resolved, from, to);
        }
        for (int i = from; i < to; i++) {
            Slot s = menu.slots.get(i);
            if (s == null || !s.isActive()) {
                continue;
            }
            ItemStack st = s.getItem();
            if (!st.isEmpty() && slotStackMatches(st, null, targetItemId)) {
                return i;
            }
        }
        return -1;
    }

    /**
     * Zero-allocation scan for the first empty active slot within {@code [startSlot, endSlotExclusive)},
     * returning {@code -1} if none.
     */
    public static int findEmptySlot(AbstractContainerMenu menu, int startSlot, int endSlotExclusive) {
        if (menu == null || menu.slots == null) {
            return -1;
        }
        int size = menu.slots.size();
        int from = Math.max(0, startSlot);
        int to = Math.min(size, endSlotExclusive);
        for (int i = from; i < to; i++) {
            Slot s = menu.slots.get(i);
            if (s != null && s.isActive() && s.getItem().isEmpty()) {
                return i;
            }
        }
        return -1;
    }

    /**
     * Zero-allocation item counter across {@code [startSlot, endSlotExclusive)} for {@code targetItem}.
     */
    public static int countItemInSlots(
            AbstractContainerMenu menu, Item targetItem, int startSlot, int endSlotExclusive) {
        if (menu == null || menu.slots == null || targetItem == null) {
            return 0;
        }
        int size = menu.slots.size();
        int from = Math.max(0, startSlot);
        int to = Math.min(size, endSlotExclusive);
        int total = 0;
        for (int i = from; i < to; i++) {
            Slot s = menu.slots.get(i);
            if (s == null || !s.isActive()) {
                continue;
            }
            ItemStack st = s.getItem();
            if (!st.isEmpty() && st.getItem() == targetItem) {
                total += st.getCount();
            }
        }
        return total;
    }

    /**
     * Zero-allocation item counter across {@code [startSlot, endSlotExclusive)} for {@code targetItemId}.
     */
    public static int countItemInSlots(
            AbstractContainerMenu menu, String targetItemId, int startSlot, int endSlotExclusive) {
        if (menu == null || menu.slots == null || targetItemId == null || targetItemId.isBlank()) {
            return 0;
        }
        int size = menu.slots.size();
        int from = Math.max(0, startSlot);
        int to = Math.min(size, endSlotExclusive);
        if (from >= to) {
            return 0;
        }
        Item resolved = resolveItemForSlotQuery(targetItemId);
        if (resolved != null) {
            return countItemInSlots(menu, resolved, from, to);
        }
        int total = 0;
        for (int i = from; i < to; i++) {
            Slot s = menu.slots.get(i);
            if (s == null || !s.isActive()) {
                continue;
            }
            ItemStack st = s.getItem();
            if (!st.isEmpty() && slotStackMatches(st, null, targetItemId)) {
                total += st.getCount();
            }
        }
        return total;
    }

    /** Zero-alloc direct main-thread container click helper (no JSON envelope allocation). */
    public static boolean clickSlotDirect(Minecraft mc, int slotIndex, ContainerInput input, int button) {
        if (mc == null || mc.player == null || mc.gameMode == null || input == null) {
            return false;
        }
        AbstractContainerMenu menu = mc.player.containerMenu;
        if (menu == null || !isValidSlotIndex(slotIndex, menu.slots.size())) {
            return false;
        }
        mc.gameMode.handleContainerInput(menu.containerId, slotIndex, button, input, mc.player);
        return true;
    }

    /** Zero-alloc direct shift-click ({@link ContainerInput#QUICK_MOVE}) on a container slot. */
    public static boolean shiftClickSlotDirect(Minecraft mc, int slotIndex) {
        return clickSlotDirect(mc, slotIndex, ContainerInput.QUICK_MOVE, 0);
    }

    /** Zero-alloc direct right-click ({@link ContainerInput#PICKUP}, button 1) on a container slot. */
    public static boolean rightClickSlotDirect(Minecraft mc, int slotIndex) {
        return clickSlotDirect(mc, slotIndex, ContainerInput.PICKUP, 1);
    }

    /** Zero-alloc direct hotbar (0..8) or offhand (40) slot swap. */
    public static boolean swapSlotWithHotbarDirect(Minecraft mc, int slotIndex, int hotbarSlot) {
        if ((hotbarSlot < 0 || hotbarSlot > 8) && hotbarSlot != 40) {
            return false;
        }
        return clickSlotDirect(mc, slotIndex, ContainerInput.SWAP, hotbarSlot);
    }

    private static Item resolveItemForSlotQuery(String rawItemId) {
        String norm = BlockInteractionEngine.normalizeItemId(rawItemId);
        if (norm.isEmpty()) {
            return null;
        }
        Item cached = ITEM_BY_ID_CACHE.get(norm);
        if (cached != null) {
            return cached;
        }
        try {
            Identifier id = Identifier.tryParse(norm);
            if (id == null || !BuiltInRegistries.ITEM.containsKey(id)) {
                return null;
            }
            Item item = BuiltInRegistries.ITEM.getValue(id);
            if (item != null && item != Items.AIR) {
                if (ITEM_BY_ID_CACHE.size() < MAX_ITEM_ID_CACHE_SIZE) {
                    ITEM_BY_ID_CACHE.putIfAbsent(norm, item);
                }
                return item;
            }
        } catch (LinkageError | RuntimeException ignored) {
            // Safe fallback in unit tests without bootstrapped Minecraft registries.
        }
        return null;
    }

    private static boolean slotStackMatches(ItemStack stack, Item resolvedTarget, String rawItemId) {
        if (resolvedTarget != null) {
            return stack.getItem() == resolvedTarget;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        if (key == null) {
            return false;
        }
        int start = 0;
        int end = rawItemId.length();
        while (start < end && rawItemId.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && rawItemId.charAt(end - 1) <= ' ') {
            end--;
        }
        int colon = -1;
        for (int i = start; i < end; i++) {
            if (rawItemId.charAt(i) == ':') {
                colon = i;
                break;
            }
        }
        if (colon < 0) {
            return "minecraft".equalsIgnoreCase(key.getNamespace())
                    && equalsAsciiLower(rawItemId, start, end, key.getPath());
        }
        String ns = key.getNamespace();
        String path = key.getPath();
        return (colon - start) == ns.length()
                && (end - colon - 1) == path.length()
                && rawItemId.regionMatches(true, start, ns, 0, ns.length())
                && rawItemId.regionMatches(true, colon + 1, path, 0, path.length());
    }

    /**
     * Resolves a key name (e.g. {@code "Escape"}, {@code "Enter"}, {@code "E"}, {@code "F10"},
     * {@code "key.keyboard.r"}) to its MC 26.4 SDL3 scancode and keycode pair.
     */
    public static KeySpec resolveKeySpec(String keyName, String scheme) {
        if (keyName == null) {
            return null;
        }
        int start = 0;
        int end = keyName.length();
        while (start < end && keyName.charAt(start) <= ' ') {
            start++;
        }
        while (end > start && keyName.charAt(end - 1) <= ' ') {
            end--;
        }
        if (start == end) {
            return null;
        }

        // Fast zero-regex numeric check (avoids compiling "-?\\d+" Pattern on every call).
        if (isAsciiInteger(keyName, start, end)) {
            int numeric = Integer.parseInt(keyName, start, end, 10);
            return resolveNumericKey(numeric, -1, scheme);
        }

        // Fast exact lookup when already trimmed lowercase.
        if (start == 0 && end == keyName.length()) {
            KeySpec fast = KEY_NAME_MAP.get(keyName);
            if (fast != null) {
                return fast;
            }
        }

        String trimmed = (start == 0 && end == keyName.length()) ? keyName : keyName.substring(start, end);
        String lower = trimmed.toLowerCase(Locale.ROOT);
        KeySpec direct = KEY_NAME_MAP.get(lower);
        if (direct != null) {
            return direct;
        }

        // Normalize prefixed forms like "key.keyboard.left.control" or "ctrl+a" simple names.
        String compact = lower.replace(" ", "").replace("-", "").replace("_", "");
        direct = KEY_NAME_MAP.get(compact);
        if (direct != null) {
            return direct;
        }

        // Support "key.keyboard.*" via direct InputConstants lookup if known.
        if (lower.startsWith("key.keyboard.")) {
            String suffix = lower.substring("key.keyboard.".length());
            direct = KEY_NAME_MAP.get(suffix);
            if (direct != null) {
                return direct;
            }
            InputConstants.Key ic = InputConstants.getKey(lower);
            if (ic != null && ic != InputConstants.UNKNOWN && ic.getType() == InputConstants.Type.KEYBOARD) {
                int sc = ic.getValue();
                return new KeySpec(sc, scancodeToSdlKeycode(sc), 0, lower);
            }
        }
        return null;
    }

    private static KeySpec resolveKeyFromParams(JsonObject params) {
        if (params == null) {
            return null;
        }
        String scheme = JsonUtil.getString(params, "keyScheme", "sdl");
        int explicitKeycode = hasInt(params, "keycode")
                ? JsonUtil.getInt(params, "keycode", -1)
                : JsonUtil.getInt(params, "keyCode", -1);

        if (params.has("key") && !params.get("key").isJsonNull()) {
            JsonElement el = params.get("key");
            if (el.isJsonPrimitive()) {
                JsonPrimitive p = el.getAsJsonPrimitive();
                if (p.isNumber()) {
                    return resolveNumericKey(p.getAsInt(), explicitKeycode, scheme);
                }
                if (p.isString()) {
                    KeySpec spec = resolveKeySpec(p.getAsString(), scheme);
                    if (spec != null && explicitKeycode >= 0) {
                        return new KeySpec(spec.scancode, explicitKeycode, spec.inferredModifiers, spec.canonicalName);
                    }
                    return spec;
                }
            }
        }
        if (explicitKeycode >= 0) {
            return resolveNumericKey(explicitKeycode, explicitKeycode, scheme);
        }
        return null;
    }

    private static KeySpec resolveNumericKey(int code, int explicitKeycode, String scheme) {
        if ("glfw".equalsIgnoreCase(scheme) && code >= 0 && code < GLFW_KEY_TABLE.length) {
            KeySpec mapped = GLFW_KEY_TABLE[code];
            if (mapped != null) {
                if (explicitKeycode < 0 || explicitKeycode == mapped.keycode) {
                    return mapped;
                }
                return new KeySpec(mapped.scancode, explicitKeycode, mapped.inferredModifiers, mapped.canonicalName);
            }
        }
        int kc = explicitKeycode >= 0 ? explicitKeycode : scancodeToSdlKeycode(code);
        return new KeySpec(code, kc, 0, "sdl:" + code);
    }

    private static int scancodeToSdlKeycode(int scancode) {
        if (scancode >= InputConstants.KEY_A && scancode <= InputConstants.KEY_Z) {
            return 'a' + (scancode - InputConstants.KEY_A);
        }
        if (scancode >= InputConstants.KEY_1 && scancode <= InputConstants.KEY_9) {
            return '1' + (scancode - InputConstants.KEY_1);
        }
        return switch (scancode) {
            case InputConstants.KEY_0 -> '0';
            case InputConstants.KEY_RETURN -> InputConstants.KEYCODE_RETURN;
            case InputConstants.KEY_ESCAPE -> 27;
            case InputConstants.KEY_BACKSPACE -> InputConstants.KEYCODE_BACKSPACE;
            case InputConstants.KEY_TAB -> InputConstants.KEYCODE_TAB;
            case InputConstants.KEY_SPACE -> InputConstants.KEYCODE_SPACE;
            case InputConstants.KEY_DELETE -> InputConstants.KEYCODE_DELETE;
            case InputConstants.KEY_MINUS -> '-';
            case InputConstants.KEY_EQUALS -> '=';
            case InputConstants.KEY_LBRACKET -> '[';
            case InputConstants.KEY_RBRACKET -> ']';
            case InputConstants.KEY_BACKSLASH -> '\\';
            case InputConstants.KEY_SEMICOLON -> ';';
            case InputConstants.KEY_APOSTROPHE -> '\'';
            case InputConstants.KEY_GRAVE -> '`';
            case InputConstants.KEY_COMMA -> ',';
            case InputConstants.KEY_PERIOD -> '.';
            case InputConstants.KEY_SLASH -> '/';
            default -> SDL_KEYCODE_SCANCODE_MASK | scancode;
        };
    }

    private static Map<String, KeySpec> buildKeyNameMap() {
        Map<String, KeySpec> map = new LinkedHashMap<>();
        // Letters A-Z
        int[] letterScans = {
                InputConstants.KEY_A, InputConstants.KEY_B, InputConstants.KEY_C, InputConstants.KEY_D,
                InputConstants.KEY_E, InputConstants.KEY_F, InputConstants.KEY_G, InputConstants.KEY_H,
                InputConstants.KEY_I, InputConstants.KEY_J, InputConstants.KEY_K, InputConstants.KEY_L,
                InputConstants.KEY_M, InputConstants.KEY_N, InputConstants.KEY_O, InputConstants.KEY_P,
                InputConstants.KEY_Q, InputConstants.KEY_R, InputConstants.KEY_S, InputConstants.KEY_T,
                InputConstants.KEY_U, InputConstants.KEY_V, InputConstants.KEY_W, InputConstants.KEY_X,
                InputConstants.KEY_Y, InputConstants.KEY_Z
        };
        for (int i = 0; i < 26; i++) {
            String ch = String.valueOf((char) ('a' + i));
            KeySpec spec = new KeySpec(letterScans[i], 'a' + i, 0, ch);
            map.put(ch, spec);
            map.put("key" + ch, spec);
        }
        // Digits 0-9
        int[] digitScans = {
                InputConstants.KEY_0, InputConstants.KEY_1, InputConstants.KEY_2, InputConstants.KEY_3,
                InputConstants.KEY_4, InputConstants.KEY_5, InputConstants.KEY_6, InputConstants.KEY_7,
                InputConstants.KEY_8, InputConstants.KEY_9
        };
        for (int i = 0; i < 10; i++) {
            String d = String.valueOf(i);
            map.put(d, new KeySpec(digitScans[i], '0' + i, 0, d));
        }
        // Function keys F1-F24
        int[] fnScans = {
                InputConstants.KEY_F1, InputConstants.KEY_F2, InputConstants.KEY_F3, InputConstants.KEY_F4,
                InputConstants.KEY_F5, InputConstants.KEY_F6, InputConstants.KEY_F7, InputConstants.KEY_F8,
                InputConstants.KEY_F9, InputConstants.KEY_F10, InputConstants.KEY_F11, InputConstants.KEY_F12,
                InputConstants.KEY_F13, InputConstants.KEY_F14, InputConstants.KEY_F15, InputConstants.KEY_F16,
                InputConstants.KEY_F17, InputConstants.KEY_F18, InputConstants.KEY_F19, InputConstants.KEY_F20,
                InputConstants.KEY_F21, InputConstants.KEY_F22, InputConstants.KEY_F23, InputConstants.KEY_F24
        };
        for (int i = 0; i < fnScans.length; i++) {
            String name = "f" + (i + 1);
            map.put(name, new KeySpec(fnScans[i], SDL_KEYCODE_SCANCODE_MASK | fnScans[i], 0, name));
        }
        // Core navigation & control keys
        putKey(map, new KeySpec(InputConstants.KEY_ESCAPE, 27, 0, "escape"), "escape", "esc");
        putKey(map, new KeySpec(InputConstants.KEY_RETURN, InputConstants.KEYCODE_RETURN, 0, "enter"), "enter", "return");
        putKey(map, new KeySpec(InputConstants.KEY_TAB, InputConstants.KEYCODE_TAB, 0, "tab"), "tab");
        putKey(map, new KeySpec(InputConstants.KEY_SPACE, InputConstants.KEYCODE_SPACE, 0, "space"), "space", " ");
        putKey(map, new KeySpec(InputConstants.KEY_BACKSPACE, InputConstants.KEYCODE_BACKSPACE, 0, "backspace"), "backspace", "bksp");
        putKey(map, new KeySpec(InputConstants.KEY_DELETE, InputConstants.KEYCODE_DELETE, 0, "delete"), "delete", "del");
        putKey(map, new KeySpec(InputConstants.KEY_INSERT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_INSERT, 0, "insert"), "insert", "ins");
        putKey(map, new KeySpec(InputConstants.KEY_HOME, InputConstants.KEYCODE_HOME, 0, "home"), "home");
        putKey(map, new KeySpec(InputConstants.KEY_END, InputConstants.KEYCODE_END, 0, "end"), "end");
        putKey(map, new KeySpec(InputConstants.KEY_PAGEUP, InputConstants.KEYCODE_PAGEUP, 0, "page_up"), "pageup", "pgup", "page.up");
        putKey(map, new KeySpec(InputConstants.KEY_PAGEDOWN, InputConstants.KEYCODE_PAGEDOWN, 0, "page_down"), "pagedown", "pgdn", "page.down");
        putKey(map, new KeySpec(InputConstants.KEY_UP, InputConstants.KEYCODE_UP, 0, "up"), "up", "arrowup");
        putKey(map, new KeySpec(InputConstants.KEY_DOWN, InputConstants.KEYCODE_DOWN, 0, "down"), "down", "arrowdown");
        putKey(map, new KeySpec(InputConstants.KEY_LEFT, InputConstants.KEYCODE_LEFT, 0, "left"), "left", "arrowleft");
        putKey(map, new KeySpec(InputConstants.KEY_RIGHT, InputConstants.KEYCODE_RIGHT, 0, "right"), "right", "arrowright");
        putKey(map, new KeySpec(InputConstants.KEY_NUMPADENTER, InputConstants.KEYCODE_NUMPADENTER, 0, "numpad_enter"), "numpadenter", "kpenter");
        // Modifiers
        putKey(map, new KeySpec(InputConstants.KEY_LSHIFT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_LSHIFT, InputConstants.MOD_SHIFT, "left_shift"), "lshift", "leftshift", "shift", "left.shift");
        putKey(map, new KeySpec(InputConstants.KEY_RSHIFT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_RSHIFT, InputConstants.MOD_SHIFT, "right_shift"), "rshift", "rightshift", "right.shift");
        putKey(map, new KeySpec(InputConstants.KEY_LCONTROL, InputConstants.KEYCODE_LCONTROL, InputConstants.MOD_CONTROL, "left_control"), "lctrl", "leftctrl", "leftcontrol", "ctrl", "control", "left.control");
        putKey(map, new KeySpec(InputConstants.KEY_RCONTROL, InputConstants.KEYCODE_RCONTROL, InputConstants.MOD_CONTROL, "right_control"), "rctrl", "rightctrl", "rightcontrol", "right.control");
        putKey(map, new KeySpec(InputConstants.KEY_LALT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_LALT, InputConstants.MOD_ALT, "left_alt"), "lalt", "leftalt", "alt", "left.alt");
        putKey(map, new KeySpec(InputConstants.KEY_RALT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_RALT, InputConstants.MOD_ALT, "right_alt"), "ralt", "rightalt", "right.alt");
        putKey(map, new KeySpec(InputConstants.KEY_CAPSLOCK, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_CAPSLOCK, 0, "caps_lock"), "capslock", "caps.lock");
        // Punctuation
        putKey(map, new KeySpec(InputConstants.KEY_MINUS, '-', 0, "minus"), "minus", "-");
        putKey(map, new KeySpec(InputConstants.KEY_EQUALS, '=', 0, "equals"), "equals", "equal", "=");
        putKey(map, new KeySpec(InputConstants.KEY_LBRACKET, '[', 0, "left_bracket"), "leftbracket", "lbracket", "[", "left.bracket");
        putKey(map, new KeySpec(InputConstants.KEY_RBRACKET, ']', 0, "right_bracket"), "rightbracket", "rbracket", "]", "right.bracket");
        putKey(map, new KeySpec(InputConstants.KEY_BACKSLASH, '\\', 0, "backslash"), "backslash", "\\");
        putKey(map, new KeySpec(InputConstants.KEY_SEMICOLON, ';', 0, "semicolon"), "semicolon", ";");
        putKey(map, new KeySpec(InputConstants.KEY_APOSTROPHE, '\'', 0, "apostrophe"), "apostrophe", "'");
        putKey(map, new KeySpec(InputConstants.KEY_GRAVE, '`', 0, "grave"), "grave", "`", "tilde", "graveaccent");
        putKey(map, new KeySpec(InputConstants.KEY_COMMA, ',', 0, "comma"), "comma", ",");
        putKey(map, new KeySpec(InputConstants.KEY_PERIOD, '.', 0, "period"), "period", ".");
        putKey(map, new KeySpec(InputConstants.KEY_SLASH, '/', 0, "slash"), "slash", "/");
        return Map.copyOf(map);
    }

    private static SlotActionSpec[] buildSwapSpecs() {
        SlotActionSpec[] arr = new SlotActionSpec[9];
        for (int i = 0; i < arr.length; i++) {
            arr[i] = new SlotActionSpec(ContainerInput.SWAP, i);
        }
        return arr;
    }

    private static SlotActionSpec[] buildQuickCraftSpecs() {
        SlotActionSpec[] arr = new SlotActionSpec[11];
        for (int i = 0; i < arr.length; i++) {
            arr[i] = new SlotActionSpec(ContainerInput.QUICK_CRAFT, i);
        }
        return arr;
    }

    private static String[] buildContainerInputLowerNames() {
        ContainerInput[] vals = ContainerInput.values();
        String[] names = new String[vals.length];
        for (int i = 0; i < vals.length; i++) {
            names[i] = vals[i].name().toLowerCase(Locale.ROOT);
        }
        return names;
    }

    private static KeySpec[] buildGlfwKeyTable() {
        KeySpec[] table = new KeySpec[GLFW_TABLE_SIZE];
        // ASCII letters A-Z (65..90)
        for (int i = 0; i < 26; i++) {
            int scan = InputConstants.KEY_A + i;
            table[65 + i] = new KeySpec(scan, 'a' + i, 0, String.valueOf((char) ('a' + i)));
        }
        // Digits 0-9 (48..57)
        table[48] = new KeySpec(InputConstants.KEY_0, '0', 0, "0");
        for (int i = 1; i <= 9; i++) {
            table[48 + i] = new KeySpec(InputConstants.KEY_1 + (i - 1), '0' + i, 0, String.valueOf(i));
        }
        table[32] = new KeySpec(InputConstants.KEY_SPACE, InputConstants.KEYCODE_SPACE, 0, "space");
        table[256] = new KeySpec(InputConstants.KEY_ESCAPE, 27, 0, "escape");
        table[257] = new KeySpec(InputConstants.KEY_RETURN, InputConstants.KEYCODE_RETURN, 0, "enter");
        table[258] = new KeySpec(InputConstants.KEY_TAB, InputConstants.KEYCODE_TAB, 0, "tab");
        table[259] = new KeySpec(InputConstants.KEY_BACKSPACE, InputConstants.KEYCODE_BACKSPACE, 0, "backspace");
        table[260] = new KeySpec(InputConstants.KEY_INSERT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_INSERT, 0, "insert");
        table[261] = new KeySpec(InputConstants.KEY_DELETE, InputConstants.KEYCODE_DELETE, 0, "delete");
        table[262] = new KeySpec(InputConstants.KEY_RIGHT, InputConstants.KEYCODE_RIGHT, 0, "right");
        table[263] = new KeySpec(InputConstants.KEY_LEFT, InputConstants.KEYCODE_LEFT, 0, "left");
        table[264] = new KeySpec(InputConstants.KEY_DOWN, InputConstants.KEYCODE_DOWN, 0, "down");
        table[265] = new KeySpec(InputConstants.KEY_UP, InputConstants.KEYCODE_UP, 0, "up");
        table[266] = new KeySpec(InputConstants.KEY_PAGEUP, InputConstants.KEYCODE_PAGEUP, 0, "page_up");
        table[267] = new KeySpec(InputConstants.KEY_PAGEDOWN, InputConstants.KEYCODE_PAGEDOWN, 0, "page_down");
        table[268] = new KeySpec(InputConstants.KEY_HOME, InputConstants.KEYCODE_HOME, 0, "home");
        table[269] = new KeySpec(InputConstants.KEY_END, InputConstants.KEYCODE_END, 0, "end");
        for (int i = 0; i < 12; i++) {
            int scan = InputConstants.KEY_F1 + i;
            table[290 + i] = new KeySpec(scan, SDL_KEYCODE_SCANCODE_MASK | scan, 0, "f" + (i + 1));
        }
        table[335] = new KeySpec(InputConstants.KEY_NUMPADENTER, InputConstants.KEYCODE_NUMPADENTER, 0, "numpad_enter");
        table[340] = new KeySpec(InputConstants.KEY_LSHIFT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_LSHIFT, InputConstants.MOD_SHIFT, "left_shift");
        table[341] = new KeySpec(InputConstants.KEY_LCONTROL, InputConstants.KEYCODE_LCONTROL, InputConstants.MOD_CONTROL, "left_control");
        table[342] = new KeySpec(InputConstants.KEY_LALT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_LALT, InputConstants.MOD_ALT, "left_alt");
        table[344] = new KeySpec(InputConstants.KEY_RSHIFT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_RSHIFT, InputConstants.MOD_SHIFT, "right_shift");
        table[345] = new KeySpec(InputConstants.KEY_RCONTROL, InputConstants.KEYCODE_RCONTROL, InputConstants.MOD_CONTROL, "right_control");
        table[346] = new KeySpec(InputConstants.KEY_RALT, SDL_KEYCODE_SCANCODE_MASK | InputConstants.KEY_RALT, InputConstants.MOD_ALT, "right_alt");
        return table;
    }

    private static char toLowerAscii(char c) {
        return (c >= 'A' && c <= 'Z') ? (char) (c + 32) : c;
    }

    private static boolean equalsAsciiLower(String s, int start, int end, String lowerLiteral) {
        int len = end - start;
        if (len != lowerLiteral.length()) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            if (toLowerAscii(s.charAt(start + i)) != lowerLiteral.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean equalsNormalizedMod(String s, int start, int end, String lowerUnderscoreLiteral) {
        int len = end - start;
        if (len != lowerUnderscoreLiteral.length()) {
            return false;
        }
        for (int i = 0; i < len; i++) {
            char c = s.charAt(start + i);
            if (c == '-' || c == ' ') {
                c = '_';
            } else {
                c = toLowerAscii(c);
            }
            if (c != lowerUnderscoreLiteral.charAt(i)) {
                return false;
            }
        }
        return true;
    }

    private static boolean isAsciiInteger(String s, int start, int end) {
        if (start >= end) {
            return false;
        }
        int i = start;
        if (s.charAt(i) == '-') {
            i++;
            if (i >= end) {
                return false;
            }
        }
        for (; i < end; i++) {
            char c = s.charAt(i);
            if (c < '0' || c > '9') {
                return false;
            }
        }
        return true;
    }

    private static void putKey(Map<String, KeySpec> map, KeySpec spec, String... aliases) {
        for (String alias : aliases) {
            map.put(alias, spec);
        }
    }

    private static Screen activeScreen(Minecraft mc) {
        return mc != null && mc.gui != null ? mc.gui.screen() : null;
    }

    private static Minecraft requireClient() {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            throw new IllegalStateException("Minecraft client instance is not available");
        }
        return mc;
    }

    private static boolean hasNumber(JsonObject obj, String key) {
        return obj != null && obj.has(key) && obj.get(key).isJsonPrimitive()
                && obj.get(key).getAsJsonPrimitive().isNumber();
    }

    private static boolean hasInt(JsonObject obj, String key) {
        return hasNumber(obj, key);
    }

    private static String safeString(String s) {
        return s != null ? s : "";
    }

    private static String readReflectString(Object obj, String methodName, String... fieldNames) {
        Class<?> cls = obj.getClass();
        MethodHandle mh = cachedNoArgHandle(cls, methodName);
        if (mh != null) {
            try {
                Object v = mh.invoke(obj);
                if (v instanceof Component c) {
                    return c.getString();
                }
                if (v instanceof String s) {
                    return s;
                }
            } catch (Throwable ignored) {
                // Fall through to fields.
            }
        }
        for (String fName : fieldNames) {
            MethodHandle getter = cachedFieldGetterHandle(cls, fName);
            if (getter != null) {
                try {
                    Object v = getter.invoke(obj);
                    if (v instanceof Component c) {
                        return c.getString();
                    }
                    if (v instanceof String s) {
                        return s;
                    }
                } catch (Throwable ignored) {
                    // Keep trying.
                }
            }
        }
        return "";
    }

    private static int readReflectInt(Object obj, int fallback, String methodName, String... fieldNames) {
        Class<?> cls = obj.getClass();
        MethodHandle mh = cachedNoArgHandle(cls, methodName);
        if (mh != null) {
            try {
                Object v = mh.invoke(obj);
                if (v instanceof Number n) {
                    return n.intValue();
                }
            } catch (Throwable ignored) {
                // Fall through to fields.
            }
        }
        for (String fName : fieldNames) {
            MethodHandle getter = cachedFieldGetterHandle(cls, fName);
            if (getter != null) {
                try {
                    Object v = getter.invoke(obj);
                    if (v instanceof Number n) {
                        return n.intValue();
                    }
                } catch (Throwable ignored) {
                    // Keep trying.
                }
            }
        }
        return fallback;
    }

    private static Field findField(Class<?> cls, String name) {
        Class<?> cur = cls;
        while (cur != null && cur != Object.class) {
            try {
                return cur.getDeclaredField(name);
            } catch (NoSuchFieldException ignored) {
                cur = cur.getSuperclass();
            }
        }
        return null;
    }

    // -------------------------------------------------------------------------
    // Inner Types
    // -------------------------------------------------------------------------

    /** Resolved MC 26.4 SDL3 scancode + keycode + inferred modifier bitmask. */
    public record KeySpec(int scancode, int keycode, int inferredModifiers, String canonicalName) {
    }

    /** Resolved MC 26.4 {@link ContainerInput} + button number. */
    public record SlotActionSpec(ContainerInput input, int button) {
    }

    private record ResolvedPoint(double x, double y, WidgetEntry widget, String error) {
    }

    private record JeiRuntimeProbe(Object runtime, Boolean overlayDisplayed, String reason) {
    }

    private record JeiReflectResult(boolean applied, String previousFilter, String reason) {
    }

    private record TapResult(boolean modifierApplied, boolean clickCountFallbackUsed, boolean keyInputDispatched) {
    }

    private record ModifierLease(
            InputConstants.Key modifierKey,
            int scancode,
            boolean sdlChanged,
            byte previousSdlState) {
        static final ModifierLease NONE = new ModifierLease(null, -1, false, (byte) 0);

        boolean active() {
            return modifierKey != null && modifierKey != InputConstants.UNKNOWN;
        }
    }

    private static final class HeldKeybind {
        final KeyMapping mapping;
        int remainingTicks;
        final ModifierLease modifierLease;
        final boolean clickCountFallbackUsed;
        final KeyEvent dispatchedKeyEvent;

        HeldKeybind(
                KeyMapping mapping,
                int remainingTicks,
                ModifierLease modifierLease,
                boolean clickCountFallbackUsed,
                KeyEvent dispatchedKeyEvent) {
            this.mapping = mapping;
            this.remainingTicks = remainingTicks;
            this.modifierLease = modifierLease != null ? modifierLease : ModifierLease.NONE;
            this.clickCountFallbackUsed = clickCountFallbackUsed;
            this.dispatchedKeyEvent = dispatchedKeyEvent;
        }
    }

    /** Lazy MethodHandle accessor for {@link KeyMapping#clickCount} when SDL modifier state cannot be toggled directly. */
    private static final class KeyMappingClickReflect {
        private static final Field CLICK_COUNT = initField();
        private static final MethodHandle GETTER = initGetter(CLICK_COUNT);
        private static final MethodHandle SETTER = initSetter(CLICK_COUNT);

        private KeyMappingClickReflect() {
        }

        private static Field initField() {
            try {
                Field f = KeyMapping.class.getDeclaredField("clickCount");
                f.setAccessible(true);
                return f;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static MethodHandle initGetter(Field f) {
            if (f == null) {
                return null;
            }
            try {
                return MethodHandles.lookup().unreflectGetter(f)
                        .asType(MethodType.methodType(int.class, KeyMapping.class));
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static MethodHandle initSetter(Field f) {
            if (f == null) {
                return null;
            }
            try {
                return MethodHandles.lookup().unreflectSetter(f)
                        .asType(MethodType.methodType(void.class, KeyMapping.class, int.class));
            } catch (Throwable ignored) {
                return null;
            }
        }

        static int get(KeyMapping km) {
            if (km == null) {
                return -1;
            }
            if (GETTER != null) {
                try {
                    return (int) GETTER.invokeExact(km);
                } catch (Throwable ignored) {
                    return -1;
                }
            }
            if (CLICK_COUNT == null) {
                return -1;
            }
            try {
                return CLICK_COUNT.getInt(km);
            } catch (Throwable ignored) {
                return -1;
            }
        }

        static boolean increment(KeyMapping km) {
            if (km == null) {
                return false;
            }
            if (GETTER != null && SETTER != null) {
                try {
                    int cur = (int) GETTER.invokeExact(km);
                    SETTER.invokeExact(km, cur + 1);
                    return true;
                } catch (Throwable ignored) {
                    return false;
                }
            }
            if (CLICK_COUNT == null) {
                return false;
            }
            try {
                CLICK_COUNT.setInt(km, CLICK_COUNT.getInt(km) + 1);
                return true;
            } catch (Throwable ignored) {
                return false;
            }
        }
    }

    private static final class PendingTickWait {
        int remainingTicks;
        final CompletableFuture<JsonObject> future;
        final java.util.function.Function<Minecraft, JsonObject> callback;

        PendingTickWait(
                int remainingTicks,
                CompletableFuture<JsonObject> future,
                java.util.function.Function<Minecraft, JsonObject> callback) {
            this.remainingTicks = remainingTicks;
            this.future = future;
            this.callback = callback;
        }
    }

    private record WidgetEntry(
            int index,
            Object instance,
            int x,
            int y,
            int width,
            int height,
            String text,
            String value,
            boolean visible,
            boolean active,
            boolean focused) {
        double centerX() {
            return x + width / 2.0;
        }

        double centerY() {
            return y + height / 2.0;
        }

        JsonObject toJson() {
            JsonObject o = new JsonObject();
            o.addProperty("index", index);
            o.addProperty("class", instance.getClass().getName());
            o.addProperty("x", x);
            o.addProperty("y", y);
            o.addProperty("width", width);
            o.addProperty("height", height);
            o.addProperty("text", text);
            if (!value.isEmpty()) {
                o.addProperty("value", value);
            }
            o.addProperty("visible", visible);
            o.addProperty("active", active);
            o.addProperty("focused", focused);
            return o;
        }
    }

    /** Lazy MethodHandle holder for {@link MouseHandler} private cursor coordinates. */
    private static final class MouseCursorReflect {
        private static final Field XPOS = initField("xpos");
        private static final Field YPOS = initField("ypos");
        private static final MethodHandle SET_XPOS = initSetter(XPOS);
        private static final MethodHandle SET_YPOS = initSetter(YPOS);

        private MouseCursorReflect() {
        }

        private static Field initField(String name) {
            try {
                Field f = MouseHandler.class.getDeclaredField(name);
                f.setAccessible(true);
                return f;
            } catch (Throwable ignored) {
                return null;
            }
        }

        private static MethodHandle initSetter(Field f) {
            if (f == null) {
                return null;
            }
            try {
                return MethodHandles.lookup().unreflectSetter(f)
                        .asType(MethodType.methodType(void.class, MouseHandler.class, double.class));
            } catch (Throwable ignored) {
                return null;
            }
        }

        static void set(MouseHandler mh, double rawX, double rawY) {
            try {
                if (SET_XPOS != null) {
                    SET_XPOS.invokeExact(mh, rawX);
                } else if (XPOS != null) {
                    XPOS.setDouble(mh, rawX);
                }
                if (SET_YPOS != null) {
                    SET_YPOS.invokeExact(mh, rawY);
                } else if (YPOS != null) {
                    YPOS.setDouble(mh, rawY);
                }
            } catch (Throwable ignored) {
                // Non-fatal; synthetic MouseButtonEvent still carries exact GUI coordinates.
            }
        }
    }
}
