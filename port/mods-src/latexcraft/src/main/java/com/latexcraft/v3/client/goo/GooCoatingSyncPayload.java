package com.latexcraft.v3.client.goo;

import com.latexcraft.ModIds;
import io.netty.buffer.ByteBuf;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;

/**
 * Server-to-client multiplayer sync payload broadcasting any {@code LivingEntity}'s active goo
 * coating state (black, white, molten crimson-black, bioluminescent cyan-violet, rubberscreen
 * sheen, intensity, amplifier, and remaining duration) to all tracking clients.
 *
 * <p>Solves vanilla Minecraft's limitation where {@code LivingEntity.getActiveEffectsMap()} is only
 * synced to the affected player themselves and remains empty on remote players and mobs.
 * Contains ZERO {@code net.minecraft.client.*} imports so dedicated servers load it cleanly.
 */
public record GooCoatingSyncPayload(
        int entityId,
        byte variantId,
        int intensityByte,
        byte amplifier,
        byte flags,
        int remainingTicks
) implements CustomPacketPayload {

    public static final int MAX_SYNCED_TICKS = 72_000;

    public static final Type<GooCoatingSyncPayload> TYPE =
            new Type<>(ModIds.id("goo_coating_sync_v3"));

    public static final StreamCodec<ByteBuf, GooCoatingSyncPayload> STREAM_CODEC = StreamCodec.composite(
            ByteBufCodecs.VAR_INT, GooCoatingSyncPayload::entityId,
            ByteBufCodecs.BYTE, GooCoatingSyncPayload::variantId,
            ByteBufCodecs.VAR_INT, GooCoatingSyncPayload::intensityByte,
            ByteBufCodecs.BYTE, GooCoatingSyncPayload::amplifier,
            ByteBufCodecs.BYTE, GooCoatingSyncPayload::flags,
            ByteBufCodecs.VAR_INT, GooCoatingSyncPayload::remainingTicks,
            GooCoatingSyncPayload::new
    );

    public GooCoatingSyncPayload {
        GooCoatingVariant resolved = GooCoatingVariant.fromId(variantId & 0xFF);
        variantId = (byte) resolved.wireId();
        intensityByte = Math.max(0, Math.min(255, intensityByte));
        amplifier = (byte) Math.max(0, Math.min(4, amplifier));
        flags = (byte) (flags & 0x0F);
        remainingTicks = Math.max(0, Math.min(MAX_SYNCED_TICKS, remainingTicks));
        if (!resolved.isVisible() && (flags & GooCoatingProfile.FLAG_RUBBERSCREEN) == 0) {
            intensityByte = 0;
            amplifier = 0;
            remainingTicks = 0;
        }
    }

    /** Builds a payload clearing any active goo coating visual on {@code entityId}. */
    public static GooCoatingSyncPayload cleared(int entityId) {
        return new GooCoatingSyncPayload(entityId, (byte) GooCoatingVariant.NONE.wireId(), 0, (byte) 0, (byte) 0, 0);
    }

    /** Builds an active goo coating sync payload for {@code entityId}. */
    public static GooCoatingSyncPayload active(
            int entityId,
            GooCoatingVariant variant,
            float intensity,
            int amplifier,
            int flags,
            int remainingTicks
    ) {
        GooCoatingVariant safeVariant = variant != null ? variant : GooCoatingVariant.NONE;
        float clampedI = Float.isFinite(intensity) ? Math.max(0.0f, Math.min(1.0f, intensity)) : 0.0f;
        int iByte = Math.round(clampedI * 255.0f);
        if (!safeVariant.isVisible() && (flags & GooCoatingProfile.FLAG_RUBBERSCREEN) == 0) {
            return cleared(entityId);
        }
        return new GooCoatingSyncPayload(
                entityId,
                (byte) safeVariant.wireId(),
                Math.max(1, iByte),
                (byte) Math.max(0, Math.min(4, amplifier)),
                (byte) (flags & 0x0F),
                Math.max(0, remainingTicks)
        );
    }

    public GooCoatingVariant variant() {
        return GooCoatingVariant.fromId(variantId & 0xFF);
    }

    public float normalizedIntensity() {
        return intensityByte / 255.0f;
    }

    public int unsignedFlags() {
        return flags & 0xFF;
    }

    public boolean isActive() {
        return (variant().isVisible() || (unsignedFlags() & GooCoatingProfile.FLAG_RUBBERSCREEN) != 0)
                && intensityByte > 0;
    }

    public GooCoatingProfile toProfile(float timeSeconds) {
        if (!isActive()) {
            return GooCoatingProfile.NONE;
        }
        return GooCoatingProfile.fromSynced(
                variant(),
                normalizedIntensity(),
                amplifier,
                unsignedFlags(),
                timeSeconds
        );
    }

    @Override
    public Type<GooCoatingSyncPayload> type() {
        return TYPE;
    }
}
