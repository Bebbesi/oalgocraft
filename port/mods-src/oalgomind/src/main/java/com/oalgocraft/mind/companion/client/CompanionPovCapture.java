package com.oalgocraft.mind.companion.client;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.client.AzyOffscreenGpuPovRenderer.CapturedPovImage;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.Base64;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import net.minecraft.client.Minecraft;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;

/**
 * Zero-flicker, shader-safe client-side helper for local {@code companion.pov} RPCs.
 *
 * <p>Routes captures cleanly through Engine A ({@link AzyOffscreenGpuPovRenderer}, strictly gated
 * against Iris/Bliss shaders, Sodium, and RenderPearl re-entrancy) and Engine B
 * ({@link AzyClientTexturedPovRenderer}, primary textured 3D DDA raymarcher). Permanently retires
 * swapchain camera hijacking so local singleplayer and client-loopback {@code companion.pov}
 * captures produce zero flicker, zero black-sky blowout, and zero GPU/Vulkan hazards.
 */
public final class CompanionPovCapture {
    private CompanionPovCapture() {
    }

    public static JsonObject capturePov(String nameOrUuid, JsonObject options) {
        Minecraft mc;
        try {
            mc = Minecraft.getInstance();
        } catch (Throwable t) {
            return JsonUtil.err("CLIENT_UNAVAILABLE", "Minecraft client is not initialized");
        }
        if (mc == null) {
            return JsonUtil.err("CLIENT_UNAVAILABLE", "Minecraft client is not initialized");
        }

        JsonObject opts = options != null ? options : new JsonObject();
        Optional<CompanionRosterEntry> rosterMatch = CompanionClientBridge.findByNameOrUuid(nameOrUuid);
        String trimmedQuery = nameOrUuid != null ? nameOrUuid.trim() : "";
        String targetUuid = rosterMatch.map(CompanionRosterEntry::uuid).orElse(trimmedQuery);
        String targetName = rosterMatch.map(CompanionRosterEntry::name).orElse(trimmedQuery);

        JsonObject poseMeta = buildPoseMeta(rosterMatch.orElse(null));
        int reqW = JsonUtil.getInt(
                opts, "width",
                JsonUtil.getInt(opts, "maxWidth", AzyClientTexturedPovRenderer.DEFAULT_WIDTH)
        );
        int reqH = JsonUtil.getInt(
                opts, "height",
                JsonUtil.getInt(opts, "maxHeight", AzyClientTexturedPovRenderer.DEFAULT_HEIGHT)
        );
        float quality = normalizeQualityOption(
                JsonUtil.getDouble(opts, "quality", AzyClientTexturedPovRenderer.DEFAULT_QUALITY)
        );
        boolean includeBase64 = JsonUtil.getBool(
                opts, "includeBase64",
                JsonUtil.getBool(opts, "include_base64", true)
        );
        long timeoutMs = Math.max(500L, Math.min(15_000L, JsonUtil.getLong(opts, "timeoutMs", 4000L)));

        boolean hasExplicitYaw = opts.has("overrideYaw") || opts.has("yaw");
        boolean hasExplicitPitch = opts.has("overridePitch") || opts.has("pitch");
        boolean useOverrideAngles = JsonUtil.getBool(
                opts, "useOverrideAngles",
                hasExplicitYaw || hasExplicitPitch
        );
        float overrideYaw = (float) JsonUtil.getDouble(
                opts, "overrideYaw",
                JsonUtil.getDouble(opts, "yaw", 0.0)
        );
        float overridePitch = (float) JsonUtil.getDouble(
                opts, "overridePitch",
                JsonUtil.getDouble(opts, "pitch", 0.0)
        );

        if (mc.isSameThread()) {
            return executeOnClientThread(
                    mc, targetUuid, targetName, poseMeta,
                    reqW, reqH, quality,
                    hasExplicitYaw, hasExplicitPitch,
                    overrideYaw, overridePitch, useOverrideAngles,
                    includeBase64
            );
        }

        CompletableFuture<JsonObject> captureFuture = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                captureFuture.complete(executeOnClientThread(
                        mc, targetUuid, targetName, poseMeta,
                        reqW, reqH, quality,
                        hasExplicitYaw, hasExplicitPitch,
                        overrideYaw, overridePitch, useOverrideAngles,
                        includeBase64
                ));
            } catch (Throwable t) {
                JsonObject fallback = JsonUtil.ok();
                fallback.addProperty("mode", "fallback_metadata");
                fallback.addProperty("foundOnClient", false);
                fallback.addProperty("reason", "Capture failed: " + t.getMessage());
                fallback.add("pose", poseMeta);
                captureFuture.complete(fallback);
            }
        });

        try {
            return captureFuture.get(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (Throwable t) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", "fallback_metadata");
            out.addProperty("foundOnClient", false);
            out.addProperty("reason", "Client POV capture timed out: " + t.getMessage());
            out.add("pose", poseMeta);
            return out;
        }
    }

    private static JsonObject executeOnClientThread(
            Minecraft mc,
            String targetUuid,
            String targetName,
            JsonObject poseMeta,
            int reqW,
            int reqH,
            float quality,
            boolean hasExplicitYaw,
            boolean hasExplicitPitch,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles,
            boolean includeBase64
    ) {
        Entity companion = CompanionClientPovStreamer.findClientCompanionEntity(mc, targetUuid, targetName);
        if (companion == null) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", "fallback_metadata");
            out.addProperty("foundOnClient", false);
            out.addProperty("reason", "Companion entity not loaded on client camera view");
            out.add("pose", poseMeta);
            return out;
        }

        float effOverrideYaw = hasExplicitYaw ? overrideYaw : companion.getYHeadRot();
        float effOverridePitch = hasExplicitPitch ? overridePitch : companion.getXRot();

        if (!CompanionClientPovStreamer.tryAcquireCaptureSlot()) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", "fallback_metadata");
            out.addProperty("foundOnClient", true);
            out.addProperty("reason", "Another client POV capture is already in flight");
            out.add("pose", poseMeta);
            return out;
        }

        Optional<CapturedPovImage> capturedOpt;
        try {
            capturedOpt = CompanionClientPovStreamer.captureCompanionPov(
                    mc,
                    companion,
                    reqW,
                    reqH,
                    quality,
                    effOverrideYaw,
                    effOverridePitch,
                    useOverrideAngles
            );
        } finally {
            CompanionClientPovStreamer.releaseCaptureSlot();
        }

        populatePoseFromEntity(poseMeta, companion, mc);

        if (capturedOpt.isEmpty() || !capturedOpt.get().isValidJpeg()) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", "fallback_metadata");
            out.addProperty("foundOnClient", true);
            out.addProperty("reason", "Client POV renderer produced empty frame");
            out.add("pose", poseMeta);
            return out;
        }

        CapturedPovImage frame = capturedOpt.get();
        CompanionClientPovStreamer.recordLocalPreview(companion, frame);

        JsonObject out = JsonUtil.ok();
        out.addProperty("mode", "client_pov");
        out.addProperty("engine", frame.engine());
        out.addProperty("companionUuid", companion.getUUID().toString());
        out.addProperty("foundOnClient", true);
        out.addProperty("format", "jpeg");
        out.addProperty("contentType", "image/jpeg");
        out.addProperty("width", frame.width());
        out.addProperty("height", frame.height());
        out.addProperty("bytes", frame.jpegBytes().length);
        out.addProperty("captureMs", frame.captureMs());
        out.addProperty("ageMs", 0L);
        out.addProperty("yaw", frame.yaw());
        out.addProperty("pitch", frame.pitch());
        if (includeBase64) {
            out.addProperty("base64", Base64.getEncoder().encodeToString(frame.jpegBytes()));
        }
        poseMeta.addProperty("yaw", frame.yaw());
        poseMeta.addProperty("pitch", frame.pitch());
        out.add("pose", poseMeta);
        out.add("diagnostics", AzyOffscreenGpuPovRenderer.getDiagnosticStatus());
        return out;
    }

    private static float normalizeQualityOption(double rawQuality) {
        if (!Double.isFinite(rawQuality) || rawQuality <= 0.0) {
            return AzyClientTexturedPovRenderer.DEFAULT_QUALITY;
        }
        double scaled = rawQuality > 1.0 ? (rawQuality / 100.0) : rawQuality;
        return AzyClientTexturedPovRenderer.clampQuality((float) scaled);
    }

    private static void populatePoseFromEntity(JsonObject poseMeta, Entity companion, Minecraft mc) {
        poseMeta.addProperty("uuid", companion.getUUID().toString());
        if (companion instanceof OalgoCompanionEntity comp && !comp.getCompanionName().isBlank()) {
            poseMeta.addProperty("name", comp.getCompanionName());
        } else if (companion.getName() != null) {
            poseMeta.addProperty("name", companion.getName().getString());
        }
        Vec3 pos = companion.position();
        Vec3 eye = companion.getEyePosition();
        poseMeta.addProperty("x", pos.x);
        poseMeta.addProperty("y", pos.y);
        poseMeta.addProperty("z", pos.z);
        poseMeta.addProperty("eyeX", eye.x);
        poseMeta.addProperty("eyeY", eye.y);
        poseMeta.addProperty("eyeZ", eye.z);
        poseMeta.addProperty("yaw", companion.getYHeadRot());
        poseMeta.addProperty("pitch", companion.getXRot());
        if (mc != null && mc.level != null) {
            poseMeta.addProperty("dimension", mc.level.dimension().identifier().toString());
        }
    }

    private static JsonObject buildPoseMeta(CompanionRosterEntry entry) {
        JsonObject pose = new JsonObject();
        if (entry != null) {
            pose.addProperty("uuid", entry.uuid());
            pose.addProperty("name", entry.name());
            pose.addProperty("x", entry.x());
            pose.addProperty("y", entry.y());
            pose.addProperty("z", entry.z());
            pose.addProperty("yaw", entry.yaw());
            pose.addProperty("pitch", entry.pitch());
            pose.addProperty("dimension", entry.dimension());
        }
        return pose;
    }
}
