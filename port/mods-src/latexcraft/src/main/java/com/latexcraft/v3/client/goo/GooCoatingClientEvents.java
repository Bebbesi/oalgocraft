package com.latexcraft.v3.client.goo;

import com.latexcraft.LatexCraft;
import com.latexcraft.ModIds;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ParticleStatus;
import net.minecraft.util.RandomSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.phys.AABB;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RenderFrameEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.level.LevelEvent;

/**
 * Client-only lifecycle and 3D dripping goo particle emitter for V3 goo coating visibility.
 *
 * <p>Registered via {@code ModV3ClientBootstrap} ({@link #initClient(IEventBus)} from
 * {@code tools/v3_fragments/lc1_goo_fbx_vis.json}) with idempotent {@link AtomicBoolean} guarding.
 * Emits variant-accurate dripping droplets around torso and limbs of both vanilla players/mobs
 * and FBXCraft avatars (respecting real avatar heights recorded by {@link FbxGooHaloLayer} and
 * multiplayer coatings stored in {@link GooCoatingSyncCache}), and resets pooled render callbacks
 * cleanly on every frame and disconnect.
 */
public final class GooCoatingClientEvents {
    private static final double DRIP_RANGE_SQ = 28.0 * 28.0;
    private static final AtomicBoolean GAME_BUS_REGISTERED = new AtomicBoolean(false);

    // Pre-allocated immutable DustParticleOptions (zero per-tick allocation on hot paths)
    private static final DustParticleOptions BLACK_DROP =
            new DustParticleOptions(GooCoatingVariant.BLACK_GOO.particleRgb(), 0.90f);
    private static final DustParticleOptions BLACK_SHEEN_DROP =
            new DustParticleOptions(GooCoatingVariant.BLACK_GOO.secondaryParticleRgb(), 0.65f);
    private static final DustParticleOptions WHITE_DROP =
            new DustParticleOptions(GooCoatingVariant.WHITE_GOO.particleRgb(), 0.90f);
    private static final DustParticleOptions WHITE_PEARL_DROP =
            new DustParticleOptions(GooCoatingVariant.WHITE_GOO.secondaryParticleRgb(), 0.68f);
    private static final DustParticleOptions MOLTEN_CRIMSON_DROP =
            new DustParticleOptions(GooCoatingVariant.MOLTEN_LATEX.particleRgb(), 0.95f);
    private static final DustParticleOptions MOLTEN_OBSIDIAN_DROP =
            new DustParticleOptions(GooCoatingVariant.MOLTEN_LATEX.secondaryParticleRgb(), 0.85f);
    private static final DustParticleOptions BIOLUM_CYAN_DROP =
            new DustParticleOptions(GooCoatingVariant.BIOLUMINESCENT.particleRgb(), 0.88f);
    private static final DustParticleOptions BIOLUM_VIOLET_DROP =
            new DustParticleOptions(GooCoatingVariant.BIOLUMINESCENT.secondaryParticleRgb(), 0.82f);

    private static long tickClock = 0L;

    private GooCoatingClientEvents() {}

    /**
     * Canonical V3 client bootstrap hook invoked by {@code ModV3ClientBootstrap} on
     * {@code Dist.CLIENT} via {@code tools/v3_fragments/lc1_goo_fbx_vis.json}. Idempotent.
     */
    public static void initClient(IEventBus modEventBus) {
        ensureGameBusRegistered();
    }

    /** Idempotently attaches all client game-bus listeners for V3 goo coating rendering &amp; FX. */
    public static void ensureGameBusRegistered() {
        if (!GAME_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        NeoForge.EVENT_BUS.addListener(GooCoatingClientEvents::onRenderFramePre);
        NeoForge.EVENT_BUS.addListener(GooCoatingClientEvents::onClientTick);
        NeoForge.EVENT_BUS.addListener(GooCoatingClientEvents::onEntityLeaveLevel);
        NeoForge.EVENT_BUS.addListener(GooCoatingClientEvents::onLevelUnload);
        NeoForge.EVENT_BUS.addListener(GooCoatingClientEvents::onClientLogout);
        LatexCraft.LOGGER.info(
                "[LatexCraft] V3 GooCoating dual-visibility client hooks initialized (fbxskins={})",
                FbxGooReflectionBridge.isAvailable()
        );
    }

    public static void onRenderFramePre(RenderFrameEvent.Pre event) {
        FbxGooHaloLayer.beginFrame();
        GooDripRibbonRenderer.beginFrame();
    }

    public static void onClientTick(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.level == null || mc.player == null || mc.isPaused()) {
            return;
        }
        tickClock++;
        GooCoatingSyncCache.setCurrentTick(tickClock);

        if ((tickClock % 40L) == 0L) {
            GooCoatingSyncCache.pruneExpired(tickClock);
        }

        if (mc.options != null && mc.options.particles().get() == ParticleStatus.MINIMAL) {
            return;
        }

        ClientLevel level = mc.level;
        LivingEntity camera = mc.player;
        double camX = camera.getX();
        double camY = camera.getY();
        double camZ = camera.getZ();
        boolean cacheEmpty = GooCoatingSyncCache.isEmpty();

        for (Entity raw : level.entitiesForRendering()) {
            if (!(raw instanceof LivingEntity living) || !living.isAlive() || living.isInvisible()) {
                continue;
            }
            if (cacheEmpty && living.getActiveEffectsMap().isEmpty()) {
                continue;
            }
            if (living.distanceToSqr(camX, camY, camZ) > DRIP_RANGE_SQ) {
                continue;
            }

            GooCoatingProfile profile = resolveClientTickProfile(living);
            if (profile == null || !profile.variant().isVisible()) {
                continue;
            }

            int interval = profile.dripIntervalTicks();
            if (interval > 0 && living.tickCount > 0 && (living.tickCount % interval == 0)) {
                spawnLimbDripParticle(level, living, profile);
            }
        }
    }

    public static void onEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (event.getLevel().isClientSide()) {
            int id = event.getEntity().getId();
            GooCoatingSyncCache.remove(id);
            FbxGooReflectionBridge.removeAvatarHeight(id);
        }
    }

    public static void onLevelUnload(LevelEvent.Unload event) {
        if (event.getLevel().isClientSide()) {
            GooCoatingSyncCache.clear();
            FbxGooReflectionBridge.clearCaches();
            FbxGooHaloLayer.clearBuffers();
            GooDripRibbonRenderer.clearPool();
        }
    }

    public static void onClientLogout(ClientPlayerNetworkEvent.LoggingOut event) {
        GooCoatingSyncCache.clear();
        FbxGooReflectionBridge.clearCaches();
        FbxGooHaloLayer.clearBuffers();
        GooDripRibbonRenderer.clearPool();
    }

    private static GooCoatingProfile resolveClientTickProfile(LivingEntity living) {
        float timeSeconds = living.tickCount / (float) LatexV2Contracts.TICKS_PER_SECOND;
        GooCoatingProfile synced = GooCoatingSyncCache.getProfile(living.getId(), timeSeconds);
        if (synced != null && synced.isVisible()) {
            return synced;
        }
        if (living.getActiveEffectsMap().isEmpty()) {
            return null;
        }

        MobEffectInstance blackInst = living.getEffect(ModEffectsV2.GOO_COATED_BLACK);
        MobEffectInstance whiteInst = living.getEffect(ModEffectsV2.GOO_COATED_WHITE);
        MobEffectInstance screenInst = living.getEffect(ModEffectsV2.RUBBERSCREEN);
        if (blackInst == null && whiteInst == null && screenInst == null) {
            return null;
        }
        return GooCoatingProfile.resolve(
                blackInst != null, blackInst != null ? blackInst.getDuration() : 0, blackInst != null ? blackInst.getAmplifier() : 0,
                whiteInst != null, whiteInst != null ? whiteInst.getDuration() : 0, whiteInst != null ? whiteInst.getAmplifier() : 0,
                false, 0, 0,
                false, 0, 0,
                screenInst != null, screenInst != null ? screenInst.getDuration() : 0,
                ModEffectsV2.isRubberCaged(living),
                living.isOnFire(),
                living.hasEffect(MobEffects.GLOWING),
                timeSeconds
        );
    }

    private static void spawnLimbDripParticle(
            ClientLevel level,
            LivingEntity entity,
            GooCoatingProfile profile
    ) {
        AABB box = entity.getBoundingBox();
        RandomSource rand = entity.getRandom();
        float realHeight = FbxGooReflectionBridge.getAvatarHeight(entity.getId(), (float) box.getYsize());
        double halfW = Math.max(0.22, box.getXsize() * 0.46);
        double angle = rand.nextDouble() * Math.PI * 2.0;
        double radius = halfW * (0.55 + rand.nextDouble() * 0.45);

        // Concentrate dripping particles organically around shoulders, torso, arms, hips, and thighs
        double heightFrac = 0.22 + rand.nextDouble() * 0.62;
        double x = entity.getX() + Math.cos(angle) * radius;
        double y = box.minY + heightFrac * Math.max(0.45, realHeight);
        double z = entity.getZ() + Math.sin(angle) * radius;

        double vx = (rand.nextDouble() - 0.5) * 0.012;
        double vy = -0.048 - rand.nextDouble() * 0.032;
        double vz = (rand.nextDouble() - 0.5) * 0.012;

        GooCoatingVariant variant = profile.variant();
        switch (variant) {
            case MOLTEN_LATEX -> {
                ParticleOptions main = rand.nextInt(3) == 0 ? MOLTEN_OBSIDIAN_DROP : MOLTEN_CRIMSON_DROP;
                level.addParticle(main, x, y, z, vx, vy, vz);
                if (rand.nextInt(3) == 0) {
                    level.addParticle(ParticleTypes.DRIPPING_LAVA, x, y, z, 0.0, -0.025, 0.0);
                }
            }
            case BIOLUMINESCENT -> {
                ParticleOptions main = rand.nextBoolean() ? BIOLUM_CYAN_DROP : BIOLUM_VIOLET_DROP;
                level.addParticle(main, x, y, z, vx, vy * 0.75, vz);
                if (rand.nextInt(3) == 0) {
                    level.addParticle(ParticleTypes.GLOW, x, y, z, vx * 0.5, 0.015, vz * 0.5);
                }
            }
            case WHITE_GOO -> {
                ParticleOptions main = rand.nextInt(4) == 0 ? WHITE_PEARL_DROP : WHITE_DROP;
                level.addParticle(main, x, y, z, vx, vy, vz);
            }
            default -> {
                ParticleOptions main = rand.nextInt(4) == 0 ? BLACK_SHEEN_DROP : BLACK_DROP;
                level.addParticle(main, x, y, z, vx, vy, vz);
                if (rand.nextInt(4) == 0) {
                    level.addParticle(ParticleTypes.DRIPPING_OBSIDIAN_TEAR, x, y, z, 0.0, -0.02, 0.0);
                }
            }
        }
    }
}
