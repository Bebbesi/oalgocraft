package com.latexcraft.v3.client.goo;

import com.latexcraft.ModIds;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.entity.living.MobEffectEvent;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.EntityTickEvent;
import net.neoforged.neoforge.network.PacketDistributor;
import net.neoforged.neoforge.network.event.RegisterPayloadHandlersEvent;
import net.neoforged.neoforge.network.handling.IPayloadContext;
import net.neoforged.neoforge.network.registration.PayloadRegistrar;
import org.jetbrains.annotations.Nullable;

/**
 * Common/server-safe multiplayer sync network and fluid-immersion coating tracker for V3 goo
 * coating visibility on both vanilla players/mobs and {@code fbxskins} avatars.
 *
 * <p>Strictly ZERO {@code net.minecraft.client.*} or {@code dev.fbxskins.*} imports so dedicated
 * servers register payloads and broadcast coating updates safely.
 */
@EventBusSubscriber(modid = ModIds.MOD_ID)
public final class GooCoatingSyncNetwork {
    public static final String PROTOCOL_VERSION = "1";

    /** Residual dripping duration (6 seconds) after stepping out of molten or bioluminescent fluid. */
    public static final int RESIDUAL_FLUID_COATING_TICKS = 120;

    /** Periodic refresh cadence (ticks) while an entity stays coated so duration fade stays smooth. */
    private static final int ACTIVE_REFRESH_INTERVAL_TICKS = 20;

    /** Cadence (ticks) for scanning block/fluid contact on uncoated entities (low overhead). */
    private static final int FLUID_PROBE_INTERVAL_TICKS = 8;

    private record ResidualCoating(GooCoatingVariant variant, long expireGameTime) {}

    private static final ConcurrentHashMap<Integer, ResidualCoating> RESIDUAL_FLUID_COATING =
            new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<Integer, GooCoatingSyncPayload> LAST_SENT =
            new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<Fluid, GooCoatingVariant> FLUID_VARIANT_CACHE =
            new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<Block, GooCoatingVariant> BLOCK_VARIANT_CACHE =
            new ConcurrentHashMap<>();
    private static final ThreadLocal<BlockPos.MutableBlockPos> ABOVE_FEET_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private GooCoatingSyncNetwork() {}

    // -------------------------------------------------------------------------
    // Payload registration (mod bus via NeoForge 26.4 IModBusEvent auto-routing)
    // -------------------------------------------------------------------------

    @SubscribeEvent
    public static void onRegisterPayloads(RegisterPayloadHandlersEvent event) {
        PayloadRegistrar registrar = event.registrar(PROTOCOL_VERSION).optional();
        registrar.playToClient(
                GooCoatingSyncPayload.TYPE,
                GooCoatingSyncPayload.STREAM_CODEC,
                GooCoatingSyncNetwork::handleSyncClient
        );
    }

    /** Handles an incoming sync payload on the client thread (zero client-only class imports). */
    static void handleSyncClient(GooCoatingSyncPayload payload, IPayloadContext context) {
        context.enqueueWork(() -> GooCoatingSyncCache.applySync(payload));
    }

    // -------------------------------------------------------------------------
    // Server-side multiplayer tracking hooks (NeoForge game event bus)
    // -------------------------------------------------------------------------

    @SubscribeEvent
    public static void onMobEffectAdded(MobEffectEvent.Added event) {
        LivingEntity entity = event.getEntity();
        if (entity == null || entity.level().isClientSide()) {
            return;
        }
        MobEffectInstance added = event.getEffectInstance();
        if (added != null && isCoatingRelevantEffect(added.getEffect())) {
            int id = entity.getId();
            GooCoatingVariant touched = detectFluidOrBlockCoating(entity);
            if (touched.isVisible()) {
                RESIDUAL_FLUID_COATING.put(
                        id,
                        new ResidualCoating(touched, entity.level().getGameTime() + RESIDUAL_FLUID_COATING_TICKS)
                );
            } else if (added.getEffect().equals(ModEffectsV2.GOO_COATED_WHITE)) {
                ResidualCoating prevRes = RESIDUAL_FLUID_COATING.isEmpty() ? null : RESIDUAL_FLUID_COATING.get(id);
                if (prevRes != null && prevRes.variant() == GooCoatingVariant.BLACK_GOO) {
                    RESIDUAL_FLUID_COATING.remove(id, prevRes);
                }
            }
            syncEntityToTrackers(entity, null, true);
        }
    }

    @SubscribeEvent
    public static void onMobEffectRemoved(MobEffectEvent.Remove event) {
        LivingEntity entity = event.getEntity();
        if (entity == null || entity.level().isClientSide()) {
            return;
        }
        Holder<MobEffect> removed = event.getEffect();
        if (removed != null && isCoatingRelevantEffect(removed)) {
            if (!RESIDUAL_FLUID_COATING.isEmpty() && !detectFluidOrBlockCoating(entity).isVisible()) {
                RESIDUAL_FLUID_COATING.remove(entity.getId());
            }
            syncEntityToTrackers(entity, removed, true);
        }
    }

    @SubscribeEvent
    public static void onMobEffectExpired(MobEffectEvent.Expired event) {
        LivingEntity entity = event.getEntity();
        if (entity == null || entity.level().isClientSide()) {
            return;
        }
        MobEffectInstance expired = event.getEffectInstance();
        if (expired != null && isCoatingRelevantEffect(expired.getEffect())) {
            syncEntityToTrackers(entity, expired.getEffect(), true);
        }
    }

    @SubscribeEvent
    public static void onStartTracking(PlayerEvent.StartTracking event) {
        if (!(event.getEntity() instanceof ServerPlayer viewer)) {
            return;
        }
        if (!(event.getTarget() instanceof LivingEntity target) || target.level().isClientSide()) {
            return;
        }
        GooCoatingSyncPayload payload = buildPayloadForEntity(target, null);
        if (payload.isActive()) {
            PacketDistributor.sendToPlayer(viewer, payload);
        }
    }

    @SubscribeEvent
    public static void onEntityTick(EntityTickEvent.Post event) {
        Entity raw = event.getEntity();
        if (!(raw instanceof LivingEntity entity) || entity.level().isClientSide() || !entity.isAlive()) {
            return;
        }

        int id = entity.getId();
        int tickMod = Math.floorMod(entity.tickCount + id, FLUID_PROBE_INTERVAL_TICKS);
        long gameTime = entity.level().getGameTime();

        if (tickMod == 0) {
            GooCoatingVariant touched = detectFluidOrBlockCoating(entity);
            if (touched.isVisible()) {
                ResidualCoating prev = RESIDUAL_FLUID_COATING.put(
                        id,
                        new ResidualCoating(touched, gameTime + RESIDUAL_FLUID_COATING_TICKS)
                );
                if (prev == null || prev.variant() != touched) {
                    syncEntityToTrackers(entity, null, true);
                    return;
                }
            }
        }

        // Expire stale residual fluid coating or refresh active coatings smoothly (zero autoboxing when empty)
        ResidualCoating residual = RESIDUAL_FLUID_COATING.isEmpty() ? null : RESIDUAL_FLUID_COATING.get(id);
        if (residual != null && gameTime >= residual.expireGameTime()) {
            RESIDUAL_FLUID_COATING.remove(id, residual);
            syncEntityToTrackers(entity, null, true);
            return;
        }

        GooCoatingSyncPayload prevSent = LAST_SENT.isEmpty() ? null : LAST_SENT.get(id);
        if (prevSent != null && shouldSyncFireStateFlip(prevSent, entity.isOnFire())) {
            // Instant 1-tick sync when black-coated entity ignites (molten) or extinguishes
            syncEntityToTrackers(entity, null, false);
            return;
        }

        if (prevSent != null || !entity.getActiveEffectsMap().isEmpty() || residual != null) {
            if (Math.floorMod(entity.tickCount + id, ACTIVE_REFRESH_INTERVAL_TICKS) == 0) {
                syncEntityToTrackers(entity, null, false);
            }
        }
    }

    @SubscribeEvent
    public static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        int id = event.getEntity().getId();
        if (event.getLevel().isClientSide()) {
            GooCoatingSyncCache.remove(id);
        } else {
            RESIDUAL_FLUID_COATING.remove(id);
            LAST_SENT.remove(id);
        }
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        RESIDUAL_FLUID_COATING.clear();
        LAST_SENT.clear();
        FLUID_VARIANT_CACHE.clear();
        BLOCK_VARIANT_CACHE.clear();
    }

    // -------------------------------------------------------------------------
    // Payload resolution & inspection helpers
    // -------------------------------------------------------------------------

    /**
     * Inspects {@code entity}'s active effects, fire/glowing synergy, and residual goo fluid
     * immersion to construct a compact {@link GooCoatingSyncPayload}.
     */
    public static GooCoatingSyncPayload buildPayloadForEntity(
            LivingEntity entity,
            @Nullable Holder<MobEffect> excludingEffect
    ) {
        if (entity == null) {
            return GooCoatingSyncPayload.cleared(0);
        }

        int entityId = entity.getId();
        boolean black = false;
        int blackTicks = 0;
        int blackAmp = 0;
        boolean white = false;
        int whiteTicks = 0;
        int whiteAmp = 0;
        boolean molten = false;
        int moltenTicks = 0;
        int moltenAmp = 0;
        boolean biolum = false;
        int biolumTicks = 0;
        int biolumAmp = 0;
        boolean rubberscreen = false;
        int screenTicks = 0;
        boolean caged = false;
        boolean glowing = false;

        Map<Holder<MobEffect>, MobEffectInstance> effects = entity.getActiveEffectsMap();
        if (!effects.isEmpty()) {
            for (Map.Entry<Holder<MobEffect>, MobEffectInstance> entry : effects.entrySet()) {
                Holder<MobEffect> holder = entry.getKey();
                MobEffectInstance inst = entry.getValue();
                if (holder == null || inst == null || holder.equals(excludingEffect)) {
                    continue;
                }
                if (holder.equals(ModEffectsV2.GOO_COATED_BLACK)) {
                    black = true;
                    blackTicks = Math.max(blackTicks, inst.getDuration());
                    blackAmp = Math.max(blackAmp, inst.getAmplifier());
                } else if (holder.equals(ModEffectsV2.GOO_COATED_WHITE)) {
                    white = true;
                    whiteTicks = Math.max(whiteTicks, inst.getDuration());
                    whiteAmp = Math.max(whiteAmp, inst.getAmplifier());
                } else if (holder.equals(ModEffectsV2.RUBBERSCREEN)) {
                    rubberscreen = true;
                    screenTicks = Math.max(screenTicks, inst.getDuration());
                } else if (holder.equals(ModEffectsV2.RUBBER_CAGED)) {
                    caged = true;
                } else if (holder.equals(MobEffects.GLOWING)) {
                    glowing = true;
                } else {
                    Identifier key = holder.unwrapKey().map(k -> k.identifier()).orElse(null);
                    if (key != null && ModIds.MOD_ID.equals(key.getNamespace())) {
                        GooCoatingVariant extra = GooCoatingVariant.classifyRegistryPath(key.getPath());
                        if (extra == GooCoatingVariant.MOLTEN_LATEX) {
                            molten = true;
                            moltenTicks = Math.max(moltenTicks, inst.getDuration());
                            moltenAmp = Math.max(moltenAmp, inst.getAmplifier());
                        } else if (extra == GooCoatingVariant.BIOLUMINESCENT) {
                            biolum = true;
                            biolumTicks = Math.max(biolumTicks, inst.getDuration());
                            biolumAmp = Math.max(biolumAmp, inst.getAmplifier());
                        }
                    }
                }
            }
        }

        // Residual fluid contact (e.g. molten_latex lava pool or bioluminescent goo)
        ResidualCoating residual = RESIDUAL_FLUID_COATING.isEmpty() ? null : RESIDUAL_FLUID_COATING.get(entityId);
        if (residual != null && entity.level() != null) {
            long remaining = residual.expireGameTime() - entity.level().getGameTime();
            if (remaining > 0) {
                int remInt = (int) Math.min(RESIDUAL_FLUID_COATING_TICKS, remaining);
                switch (residual.variant()) {
                    case MOLTEN_LATEX -> {
                        molten = true;
                        moltenTicks = Math.max(moltenTicks, remInt * 6);
                        moltenAmp = Math.max(moltenAmp, blackAmp);
                    }
                    case BIOLUMINESCENT -> {
                        biolum = true;
                        biolumTicks = Math.max(biolumTicks, remInt * 6);
                        biolumAmp = Math.max(biolumAmp, Math.max(blackAmp, whiteAmp));
                    }
                    case BLACK_GOO -> {
                        black = true;
                        blackTicks = Math.max(blackTicks, remInt * 6);
                    }
                    case WHITE_GOO -> {
                        white = true;
                        whiteTicks = Math.max(whiteTicks, remInt * 6);
                    }
                    default -> {}
                }
            }
        }

        GooCoatingProfile resolved = GooCoatingProfile.resolve(
                black, blackTicks, blackAmp,
                white, whiteTicks, whiteAmp,
                molten, moltenTicks, moltenAmp,
                biolum, biolumTicks, biolumAmp,
                rubberscreen, screenTicks,
                caged,
                entity.isOnFire(),
                glowing,
                0.0f
        );

        if (!resolved.isVisible()) {
            return GooCoatingSyncPayload.cleared(entityId);
        }

        int flags = (rubberscreen ? GooCoatingProfile.FLAG_RUBBERSCREEN : 0)
                | (caged ? GooCoatingProfile.FLAG_CAGED : 0)
                | (molten ? GooCoatingProfile.FLAG_MOLTEN_IMMERSION : 0)
                | (biolum ? GooCoatingProfile.FLAG_BIOLUM_IMMERSION : 0);

        int bestTicks = Math.max(
                Math.max(blackTicks, whiteTicks),
                Math.max(Math.max(moltenTicks, biolumTicks), screenTicks)
        );
        if (bestTicks <= 0) {
            bestTicks = LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        }

        return GooCoatingSyncPayload.active(
                entityId,
                resolved.variant(),
                resolved.intensity(),
                resolved.amplifier(),
                flags,
                bestTicks
        );
    }

    private static void syncEntityToTrackers(
            LivingEntity entity,
            @Nullable Holder<MobEffect> excludingEffect,
            boolean forceSend
    ) {
        GooCoatingSyncPayload payload = buildPayloadForEntity(entity, excludingEffect);
        int id = entity.getId();
        GooCoatingSyncPayload prev = LAST_SENT.get(id);

        if (!payload.isActive()) {
            if (prev != null) {
                LAST_SENT.remove(id);
                PacketDistributor.sendToPlayersTrackingEntityAndSelf(entity, payload);
            }
            return;
        }

        if (!forceSend && prev != null && payloadsNearlyEqual(prev, payload)) {
            return;
        }

        LAST_SENT.put(id, payload);
        PacketDistributor.sendToPlayersTrackingEntityAndSelf(entity, payload);
    }

    /**
     * Returns {@code true} when an already-coated entity's fire state transitioned between
     * {@code BLACK_GOO <-> MOLTEN_LATEX} so remote clients sync in 1 tick instead of waiting
     * for the 20-tick periodic refresh.
     */
    static boolean shouldSyncFireStateFlip(@Nullable GooCoatingSyncPayload prev, boolean onFire) {
        if (prev == null || !prev.isActive()) {
            return false;
        }
        GooCoatingVariant prevVariant = prev.variant();
        if (onFire && prevVariant == GooCoatingVariant.BLACK_GOO) {
            return true;
        }
        boolean moltenFromFire = prevVariant == GooCoatingVariant.MOLTEN_LATEX
                && (prev.unsignedFlags() & GooCoatingProfile.FLAG_MOLTEN_IMMERSION) == 0;
        return !onFire && moltenFromFire;
    }

    /** Returns true when two payloads match closely enough to skip redundant network traffic. */
    static boolean payloadsNearlyEqual(GooCoatingSyncPayload a, GooCoatingSyncPayload b) {
        return a.variantId() == b.variantId()
                && a.amplifier() == b.amplifier()
                && a.flags() == b.flags()
                && Math.abs(a.intensityByte() - b.intensityByte()) <= 4;
    }

    private static boolean isCoatingRelevantEffect(Holder<MobEffect> holder) {
        if (holder.equals(ModEffectsV2.GOO_COATED_BLACK)
                || holder.equals(ModEffectsV2.GOO_COATED_WHITE)
                || holder.equals(ModEffectsV2.RUBBERSCREEN)
                || holder.equals(ModEffectsV2.RUBBER_CAGED)
                || holder.equals(MobEffects.GLOWING)) {
            return true;
        }
        Identifier key = holder.unwrapKey().map(k -> k.identifier()).orElse(null);
        return key != null
                && ModIds.MOD_ID.equals(key.getNamespace())
                && GooCoatingVariant.classifyRegistryPath(key.getPath()).isVisible();
    }

    private static GooCoatingVariant detectFluidOrBlockCoating(LivingEntity entity) {
        if (entity.level() == null) {
            return GooCoatingVariant.NONE;
        }
        BlockPos feet = entity.blockPosition();
        GooCoatingVariant atFeet = classifyFluidOrBlockAt(entity, feet);
        if (atFeet.isVisible()) {
            return atFeet;
        }
        if (entity.getEyeHeight() >= 1.0F) {
            BlockPos.MutableBlockPos above = ABOVE_FEET_CURSOR.get()
                    .set(feet.getX(), feet.getY() + 1, feet.getZ());
            return classifyFluidOrBlockAt(entity, above);
        }
        return GooCoatingVariant.NONE;
    }

    private static GooCoatingVariant classifyFluidOrBlockAt(LivingEntity entity, BlockPos pos) {
        if (!entity.level().isLoaded(pos)) {
            return GooCoatingVariant.NONE;
        }
        FluidState fluid = entity.level().getFluidState(pos);
        if (!fluid.isEmpty()) {
            Fluid fluidType = fluid.getType();
            if (fluidType != Fluids.WATER && fluidType != Fluids.LAVA) {
                GooCoatingVariant v = FLUID_VARIANT_CACHE.get(fluidType);
                if (v == null) {
                    v = resolveFluidVariant(fluidType);
                    FLUID_VARIANT_CACHE.put(fluidType, v);
                }
                if (v.isVisible()) {
                    return v;
                }
            }
        }
        BlockState state = entity.level().getBlockState(pos);
        if (!state.isAir()) {
            Block block = state.getBlock();
            GooCoatingVariant v = BLOCK_VARIANT_CACHE.get(block);
            if (v == null) {
                v = resolveBlockVariant(block);
                BLOCK_VARIANT_CACHE.put(block, v);
            }
            if (v.isVisible()) {
                return v;
            }
        }
        return GooCoatingVariant.NONE;
    }

    private static GooCoatingVariant resolveFluidVariant(Fluid fluidType) {
        Identifier fluidId = BuiltInRegistries.FLUID.getKey(fluidType);
        if (fluidId != null && ModIds.MOD_ID.equals(fluidId.getNamespace())) {
            GooCoatingVariant v = GooCoatingVariant.classifyRegistryPath(fluidId.getPath());
            if (v.isVisible()) {
                return v;
            }
        }
        return GooCoatingVariant.NONE;
    }

    private static GooCoatingVariant resolveBlockVariant(Block block) {
        Identifier blockId = BuiltInRegistries.BLOCK.getKey(block);
        if (blockId != null && ModIds.MOD_ID.equals(blockId.getNamespace())) {
            String path = blockId.getPath();
            if (path.contains("molten_latex") || path.contains("bioluminescent_")
                    || path.contains("liquid_goo") || path.contains("liquid_latex")) {
                return GooCoatingVariant.classifyRegistryPath(path);
            }
        }
        return GooCoatingVariant.NONE;
    }
}
