package com.oalgocraft.client.ctl;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.blaze3d.platform.NativeImage;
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
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.GameShuttingDownEvent;

import java.lang.management.ManagementFactory;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

/**
 * Dispatches control socket commands against the running Minecraft client,
 * marshaling all client/UI mutations safely onto the Render thread via {@link Minecraft#execute(Runnable)}.
 */
public final class ControlCommands {
    private static final long RENDER_THREAD_TIMEOUT_SEC = 10L;
    private static final long AUDIT_THREAD_TIMEOUT_SEC = 120L;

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
            case "memory" -> onRenderThread(() -> MemoryCensus.collectFullCensus(Minecraft.getInstance()));
            case "screen" -> onRenderThread(() -> handleScreen(Minecraft.getInstance()));
            case "action" -> handleAction(args);
            case "audit_items" -> onRenderThread(() -> ItemAuditor.runAudit(Minecraft.getInstance(), args), AUDIT_THREAD_TIMEOUT_SEC);
            default -> throw new IllegalArgumentException("Unknown command: " + cmd);
        };
    }

    private static JsonObject dispatchStatus() throws Exception {
        if (Minecraft.getInstance() == null) {
            JsonObject o = new JsonObject();
            o.addProperty("initialized", false);
            o.addProperty("uptimeMs", ManagementFactory.getRuntimeMXBean().getUptime());
            o.addProperty("fps", 0);
            o.addProperty("inWorld", false);
            o.addProperty("screenClass", "");
            o.addProperty("screenTitle", "");
            return o;
        }
        return onRenderThread(() -> handleStatus(Minecraft.getInstance()));
    }

    private static JsonObject handlePing() {
        JsonObject o = new JsonObject();
        o.addProperty("pong", true);
        o.addProperty("uptimeMs", ManagementFactory.getRuntimeMXBean().getUptime());
        return o;
    }

    private static JsonObject handleStatus(Minecraft mc) {
        JsonObject o = new JsonObject();
        o.addProperty("initialized", true);
        o.addProperty("uptimeMs", ManagementFactory.getRuntimeMXBean().getUptime());
        o.addProperty("fps", mc.getFps());
        o.addProperty("inWorld", mc.level != null && mc.player != null);

        Screen screen = currentScreen(mc);
        if (screen != null) {
            o.addProperty("screenClass", screen.getClass().getName());
            o.addProperty("screenTitle", screen.getTitle().getString());
        } else {
            o.addProperty("screenClass", "");
            o.addProperty("screenTitle", "");
        }

        ClientLevel level = mc.level;
        if (level != null) {
            o.addProperty("dimension", level.dimension().identifier().toString());
            o.addProperty("loadedClientChunks", level.getChunkSource().getLoadedChunksCount());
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
        Screen screen = currentScreen(mc);
        if (screen == null) {
            o.addProperty("open", false);
            return o;
        }
        o.addProperty("open", true);
        o.addProperty("screenClass", screen.getClass().getName());
        o.addProperty("title", screen.getTitle().getString());

        if (screen instanceof AbstractContainerScreen<?> cs) {
            o.addProperty("menuClass", cs.getMenu().getClass().getName());
            o.addProperty("slotCount", cs.getMenu().slots.size());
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
            wo.addProperty("text", w.getMessage().getString());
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

        if ("screenshot".equals(type)) {
            return handleScreenshot(args);
        }

        return onRenderThread(() -> {
            Minecraft mc = Minecraft.getInstance();
            JsonObject result = new JsonObject();
            result.addProperty("action", type);

            switch (type) {
                case "open_inventory" -> {
                    if (mc.player == null) {
                        throw new IllegalStateException("Cannot open inventory: player not in world");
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
                        throw new IllegalStateException("No active screen");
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
                    result.addProperty("clicked", target.getMessage().getString());
                    result.addProperty("handled", handled);
                }
                case "key_press" -> {
                    int key = resolveKeyCode(args);
                    int modifiers = args.has("modifiers") ? args.get("modifiers").getAsInt() : 0;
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
                        throw new IllegalStateException("Cannot run command: not connected to a world");
                    }
                    String command = args.has("command") ? args.get("command").getAsString().trim() : "";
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
        Path outPath = Path.of(rawPath).toAbsolutePath();
        Path parent = outPath.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }

        Minecraft mc = Minecraft.getInstance();
        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                Screenshot.takeScreenshot(mc.gameRenderer.mainRenderTarget(), (NativeImage image) -> {
                    try (NativeImage img = image) {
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
        return future.get(RENDER_THREAD_TIMEOUT_SEC, TimeUnit.SECONDS);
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
            throw new IllegalStateException("Minecraft instance not initialized");
        }
        if (mc.isSameThread()) {
            return task.get();
        }
        CompletableFuture<T> future = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                future.complete(task.get());
            } catch (Throwable t) {
                future.completeExceptionally(t);
            }
        });
        return future.get(timeoutSeconds, TimeUnit.SECONDS);
    }
}
