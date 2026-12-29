package com.latexcraft.leash;

import com.latexcraft.ModIds;
import io.netty.buffer.ByteBuf;
import net.minecraft.core.BlockPos;
import net.minecraft.network.codec.ByteBufCodecs;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.network.protocol.common.custom.CustomPacketPayload;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.neoforged.neoforge.network.PacketDistributor;
import net.neoforged.neoforge.network.event.RegisterPayloadHandlersEvent;
import net.neoforged.neoforge.network.handling.IPayloadContext;
import net.neoforged.neoforge.network.registration.PayloadRegistrar;

import java.util.Optional;
import java.util.UUID;

/**
 * Network payloads and registration hooks for the collar &amp; leash system.
 * <p>
 * Contains ZERO {@code net.minecraft.client.*} imports so dedicated servers can register and
 * invoke all handlers safely. Client rendering reads from {@link LeashClientCache}.
 */
public final class LeashNetwork {

    public static final String PROTOCOL_VERSION = "1";

    /** Vertical world coordinate guard for synced tether anchor positions. */
    public static final int MAX_VALID_TETHER_Y = 4096;

    /** Horizontal world border coordinate guard for synced tether anchor positions. */
    public static final int MAX_VALID_TETHER_XZ = 30_000_000;

    private LeashNetwork() {
    }

    /**
     * Returns true iff {@code pos} lies within safe sane world bounds (|y| &lt;= 4096, |x|,|z| &lt;= 30M).
     */
    public static boolean isValidTetherPos(BlockPos pos) {
        return pos != null
                && Math.abs(pos.getY()) <= MAX_VALID_TETHER_Y
                && Math.abs(pos.getX()) <= MAX_VALID_TETHER_XZ
                && Math.abs(pos.getZ()) <= MAX_VALID_TETHER_XZ;
    }

    /**
     * Server-to-client payload syncing an active or detached leash edge for real-time rendering.
     *
     * @param entityId       network ID of the leashed entity
     * @param holderEntityId network ID of the holder entity, or {@code -1} if anchored/detached
     * @param tetherPos      world position of an anchored tether post or fence, or empty
     * @param colorArgb      glossy cord ARGB tint
     */
    public record LeashSyncPayload(
            int entityId,
            int holderEntityId,
            Optional<BlockPos> tetherPos,
            int colorArgb
    ) implements CustomPacketPayload {

        public static final Type<LeashSyncPayload> TYPE =
                new Type<>(ModIds.id("leash_sync"));

        public static final StreamCodec<ByteBuf, LeashSyncPayload> STREAM_CODEC = StreamCodec.composite(
                ByteBufCodecs.VAR_INT, LeashSyncPayload::entityId,
                ByteBufCodecs.VAR_INT, LeashSyncPayload::holderEntityId,
                ByteBufCodecs.optional(BlockPos.STREAM_CODEC), LeashSyncPayload::tetherPos,
                ByteBufCodecs.INT, LeashSyncPayload::colorArgb,
                LeashSyncPayload::new
        );

        public LeashSyncPayload {
            if (holderEntityId < 0 || holderEntityId == entityId) {
                holderEntityId = -1;
            }
            if (holderEntityId >= 0) {
                tetherPos = Optional.empty();
            } else if (tetherPos != null && tetherPos.isPresent() && isValidTetherPos(tetherPos.get())) {
                tetherPos = Optional.of(tetherPos.get().immutable());
            } else {
                tetherPos = Optional.empty();
            }
        }

        public static LeashSyncPayload toHolder(int entityId, int holderEntityId, int colorArgb) {
            return new LeashSyncPayload(entityId, holderEntityId, Optional.empty(), colorArgb);
        }

        public static LeashSyncPayload toTether(int entityId, BlockPos tetherPos, int colorArgb) {
            return new LeashSyncPayload(entityId, -1, Optional.of(tetherPos.immutable()), colorArgb);
        }

        public static LeashSyncPayload detached(int entityId) {
            return new LeashSyncPayload(entityId, -1, Optional.empty(), LeashAttachment.DEFAULT_LEASH_COLOR);
        }

        public boolean isActive() {
            return holderEntityId >= 0 || tetherPos.isPresent();
        }

        public LeashClientCache.LeashEdge toEdge() {
            return new LeashClientCache.LeashEdge(entityId, holderEntityId, tetherPos, colorArgb);
        }

        @Override
        public Type<LeashSyncPayload> type() {
            return TYPE;
        }
    }

    /**
     * Client-to-server safety escape payload sent when a collared player presses {@code Shift+K}.
     */
    public record LeashReleasePayload() implements CustomPacketPayload {

        public static final LeashReleasePayload INSTANCE = new LeashReleasePayload();

        public static final Type<LeashReleasePayload> TYPE =
                new Type<>(ModIds.id("leash_release"));

        public static final StreamCodec<ByteBuf, LeashReleasePayload> STREAM_CODEC =
                StreamCodec.unit(INSTANCE);

        @Override
        public Type<LeashReleasePayload> type() {
            return TYPE;
        }
    }

    /**
     * Mod-bus hook wired by {@code LatexCraft} / {@code lc-integrator-release} on
     * {@link RegisterPayloadHandlersEvent}.
     */
    public static void registerPayloads(RegisterPayloadHandlersEvent event) {
        PayloadRegistrar registrar = event.registrar(PROTOCOL_VERSION);
        registrar.playToClient(
                LeashSyncPayload.TYPE,
                LeashSyncPayload.STREAM_CODEC,
                LeashNetwork::handleSyncClient
        );
        registrar.playToServer(
                LeashReleasePayload.TYPE,
                LeashReleasePayload.STREAM_CODEC,
                LeashNetwork::handleReleaseServer
        );
    }

    private static void handleSyncClient(LeashSyncPayload payload, IPayloadContext context) {
        context.enqueueWork(() -> LeashClientCache.applySync(payload));
    }

    private static void handleReleaseServer(LeashReleasePayload payload, IPayloadContext context) {
        context.enqueueWork(() -> {
            if (context.player() instanceof ServerPlayer serverPlayer) {
                LeashTickHandler.releaseEntityBySelf(serverPlayer);
            }
        });
    }

    /**
     * Builds a {@link LeashSyncPayload} representing {@code leashedEntity}'s current attachment state.
     */
    public static LeashSyncPayload buildPayload(Entity leashedEntity, LeashAttachment data) {
        if (data == null || !data.isLeashed()) {
            return LeashSyncPayload.detached(leashedEntity.getId());
        }
        if (data.isHeldByEntity() && leashedEntity.level() instanceof ServerLevel serverLevel) {
            UUID holderUuid = data.holderUuid().orElseThrow();
            Entity holder = serverLevel.getEntity(holderUuid);
            if (holder != null && holder.isAlive() && !holder.isRemoved()) {
                return LeashSyncPayload.toHolder(leashedEntity.getId(), holder.getId(), data.colorArgb());
            }
            return LeashSyncPayload.detached(leashedEntity.getId());
        }
        if (data.isTetheredToBlock()) {
            return LeashSyncPayload.toTether(leashedEntity.getId(), data.tetherPos().orElseThrow(), data.colorArgb());
        }
        return LeashSyncPayload.detached(leashedEntity.getId());
    }

    /**
     * Broadcasts the entity's current leash edge to all tracking clients and the entity itself.
     */
    public static void syncToTrackers(Entity leashedEntity, LeashAttachment data) {
        if (leashedEntity == null || leashedEntity.level().isClientSide()) {
            return;
        }
        PacketDistributor.sendToPlayersTrackingEntityAndSelf(leashedEntity, buildPayload(leashedEntity, data));
    }

    /**
     * Sends the entity's current leash edge to a single newly-tracking player.
     */
    public static void syncToPlayer(ServerPlayer viewer, Entity leashedEntity, LeashAttachment data) {
        if (viewer == null || leashedEntity == null || leashedEntity.level().isClientSide()) {
            return;
        }
        PacketDistributor.sendToPlayer(viewer, buildPayload(leashedEntity, data));
    }

    /**
     * Broadcasts detachment to all tracking clients and the entity itself.
     */
    public static void sendDetach(Entity leashedEntity) {
        if (leashedEntity == null || leashedEntity.level().isClientSide()) {
            return;
        }
        PacketDistributor.sendToPlayersTrackingEntityAndSelf(
                leashedEntity,
                LeashSyncPayload.detached(leashedEntity.getId())
        );
    }
}
