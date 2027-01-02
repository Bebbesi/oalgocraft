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
 * ({@link AzyClientTexturedPovRenderer}, primary textured 3D DDA raymarcher). Offloads Base64
 * encoding, diagnostic collection, and JSON response assembly off the Minecraft client thread so
 * local RPCs never stall client frame pacing.
 */
public final class CompanionPovCapture {
    private static final JsonObject EMPTY_OPTIONS = new JsonObject();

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

        JsonObject opts = options != null ? options : EMPTY_OPTIONS;
        Optional<CompanionRosterEntry> rosterMatch = CompanionClientBridge.findByNameOrUuid(nameOrUuid);
        String trimmedQuery = nameOrUuid != null ? nameOrUuid.trim() : "";
        String targetUuid = rosterMatch.map(CompanionRosterEntry::uuid).orElse(trimmedQuery);
        String targetName = rosterMatch.map(CompanionRosterEntry::name).orElse(trimmedQuery);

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

        ClientCaptureSnapshot snapshot;
        if (mc.isSameThread()) {
            snapshot = captureSnapshotOnClientThread(
                    mc, targetUuid, targetName,
                    reqW, reqH, quality,
                    hasExplicitYaw, hasExplicitPitch,
                    overrideYaw, overridePitch, useOverrideAngles
            );
        } else {
            CompletableFuture<ClientCaptureSnapshot> captureFuture = new CompletableFuture<>();
            mc.execute(() -> {
                try {
                    captureFuture.complete(captureSnapshotOnClientThread(
                            mc, targetUuid, targetName,
                            reqW, reqH, quality,
                            hasExplicitYaw, hasExplicitPitch,
                            overrideYaw, overridePitch, useOverrideAngles
                    ));
                } catch (Throwable t) {
                    captureFuture.complete(ClientCaptureSnapshot.failure(false, "Capture failed: " + t.getMessage()));
                }
            });

            try {
                snapshot = captureFuture.get(timeoutMs, TimeUnit.MILLISECONDS);
            } catch (Throwable t) {
                snapshot = ClientCaptureSnapshot.failure(false, "Client POV capture timed out: " + t.getMessage());
            }
        }

        // Assemble JSON, Base64 encode, and collect diagnostics OFF the client thread when possible.
        return buildResponseJson(snapshot, rosterMatch.orElse(null), includeBase64);
    }

    private static ClientCaptureSnapshot captureSnapshotOnClientThread(
            Minecraft mc,
            String targetUuid,
            String targetName,
            int reqW,
            int reqH,
            float quality,
            boolean hasExplicitYaw,
            boolean hasExplicitPitch,
            float overrideYaw,
            float overridePitch,
            boolean useOverrideAngles
    ) {
        Entity companion = CompanionClientPovStreamer.findClientCompanionEntity(mc, targetUuid, targetName);
        if (companion == null) {
            return ClientCaptureSnapshot.failure(false, "Companion entity not loaded on client camera view");
        }

        float effOverrideYaw = hasExplicitYaw ? overrideYaw : companion.getYHeadRot();
        float effOverridePitch = hasExplicitPitch ? overridePitch : companion.getXRot();

        if (!CompanionClientPovStreamer.tryAcquireCaptureSlot()) {
            return ClientCaptureSnapshot.failure(true, "Another client POV capture is already in flight");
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

        String entityUuid = companion.getUUID().toString();
        String entityName = resolveEntityName(companion);
        Vec3 pos = companion.position();
        Vec3 eye = companion.getEyePosition();
        float entityYaw = companion.getYHeadRot();
        float entityPitch = companion.getXRot();
        String dimId = (mc != null && mc.level != null) ? mc.level.dimension().identifier().toString() : "";

        if (capturedOpt.isEmpty() || !capturedOpt.get().isValidJpeg()) {
            return new ClientCaptureSnapshot(
                    true,
                    true,
                    "Client POV renderer produced empty frame",
                    null,
                    entityUuid,
                    entityName,
                    pos.x, pos.y, pos.z,
                    eye.x, eye.y, eye.z,
                    entityYaw, entityPitch,
                    dimId
            );
        }

        CapturedPovImage frame = capturedOpt.get();
        CompanionClientPovStreamer.recordLocalPreview(companion, frame);

        return new ClientCaptureSnapshot(
                true,
                true,
                null,
                frame,
                entityUuid,
                entityName,
                pos.x, pos.y, pos.z,
                eye.x, eye.y, eye.z,
                entityYaw, entityPitch,
                dimId
        );
    }

    static JsonObject buildResponseJson(
            ClientCaptureSnapshot snapshot,
            CompanionRosterEntry rosterEntry,
            boolean includeBase64
    ) {
        JsonObject poseMeta = buildPoseMeta(rosterEntry);
        if (snapshot == null) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", "fallback_metadata");
            out.addProperty("foundOnClient", false);
            out.addProperty("reason", "Client POV capture returned null snapshot");
            out.add("pose", poseMeta);
            return out;
        }

        if (snapshot.hasEntityPose) {
            poseMeta.addProperty("uuid", snapshot.uuid);
            if (!snapshot.name.isEmpty()) {
                poseMeta.addProperty("name", snapshot.name);
            }
            poseMeta.addProperty("x", snapshot.x);
            poseMeta.addProperty("y", snapshot.y);
            poseMeta.addProperty("z", snapshot.z);
            poseMeta.addProperty("eyeX", snapshot.eyeX);
            poseMeta.addProperty("eyeY", snapshot.eyeY);
            poseMeta.addProperty("eyeZ", snapshot.eyeZ);
            poseMeta.addProperty("yaw", snapshot.entityYaw);
            poseMeta.addProperty("pitch", snapshot.entityPitch);
            if (!snapshot.dimension.isEmpty()) {
                poseMeta.addProperty("dimension", snapshot.dimension);
            }
        }

        CapturedPovImage frame = snapshot.frame;
        if (frame == null || !frame.isValidJpeg()) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", "fallback_metadata");
            out.addProperty("foundOnClient", snapshot.foundOnClient);
            out.addProperty("reason", snapshot.failureReason != null
                    ? snapshot.failureReason
                    : "Client POV renderer produced empty frame");
            out.add("pose", poseMeta);
            return out;
        }

        JsonObject out = JsonUtil.ok();
        out.addProperty("mode", "client_pov");
        out.addProperty("engine", frame.engine());
        out.addProperty("companionUuid", snapshot.uuid);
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

    static float normalizeQualityOption(double rawQuality) {
        if (!Double.isFinite(rawQuality) || rawQuality <= 0.0) {
            return AzyClientTexturedPovRenderer.DEFAULT_QUALITY;
        }
        double scaled = rawQuality > 1.0 ? (rawQuality / 100.0) : rawQuality;
        return AzyClientTexturedPovRenderer.clampQuality((float) scaled);
    }

    private static String resolveEntityName(Entity companion) {
        if (companion instanceof OalgoCompanionEntity comp && !comp.getCompanionName().isBlank()) {
            return comp.getCompanionName();
        }
        if (companion.getName() != null) {
            return companion.getName().getString();
        }
        return "";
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

    static final class ClientCaptureSnapshot {
        final boolean foundOnClient;
        final boolean hasEntityPose;
        final String failureReason;
        final CapturedPovImage frame;
        final String uuid;
        final String name;
        final double x;
        final double y;
        final double z;
        final double eyeX;
        final double eyeY;
        final double eyeZ;
        final float entityYaw;
        final float entityPitch;
        final String dimension;

        ClientCaptureSnapshot(
                boolean foundOnClient,
                boolean hasEntityPose,
                String failureReason,
                CapturedPovImage frame,
                String uuid,
                String name,
                double x, double y, double z,
                double eyeX, double eyeY, double eyeZ,
                float entityYaw, float entityPitch,
                String dimension
        ) {
            this.foundOnClient = foundOnClient;
            this.hasEntityPose = hasEntityPose;
            this.failureReason = failureReason;
            this.frame = frame;
            this.uuid = uuid != null ? uuid : "";
            this.name = name != null ? name : "";
            this.x = x;
            this.y = y;
            this.z = z;
            this.eyeX = eyeX;
            this.eyeY = eyeY;
            this.eyeZ = eyeZ;
            this.entityYaw = entityYaw;
            this.entityPitch = entityPitch;
            this.dimension = dimension != null ? dimension : "";
        }

        static ClientCaptureSnapshot failure(boolean foundOnClient, String reason) {
            return new ClientCaptureSnapshot(
                    foundOnClient, false, reason, null,
                    "", "", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0f, 0.0f, ""
            );
        }
    }
}
