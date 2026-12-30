package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.platform.NativeImage;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Comparator;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import javax.imageio.IIOImage;
import javax.imageio.ImageIO;
import javax.imageio.ImageWriteParam;
import javax.imageio.ImageWriter;
import javax.imageio.stream.ImageOutputStream;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Vulkan/RenderPearl-safe screenshot and visual-overlay perception service for MC 26.4.
 *
 * <p>Uses MC 26.4's asynchronous GPU-fenced readback:
 * {@code mc.gameRenderer.mainRenderTarget()} + {@code Screenshot.takeScreenshot(RenderTarget, int, Consumer<NativeImage>)}.
 * {@link NativeImage} pixels are copied and closed immediately on the render thread inside a
 * try-with-resources block; scaling, PNG/JPEG compression, and Base64 encoding run off-thread so
 * the render loop is never stalled.
 */
public final class VisionCaptureService {
    public static final String DEFAULT_FORMAT = "png";
    public static final float DEFAULT_JPEG_QUALITY = 0.85f;
    public static final long DEFAULT_TIMEOUT_MS = 5000L;
    public static final double DEFAULT_ENTITY_OVERLAY_RADIUS = 32.0;
    public static final int MAX_ENTITY_OVERLAY_HINTS = 24;

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.vision");
    private static volatile ExecutorService encodeExecutor;

    private static synchronized ExecutorService encodeExecutor() {
        ExecutorService exec = encodeExecutor;
        if (exec == null || exec.isShutdown()) {
            exec = Executors.newThreadPerTaskExecutor(
                    Thread.ofVirtual().name("oalgomind-vision-enc-", 0).factory()
            );
            encodeExecutor = exec;
        }
        return exec;
    }

    /** Stops the shared vision encode executor and waits briefly for in-flight tasks. */
    public static synchronized void shutdown() {
        ExecutorService exec = encodeExecutor;
        encodeExecutor = null;
        if (exec != null) {
            exec.shutdownNow();
            try {
                exec.awaitTermination(2, TimeUnit.SECONDS);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            }
        }
    }

    private final MindContext context;
    private final AtomicLong totalCaptures = new AtomicLong();
    private final AtomicLong totalFailures = new AtomicLong();
    private volatile long lastCaptureMs = 0L;
    private volatile int lastWidth = 0;
    private volatile int lastHeight = 0;
    private volatile String lastFormat = "";
    private volatile long lastTimestampMs = 0L;

    public VisionCaptureService() {
        this(MindContext.get(), true);
    }

    public VisionCaptureService(MindContext context, boolean registerInContext) {
        if (context == null) {
            throw new IllegalArgumentException("MindContext must not be null");
        }
        this.context = context;
        if (registerInContext) {
            register();
        }
    }

    /** Installs the service (and {@link PanoramaScanner} RPC) into the global {@link MindContext}. */
    public static VisionCaptureService install() {
        VisionCaptureService service = MindContext.get()
                .findService(VisionCaptureService.class)
                .orElseGet(VisionCaptureService::new);
        service.register();
        PanoramaScanner.registerRpc(MindContext.get());
        return service;
    }

    /** Registers this service and {@code vision.capture}, {@code vision.save}, {@code vision.info}. */
    public void register() {
        context.registerService(VisionCaptureService.class, this);
        context.registerRpc("vision.capture", this::rpcCapture);
        context.registerRpc("vision.save", this::rpcSave);
        context.registerRpc("vision.info", this::rpcInfo);
    }

    public record CaptureOptions(
            String format,
            int maxWidth,
            int maxHeight,
            float quality,
            int downscale,
            boolean includeOverlay,
            boolean includeBase64,
            long timeoutMs
    ) {
        public static CaptureOptions fromJson(JsonObject params, String defaultFormat, boolean defaultBase64) {
            String fmt = normalizeFormat(JsonUtil.getString(params, "format", defaultFormat));
            int maxW = JsonUtil.getInt(params, "maxWidth", JsonUtil.getInt(params, "width", 0));
            int maxH = JsonUtil.getInt(params, "maxHeight", JsonUtil.getInt(params, "height", 0));
            double rawQ = JsonUtil.getDouble(params, "quality", DEFAULT_JPEG_QUALITY);
            float q = normalizeQuality(rawQ);
            int downscale = JsonUtil.getInt(params, "downscale", 0);
            boolean overlay = JsonUtil.getBool(params, "overlay", true);
            boolean base64 = JsonUtil.getBool(params, "includeBase64", defaultBase64);
            long timeoutMs = Math.max(500L, Math.min(30_000L,
                    JsonUtil.getLong(params, "timeoutMs", DEFAULT_TIMEOUT_MS)));
            return new CaptureOptions(fmt, Math.max(0, maxW), Math.max(0, maxH), q, downscale, overlay, base64, timeoutMs);
        }
    }

    public record CapturedFrame(
            byte[] bytes,
            String format,
            String contentType,
            int width,
            int height,
            int sourceWidth,
            int sourceHeight,
            int effectiveDownscale,
            long captureMs,
            JsonObject overlay
    ) {
    }

    /**
     * Captures the current MC 26.4 framebuffer asynchronously.
     * Safe to invoke from any thread; queues GPU readback on the client render thread and encodes off-thread.
     */
    public CompletableFuture<CapturedFrame> captureAsync(CaptureOptions options) {
        CaptureOptions opts = options != null
                ? options
                : new CaptureOptions(DEFAULT_FORMAT, 0, 0, DEFAULT_JPEG_QUALITY, 0, true, true, DEFAULT_TIMEOUT_MS);
        long startNanos = System.nanoTime();
        CompletableFuture<CapturedFrame> result = new CompletableFuture<>();

        Minecraft mc;
        try {
            mc = Minecraft.getInstance();
        } catch (Throwable t) {
            totalFailures.incrementAndGet();
            result.completeExceptionally(new IllegalStateException("Minecraft client unavailable", t));
            return result;
        }
        if (mc == null) {
            totalFailures.incrementAndGet();
            result.completeExceptionally(new IllegalStateException("Minecraft client not initialized"));
            return result;
        }

        Runnable captureTask = () -> {
            try {
                RenderTarget target = mc.gameRenderer != null ? mc.gameRenderer.mainRenderTarget() : null;
                if (target == null || target.getColorTexture() == null || target.width <= 0 || target.height <= 0) {
                    fail(result, new IllegalStateException("Main render target is incomplete or unavailable"));
                    return;
                }

                int srcW = target.width;
                int srcH = target.height;
                int effectiveDownscale = selectSafeDownscale(srcW, srcH, opts.downscale(), opts.maxWidth(), opts.maxHeight());
                JsonObject overlay = opts.includeOverlay()
                        ? extractOverlay(mc, srcW, srcH, opts.maxWidth(), opts.maxHeight())
                        : null;

                Screenshot.takeScreenshot(target, effectiveDownscale, nativeImage -> {
                    int capW;
                    int capH;
                    int[] argbPixels;
                    try (NativeImage img = nativeImage) {
                        if (img == null || img.isClosed()) {
                            fail(result, new IllegalStateException("Screenshot callback received closed NativeImage"));
                            return;
                        }
                        capW = img.getWidth();
                        capH = img.getHeight();
                        argbPixels = img.getPixels();
                    } catch (Throwable t) {
                        fail(result, t);
                        return;
                    }

                    encodeExecutor().submit(() -> {
                        try {
                            int[] finalDims = computeScaledDimensions(capW, capH, opts.maxWidth(), opts.maxHeight());
                            byte[] encoded = encodeArgbToImageBytes(
                                    argbPixels, capW, capH, opts.format(),
                                    opts.maxWidth(), opts.maxHeight(), opts.quality()
                            );
                            long elapsedMs = Math.max(0L, (System.nanoTime() - startNanos) / 1_000_000L);
                            JsonObject updatedOverlay = overlay != null
                                    ? rescaleOverlayHints(overlay, srcW, srcH, finalDims[0], finalDims[1])
                                    : null;
                            recordSuccess(elapsedMs, finalDims[0], finalDims[1], opts.format());
                            result.complete(new CapturedFrame(
                                    encoded,
                                    opts.format(),
                                    contentTypeFor(opts.format()),
                                    finalDims[0],
                                    finalDims[1],
                                    srcW,
                                    srcH,
                                    effectiveDownscale,
                                    elapsedMs,
                                    updatedOverlay
                            ));
                        } catch (Throwable t) {
                            fail(result, t);
                        }
                    });
                });
            } catch (Throwable t) {
                fail(result, t);
            }
        };

        if (mc.isSameThread()) {
            captureTask.run();
        } else {
            mc.execute(captureTask);
        }
        return result;
    }

    /** Captures a frame and waits up to {@link CaptureOptions#timeoutMs()}. Must not be called on the render thread. */
    public CapturedFrame captureBlocking(CaptureOptions options) throws Exception {
        Minecraft mc = Minecraft.getInstance();
        if (mc != null && mc.isSameThread()) {
            throw new IllegalStateException("CAPTURE_REENTRANT: cannot block waiting for GPU fence on the render thread");
        }
        long timeoutMs = options != null ? options.timeoutMs() : DEFAULT_TIMEOUT_MS;
        return captureAsync(options).get(timeoutMs, TimeUnit.MILLISECONDS);
    }

    /** Convenience helper returning raw encoded image bytes for HTTP endpoints or callers. */
    public byte[] captureRawBytes(String format, int maxWidth, int maxHeight, float quality, int downscale) throws Exception {
        CaptureOptions opts = new CaptureOptions(
                normalizeFormat(format),
                Math.max(0, maxWidth),
                Math.max(0, maxHeight),
                normalizeQuality(quality),
                downscale,
                false,
                false,
                DEFAULT_TIMEOUT_MS
        );
        return captureBlocking(opts).bytes();
    }

    private JsonObject rpcCapture(JsonObject params) {
        try {
            CaptureOptions opts = CaptureOptions.fromJson(params, DEFAULT_FORMAT, true);
            CapturedFrame frame = captureBlocking(opts);
            JsonObject out = JsonUtil.ok();
            out.addProperty("format", frame.format());
            out.addProperty("contentType", frame.contentType());
            out.addProperty("width", frame.width());
            out.addProperty("height", frame.height());
            out.addProperty("sourceWidth", frame.sourceWidth());
            out.addProperty("sourceHeight", frame.sourceHeight());
            out.addProperty("downscale", frame.effectiveDownscale());
            out.addProperty("bytes", frame.bytes().length);
            out.addProperty("captureMs", frame.captureMs());
            if (opts.includeBase64()) {
                out.addProperty("base64", Base64.getEncoder().encodeToString(frame.bytes()));
            }
            if (frame.overlay() != null) {
                out.add("overlay", frame.overlay());
            }
            return out;
        } catch (Throwable t) {
            return JsonUtil.err("CAPTURE_FAILED", describeThrowable(t));
        }
    }

    private JsonObject rpcSave(JsonObject params) {
        String rawPath = JsonUtil.getString(params, "path", null);
        if (rawPath == null || rawPath.isBlank()) {
            return JsonUtil.err("INVALID_PARAMS", "Missing required string field 'path'");
        }
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null && mc.isSameThread()) {
                return JsonUtil.err("CAPTURE_REENTRANT", "vision.save cannot block on the render thread");
            }
            Path requested = Path.of(rawPath.trim());
            Path resolved = requested.isAbsolute() || mc == null || mc.gameDirectory == null
                    ? requested.toAbsolutePath().normalize()
                    : mc.gameDirectory.toPath().resolve(requested).toAbsolutePath().normalize();

            String inferredFormat = inferFormatFromPath(resolved, JsonUtil.getString(params, "format", null));
            CaptureOptions opts = CaptureOptions.fromJson(params, inferredFormat, false);

            // Zero-reencode fast path when saving full/evenly-downscaled PNG directly via NativeImage.writeToFile(Path).
            if ("png".equals(opts.format()) && opts.maxWidth() == 0 && opts.maxHeight() == 0) {
                return saveDirectPng(mc, resolved, opts);
            }

            CapturedFrame frame = captureBlocking(opts);
            writeBytesAtomically(resolved, frame.bytes());

            JsonObject out = JsonUtil.ok();
            out.addProperty("path", resolved.toString());
            out.addProperty("format", frame.format());
            out.addProperty("contentType", frame.contentType());
            out.addProperty("width", frame.width());
            out.addProperty("height", frame.height());
            out.addProperty("sourceWidth", frame.sourceWidth());
            out.addProperty("sourceHeight", frame.sourceHeight());
            out.addProperty("downscale", frame.effectiveDownscale());
            out.addProperty("bytes", frame.bytes().length);
            out.addProperty("captureMs", frame.captureMs());
            if (frame.overlay() != null) {
                out.add("overlay", frame.overlay());
            }
            publishVisionEvent("saved", resolved.toString(), frame.width(), frame.height(), frame.format());
            return out;
        } catch (Throwable t) {
            return JsonUtil.err("SAVE_FAILED", describeThrowable(t));
        }
    }

    private JsonObject saveDirectPng(Minecraft mc, Path targetPath, CaptureOptions opts) throws Exception {
        long startNanos = System.nanoTime();
        CompletableFuture<JsonObject> future = new CompletableFuture<>();
        if (mc == null) {
            throw new IllegalStateException("Minecraft client not initialized");
        }

        mc.execute(() -> {
            try {
                RenderTarget rt = mc.gameRenderer != null ? mc.gameRenderer.mainRenderTarget() : null;
                if (rt == null || rt.getColorTexture() == null || rt.width <= 0 || rt.height <= 0) {
                    fail(future, new IllegalStateException("Main render target is incomplete or unavailable"));
                    return;
                }
                int srcW = rt.width;
                int srcH = rt.height;
                int effDownscale = selectSafeDownscale(srcW, srcH, opts.downscale(), 0, 0);
                JsonObject overlay = opts.includeOverlay() ? extractOverlay(mc, srcW, srcH, 0, 0) : null;

                Screenshot.takeScreenshot(rt, effDownscale, nativeImage -> {
                    try (NativeImage img = nativeImage) {
                        if (img == null || img.isClosed()) {
                            fail(future, new IllegalStateException("Screenshot callback received closed NativeImage"));
                            return;
                        }
                        Path parent = targetPath.getParent();
                        if (parent != null) {
                            Files.createDirectories(parent);
                        }
                        img.writeToFile(targetPath);
                        int w = img.getWidth();
                        int h = img.getHeight();
                        long size = Files.size(targetPath);
                        long elapsedMs = Math.max(0L, (System.nanoTime() - startNanos) / 1_000_000L);
                        recordSuccess(elapsedMs, w, h, "png");
                        JsonObject out = JsonUtil.ok();
                        out.addProperty("path", targetPath.toString());
                        out.addProperty("format", "png");
                        out.addProperty("contentType", "image/png");
                        out.addProperty("width", w);
                        out.addProperty("height", h);
                        out.addProperty("sourceWidth", srcW);
                        out.addProperty("sourceHeight", srcH);
                        out.addProperty("downscale", effDownscale);
                        out.addProperty("bytes", size);
                        out.addProperty("captureMs", elapsedMs);
                        if (overlay != null) {
                            out.add("overlay", rescaleOverlayHints(overlay, srcW, srcH, w, h));
                        }
                        publishVisionEvent("saved", targetPath.toString(), w, h, "png");
                        future.complete(out);
                    } catch (Throwable t) {
                        fail(future, t);
                    }
                });
            } catch (Throwable t) {
                fail(future, t);
            }
        });

        return future.get(opts.timeoutMs(), TimeUnit.MILLISECONDS);
    }

    private JsonObject rpcInfo(JsonObject params) {
        JsonObject out = JsonUtil.ok();
        JsonArray formats = new JsonArray();
        formats.add("png");
        formats.add("jpeg");
        out.add("supportedFormats", formats);

        JsonObject stats = new JsonObject();
        stats.addProperty("totalCaptures", totalCaptures.get());
        stats.addProperty("totalFailures", totalFailures.get());
        stats.addProperty("lastCaptureMs", lastCaptureMs);
        stats.addProperty("lastWidth", lastWidth);
        stats.addProperty("lastHeight", lastHeight);
        stats.addProperty("lastFormat", lastFormat);
        stats.addProperty("lastTimestampMs", lastTimestampMs);
        out.add("stats", stats);

        Minecraft mc;
        try {
            mc = Minecraft.getInstance();
        } catch (Throwable t) {
            out.addProperty("available", false);
            out.addProperty("reason", describeThrowable(t));
            return out;
        }
        if (mc == null) {
            out.addProperty("available", false);
            out.addProperty("reason", "Minecraft instance is null");
            return out;
        }

        try {
            CompletableFuture<JsonObject> infoFuture = new CompletableFuture<>();
            Runnable probe = () -> {
                try {
                    RenderTarget rt = mc.gameRenderer != null ? mc.gameRenderer.mainRenderTarget() : null;
                    boolean available = rt != null && rt.getColorTexture() != null && rt.width > 0 && rt.height > 0;
                    out.addProperty("available", available);
                    out.addProperty("renderWidth", rt != null ? rt.width : 0);
                    out.addProperty("renderHeight", rt != null ? rt.height : 0);
                    if (mc.getWindow() != null) {
                        out.addProperty("windowWidth", mc.getWindow().getWidth());
                        out.addProperty("windowHeight", mc.getWindow().getHeight());
                        out.addProperty("guiWidth", mc.getWindow().getGuiScaledWidth());
                        out.addProperty("guiHeight", mc.getWindow().getGuiScaledHeight());
                    }
                    out.addProperty("fps", mc.getFps());
                    out.addProperty("inWorld", mc.level != null && mc.player != null);
                    out.addProperty("fov", readFov(mc));

                    Screen screen = mc.gui != null ? mc.gui.screen() : null;
                    if (screen != null) {
                        out.addProperty("screenClass", screen.getClass().getName());
                        out.addProperty("screenTitle", safeComponentText(screen.getTitle()));
                    } else {
                        out.addProperty("screenClass", "");
                        out.addProperty("screenTitle", "");
                    }

                    if (mc.gameRenderer != null && mc.gameRenderer.mainCamera() != null) {
                        Camera cam = mc.gameRenderer.mainCamera();
                        JsonObject camJson = new JsonObject();
                        camJson.addProperty("initialized", cam.isInitialized());
                        camJson.addProperty("detached", cam.isDetached());
                        Vec3 p = cam.position();
                        if (p != null) {
                            camJson.addProperty("x", p.x);
                            camJson.addProperty("y", p.y);
                            camJson.addProperty("z", p.z);
                        }
                        camJson.addProperty("yaw", cam.yRot());
                        camJson.addProperty("pitch", cam.xRot());
                        camJson.addProperty("fov", cam.getFov());
                        out.add("camera", camJson);
                    }
                    infoFuture.complete(out);
                } catch (Throwable t) {
                    infoFuture.completeExceptionally(t);
                }
            };
            if (mc.isSameThread()) {
                probe.run();
            } else {
                mc.execute(probe);
            }
            return infoFuture.get(2000L, TimeUnit.MILLISECONDS);
        } catch (Throwable t) {
            out.addProperty("available", false);
            out.addProperty("reason", describeThrowable(t));
            return out;
        }
    }

    /** Builds overlay metadata on the client render thread. */
    private static JsonObject extractOverlay(Minecraft mc, int srcW, int srcH, int reqMaxW, int reqMaxH) {
        JsonObject ov = new JsonObject();
        ov.addProperty("timestampMs", System.currentTimeMillis());
        ov.addProperty("fps", mc.getFps());
        ov.addProperty("renderWidth", srcW);
        ov.addProperty("renderHeight", srcH);

        Screen screen = mc.gui != null ? mc.gui.screen() : null;
        if (screen != null) {
            ov.addProperty("screenClass", screen.getClass().getName());
            ov.addProperty("screenTitle", safeComponentText(screen.getTitle()));
        } else {
            ov.addProperty("screenClass", "");
            ov.addProperty("screenTitle", "");
        }

        LocalPlayer player = mc.player;
        if (player != null) {
            JsonObject pJson = new JsonObject();
            Vec3 pos = player.position();
            pJson.addProperty("x", round3(pos.x));
            pJson.addProperty("y", round3(pos.y));
            pJson.addProperty("z", round3(pos.z));
            pJson.addProperty("yaw", round2(player.getYRot()));
            pJson.addProperty("pitch", round2(player.getXRot()));
            pJson.addProperty("health", round2(player.getHealth()));
            pJson.addProperty("maxHealth", round2(player.getMaxHealth()));
            ov.add("player", pJson);
        }

        ov.add("crosshair", describeCrosshairTarget(mc.hitResult, mc.level, mc.crosshairPickEntity));

        ClientLevel level = mc.level;
        Camera cam = mc.gameRenderer != null ? mc.gameRenderer.mainCamera() : null;
        if (level != null && cam != null && cam.isInitialized() && cam.position() != null) {
            double fov = cam.getFov() > 1.0f ? cam.getFov() : readFov(mc);
            Vec3 camPos = cam.position();
            ov.addProperty("fov", round2(fov));

            int projW = srcW;
            int projH = srcH;
            if (reqMaxW > 0 || reqMaxH > 0) {
                int[] dims = computeScaledDimensions(srcW, srcH, reqMaxW, reqMaxH);
                projW = dims[0];
                projH = dims[1];
            }

            List<Entity> candidates = new ArrayList<>();
            double maxDistSq = DEFAULT_ENTITY_OVERLAY_RADIUS * DEFAULT_ENTITY_OVERLAY_RADIUS;
            for (Entity entity : level.entitiesForRendering()) {
                if (entity == null || entity == player || entity.isRemoved() || !entity.isAlive() || entity.isInvisible()) {
                    continue;
                }
                Vec3 ePos = entity.position();
                double dx = ePos.x - camPos.x;
                double dy = ePos.y - camPos.y;
                double dz = ePos.z - camPos.z;
                if (dx * dx + dy * dy + dz * dz <= maxDistSq) {
                    candidates.add(entity);
                }
            }
            candidates.sort(Comparator.comparingDouble(e -> {
                Vec3 ep = e.position();
                double dx = ep.x - camPos.x;
                double dy = ep.y - camPos.y;
                double dz = ep.z - camPos.z;
                return dx * dx + dy * dy + dz * dz;
            }));

            JsonArray hints = new JsonArray();
            for (Entity entity : candidates) {
                if (hints.size() >= MAX_ENTITY_OVERLAY_HINTS) {
                    break;
                }
                AABB bb = entity.getBoundingBox();
                if (bb == null) {
                    continue;
                }
                JsonObject box = projectBoxToScreen(
                        camPos.x, camPos.y, camPos.z,
                        cam.yRot(), cam.xRot(), fov,
                        projW, projH,
                        bb.minX, bb.minY, bb.minZ,
                        bb.maxX, bb.maxY, bb.maxZ
                );
                if (box == null) {
                    continue;
                }
                Identifier typeKey = EntityType.getKey(entity.getType());
                box.addProperty("entityId", entity.getId());
                box.addProperty("uuid", entity.getUUID().toString());
                box.addProperty("type", typeKey != null ? typeKey.toString() : "unknown");
                box.addProperty("name", safeComponentText(entity.getName()));
                Vec3 ep = entity.position();
                double dist = Math.sqrt(
                        (ep.x - camPos.x) * (ep.x - camPos.x)
                                + (ep.y - camPos.y) * (ep.y - camPos.y)
                                + (ep.z - camPos.z) * (ep.z - camPos.z)
                );
                box.addProperty("distance", round2(dist));
                if (entity instanceof LivingEntity living) {
                    box.addProperty("hp", round2(living.getHealth()));
                    box.addProperty("maxHp", round2(living.getMaxHealth()));
                }
                hints.add(box);
            }
            ov.add("entities", hints);
            ov.addProperty("entityHintRefWidth", projW);
            ov.addProperty("entityHintRefHeight", projH);
        } else {
            ov.add("entities", new JsonArray());
        }
        return ov;
    }

    private static JsonObject describeCrosshairTarget(HitResult hit, ClientLevel level, Entity pickEntity) {
        JsonObject target = new JsonObject();
        if (hit == null || hit.getType() == HitResult.Type.MISS) {
            target.addProperty("type", "MISS");
            return target;
        }
        target.addProperty("type", hit.getType().name());
        Vec3 loc = hit.getLocation();
        if (loc != null) {
            target.addProperty("x", round3(loc.x));
            target.addProperty("y", round3(loc.y));
            target.addProperty("z", round3(loc.z));
        }
        if (hit instanceof BlockHitResult bhr) {
            BlockPos bp = bhr.getBlockPos();
            target.addProperty("blockX", bp.getX());
            target.addProperty("blockY", bp.getY());
            target.addProperty("blockZ", bp.getZ());
            target.addProperty("face", bhr.getDirection() != null ? bhr.getDirection().getName() : "");
            if (level != null) {
                BlockState state = level.getBlockState(bp);
                Identifier id = BuiltInRegistries.BLOCK.getKey(state.getBlock());
                target.addProperty("blockId", id != null ? id.toString() : "unknown");
            }
        } else if (hit instanceof EntityHitResult ehr) {
            Entity e = ehr.getEntity() != null ? ehr.getEntity() : pickEntity;
            if (e != null) {
                Identifier id = EntityType.getKey(e.getType());
                target.addProperty("entityId", e.getId());
                target.addProperty("uuid", e.getUUID().toString());
                target.addProperty("entityType", id != null ? id.toString() : "unknown");
                target.addProperty("name", safeComponentText(e.getName()));
            }
        }
        return target;
    }

    private static JsonObject rescaleOverlayHints(JsonObject overlay, int srcW, int srcH, int finalW, int finalH) {
        if (overlay == null || !overlay.has("entities") || !overlay.has("entityHintRefWidth")) {
            return overlay;
        }
        int refW = JsonUtil.getInt(overlay, "entityHintRefWidth", finalW);
        int refH = JsonUtil.getInt(overlay, "entityHintRefHeight", finalH);
        if (refW <= 0 || refH <= 0 || (refW == finalW && refH == finalH)) {
            overlay.remove("entityHintRefWidth");
            overlay.remove("entityHintRefHeight");
            return overlay;
        }
        double sx = (double) finalW / refW;
        double sy = (double) finalH / refH;
        JsonArray entities = overlay.getAsJsonArray("entities");
        for (int i = 0; i < entities.size(); i++) {
            JsonObject box = entities.get(i).getAsJsonObject();
            int x = (int) Math.round(JsonUtil.getDouble(box, "x", 0) * sx);
            int y = (int) Math.round(JsonUtil.getDouble(box, "y", 0) * sy);
            int w = (int) Math.round(JsonUtil.getDouble(box, "w", 0) * sx);
            int h = (int) Math.round(JsonUtil.getDouble(box, "h", 0) * sy);
            box.addProperty("x", x);
            box.addProperty("y", y);
            box.addProperty("w", w);
            box.addProperty("h", h);
        }
        overlay.remove("entityHintRefWidth");
        overlay.remove("entityHintRefHeight");
        return overlay;
    }

    /**
     * Pure static helper: projects a world-space AABB into screen-space pixel coordinates using
     * Minecraft's yaw/pitch convention ({@code yaw=0} -> {@code +Z}, {@code yaw=-90} -> {@code +X},
     * {@code pitch=+90} -> down). Returns {@code null} if the box is fully behind the camera or
     * outside the viewport.
     */
    public static JsonObject projectBoxToScreen(
            double camX, double camY, double camZ,
            double yawDeg, double pitchDeg, double verticalFovDeg,
            int screenW, int screenH,
            double minX, double minY, double minZ,
            double maxX, double maxY, double maxZ
    ) {
        if (screenW <= 0 || screenH <= 0 || verticalFovDeg <= 1.0 || verticalFovDeg >= 179.0) {
            return null;
        }
        double yawRad = Math.toRadians(yawDeg);
        double pitchRad = Math.toRadians(pitchDeg);
        double sinY = Math.sin(yawRad);
        double cosY = Math.cos(yawRad);
        double sinP = Math.sin(pitchRad);
        double cosP = Math.cos(pitchRad);

        // Minecraft forward vector: (-sinY * cosP, -sinP, cosY * cosP)
        double fwdX = -sinY * cosP;
        double fwdY = -sinP;
        double fwdZ = cosY * cosP;

        // Singularity-free right vector (matches cross(forward, worldUp) normalized)
        double rightX = -cosY;
        double rightY = 0.0;
        double rightZ = -sinY;

        // Orthonormal up = cross(right, forward)
        double upX = rightY * fwdZ - rightZ * fwdY;
        double upY = rightZ * fwdX - rightX * fwdZ;
        double upZ = rightX * fwdY - rightY * fwdX;

        double tanHalfV = Math.tan(Math.toRadians(verticalFovDeg) * 0.5);
        double tanHalfH = tanHalfV * ((double) screenW / (double) screenH);

        double[] xs = {minX, maxX};
        double[] ys = {minY, maxY};
        double[] zs = {minZ, maxZ};

        double sxMin = Double.POSITIVE_INFINITY;
        double syMin = Double.POSITIVE_INFINITY;
        double sxMax = Double.NEGATIVE_INFINITY;
        double syMax = Double.NEGATIVE_INFINITY;
        int visibleCorners = 0;

        for (double cx : xs) {
            for (double cy : ys) {
                for (double cz : zs) {
                    double dx = cx - camX;
                    double dy = cy - camY;
                    double dz = cz - camZ;

                    double zCam = dx * fwdX + dy * fwdY + dz * fwdZ;
                    if (zCam <= 0.05) {
                        continue;
                    }
                    double xCam = dx * rightX + dy * rightY + dz * rightZ;
                    double yCam = dx * upX + dy * upY + dz * upZ;

                    double ndcX = xCam / (zCam * tanHalfH);
                    double ndcY = yCam / (zCam * tanHalfV);

                    double px = (ndcX + 1.0) * 0.5 * screenW;
                    double py = (1.0 - ndcY) * 0.5 * screenH;
                    sxMin = Math.min(sxMin, px);
                    syMin = Math.min(syMin, py);
                    sxMax = Math.max(sxMax, px);
                    syMax = Math.max(syMax, py);
                    visibleCorners++;
                }
            }
        }

        if (visibleCorners == 0) {
            return null;
        }
        int x0 = (int) Math.max(0, Math.floor(sxMin));
        int y0 = (int) Math.max(0, Math.floor(syMin));
        int x1 = (int) Math.min(screenW, Math.ceil(sxMax));
        int y1 = (int) Math.min(screenH, Math.ceil(syMax));
        if (x1 <= x0 || y1 <= y0) {
            return null;
        }
        JsonObject box = new JsonObject();
        box.addProperty("x", x0);
        box.addProperty("y", y0);
        box.addProperty("w", x1 - x0);
        box.addProperty("h", y1 - y0);
        return box;
    }

    /**
     * Pure static helper: selects the largest safe GPU downscale factor that evenly divides BOTH
     * {@code width} and {@code height} (required by MC 26.4 {@code Screenshot.takeScreenshot}).
     */
    public static int selectSafeDownscale(int width, int height, int requestedDownscale, int maxWidth, int maxHeight) {
        if (width <= 0 || height <= 0) {
            return 1;
        }
        if (requestedDownscale > 1) {
            for (int d = Math.min(requestedDownscale, 8); d >= 1; d--) {
                if (width % d == 0 && height % d == 0) {
                    return d;
                }
            }
            return 1;
        }
        if (requestedDownscale == 1) {
            return 1;
        }
        if (maxWidth <= 0 && maxHeight <= 0) {
            return 1;
        }
        int[] target = computeScaledDimensions(width, height, maxWidth, maxHeight);
        int chosen = 1;
        for (int d = 2; d <= 4; d++) {
            if (width % d == 0 && height % d == 0) {
                int dw = width / d;
                int dh = height / d;
                if (dw >= target[0] && dh >= target[1]) {
                    chosen = d;
                }
            }
        }
        return chosen;
    }

    /** Pure static helper: computes aspect-preserving target dimensions within {@code maxW x maxH}. */
    public static int[] computeScaledDimensions(int srcW, int srcH, int maxW, int maxH) {
        int safeW = Math.max(1, srcW);
        int safeH = Math.max(1, srcH);
        if (maxW <= 0 && maxH <= 0) {
            return new int[]{safeW, safeH};
        }
        double scale = 1.0;
        if (maxW > 0 && safeW > maxW) {
            scale = Math.min(scale, (double) maxW / safeW);
        }
        if (maxH > 0 && safeH > maxH) {
            scale = Math.min(scale, (double) maxH / safeH);
        }
        if (scale >= 1.0) {
            return new int[]{safeW, safeH};
        }
        int outW = Math.max(1, (int) Math.round(safeW * scale));
        int outH = Math.max(1, (int) Math.round(safeH * scale));
        return new int[]{outW, outH};
    }

    /** Pure static helper: converts packed ARGB pixels to scaled PNG or JPEG bytes. */
    public static byte[] encodeArgbToImageBytes(
            int[] argbPixels, int srcW, int srcH,
            String format, int maxWidth, int maxHeight, float quality
    ) throws IOException {
        if (argbPixels == null || argbPixels.length < srcW * srcH) {
            throw new IllegalArgumentException("Invalid pixel array for " + srcW + "x" + srcH);
        }
        BufferedImage img = new BufferedImage(srcW, srcH, BufferedImage.TYPE_INT_RGB);
        int[] rgb = new int[srcW * srcH];
        for (int i = 0; i < rgb.length; i++) {
            rgb[i] = argbPixels[i] & 0x00FFFFFF;
        }
        img.setRGB(0, 0, srcW, srcH, rgb, 0, srcW);

        int[] dims = computeScaledDimensions(srcW, srcH, maxWidth, maxHeight);
        BufferedImage finalImg = (dims[0] == srcW && dims[1] == srcH)
                ? img
                : scaleBufferedImage(img, dims[0], dims[1]);
        return encodeBufferedImage(finalImg, format, quality);
    }

    /** Encodes a {@link BufferedImage} as PNG or JPEG bytes (always disposing any {@link ImageWriter}). */
    public static byte[] encodeBufferedImage(BufferedImage image, String format, float quality) throws IOException {
        String fmt = normalizeFormat(format);
        BufferedImage rgbImage = image.getType() == BufferedImage.TYPE_INT_RGB
                ? image
                : toRgbImage(image);
        ByteArrayOutputStream baos = new ByteArrayOutputStream(Math.max(4096, rgbImage.getWidth() * rgbImage.getHeight() / 4));
        if ("png".equals(fmt)) {
            ImageIO.write(rgbImage, "png", baos);
            return baos.toByteArray();
        }
        Iterator<ImageWriter> writers = ImageIO.getImageWritersByFormatName("jpeg");
        if (!writers.hasNext()) {
            throw new IOException("No JPEG ImageWriter available");
        }
        ImageWriter writer = writers.next();
        try (ImageOutputStream ios = ImageIO.createImageOutputStream(baos)) {
            writer.setOutput(ios);
            ImageWriteParam param = writer.getDefaultWriteParam();
            if (param.canWriteCompressed()) {
                param.setCompressionMode(ImageWriteParam.MODE_EXPLICIT);
                param.setCompressionQuality(normalizeQuality(quality));
            }
            writer.write(null, new IIOImage(rgbImage, null, null), param);
        } finally {
            writer.dispose();
        }
        return baos.toByteArray();
    }

    public static BufferedImage scaleBufferedImage(BufferedImage src, int targetW, int targetH) {
        BufferedImage dst = new BufferedImage(targetW, targetH, BufferedImage.TYPE_INT_RGB);
        Graphics2D g = dst.createGraphics();
        try {
            g.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR);
            g.setRenderingHint(RenderingHints.KEY_RENDERING, RenderingHints.VALUE_RENDER_QUALITY);
            g.drawImage(src, 0, 0, targetW, targetH, null);
        } finally {
            g.dispose();
        }
        return dst;
    }

    public static String normalizeFormat(String format) {
        if (format == null || format.isBlank()) {
            return DEFAULT_FORMAT;
        }
        String f = format.trim().toLowerCase(Locale.ROOT);
        if ("jpg".equals(f) || "jpeg".equals(f)) {
            return "jpeg";
        }
        return "png";
    }

    public static String contentTypeFor(String format) {
        return "jpeg".equals(normalizeFormat(format)) ? "image/jpeg" : "image/png";
    }

    public static float normalizeQuality(double quality) {
        if (!Double.isFinite(quality)) {
            return DEFAULT_JPEG_QUALITY;
        }
        double q = quality > 1.0 ? quality / 100.0 : quality;
        return (float) Math.max(0.1, Math.min(1.0, q));
    }

    static void writeBytesAtomically(Path target, byte[] bytes) throws IOException {
        Path parent = target.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        Path tmp = target.resolveSibling(target.getFileName().toString() + ".tmp");
        Files.write(tmp, bytes);
        try {
            Files.move(tmp, target, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (AtomicMoveNotSupportedException ignored) {
            Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
        }
    }

    private static BufferedImage toRgbImage(BufferedImage src) {
        BufferedImage rgb = new BufferedImage(src.getWidth(), src.getHeight(), BufferedImage.TYPE_INT_RGB);
        Graphics2D g = rgb.createGraphics();
        try {
            g.drawImage(src, 0, 0, null);
        } finally {
            g.dispose();
        }
        return rgb;
    }

    private static String inferFormatFromPath(Path path, String explicitFormat) {
        if (explicitFormat != null && !explicitFormat.isBlank()) {
            return normalizeFormat(explicitFormat);
        }
        String name = path.getFileName() != null ? path.getFileName().toString().toLowerCase(Locale.ROOT) : "";
        if (name.endsWith(".jpg") || name.endsWith(".jpeg")) {
            return "jpeg";
        }
        return "png";
    }

    private static double readFov(Minecraft mc) {
        try {
            if (mc.options != null && mc.options.fov() != null) {
                Integer val = mc.options.fov().get();
                if (val != null) {
                    return val;
                }
            }
        } catch (Throwable ignored) {
        }
        return 70.0;
    }

    private static String safeComponentText(Component c) {
        try {
            return c != null ? c.getString() : "";
        } catch (Throwable ignored) {
            return "";
        }
    }

    private void recordSuccess(long elapsedMs, int width, int height, String format) {
        totalCaptures.incrementAndGet();
        lastCaptureMs = elapsedMs;
        lastWidth = width;
        lastHeight = height;
        lastFormat = format;
        lastTimestampMs = System.currentTimeMillis();
    }

    private void fail(CompletableFuture<?> future, Throwable t) {
        totalFailures.incrementAndGet();
        LOG.warn("[oalgomind] Vision capture failed: {}", describeThrowable(t));
        future.completeExceptionally(t);
    }

    private void publishVisionEvent(String action, String path, int width, int height, String format) {
        JsonObject data = new JsonObject();
        data.addProperty("action", action);
        data.addProperty("path", path);
        data.addProperty("width", width);
        data.addProperty("height", height);
        data.addProperty("format", format);
        context.publish("vision", "INFO", data);
    }

    private static double round2(double v) {
        return Double.isFinite(v) ? Math.round(v * 100.0) / 100.0 : 0.0;
    }

    private static double round3(double v) {
        return Double.isFinite(v) ? Math.round(v * 1000.0) / 1000.0 : 0.0;
    }

    private static String describeThrowable(Throwable t) {
        Throwable cause = t;
        while (cause.getCause() != null && cause.getCause() != cause
                && (cause instanceof java.util.concurrent.ExecutionException
                || cause instanceof java.util.concurrent.CompletionException)) {
            cause = cause.getCause();
        }
        String msg = cause.getMessage();
        return (msg != null && !msg.isBlank()) ? msg : cause.getClass().getSimpleName();
    }
}
