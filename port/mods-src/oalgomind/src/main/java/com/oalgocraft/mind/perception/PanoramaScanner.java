package com.oalgocraft.mind.perception;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.api.MindContext;
import com.oalgocraft.mind.api.MindTask;
import com.oalgocraft.mind.core.TaskManager;
import java.awt.Color;
import java.awt.Font;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Base64;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;
import javax.imageio.ImageIO;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.projectile.ProjectileUtil;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Multi-angle visual panorama scanner implemented as a cancellable {@link MindTask}.
 *
 * <p>Smoothly sweeps the player's camera across {@code N} yaw angles (default 4 cardinal or 8 octants)
 * and optional pitch rings, waits {@code settleFrames} client ticks per orientation so the renderer
 * settles cleanly, captures downscaled Vulkan/RenderPearl-safe frames via {@link VisionCaptureService}
 * alongside block/entity raycast probes, stitches an annotated contact sheet off-thread, and always
 * restores the original player yaw/pitch on completion, failure, or cancellation.
 */
public final class PanoramaScanner implements MindTask {
    public static final String TASK_TYPE = "vision.panorama";
    public static final int DEFAULT_ANGLES = 4;
    public static final int DEFAULT_SETTLE_FRAMES = 3;
    public static final int DEFAULT_DOWNSCALE = 2;
    public static final int DEFAULT_TILE_MAX_W = 384;
    public static final int DEFAULT_TILE_MAX_H = 216;
    public static final float DEFAULT_QUALITY = 0.78f;
    public static final double DEFAULT_RAYCAST_DIST = 48.0;
    private static final int PER_VIEW_TIMEOUT_TICKS = 100;
    private static final Color SHEET_BG_COLOR = new Color(18, 20, 26);
    private static final Color BADGE_BG_COLOR = new Color(0, 0, 0, 175);
    private static final Color BADGE_FG_COLOR = new Color(235, 245, 255);
    private static final Font BADGE_FONT = new Font(Font.MONOSPACED, Font.BOLD, 12);

    private static final Logger LOG = LoggerFactory.getLogger("oalgomind.vision");
    private static volatile ExecutorService stitchExecutor;

    private static synchronized ExecutorService stitchExecutor() {
        ExecutorService exec = stitchExecutor;
        if (exec == null || exec.isShutdown()) {
            exec = Executors.newThreadPerTaskExecutor(
                    Thread.ofVirtual().name("oalgomind-pano-", 0).factory()
            );
            stitchExecutor = exec;
        }
        return exec;
    }

    /** Stops the shared panorama stitch executor and waits briefly for in-flight tasks. */
    public static synchronized void shutdown() {
        ExecutorService exec = stitchExecutor;
        stitchExecutor = null;
        if (exec != null) {
            exec.shutdownNow();
            try {
                exec.awaitTermination(2, TimeUnit.SECONDS);
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
            }
        }
    }

    public record ViewSpec(int index, double yawDeg, double pitchDeg) {
    }

    public record TileInput(BufferedImage image, String label) {
    }

    private record RawTileInput(byte[] encodedBytes, int viewIndex, String label) {
    }

    public record Config(
            int angles,
            double[] pitches,
            Double explicitStartYaw,
            boolean relative,
            int settleFrames,
            int downscale,
            int maxWidth,
            int maxHeight,
            float quality,
            String format,
            double raycastDistance,
            boolean includeBase64,
            boolean contactSheet,
            String saveDir
    ) {
        public static Config fromJson(JsonObject params) {
            int angles = Math.max(1, Math.min(16, JsonUtil.getInt(params, "angles", DEFAULT_ANGLES)));
            double[] pitches = parsePitches(params);
            boolean relative = JsonUtil.getBool(params, "relative", true);
            Double startYaw = null;
            if (params != null && params.has("startYaw") && !params.get("startYaw").isJsonNull()) {
                startYaw = JsonUtil.getDouble(params, "startYaw", 0.0);
            } else if (params != null && params.has("yawOffset") && !params.get("yawOffset").isJsonNull()) {
                startYaw = JsonUtil.getDouble(params, "yawOffset", 0.0);
            }
            int settle = Math.max(1, Math.min(10, JsonUtil.getInt(params, "settleFrames", DEFAULT_SETTLE_FRAMES)));
            int downscale = Math.max(1, Math.min(8, JsonUtil.getInt(params, "downscale", DEFAULT_DOWNSCALE)));
            int maxW = Math.max(64, Math.min(1920, JsonUtil.getInt(params, "maxWidth", DEFAULT_TILE_MAX_W)));
            int maxH = Math.max(64, Math.min(1080, JsonUtil.getInt(params, "maxHeight", DEFAULT_TILE_MAX_H)));
            float quality = VisionCaptureService.normalizeQuality(JsonUtil.getDouble(params, "quality", DEFAULT_QUALITY));
            String format = VisionCaptureService.normalizeFormat(JsonUtil.getString(params, "format", "jpeg"));
            double rayDist = Math.max(1.0, Math.min(128.0, JsonUtil.getDouble(params, "raycastDistance", DEFAULT_RAYCAST_DIST)));
            boolean includeBase64 = JsonUtil.getBool(params, "includeBase64", true);
            boolean contactSheet = JsonUtil.getBool(params, "contactSheet", true);
            String saveDir = JsonUtil.getString(params, "saveDir", null);
            return new Config(
                    angles, pitches, startYaw, relative, settle, downscale,
                    maxW, maxH, quality, format, rayDist, includeBase64, contactSheet, saveDir
            );
        }

        private static double[] parsePitches(JsonObject params) {
            if (params != null && params.has("pitches") && params.get("pitches").isJsonArray()) {
                JsonArray arr = params.getAsJsonArray("pitches");
                int n = arr.size();
                if (n > 0) {
                    double[] tmp = new double[n];
                    int count = 0;
                    for (int i = 0; i < n; i++) {
                        try {
                            double v = arr.get(i).getAsDouble();
                            if (Double.isFinite(v)) {
                                tmp[count++] = clampPitch(v);
                            }
                        } catch (Exception ignored) {
                        }
                    }
                    if (count > 0) {
                        return count == n ? tmp : Arrays.copyOf(tmp, count);
                    }
                }
            }
            if (params != null && params.has("pitch") && !params.get("pitch").isJsonNull()) {
                return new double[]{clampPitch(JsonUtil.getDouble(params, "pitch", 0.0))};
            }
            return new double[]{0.0};
        }
    }

    private enum Phase {
        INIT,
        AIM,
        SETTLE,
        CAPTURING,
        STITCHING,
        DONE
    }

    private final String id = "pano-" + UUID.randomUUID().toString().substring(0, 8);
    private final MindContext context;
    private final VisionCaptureService vision;
    private final Config config;
    private final CompletableFuture<JsonObject> completionFuture = new CompletableFuture<>();
    private final AtomicReference<Status> status = new AtomicReference<>(Status.PENDING);
    private final AtomicBoolean poseCaptured = new AtomicBoolean(false);
    private final AtomicBoolean poseRestored = new AtomicBoolean(false);
    private final List<JsonObject> viewsJson = new ArrayList<>();
    private final List<RawTileInput> stitchTiles = new ArrayList<>();

    private volatile Phase phase = Phase.INIT;
    private volatile String errorMessage = "";
    private volatile JsonObject finalResult = new JsonObject();
    private volatile double progress = 0.0;

    private float origYaw;
    private float origPitch;
    private float origYRotO;
    private float origXRotO;
    private float origHeadYaw;
    private float origHeadYawO;

    private List<ViewSpec> schedule = List.of();
    private int currentIndex = 0;
    private int settleRemaining = 0;
    private int captureWaitTicks = 0;
    private CompletableFuture<VisionCaptureService.CapturedFrame> inflightCapture;
    private JsonObject inflightRaycast;
    private CompletableFuture<JsonObject> inflightStitch;
    private Path resolvedSaveDir;
    private long startedAtMs = 0L;

    public PanoramaScanner(MindContext context, VisionCaptureService vision, Config config) {
        this.context = context != null ? context : MindContext.get();
        this.vision = vision;
        this.config = config;
    }

    /** Registers the {@code vision.panorama} RPC in the given {@link MindContext}. */
    public static void registerRpc(MindContext context) {
        MindContext ctx = context != null ? context : MindContext.get();
        ctx.registerRpc("vision.panorama", params -> handleRpcPanorama(ctx, params));
    }

    private static JsonObject handleRpcPanorama(MindContext ctx, JsonObject params) {
        TaskManager taskManager = ctx.findService(TaskManager.class).orElse(null);
        if (taskManager == null) {
            return JsonUtil.err("SERVICE_UNAVAILABLE", "TaskManager is not registered");
        }
        VisionCaptureService vision = ctx.findService(VisionCaptureService.class).orElse(null);
        if (vision == null) {
            return JsonUtil.err("SERVICE_UNAVAILABLE", "VisionCaptureService is not registered");
        }
        Config cfg = Config.fromJson(params);
        boolean wait = JsonUtil.getBool(params, "wait", false);
        long timeoutMs = Math.max(2000L, Math.min(120_000L, JsonUtil.getLong(params, "timeoutMs", 30_000L)));

        Minecraft mc = null;
        try {
            mc = Minecraft.getInstance();
        } catch (Throwable ignored) {
        }
        if (wait && mc != null && mc.isSameThread()) {
            return JsonUtil.err("CAPTURE_REENTRANT", "vision.panorama with wait=true cannot block on the render thread");
        }

        PanoramaScanner scanner = new PanoramaScanner(ctx, vision, cfg);
        String taskId = taskManager.submit(scanner, true);
        int totalViews = cfg.angles() * cfg.pitches().length;

        if (!wait) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("taskId", taskId);
            out.addProperty("type", TASK_TYPE);
            out.addProperty("status", scanner.status().name());
            out.addProperty("angles", cfg.angles());
            out.addProperty("pitchRings", cfg.pitches().length);
            out.addProperty("totalViews", totalViews);
            return out;
        }

        try {
            return scanner.completionFuture.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (Throwable t) {
            scanner.cancel();
            return JsonUtil.err("PANORAMA_TIMEOUT", t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
        }
    }

    @Override
    public String id() {
        return id;
    }

    @Override
    public String type() {
        return TASK_TYPE;
    }

    @Override
    public Status status() {
        return status.get();
    }

    @Override
    public double progress() {
        return progress;
    }

    @Override
    public String errorMessage() {
        return errorMessage;
    }

    @Override
    public JsonObject resultJson() {
        return finalResult != null ? finalResult.deepCopy() : new JsonObject();
    }

    @Override
    public void tick(Minecraft mc) {
        if (isDone()) {
            return;
        }
        if (mc == null || mc.level == null || mc.player == null) {
            finishFailure(mc, "Player or level not available for panorama scan");
            return;
        }

        LocalPlayer player = mc.player;
        try {
            switch (phase) {
                case INIT -> initScan(mc, player);
                case AIM -> applyViewAngle(player);
                case SETTLE -> tickSettle(mc, player);
                case CAPTURING -> tickCapturing(mc);
                case STITCHING -> tickStitching(mc);
                case DONE -> {
                }
            }
        } catch (Throwable t) {
            finishFailure(mc, t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
        }
    }

    @Override
    public void cancel() {
        JsonObject err = JsonUtil.err("CANCELLED", "Panorama scan cancelled");
        err.addProperty("taskId", id);
        synchronized (status) {
            Status prev = status.get();
            if (prev == Status.SUCCEEDED || prev == Status.FAILED || prev == Status.CANCELLED) {
                return;
            }
            phase = Phase.DONE;
            errorMessage = "Cancelled";
            finalResult = err;
            status.set(Status.CANCELLED);
        }
        CompletableFuture<?> cap = inflightCapture;
        if (cap != null) {
            cap.cancel(false);
        }
        CompletableFuture<?> st = inflightStitch;
        if (st != null) {
            st.cancel(false);
        }
        clearTiles();
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null) {
                if (mc.isSameThread()) {
                    restorePoseIfNeeded(mc);
                } else {
                    mc.execute(() -> restorePoseIfNeeded(mc));
                }
            }
        } catch (Throwable ignored) {
        }
        completionFuture.complete(err);
        publishEvent("panorama_cancelled", "INFO", err);
    }

    private void initScan(Minecraft mc, LocalPlayer player) {
        synchronized (status) {
            if (status.get() != Status.PENDING) {
                return;
            }
            status.set(Status.RUNNING);
        }
        startedAtMs = System.currentTimeMillis();
        origYaw = player.getYRot();
        origPitch = player.getXRot();
        origYRotO = player.yRotO;
        origXRotO = player.xRotO;
        origHeadYaw = player.getYHeadRot();
        origHeadYawO = player.yHeadRotO;
        poseCaptured.set(true);

        double startYaw;
        if (config.explicitStartYaw() != null) {
            startYaw = config.relative() ? origYaw + config.explicitStartYaw() : config.explicitStartYaw();
        } else {
            startYaw = config.relative() ? origYaw : 0.0;
        }
        schedule = buildViewSchedule(startYaw, config.angles(), config.pitches());
        if (schedule.isEmpty()) {
            finishFailure(mc, "Empty panorama view schedule");
            return;
        }

        if (config.saveDir() != null && !config.saveDir().isBlank()) {
            Path p = Path.of(config.saveDir().trim());
            resolvedSaveDir = p.isAbsolute() || mc.gameDirectory == null
                    ? p.toAbsolutePath().normalize()
                    : mc.gameDirectory.toPath().resolve(p).toAbsolutePath().normalize();
        }

        currentIndex = 0;
        progress = 0.02;
        phase = Phase.AIM;
    }

    private void applyViewAngle(LocalPlayer player) {
        ViewSpec view = schedule.get(currentIndex);
        forcePlayerAngles(player, (float) view.yawDeg(), (float) view.pitchDeg());
        settleRemaining = config.settleFrames();
        phase = Phase.SETTLE;
    }

    private void tickSettle(Minecraft mc, LocalPlayer player) {
        ViewSpec view = schedule.get(currentIndex);
        forcePlayerAngles(player, (float) view.yawDeg(), (float) view.pitchDeg());
        settleRemaining--;
        if (settleRemaining > 0) {
            return;
        }
        inflightRaycast = probeRaycast(mc.level, player, config.raycastDistance());
        VisionCaptureService.CaptureOptions opts = new VisionCaptureService.CaptureOptions(
                config.format(),
                config.maxWidth(),
                config.maxHeight(),
                config.quality(),
                config.downscale(),
                false,
                config.includeBase64(),
                VisionCaptureService.DEFAULT_TIMEOUT_MS
        );
        inflightCapture = vision.captureAsync(opts);
        captureWaitTicks = 0;
        phase = Phase.CAPTURING;
    }

    private void tickCapturing(Minecraft mc) {
        if (inflightCapture == null) {
            finishFailure(mc, "Missing in-flight panorama capture future");
            return;
        }
        if (!inflightCapture.isDone()) {
            captureWaitTicks++;
            if (captureWaitTicks > PER_VIEW_TIMEOUT_TICKS) {
                inflightCapture.cancel(false);
                finishFailure(mc, "Timed out waiting for frame capture at view " + currentIndex);
            }
            return;
        }

        VisionCaptureService.CapturedFrame frame;
        try {
            frame = inflightCapture.join();
        } catch (Throwable t) {
            finishFailure(mc, "Capture failed at view " + currentIndex + ": " + t.getMessage());
            return;
        } finally {
            inflightCapture = null;
        }

        ViewSpec view = schedule.get(currentIndex);
        JsonObject viewObj = new JsonObject();
        viewObj.addProperty("index", view.index());
        viewObj.addProperty("yaw", round2(view.yawDeg()));
        viewObj.addProperty("pitch", round2(view.pitchDeg()));
        viewObj.addProperty("width", frame.width());
        viewObj.addProperty("height", frame.height());
        viewObj.addProperty("format", frame.format());
        viewObj.addProperty("contentType", frame.contentType());
        viewObj.addProperty("captureMs", frame.captureMs());
        viewObj.add("raycast", inflightRaycast != null ? inflightRaycast : new JsonObject());

        if (config.includeBase64()) {
            viewObj.addProperty("base64", Base64.getEncoder().encodeToString(frame.bytes()));
        }

        String label = formatTileLabel(view, inflightRaycast);
        viewObj.addProperty("label", label);

        if (resolvedSaveDir != null) {
            String ext = "jpeg".equals(frame.format()) ? "jpg" : "png";
            Path tilePath = resolvedSaveDir.resolve(String.format(Locale.ROOT,
                    "pano_%s_%02d_y%d_p%d.%s",
                    id, view.index(), Math.round(view.yawDeg()), Math.round(view.pitchDeg()), ext));
            try {
                VisionCaptureService.writeBytesAtomically(tilePath, frame.bytes());
                viewObj.addProperty("path", tilePath.toString());
            } catch (IOException e) {
                LOG.warn("[oalgomind] Failed saving panorama tile {}: {}", tilePath, e.getMessage());
                viewObj.addProperty("saveError", e.getMessage());
            }
        }

        if (config.contactSheet()) {
            byte[] rawBytes = frame.bytes();
            if (rawBytes != null && rawBytes.length > 0) {
                synchronized (stitchTiles) {
                    stitchTiles.add(new RawTileInput(rawBytes, view.index(), label));
                }
            }
        }

        viewsJson.add(viewObj);
        inflightRaycast = null;
        currentIndex++;
        progress = Math.min(0.90, (double) currentIndex / schedule.size() * 0.90);

        if (currentIndex < schedule.size()) {
            phase = Phase.AIM;
        } else {
            restorePoseIfNeeded(mc);
            startStitching();
        }
    }

    private void startStitching() {
        List<RawTileInput> rawTilesCopy;
        synchronized (stitchTiles) {
            rawTilesCopy = new ArrayList<>(stitchTiles);
            stitchTiles.clear();
        }
        int cols = config.pitches().length > 1 && config.angles() <= 8
                ? config.angles()
                : (int) Math.ceil(Math.sqrt(Math.max(1, rawTilesCopy.size())));
        JsonArray viewsArray = new JsonArray(viewsJson.size());
        for (int i = 0, n = viewsJson.size(); i < n; i++) {
            viewsArray.add(viewsJson.get(i));
        }
        Path saveDir = resolvedSaveDir;
        String taskId = id;
        String format = config.format();
        float quality = config.quality();
        boolean makeSheet = config.contactSheet() && !rawTilesCopy.isEmpty();
        boolean includeBase64 = config.includeBase64();
        long elapsedBase = startedAtMs;
        int angles = config.angles();
        int pitchRings = config.pitches().length;

        phase = Phase.STITCHING;
        inflightStitch = CompletableFuture.supplyAsync(() -> {
            JsonObject out = JsonUtil.ok();
            out.addProperty("taskId", taskId);
            out.addProperty("angles", angles);
            out.addProperty("pitchRings", pitchRings);
            out.addProperty("count", viewsArray.size());
            out.addProperty("elapsedMs", Math.max(0L, System.currentTimeMillis() - elapsedBase));
            out.add("views", viewsArray);

            if (makeSheet) {
                try {
                    List<TileInput> decodedTiles = new ArrayList<>(rawTilesCopy.size());
                    for (int i = 0, n = rawTilesCopy.size(); i < n; i++) {
                        RawTileInput raw = rawTilesCopy.get(i);
                        try {
                            BufferedImage img = ImageIO.read(new ByteArrayInputStream(raw.encodedBytes()));
                            if (img != null) {
                                decodedTiles.add(new TileInput(img, raw.label()));
                            }
                        } catch (IOException e) {
                            LOG.warn("[oalgomind] Failed decoding tile {} for contact sheet: {}",
                                    raw.viewIndex(), e.getMessage());
                        }
                    }
                    if (!decodedTiles.isEmpty()) {
                        int effCols = Math.max(1, Math.min(decodedTiles.size(), cols));
                        BufferedImage sheet = buildContactSheet(decodedTiles, effCols);
                        byte[] sheetBytes = VisionCaptureService.encodeBufferedImage(sheet, format, quality);
                        JsonObject sheetMeta = new JsonObject();
                        sheetMeta.addProperty("width", sheet.getWidth());
                        sheetMeta.addProperty("height", sheet.getHeight());
                        sheetMeta.addProperty("cols", effCols);
                        sheetMeta.addProperty("rows", (int) Math.ceil((double) decodedTiles.size() / effCols));
                        sheetMeta.addProperty("format", format);
                        sheetMeta.addProperty("contentType", VisionCaptureService.contentTypeFor(format));
                        sheetMeta.addProperty("bytes", sheetBytes.length);
                        if (includeBase64) {
                            sheetMeta.addProperty("base64", Base64.getEncoder().encodeToString(sheetBytes));
                        }
                        if (saveDir != null) {
                            String ext = "jpeg".equals(format) ? "jpg" : "png";
                            Path sheetPath = saveDir.resolve("pano_" + taskId + "_contact_sheet." + ext);
                            VisionCaptureService.writeBytesAtomically(sheetPath, sheetBytes);
                            sheetMeta.addProperty("path", sheetPath.toString());
                        }
                        out.add("contactSheet", sheetMeta);
                    }
                } catch (Throwable t) {
                    out.addProperty("contactSheetError", t.getMessage() != null ? t.getMessage() : t.getClass().getSimpleName());
                }
            }
            return out;
        }, stitchExecutor());
    }

    private void tickStitching(Minecraft mc) {
        if (inflightStitch == null) {
            finishFailure(mc, "Missing panorama stitch future");
            return;
        }
        if (!inflightStitch.isDone()) {
            return;
        }
        try {
            JsonObject result = inflightStitch.join();
            inflightStitch = null;
            restorePoseIfNeeded(mc);
            synchronized (status) {
                if (status.get() != Status.RUNNING) {
                    return;
                }
                finalResult = result;
                progress = 1.0;
                phase = Phase.DONE;
                status.set(Status.SUCCEEDED);
            }
            completionFuture.complete(result);
            JsonObject ev = new JsonObject();
            ev.addProperty("action", "panorama_done");
            ev.addProperty("taskId", id);
            ev.addProperty("count", JsonUtil.getInt(result, "count", 0));
            publishEvent("panorama_done", "INFO", ev);
        } catch (Throwable t) {
            finishFailure(mc, "Contact sheet failed: " + t.getMessage());
        }
    }

    private void finishFailure(Minecraft mc, String message) {
        restorePoseIfNeeded(mc);
        clearTiles();
        String msg = message != null ? message : "Panorama failed";
        JsonObject err = JsonUtil.err("PANORAMA_FAILED", msg);
        err.addProperty("taskId", id);
        synchronized (status) {
            Status prev = status.get();
            if (prev == Status.SUCCEEDED || prev == Status.FAILED || prev == Status.CANCELLED) {
                return;
            }
            phase = Phase.DONE;
            errorMessage = msg;
            finalResult = err;
            status.set(Status.FAILED);
        }
        completionFuture.complete(err);
        publishEvent("panorama_failed", "WARN", err);
    }

    private void restorePoseIfNeeded(Minecraft mc) {
        if (!poseCaptured.get() || !poseRestored.compareAndSet(false, true)) {
            return;
        }
        if (mc == null || mc.player == null) {
            return;
        }
        LocalPlayer p = mc.player;
        p.setYRot(origYaw);
        p.setXRot(origPitch);
        p.yRotO = origYRotO;
        p.xRotO = origXRotO;
        p.setYHeadRot(origHeadYaw);
        p.yHeadRotO = origHeadYawO;
    }

    private void clearTiles() {
        synchronized (stitchTiles) {
            stitchTiles.clear();
        }
    }

    private static void forcePlayerAngles(LocalPlayer player, float yaw, float pitch) {
        player.setYRot(yaw);
        player.setXRot(pitch);
        player.yRotO = yaw;
        player.xRotO = pitch;
        player.setYHeadRot(yaw);
        player.yHeadRotO = yaw;
    }

    private static JsonObject probeRaycast(ClientLevel level, LocalPlayer player, double maxDist) {
        JsonObject out = new JsonObject();
        Vec3 eye = player.getEyePosition();
        Vec3 look = player.getLookAngle();
        Vec3 end = eye.add(look.x * maxDist, look.y * maxDist, look.z * maxDist);

        BlockHitResult blockHit = level.clip(new ClipContext(
                eye, end, ClipContext.Block.OUTLINE, ClipContext.Fluid.NONE, player
        ));
        double closestDist = maxDist;
        if (blockHit != null && blockHit.getType() != HitResult.Type.MISS) {
            Vec3 loc = blockHit.getLocation();
            closestDist = eye.distanceTo(loc);
        }

        AABB searchBox = new AABB(
                Math.min(eye.x, end.x), Math.min(eye.y, end.y), Math.min(eye.z, end.z),
                Math.max(eye.x, end.x), Math.max(eye.y, end.y), Math.max(eye.z, end.z)
        ).inflate(1.0);
        EntityHitResult entityHit = ProjectileUtil.getEntityHitResult(
                player, eye, end, searchBox,
                e -> e != null && e != player && e.isAlive() && !e.isInvisible(),
                maxDist * maxDist
        );

        if (entityHit != null && entityHit.getEntity() != null) {
            double eDist = eye.distanceTo(entityHit.getLocation());
            if (eDist < closestDist) {
                Entity e = entityHit.getEntity();
                Identifier key = EntityType.getKey(e.getType());
                out.addProperty("type", "ENTITY");
                out.addProperty("distance", round2(eDist));
                out.addProperty("entityId", e.getId());
                out.addProperty("uuid", e.getUUID().toString());
                out.addProperty("entityType", key != null ? key.toString() : "unknown");
                out.addProperty("name", e.getName() != null ? e.getName().getString() : "");
                out.addProperty("x", round2(entityHit.getLocation().x));
                out.addProperty("y", round2(entityHit.getLocation().y));
                out.addProperty("z", round2(entityHit.getLocation().z));
                return out;
            }
        }

        if (blockHit != null && blockHit.getType() == HitResult.Type.BLOCK) {
            BlockPos bp = blockHit.getBlockPos();
            BlockState state = level.getBlockState(bp);
            Identifier key = BuiltInRegistries.BLOCK.getKey(state.getBlock());
            out.addProperty("type", "BLOCK");
            out.addProperty("distance", round2(closestDist));
            out.addProperty("blockId", key != null ? key.toString() : "unknown");
            out.addProperty("blockX", bp.getX());
            out.addProperty("blockY", bp.getY());
            out.addProperty("blockZ", bp.getZ());
            out.addProperty("face", blockHit.getDirection() != null ? blockHit.getDirection().getName() : "");
            return out;
        }

        out.addProperty("type", "MISS");
        out.addProperty("distance", round2(maxDist));
        return out;
    }

    /** Pure static helper: builds an evenly-spaced yaw/pitch sweep schedule normalized to [-180, 180]. */
    public static List<ViewSpec> buildViewSchedule(double startYawDeg, int angles, double[] pitches) {
        int safeAngles = Math.max(1, Math.min(16, angles));
        double[] safePitches = (pitches != null && pitches.length > 0) ? pitches : new double[]{0.0};
        double yawStep = 360.0 / safeAngles;
        List<ViewSpec> out = new ArrayList<>(safeAngles * safePitches.length);
        int idx = 0;
        for (double p : safePitches) {
            double clampedP = clampPitch(p);
            for (int i = 0; i < safeAngles; i++) {
                double yaw = wrapYaw(startYawDeg + i * yawStep);
                out.add(new ViewSpec(idx++, yaw, clampedP));
            }
        }
        return out;
    }

    /** Pure static helper: stitches labeled tiles into a single RGB contact sheet image. */
    public static BufferedImage buildContactSheet(List<TileInput> tiles, int requestedCols) {
        if (tiles == null || tiles.isEmpty()) {
            throw new IllegalArgumentException("tiles must not be empty");
        }
        int tileW = 1;
        int tileH = 1;
        for (TileInput t : tiles) {
            if (t.image() != null) {
                tileW = Math.max(tileW, t.image().getWidth());
                tileH = Math.max(tileH, t.image().getHeight());
            }
        }
        int cols = Math.max(1, Math.min(tiles.size(), requestedCols));
        int rows = (int) Math.ceil((double) tiles.size() / cols);

        BufferedImage sheet = new BufferedImage(cols * tileW, rows * tileH, BufferedImage.TYPE_INT_RGB);
        Graphics2D g = sheet.createGraphics();
        try {
            g.setColor(SHEET_BG_COLOR);
            g.fillRect(0, 0, sheet.getWidth(), sheet.getHeight());
            g.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING, RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
            g.setFont(BADGE_FONT);

            for (int i = 0; i < tiles.size(); i++) {
                TileInput tile = tiles.get(i);
                int col = i % cols;
                int row = i / cols;
                int ox = col * tileW;
                int oy = row * tileH;
                if (tile.image() != null) {
                    g.drawImage(tile.image(), ox, oy, tileW, tileH, null);
                }
                String label = tile.label() != null ? tile.label() : ("#" + i);
                int badgeW = Math.min(tileW - 4, Math.max(60, label.length() * 7 + 10));
                g.setClip(ox + 2, oy + 2, Math.max(1, badgeW), Math.min(18, Math.max(1, tileH - 2)));
                g.setColor(BADGE_BG_COLOR);
                g.fillRect(ox + 2, oy + 2, badgeW, 18);
                g.setColor(BADGE_FG_COLOR);
                g.drawString(label, ox + 6, oy + 15);
                g.setClip(null);
            }
        } finally {
            g.dispose();
        }
        return sheet;
    }

    public static double wrapYaw(double yawDeg) {
        if (yawDeg >= -180.0 && yawDeg <= 180.0) {
            return yawDeg;
        }
        double y = yawDeg % 360.0;
        if (y > 180.0) {
            y -= 360.0;
        } else if (y < -180.0) {
            y += 360.0;
        }
        return y;
    }

    public static double clampPitch(double pitchDeg) {
        return Math.max(-89.5, Math.min(89.5, pitchDeg));
    }

    private static String formatTileLabel(ViewSpec view, JsonObject raycast) {
        StringBuilder sb = new StringBuilder(48);
        sb.append('#').append(view.index())
                .append(" y").append(Math.round(view.yawDeg()))
                .append(" p").append(Math.round(view.pitchDeg()))
                .append(' ');
        if (raycast != null) {
            String type = JsonUtil.getString(raycast, "type", "MISS");
            if ("BLOCK".equals(type)) {
                double dist = JsonUtil.getDouble(raycast, "distance", 0.0);
                String bid = JsonUtil.getString(raycast, "blockId", "");
                int colon = bid.indexOf(':');
                if (colon >= 0) {
                    sb.append(bid, colon + 1, bid.length());
                } else {
                    sb.append(bid);
                }
                sb.append(' ').append(Math.round(dist)).append('m');
                return sb.toString();
            }
            if ("ENTITY".equals(type)) {
                double dist = JsonUtil.getDouble(raycast, "distance", 0.0);
                sb.append(JsonUtil.getString(raycast, "name", "entity"))
                        .append(' ').append(Math.round(dist)).append('m');
                return sb.toString();
            }
        }
        sb.append("MISS");
        return sb.toString();
    }

    private void publishEvent(String action, String severity, JsonObject data) {
        JsonObject payload = data != null ? data.deepCopy() : new JsonObject();
        payload.addProperty("action", action);
        context.publish("vision", severity, payload);
    }

    private static double round2(double v) {
        return Double.isFinite(v) ? Math.round(v * 100.0) / 100.0 : 0.0;
    }
}
