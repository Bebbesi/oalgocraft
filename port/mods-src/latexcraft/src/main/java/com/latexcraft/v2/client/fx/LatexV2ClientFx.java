package com.latexcraft.v2.client.fx;

import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.client.sky.LatexDimensionSkyRenderer;
import com.latexcraft.v2.effect.EffectMathV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ParticleStatus;
import net.minecraft.util.RandomSource;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.renderstate.RegisterRenderStateModifiersEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.jetbrains.annotations.Nullable;

/**
 * Client-side particle &amp; FX helper library for LatexCraft v2.0.
 *
 * <p>Provides crisp glossy black/white/goo splash droplets, shower mist spray, rubberscreen pulse
 * sparkles, tentacle slam dust/goo shockwave rings, fruit pop droplets, portal swirls, and ambient
 * dripping coating particles for nearby coated entities.
 *
 * <p>All particle helpers are strictly client-side guarded ({@code level.isClientSide()}) and
 * allocate zero OpenGL resources.
 */
public final class LatexV2ClientFx {
    private static final double AMBIENT_DRIP_RANGE_SQ = 24.0 * 24.0;

    // Reusable immutable DustParticleOptions (zero per-tick allocation on hot paths)
    private static final DustParticleOptions BLACK_LATEX_DROPLET =
            new DustParticleOptions(CoatingFxState.BLACK_DRIP_RGB, 0.85f);
    private static final DustParticleOptions BLACK_LATEX_LARGE =
            new DustParticleOptions(CoatingFxState.BLACK_DRIP_RGB, 1.25f);
    private static final DustParticleOptions WHITE_LATEX_DROPLET =
            new DustParticleOptions(CoatingFxState.WHITE_DRIP_RGB, 0.85f);
    private static final DustParticleOptions WHITE_LATEX_LARGE =
            new DustParticleOptions(CoatingFxState.WHITE_DRIP_RGB, 1.25f);
    private static final DustParticleOptions GOO_VIOLET_DROPLET =
            new DustParticleOptions(CoatingFxState.GOO_DRIP_RGB, 0.95f);
    private static final DustParticleOptions GOO_VIOLET_LARGE =
            new DustParticleOptions(CoatingFxState.GOO_DRIP_RGB, 1.35f);
    private static final DustParticleOptions RUBBERSCREEN_CYAN =
            new DustParticleOptions(CoatingFxState.RUBBERSCREEN_CYAN_RGB, 0.72f);
    private static final DustParticleOptions RUBBERSCREEN_VIOLET =
            new DustParticleOptions(CoatingFxState.RUBBERSCREEN_VIOLET_RGB, 0.68f);

    private static volatile boolean clientHooksRegistered;

    private LatexV2ClientFx() {}

    /**
     * Convenience single-call wiring helper for {@code w5-int-registries} on {@code Dist.CLIENT}.
     * Registers:
     * <ul>
     *   <li>{@link GooCoatingRenderLayer#onRegisterRenderStateModifiers} (mod bus)</li>
     *   <li>{@link GooCoatingRenderLayer#onAddLayers} (mod bus)</li>
     *   <li>{@link RubberscreenHudOverlay#onRegisterHudLayers} (mod bus)</li>
     *   <li>{@link #onClientTick(ClientTickEvent.Post)} (NeoForge game bus)</li>
     * </ul>
     */
    public static synchronized void registerClientHooks(IEventBus modEventBus) {
        if (clientHooksRegistered) {
            return;
        }
        clientHooksRegistered = true;
        modEventBus.addListener(
                RegisterRenderStateModifiersEvent.class,
                GooCoatingRenderLayer::onRegisterRenderStateModifiers);
        modEventBus.addListener(
                EntityRenderersEvent.AddLayers.class,
                GooCoatingRenderLayer::onAddLayers);
        modEventBus.addListener(RubberscreenHudOverlay::onRegisterHudLayers);
        LatexDimensionSkyRenderer.register(modEventBus);
        NeoForge.EVENT_BUS.addListener(LatexV2ClientFx::onClientTick);
    }

    /**
     * Game-bus {@link ClientTickEvent.Post} listener spawning subtle dripping black/white latex
     * droplets, rubberscreen shimmer sparkles, and nighttime falling goo-orb rain FX in the Latex
     * Dimension.
     */
    public static void onClientTick(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null) {
            return;
        }
        ClientLevel level = mc.level;
        LivingEntity cameraEntity = mc.player;
        if (level == null || cameraEntity == null) {
            NightGooRainFx.reset();
            return;
        }
        if (mc.isPaused()) {
            return;
        }

        NightGooRainFx.tick(level, cameraEntity, mc.options);

        if (mc.options != null && mc.options.particles().get() == ParticleStatus.MINIMAL) {
            return;
        }

        double camX = cameraEntity.getX();
        double camY = cameraEntity.getY();
        double camZ = cameraEntity.getZ();

        for (Entity entity : level.entitiesForRendering()) {
            if (!(entity instanceof LivingEntity living) || !living.isAlive() || living.isInvisible()
                    || living.getActiveEffectsMap().isEmpty()) {
                continue;
            }
            if (living.distanceToSqr(camX, camY, camZ) > AMBIENT_DRIP_RANGE_SQ) {
                continue;
            }

            MobEffectInstance blackInst = living.getEffect(ModEffectsV2.GOO_COATED_BLACK);
            MobEffectInstance whiteInst = blackInst == null ? living.getEffect(ModEffectsV2.GOO_COATED_WHITE) : null;
            boolean black = blackInst != null;
            boolean white = whiteInst != null;
            boolean screen = ModEffectsV2.hasRubberscreen(living);
            if (!black && !white && !screen) {
                continue;
            }

            if (black || white) {
                MobEffectInstance inst = black ? blackInst : whiteInst;
                int remaining = inst != null ? inst.getDuration() : LatexV2Contracts.GOO_COATED_DURATION_TICKS;
                float intensity = Math.max(0.20f, EffectMathV2.coatingIntensity(
                        Math.max(1, remaining),
                        LatexV2Contracts.GOO_COATED_DURATION_TICKS));
                int dripInterval = CoatingFxState.computeDripIntervalTicks(black, !black && white, intensity);
                if (CoatingFxState.shouldSpawnDrip(living.tickCount, dripInterval)) {
                    spawnEntityGooDrip(living, !black && white);
                }
            }

            if (screen && (living.tickCount % 14 == 0)) {
                spawnRubberscreenPulseSparkles(
                        level,
                        living.getX(),
                        living.getY() + living.getBbHeight() * 0.55,
                        living.getZ(),
                        Math.max(0.45, living.getBbWidth() * 0.65),
                        2);
            }
        }
    }

    /**
     * Spawns a single glossy dripping latex droplet on a coated {@link LivingEntity}'s surface.
     */
    public static void spawnEntityGooDrip(@Nullable LivingEntity entity, boolean whiteCoating) {
        if (entity == null || !entity.level().isClientSide()) {
            return;
        }
        AABB box = entity.getBoundingBox();
        RandomSource rand = entity.getRandom();
        double x = box.minX + rand.nextDouble() * Math.max(0.2, box.getXsize());
        double y = box.minY + (0.18 + rand.nextDouble() * 0.68) * Math.max(0.3, box.getYsize());
        double z = box.minZ + rand.nextDouble() * Math.max(0.2, box.getZsize());
        spawnGooCoatingDrip(entity.level(), x, y, z, whiteCoating);
    }

    /**
     * Spawns a glossy black or pearl-white dripping goo droplet at {@code (x, y, z)}.
     */
    public static void spawnGooCoatingDrip(
            @Nullable Level level, double x, double y, double z, boolean whiteCoating) {
        if (level == null || !level.isClientSide()) {
            return;
        }
        RandomSource rand = level.getRandom();
        ParticleOptions droplet = whiteCoating ? WHITE_LATEX_DROPLET : BLACK_LATEX_DROPLET;
        level.addParticle(
                droplet,
                x, y, z,
                (rand.nextDouble() - 0.5) * 0.015,
                -0.045 - rand.nextDouble() * 0.03,
                (rand.nextDouble() - 0.5) * 0.015);
        if (!whiteCoating && rand.nextInt(4) == 0) {
            level.addParticle(ParticleTypes.DRIPPING_OBSIDIAN_TEAR, x, y, z, 0.0, -0.02, 0.0);
        }
    }

    /**
     * Spawns glossy splash droplets arcing outward from a tank, pool, or coating impact.
     */
    public static void spawnGooSplashDroplets(
            @Nullable Level level,
            double x,
            double y,
            double z,
            @Nullable LatexV2Contracts.TankLiquidType liquidType,
            int count
    ) {
        if (level == null || !level.isClientSide() || count <= 0) {
            return;
        }
        RandomSource rand = level.getRandom();
        ParticleOptions main = dropletForLiquid(liquidType, false);
        ParticleOptions heavy = dropletForLiquid(liquidType, true);
        int clamped = Math.min(48, count);
        for (int i = 0; i < clamped; i++) {
            double angle = rand.nextDouble() * Math.PI * 2.0;
            double speed = 0.08 + rand.nextDouble() * 0.16;
            double vx = Math.cos(angle) * speed;
            double vy = 0.14 + rand.nextDouble() * 0.22;
            double vz = Math.sin(angle) * speed;
            level.addParticle(
                    (i % 3 == 0) ? heavy : main,
                    x + (rand.nextDouble() - 0.5) * 0.35,
                    y + rand.nextDouble() * 0.2,
                    z + (rand.nextDouble() - 0.5) * 0.35,
                    vx, vy, vz);
            if (i % 4 == 0) {
                level.addParticle(ParticleTypes.SPLASH, x, y + 0.05, z, vx * 0.6, vy * 0.5, vz * 0.6);
            }
        }
    }

    /**
     * Spawns a downward glossy mist &amp; spray curtain underneath a {@code latex_shower} nozzle.
     */
    public static void spawnShowerMistSpray(
            @Nullable Level level,
            double x,
            double y,
            double z,
            @Nullable LatexV2Contracts.TankLiquidType liquidType,
            int count
    ) {
        if (level == null || !level.isClientSide() || count <= 0) {
            return;
        }
        RandomSource rand = level.getRandom();
        ParticleOptions droplet = dropletForLiquid(liquidType, false);
        int clamped = Math.min(32, count);
        for (int i = 0; i < clamped; i++) {
            double ox = (rand.nextDouble() - 0.5) * 0.42;
            double oz = (rand.nextDouble() - 0.5) * 0.42;
            double vx = ox * 0.18;
            double vy = -0.22 - rand.nextDouble() * 0.14;
            double vz = oz * 0.18;
            level.addParticle(droplet, x + ox, y, z + oz, vx, vy, vz);
            if (i % 3 == 0) {
                level.addParticle(
                        ParticleTypes.BUBBLE_POP,
                        x + ox * 0.8, y - 0.08, z + oz * 0.8,
                        vx * 0.3, -0.08, vz * 0.3);
            }
        }
    }

    /**
     * Spawns iridescent cyan-violet-pearl rubberscreen pulse sparkles orbiting a shielded entity.
     */
    public static void spawnRubberscreenPulseSparkles(
            @Nullable Level level,
            double x,
            double y,
            double z,
            double radius,
            int count
    ) {
        if (level == null || !level.isClientSide() || count <= 0) {
            return;
        }
        RandomSource rand = level.getRandom();
        double safeRadius = Math.max(0.25, radius);
        int clamped = Math.min(36, count);
        for (int i = 0; i < clamped; i++) {
            double angle = (Math.PI * 2.0 * i / clamped) + rand.nextDouble() * 0.45;
            double px = x + Math.cos(angle) * safeRadius;
            double py = y + (rand.nextDouble() - 0.5) * 0.8;
            double pz = z + Math.sin(angle) * safeRadius;
            ParticleOptions sparkle = (i % 2 == 0) ? RUBBERSCREEN_CYAN : RUBBERSCREEN_VIOLET;
            level.addParticle(sparkle, px, py, pz, 0.0, 0.03 + rand.nextDouble() * 0.025, 0.0);
            if (i % 3 == 0) {
                level.addParticle(ParticleTypes.END_ROD, px, py, pz, 0.0, 0.02, 0.0);
            }
        }
    }

    /**
     * Spawns a radial dust + glossy obsidian/violet goo shockwave ring for Leviathan tentacle slams.
     */
    public static void spawnTentacleSlamRing(
            @Nullable Level level,
            double x,
            double y,
            double z,
            double radius,
            int count
    ) {
        if (level == null || !level.isClientSide() || count <= 0) {
            return;
        }
        RandomSource rand = level.getRandom();
        double safeRadius = Math.max(0.6, radius);
        int clamped = Math.min(64, count);
        for (int i = 0; i < clamped; i++) {
            double angle = (Math.PI * 2.0 * i) / clamped;
            double cos = Math.cos(angle);
            double sin = Math.sin(angle);
            double r = safeRadius * (0.45 + rand.nextDouble() * 0.55);
            double px = x + cos * r;
            double pz = z + sin * r;
            double speed = 0.14 + rand.nextDouble() * 0.12;
            ParticleOptions goo = (i % 3 == 0) ? GOO_VIOLET_LARGE : BLACK_LATEX_LARGE;
            level.addParticle(goo, px, y + 0.12, pz, cos * speed, 0.12 + rand.nextDouble() * 0.1, sin * speed);
            if (i % 2 == 0) {
                level.addParticle(
                        ParticleTypes.CLOUD,
                        px, y + 0.08, pz,
                        cos * speed * 0.55, 0.05, sin * speed * 0.55);
            }
        }
    }

    /**
     * Spawns glossy black latex droplets and subtle sheen glints when a Latex Tree fruit pops.
     */
    public static void spawnFruitPopDroplets(
            @Nullable Level level, double x, double y, double z, int count) {
        if (level == null || !level.isClientSide() || count <= 0) {
            return;
        }
        RandomSource rand = level.getRandom();
        int clamped = Math.min(28, count);
        for (int i = 0; i < clamped; i++) {
            double vx = (rand.nextDouble() - 0.5) * 0.22;
            double vy = 0.08 + rand.nextDouble() * 0.18;
            double vz = (rand.nextDouble() - 0.5) * 0.22;
            level.addParticle(
                    (i % 4 == 0) ? BLACK_LATEX_LARGE : BLACK_LATEX_DROPLET,
                    x, y, z, vx, vy, vz);
            if (i % 5 == 0) {
                level.addParticle(ParticleTypes.GLOW, x, y, z, vx * 0.35, vy * 0.4, vz * 0.35);
            }
        }
    }

    /**
     * Spawns viscous obsidian-cyan-violet swirling particles inside or around a {@code latex_portal}.
     */
    public static void spawnPortalSwirls(
            @Nullable Level level, double x, double y, double z, int count) {
        if (level == null || !level.isClientSide() || count <= 0) {
            return;
        }
        RandomSource rand = level.getRandom();
        int clamped = Math.min(32, count);
        for (int i = 0; i < clamped; i++) {
            double angle = rand.nextDouble() * Math.PI * 2.0;
            double r = 0.2 + rand.nextDouble() * 0.45;
            double px = x + Math.cos(angle) * r;
            double py = y + (rand.nextDouble() - 0.5) * 0.7;
            double pz = z + Math.sin(angle) * r;
            double vx = -Math.sin(angle) * 0.06;
            double vy = (rand.nextDouble() - 0.45) * 0.04;
            double vz = Math.cos(angle) * 0.06;

            int mod = i % 3;
            if (mod == 0) {
                level.addParticle(ParticleTypes.PORTAL, px, py, pz, vx, vy, vz);
            } else if (mod == 1) {
                level.addParticle(GOO_VIOLET_DROPLET, px, py, pz, vx * 0.5, vy, vz * 0.5);
            } else {
                level.addParticle(RUBBERSCREEN_CYAN, px, py, pz, vx * 0.4, vy + 0.02, vz * 0.4);
            }
        }
    }

    private static ParticleOptions dropletForLiquid(
            @Nullable LatexV2Contracts.TankLiquidType liquidType, boolean large) {
        if (liquidType == LatexV2Contracts.TankLiquidType.WHITE_LATEX) {
            return large ? WHITE_LATEX_LARGE : WHITE_LATEX_DROPLET;
        }
        if (liquidType == LatexV2Contracts.TankLiquidType.GOO) {
            return large ? GOO_VIOLET_LARGE : GOO_VIOLET_DROPLET;
        }
        return large ? BLACK_LATEX_LARGE : BLACK_LATEX_DROPLET;
    }
}
