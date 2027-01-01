package com.oalgocraft.client.ctl;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.blaze3d.platform.NativeImage;
import com.oalgocraft.client.crafting.CraftingConflictLayout.CyclerPlacement;
import com.oalgocraft.client.crafting.CraftingConflictUiHandler;
import com.oalgocraft.client.crafting.CraftingConflictUiHandler.ConflictDiagnostic;
import com.oalgocraft.client.crafting.CraftingConflictUiHandler.ResultSlotSnapshot;
import com.oalgocraft.client.ui.UiRect;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.client.gui.screens.inventory.InventoryScreen;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.client.input.MouseButtonInfo;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.server.IntegratedServer;
import net.neoforged.neoforge.client.ClientHooks;
import net.neoforged.neoforge.client.event.ScreenEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.GameShuttingDownEvent;

import java.lang.management.ManagementFactory;
import java.nio.file.Files;
import java.nio.file.InvalidPathException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Executor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Supplier;

/**
 * Dispatches control socket commands against the running Minecraft client,
 * marshaling all client/UI mutations safely onto the Render thread via {@link Minecraft#execute(Runnable)}.
 */
public final class ControlCommands {
    private static final long RENDER_THREAD_TIMEOUT_SEC = 10L;
    private static final long AUDIT_THREAD_TIMEOUT_SEC = 120L;

    /**
     * Signals an expected client readiness or precondition failure (early boot, not in world,
     * no active screen) so {@link OalgoControlServer} logs it at DEBUG without WARN stacktrace spam.
     */
    static final class ClientNotReadyException extends IllegalStateException {
        ClientNotReadyException(String message) {
            super(message);
        }
    }

    private ControlCommands() {}

    static void registerShutdownHook(OalgoControlServer server) {
        try {
            NeoForge.EVENT_BUS.addListener((GameShuttingDownEvent e) -> server.close());
        } catch (Throwable ignored) {
            // JVM shutdown hook in OalgoControlServer still handles cleanup
        }
    }

    public static JsonObject dispatch(String cmd, JsonObject args) throws Exception {
        return switch (cmd) {
            case "ping" -> handlePing();
            case "status" -> dispatchStatus();
            case "memory" -> dispatchMemory();
            case "screen" -> dispatchScreen();
            case "action" -> handleAction(args);
            case "audit_items" -> dispatchAuditItems(args);
            default -> throw new IllegalArgumentException("Unknown command: " + cmd);
        };
    }

    private static JsonObject dispatchStatus() throws Exception {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return bootingStatusResponse();
        }
        return onRenderThread(() -> handleStatus(Minecraft.getInstance()));
    }

    private static JsonObject dispatchMemory() throws Exception {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return bootingMemoryResponse();
        }
        return onRenderThread(() -> MemoryCensus.collectFullCensus(Minecraft.getInstance()));
    }

    private static JsonObject dispatchScreen() throws Exception {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return bootingScreenResponse();
        }
        return onRenderThread(() -> handleScreen(Minecraft.getInstance()));
    }

    private static JsonObject dispatchAuditItems(JsonObject args) throws Exception {
        if (Minecraft.getInstance() == null) {
            throw new ClientNotReadyException("Minecraft instance not initialized");
        }
        return onRenderThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null) {
                throw new ClientNotReadyException("Minecraft instance not initialized");
            }
            boolean hasPath = args.has("path") && args.get("path").isJsonPrimitive()
                    && !args.get("path").getAsString().isBlank();
            if (mc.getModelManager() == null || mc.getItemModelResolver() == null || (!hasPath && mc.gameDirectory == null)) {
                throw new ClientNotReadyException("Minecraft item audit services not initialized");
            }
            return ItemAuditor.runAudit(mc, args);
        }, AUDIT_THREAD_TIMEOUT_SEC);
    }

    static JsonObject bootingStatusResponse() {
        JsonObject o = new JsonObject();
        o.addProperty("initialized", false);
        o.addProperty("uptimeMs", ManagementFactory.getRuntimeMXBean().getUptime());
        o.addProperty("fps", 0);
        o.addProperty("inWorld", false);
        o.addProperty("screenClass", "");
        o.addProperty("screenTitle", "");
        return o;
    }

    static JsonObject bootingMemoryResponse() {
        JsonObject o = new JsonObject();
        o.addProperty("initialized", false);
        o.add("jvm", MemoryCensus.collectJvmMetrics());
        return o;
    }

    static JsonObject bootingScreenResponse() {
        JsonObject o = new JsonObject();
        o.addProperty("initialized", false);
        o.addProperty("open", false);
        o.addProperty("screenClass", "");
        o.addProperty("title", "");
        o.add("widgets", new JsonArray());
        return o;
    }

    private static JsonObject handlePing() {
        JsonObject o = new JsonObject();
        o.addProperty("pong", true);
        o.addProperty("uptimeMs", ManagementFactory.getRuntimeMXBean().getUptime());
        return o;
    }

    private static JsonObject handleStatus(Minecraft mc) {
        JsonObject o = new JsonObject();
        o.addProperty("initialized", mc.gui != null);
        o.addProperty("uptimeMs", ManagementFactory.getRuntimeMXBean().getUptime());
        o.addProperty("fps", mc.getFps());
        o.addProperty("inWorld", mc.level != null && mc.player != null);

        Screen screen = currentScreen(mc);
        if (screen != null) {
            o.addProperty("screenClass", screen.getClass().getName());
            o.addProperty("screenTitle", screen.getTitle() != null ? screen.getTitle().getString() : "");
        } else {
            o.addProperty("screenClass", "");
            o.addProperty("screenTitle", "");
        }

        ClientLevel level = mc.level;
        if (level != null) {
            if (level.dimension() != null && level.dimension().identifier() != null) {
                o.addProperty("dimension", level.dimension().identifier().toString());
            }
            if (level.getChunkSource() != null) {
                o.addProperty("loadedClientChunks", level.getChunkSource().getLoadedChunksCount());
            }
        }

        LocalPlayer player = mc.player;
        if (player != null) {
            JsonObject pos = new JsonObject();
            pos.addProperty("x", Math.round(player.getX() * 1000.0) / 1000.0);
            pos.addProperty("y", Math.round(player.getY() * 1000.0) / 1000.0);
            pos.addProperty("z", Math.round(player.getZ() * 1000.0) / 1000.0);
            pos.addProperty("yRot", Math.round(player.getYRot() * 100.0) / 100.0);
            pos.addProperty("xRot", Math.round(player.getXRot() * 100.0) / 100.0);
            o.add("player", pos);
        }

        IntegratedServer server = mc.getSingleplayerServer();
        if (server != null) {
            double avgTickMs = server.getAverageTickTimeNanos() / 1_000_000.0;
            o.addProperty("integratedServerAvgTickMs", Math.round(avgTickMs * 100.0) / 100.0);
            o.addProperty("integratedServerTps",
                    Math.round((avgTickMs > 0.0 ? Math.min(20.0, 1000.0 / avgTickMs) : 20.0) * 100.0) / 100.0);
        }
        return o;
    }

    private static JsonObject handleScreen(Minecraft mc) {
        JsonObject o = new JsonObject();
        o.addProperty("initialized", mc != null && mc.gui != null);
        Screen screen = currentScreen(mc);
        if (screen == null) {
            o.addProperty("open", false);
            o.addProperty("screenClass", "");
            o.addProperty("title", "");
            o.add("widgets", new JsonArray());
            return o;
        }
        o.addProperty("open", true);
        o.addProperty("screenClass", screen.getClass().getName());
        o.addProperty("title", screen.getTitle() != null ? screen.getTitle().getString() : "");

        if (screen instanceof AbstractContainerScreen<?> cs && cs.getMenu() != null) {
            o.addProperty("menuClass", cs.getMenu().getClass().getName());
            o.addProperty("containerId", cs.getMenu().containerId);
            o.addProperty("slotCount", cs.getMenu().slots != null ? cs.getMenu().slots.size() : 0);
            o.addProperty("leftPos", cs.getLeftPos());
            o.addProperty("topPos", cs.getTopPos());
            o.addProperty("imageWidth", cs.getImageWidth());
            o.addProperty("imageHeight", cs.getImageHeight());
            o.addProperty("guiWidth", cs.width);
            o.addProperty("guiHeight", cs.height);
            o.add("craftingConflict", serializeConflictDiagnostic(CraftingConflictUiHandler.describeActiveConflict(cs)));
        }

        JsonArray widgets = new JsonArray();
        int idx = 0;
        for (AbstractWidget w : collectWidgets(screen)) {
            JsonObject wo = new JsonObject();
            wo.addProperty("index", idx++);
            wo.addProperty("class", w.getClass().getSimpleName());
            wo.addProperty("x", w.getX());
            wo.addProperty("y", w.getY());
            wo.addProperty("w", w.getWidth());
            wo.addProperty("h", w.getHeight());
            wo.addProperty("text", w.getMessage() != null ? w.getMessage().getString() : "");
            wo.addProperty("active", w.isActive());
            wo.addProperty("visible", w.isVisible());
            widgets.add(wo);
        }
        o.add("widgets", widgets);
        return o;
    }

    private static JsonObject handleAction(JsonObject args) throws Exception {
        String type = args.has("type") && args.get("type").isJsonPrimitive()
                ? args.get("type").getAsString()
                : "";
        if (type.isBlank()) {
            throw new IllegalArgumentException("Missing required 'args.type' for action");
        }

        if (Minecraft.getInstance() == null) {
            throw new ClientNotReadyException("Minecraft instance not initialized");
        }

        if ("screenshot".equals(type)) {
            return handleScreenshot(args);
        }

        return onRenderThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            if (mc == null) {
                throw new ClientNotReadyException("Minecraft instance not initialized");
            }
            JsonObject result = new JsonObject();
            result.addProperty("action", type);

            switch (type) {
                case "open_inventory" -> {
                    if (mc.player == null || mc.gui == null) {
                        throw new ClientNotReadyException("Cannot open inventory: player not in world");
                    }
                    mc.gui.setScreen(new InventoryScreen(mc.player));
                    Screen opened = currentScreen(mc);
                    result.addProperty("screenClass",
                            opened != null ? opened.getClass().getName() : "");
                }
                case "close_screen" -> {
                    Screen cur = currentScreen(mc);
                    if (cur != null) {
                        cur.onClose();
                    }
                    result.addProperty("closed", currentScreen(mc) == null);
                }
                case "click_widget" -> {
                    Screen cur = currentScreen(mc);
                    if (cur == null) {
                        throw new ClientNotReadyException("No active screen");
                    }
                    List<AbstractWidget> widgets = collectWidgets(cur);
                    AbstractWidget target = findWidget(widgets, args);
                    if (target == null) {
                        throw new IllegalArgumentException("No matching widget found");
                    }
                    double cx = target.getX() + target.getWidth() / 2.0;
                    double cy = target.getY() + target.getHeight() / 2.0;
                    boolean handled = target.mouseClicked(
                            new MouseButtonEvent(cx, cy, new MouseButtonInfo(com.mojang.blaze3d.platform.InputConstants.MOUSE_BUTTON_LEFT, 0)), false);
                    result.addProperty("clicked", target.getMessage() != null ? target.getMessage().getString() : "");
                    result.addProperty("handled", handled);
                }
                case "mouse_click" -> {
                    Screen cur = currentScreen(mc);
                    if (cur == null) {
                        throw new ClientNotReadyException("No active screen");
                    }
                    double x = requireDoubleArg(args, "x");
                    double y = requireDoubleArg(args, "y");
                    int button = optionalIntArg(args, "button", InputConstants.MOUSE_BUTTON_LEFT);
                    int modifiers = optionalIntArg(args, "modifiers", 0);
                    boolean doubleClick = args.has("doubleClick") && args.get("doubleClick").isJsonPrimitive()
                            && args.get("doubleClick").getAsBoolean();
                    MouseButtonEvent ev = new MouseButtonEvent(x, y, new MouseButtonInfo(button, modifiers));
                    boolean canceledPre = ClientHooks.onScreenMouseClickedPre(cur, ev, doubleClick);
                    boolean handled = canceledPre;
                    if (!canceledPre) {
                        handled = cur.mouseClicked(ev, doubleClick);
                        handled = ClientHooks.onScreenMouseClickedPost(cur, ev, doubleClick, handled);
                    }
                    result.addProperty("x", x);
                    result.addProperty("y", y);
                    result.addProperty("button", button);
                    result.addProperty("canceledPre", canceledPre);
                    result.addProperty("handled", handled);
                }
                case "mouse_scroll" -> {
                    Screen cur = currentScreen(mc);
                    if (cur == null) {
                        throw new ClientNotReadyException("No active screen");
                    }
                    double x = requireDoubleArg(args, "x");
                    double y = requireDoubleArg(args, "y");
                    double deltaX = optionalDoubleArg(args, "deltaX", 0.0);
                    double deltaY = requireDoubleArg(args, "deltaY");
                    var pre = new ScreenEvent.MouseScrolled.Pre(cur, x, y, deltaX, deltaY);
                    boolean canceledPre = NeoForge.EVENT_BUS.post(pre).isCanceled();
                    boolean handled = canceledPre;
                    if (!canceledPre) {
                        handled = cur.mouseScrolled(x, y, deltaX, deltaY);
                        if (!handled) {
                            NeoForge.EVENT_BUS.post(new ScreenEvent.MouseScrolled.Post(cur, x, y, deltaX, deltaY));
                        }
                    }
                    result.addProperty("x", x);
                    result.addProperty("y", y);
                    result.addProperty("deltaY", deltaY);
                    result.addProperty("canceledPre", canceledPre);
                    result.addProperty("handled", handled);
                }
                case "key_press" -> {
                    int key = resolveKeyCode(args);
                    int modifiers = 0;
                    if (args.has("modifiers") && !args.get("modifiers").isJsonNull()) {
                        if (!args.get("modifiers").isJsonPrimitive() || !args.get("modifiers").getAsJsonPrimitive().isNumber()) {
                            throw new IllegalArgumentException("Invalid 'args.modifiers': expected integer");
                        }
                        modifiers = args.get("modifiers").getAsInt();
                    }
                    KeyEvent ev = new KeyEvent(key, key, modifiers, false);
                    boolean handled = false;
                    Screen cur = currentScreen(mc);
                    if (cur != null) {
                        handled = cur.keyPressed(ev);
                    }
                    result.addProperty("key", key);
                    result.addProperty("handled", handled);
                }
                case "run_command" -> {
                    if (mc.player == null || mc.player.connection == null) {
                        throw new ClientNotReadyException("Cannot run command: not connected to a world");
                    }
                    String command = args.has("command") && args.get("command").isJsonPrimitive()
                            ? args.get("command").getAsString().trim()
                            : "";
                    if (command.startsWith("/")) {
                        command = command.substring(1);
                    }
                    if (command.isEmpty()) {
                        throw new IllegalArgumentException("Missing 'args.command'");
                    }
                    mc.player.connection.sendCommand(command);
                    result.addProperty("command", command);
                }
                default -> throw new IllegalArgumentException("Unknown action type: " + type);
            }
            return result;
        });
    }

    private static JsonObject handleScreenshot(JsonObject args) throws Exception {
        String rawPath = args.has("path") && args.get("path").isJsonPrimitive()
                ? args.get("path").getAsString().trim()
                : "";
        if (rawPath.isEmpty()) {
            throw new IllegalArgumentException("Missing 'args.path' for screenshot");
        }
        final Path outPath;
        try {
            outPath = Path.of(rawPath).toAbsolutePath();
        } catch (InvalidPathException e) {
            throw new IllegalArgumentException("Invalid screenshot path: " + e.getMessage());
        }

        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.gameRenderer == null || mc.gameRenderer.mainRenderTarget() == null) {
            throw new ClientNotReadyException("Minecraft render target not initialized");
        }
        Path parent = outPath.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }

        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        AtomicBoolean cancelled = new AtomicBoolean(false);
        mc.execute(() -> {
            if (cancelled.get()) {
                return;
            }
            try {
                if (mc.gameRenderer == null || mc.gameRenderer.mainRenderTarget() == null) {
                    future.completeExceptionally(new ClientNotReadyException("Minecraft render target not initialized"));
                    return;
                }
                Screenshot.takeScreenshot(mc.gameRenderer.mainRenderTarget(), (NativeImage image) -> {
                    if (image == null) {
                        future.completeExceptionally(new IllegalStateException("Screenshot returned null image"));
                        return;
                    }
                    try (NativeImage img = image) {
                        if (cancelled.get()) {
                            return;
                        }
                        img.writeToFile(outPath);
                        JsonObject o = new JsonObject();
                        o.addProperty("path", outPath.toString());
                        o.addProperty("width", img.getWidth());
                        o.addProperty("height", img.getHeight());
                        o.addProperty("bytes", Files.size(outPath));
                        future.complete(o);
                    } catch (Throwable t) {
                        future.completeExceptionally(t);
                    }
                });
            } catch (Throwable t) {
                future.completeExceptionally(t);
            }
        });
        try {
            return future.get(RENDER_THREAD_TIMEOUT_SEC, TimeUnit.SECONDS);
        } catch (ExecutionException e) {
            throw unwrapExecutionException(e);
        } catch (InterruptedException e) {
            cancelled.set(true);
            future.cancel(false);
            Thread.currentThread().interrupt();
            throw e;
        } catch (Exception e) {
            cancelled.set(true);
            future.cancel(false);
            throw e;
        }
    }

    private static JsonObject serializeConflictDiagnostic(ConflictDiagnostic diag) {
        JsonObject cc = new JsonObject();
        cc.addProperty("bridgeAvailable", diag.bridgeAvailable());
        cc.addProperty("containerId", diag.containerId());
        cc.addProperty("hasConflict", diag.hasConflict());
        cc.addProperty("selectedIndex", diag.selectedIndex());
        cc.addProperty("totalCount", diag.totalCount());
        cc.addProperty("recipeId", diag.recipeId());
        cc.addProperty("outputLabel", diag.outputLabel());
        cc.addProperty("modName", diag.modName());
        cc.addProperty("suppressedByRecipeBook", diag.suppressedByRecipeBook());
        cc.addProperty("suppressedByNativeSelector", diag.suppressedByNativeSelector());
        ResultSlotSnapshot rs = diag.resultSlot();
        if (rs != null) {
            JsonObject rso = new JsonObject();
            rso.addProperty("index", rs.index());
            rso.addProperty("x", rs.x());
            rso.addProperty("y", rs.y());
            rso.addProperty("itemId", rs.itemId());
            rso.addProperty("count", rs.count());
            cc.add("resultSlot", rso);
        }
        CyclerPlacement p = diag.placement();
        if (p != null) {
            JsonObject po = new JsonObject();
            po.addProperty("tag", p.placementTag());
            po.add("widget", rectToJson(p.widgetRect()));
            po.add("prev", rectToJson(p.prevButtonRect()));
            po.add("next", rectToJson(p.nextButtonRect()));
            po.add("label", rectToJson(p.labelRect()));
            cc.add("cycler", po);
        }
        return cc;
    }

    private static JsonObject rectToJson(UiRect rect) {
        JsonObject o = new JsonObject();
        o.addProperty("x", rect.x());
        o.addProperty("y", rect.y());
        o.addProperty("w", rect.width());
        o.addProperty("h", rect.height());
        o.addProperty("cx", rect.centerX());
        o.addProperty("cy", rect.centerY());
        return o;
    }

    private static double requireDoubleArg(JsonObject args, String key) {
        if (!args.has(key) || !args.get(key).isJsonPrimitive() || !args.get(key).getAsJsonPrimitive().isNumber()) {
            throw new IllegalArgumentException("Missing or non-numeric 'args." + key + "'");
        }
        return args.get(key).getAsDouble();
    }

    private static double optionalDoubleArg(JsonObject args, String key, double fallback) {
        if (!args.has(key) || args.get(key).isJsonNull()) {
            return fallback;
        }
        if (!args.get(key).isJsonPrimitive() || !args.get(key).getAsJsonPrimitive().isNumber()) {
            throw new IllegalArgumentException("Invalid 'args." + key + "': expected number");
        }
        return args.get(key).getAsDouble();
    }

    private static int optionalIntArg(JsonObject args, String key, int fallback) {
        if (!args.has(key) || args.get(key).isJsonNull()) {
            return fallback;
        }
        if (!args.get(key).isJsonPrimitive() || !args.get(key).getAsJsonPrimitive().isNumber()) {
            throw new IllegalArgumentException("Invalid 'args." + key + "': expected integer");
        }
        return args.get(key).getAsInt();
    }

    private static Screen currentScreen(Minecraft mc) {
        return (mc != null && mc.gui != null) ? mc.gui.screen() : null;
    }

    private static List<AbstractWidget> collectWidgets(Screen screen) {
        List<AbstractWidget> out = new ArrayList<>();
        for (GuiEventListener child : screen.children()) {
            if (child instanceof AbstractWidget w) {
                out.add(w);
            }
        }
        return out;
    }

    private static AbstractWidget findWidget(List<AbstractWidget> widgets, JsonObject args) {
        if (args.has("index") && args.get("index").isJsonPrimitive()) {
            int idx = args.get("index").getAsInt();
            return (idx >= 0 && idx < widgets.size()) ? widgets.get(idx) : null;
        }
        if (args.has("text") && args.get("text").isJsonPrimitive()) {
            String needle = args.get("text").getAsString().toLowerCase(Locale.ROOT);
            for (AbstractWidget w : widgets) {
                if (w.isVisible() && w.getMessage().getString().toLowerCase(Locale.ROOT).contains(needle)) {
                    return w;
                }
            }
        }
        return null;
    }

    private static int resolveKeyCode(JsonObject args) {
        if (args.has("key") && args.get("key").isJsonPrimitive()) {
            var p = args.get("key").getAsJsonPrimitive();
            if (p.isNumber()) {
                return p.getAsInt();
            }
            String name = p.getAsString().trim().toLowerCase(Locale.ROOT);
            return switch (name) {
                case "esc", "escape" -> InputConstants.KEY_ESCAPE;
                case "enter", "return" -> InputConstants.KEY_RETURN;
                case "tab" -> InputConstants.KEY_TAB;
                case "space" -> InputConstants.KEY_SPACE;
                case "e" -> InputConstants.KEY_E;
                default -> throw new IllegalArgumentException("Unknown key name: " + name);
            };
        }
        throw new IllegalArgumentException("Missing 'args.key'");
    }

    private static <T> T onRenderThread(Supplier<T> task) throws Exception {
        return onRenderThread(task, RENDER_THREAD_TIMEOUT_SEC);
    }

    private static <T> T onRenderThread(Supplier<T> task, long timeoutSeconds) throws Exception {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            throw new ClientNotReadyException("Minecraft instance not initialized");
        }
        return runOnExecutor(mc, mc.isSameThread(), task, TimeUnit.SECONDS.toMillis(timeoutSeconds));
    }

    static <T> T runOnExecutor(Executor executor, boolean sameThread, Supplier<T> task, long timeoutMs) throws Exception {
        if (sameThread) {
            return task.get();
        }
        CompletableFuture<T> future = new CompletableFuture<>();
        AtomicBoolean cancelled = new AtomicBoolean(false);
        executor.execute(() -> {
            if (cancelled.get()) {
                return;
            }
            try {
                future.complete(task.get());
            } catch (Throwable t) {
                future.completeExceptionally(t);
            }
        });
        try {
            return future.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (ExecutionException e) {
            throw unwrapExecutionException(e);
        } catch (InterruptedException e) {
            cancelled.set(true);
            future.cancel(false);
            Thread.currentThread().interrupt();
            throw e;
        } catch (Exception e) {
            cancelled.set(true);
            future.cancel(false);
            throw e;
        }
    }

    private static Exception unwrapExecutionException(ExecutionException e) {
        Throwable cause = e.getCause();
        if (cause instanceof Exception ex) {
            return ex;
        }
        if (cause instanceof Error err) {
            throw err;
        }
        return new RuntimeException(cause != null ? cause : e);
    }
}
