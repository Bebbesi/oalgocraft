package com.oalgocraft.mind.companion.client;

import com.google.gson.JsonObject;
import com.oalgocraft.mind.api.JsonUtil;
import com.oalgocraft.mind.companion.client.CompanionClientBridge.CompanionRosterEntry;
import com.oalgocraft.mind.perception.VisionCaptureService;
import java.util.Base64;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import net.minecraft.client.Minecraft;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;

/**
 * Lightweight client-side helper for {@code companion.pov} RPC.
 * Temporarily switches {@link Minecraft#setCameraEntity(Entity)} to the requested companion entity
 * for a single {@link VisionCaptureService} readback frame, restoring the player camera safely in a
 * {@code finally} block. Falls back gracefully to pose metadata + standard capture when the entity
 * is not loaded on the client or when the render hook is unavailable.
 */
public final class CompanionPovCapture {
    private CompanionPovCapture() {
    }

    public static JsonObject capturePov(String nameOrUuid, JsonObject options) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return JsonUtil.err("CLIENT_UNAVAILABLE", "Minecraft client is not initialized");
        }
        if (mc.isSameThread()) {
            return JsonUtil.err("CAPTURE_REENTRANT", "companion.pov cannot block on the render thread");
        }

        Optional<CompanionRosterEntry> rosterMatch = CompanionClientBridge.findByNameOrUuid(nameOrUuid);
        String targetUuid = rosterMatch.map(CompanionRosterEntry::uuid).orElse(nameOrUuid != null ? nameOrUuid.trim() : "");
        String targetName = rosterMatch.map(CompanionRosterEntry::name).orElse(nameOrUuid != null ? nameOrUuid.trim() : "");

        JsonObject poseMeta = buildPoseMeta(rosterMatch.orElse(null));
        int maxW = JsonUtil.getInt(options, "maxWidth", JsonUtil.getInt(options, "width", 960));
        int maxH = JsonUtil.getInt(options, "maxHeight", JsonUtil.getInt(options, "height", 540));
        String format = JsonUtil.getString(options, "format", "jpeg");
        float quality = (float) JsonUtil.getDouble(options, "quality", 0.80);
        boolean includeBase64 = JsonUtil.getBool(options, "includeBase64", true);
        long timeoutMs = Math.max(500L, Math.min(15_000L, JsonUtil.getLong(options, "timeoutMs", 4000L)));

        CompletableFuture<Entity> entityFuture = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                Entity found = findClientEntity(mc, targetUuid, targetName);
                entityFuture.complete(found);
            } catch (Throwable t) {
                entityFuture.complete(null);
            }
        });

        Entity companionEntity;
        try {
            companionEntity = entityFuture.get(1500L, TimeUnit.MILLISECONDS);
        } catch (Throwable ignored) {
            companionEntity = null;
        }

        VisionCaptureService vision = new VisionCaptureService();
        VisionCaptureService.CaptureOptions captureOpts = new VisionCaptureService.CaptureOptions(
                format, Math.max(0, maxW), Math.max(0, maxH), quality, 0, true, includeBase64, timeoutMs
        );

        if (companionEntity == null) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", "fallback_metadata");
            out.addProperty("foundOnClient", false);
            out.addProperty("reason", "Companion entity not loaded on client camera view");
            out.add("pose", poseMeta);
            return out;
        }

        final Entity target = companionEntity;
        final Entity[] previousHolder = new Entity[1];
        CompletableFuture<Boolean> switchFuture = new CompletableFuture<>();
        mc.execute(() -> {
            try {
                previousHolder[0] = mc.getCameraEntity();
                mc.setCameraEntity(target);
                switchFuture.complete(true);
            } catch (Throwable t) {
                switchFuture.complete(false);
            }
        });

        boolean switched = false;
        try {
            switched = Boolean.TRUE.equals(switchFuture.get(1000L, TimeUnit.MILLISECONDS));
            if (switched) {
                // Brief settle so the next rendered frame uses the companion viewpoint
                Thread.sleep(60L);
            }
            VisionCaptureService.CapturedFrame frame = vision.captureBlocking(captureOpts);
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", switched ? "companion_camera" : "player_camera_fallback");
            out.addProperty("foundOnClient", true);
            out.addProperty("format", frame.format());
            out.addProperty("contentType", frame.contentType());
            out.addProperty("width", frame.width());
            out.addProperty("height", frame.height());
            out.addProperty("bytes", frame.bytes().length);
            out.addProperty("captureMs", frame.captureMs());
            if (includeBase64) {
                out.addProperty("base64", Base64.getEncoder().encodeToString(frame.bytes()));
            }
            if (frame.overlay() != null) {
                out.add("overlay", frame.overlay());
            }
            Vec3 pos = target.position();
            poseMeta.addProperty("x", pos.x);
            poseMeta.addProperty("y", pos.y);
            poseMeta.addProperty("z", pos.z);
            poseMeta.addProperty("yaw", target.getYRot());
            poseMeta.addProperty("pitch", target.getXRot());
            out.add("pose", poseMeta);
            return out;
        } catch (Throwable t) {
            JsonObject out = JsonUtil.ok();
            out.addProperty("mode", "fallback_metadata");
            out.addProperty("foundOnClient", true);
            out.addProperty("reason", "Capture failed: " + t.getMessage());
            out.add("pose", poseMeta);
            return out;
        } finally {
            if (switched) {
                final Entity restore = previousHolder[0] != null ? previousHolder[0] : mc.player;
                mc.execute(() -> {
                    try {
                        if (restore != null) {
                            mc.setCameraEntity(restore);
                        }
                    } catch (Throwable ignored) {
                    }
                });
            }
        }
    }

    private static Entity findClientEntity(Minecraft mc, String uuidStr, String name) {
        if (mc.level == null) {
            return null;
        }
        for (Entity e : mc.level.entitiesForRendering()) {
            if (e == null || e.isRemoved()) {
                continue;
            }
            if (!uuidStr.isEmpty() && e.getUUID().toString().equalsIgnoreCase(uuidStr)) {
                return e;
            }
            if (!name.isEmpty() && e.getName().getString().equalsIgnoreCase(name)) {
                return e;
            }
        }
        return null;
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
