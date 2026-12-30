package com.latexcraft.v2.client;

import com.latexcraft.LatexCraft;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.fx.LatexV2ClientFx;
import com.latexcraft.v2.client.model.GooSlimeStalkerModel;
import com.latexcraft.v2.client.model.LatexCultistModel;
import com.latexcraft.v2.client.model.LatexLeviathanModel;
import com.latexcraft.v2.cross.client.CrossPoseClientHandler;
import com.latexcraft.v2.decor.client.DecorSeatRenderer;
import com.latexcraft.v2.dim.client.LatexCavernAmbienceFx;
import com.latexcraft.v2.dim.client.LatexCelestialFxV9;
import com.latexcraft.v2.dim.client.LatexDimensionAtmosphereV3Fx;
import com.latexcraft.v2.entity.boss.LatexLeviathanEntity;
import com.latexcraft.v2.entity.boss.ModBossLeviathanV2;
import com.latexcraft.v2.entity.boss.client.LatexLeviathanRenderer;
import com.latexcraft.v2.entity.cultist.LatexCultistEntity;
import com.latexcraft.v2.entity.cultist.ModMobCultistV2;
import com.latexcraft.v2.entity.cultist.client.LatexCultistRenderer;
import com.latexcraft.v2.entity.drone.client.ModMobDroneV2Client;
import com.latexcraft.v2.entity.goo.GooSlimeStalkerEntity;
import com.latexcraft.v2.entity.goo.ModMobGooV2;
import com.latexcraft.v2.entity.goo.client.GooSlimeStalkerRenderer;
import com.latexcraft.v2.entity.hound.client.ModMobHoundV2Client;
import com.latexcraft.v2.entity.juggernaut.client.ModMobJuggernautV2Client;
import com.latexcraft.v2.entity.prowler.client.ModMobProwlerV2Client;
import com.latexcraft.v2.entity.sentinel.client.ModMobSentinelV2Client;
import com.latexcraft.v2.entity.swooper.client.ModMobSwooperV2Client;
import com.latexcraft.v2.entity.weaver.client.ModMobWeaverV2Client;
import com.latexcraft.v2.fluid.client.ModFluidsV2Client;
import com.latexcraft.v2.mob.v3.client.ModEntityRenderersV3;
import com.latexcraft.v2.mob.v4.client.ModEntityRenderersV4;
import com.latexcraft.v2.mob.v5.client.ModEntityRenderersV5;
import com.latexcraft.v2.mob.v6.client.ModEntityRenderersV6;
import com.latexcraft.v2.mob.v7.client.ModEntityRenderersV7;
import com.latexcraft.v2.mob.v8.client.ModEntityRenderersV8;
import com.latexcraft.v2.mob.v9.client.ModEntityRenderersV9;
import com.latexcraft.v2.tank.LatexTankBlockEntity;
import com.latexcraft.v2.tank.ModTanksV2;
import com.latexcraft.v2.tank.client.LatexTankBlockEntityRenderer;
import com.latexcraft.v2.utility.LatexShowerBlockEntity;
import com.latexcraft.v2.utility.ModUtilityV2;
import com.latexcraft.v2.utility.client.LatexShowerBlockEntityRenderer;
import com.latexcraft.v2.vacbed.ModVacbedV2;
import com.latexcraft.v2.vacbed.VacbedSeatEntity;
import com.latexcraft.v2.weapon.bolas.ChainBolasProjectileEntity;
import com.latexcraft.v2.weapon.bolas.ModBolasWeaponV2;
import com.latexcraft.v2.weapon.bolas.RubberCageEntity;
import com.latexcraft.v2.weapon.bolas.client.ChainBolasRenderer;
import com.latexcraft.v2.weapon.bolas.client.RubberCageRenderer;
import com.latexcraft.v2.weapon.rope.ModRopeWeaponV2;
import com.latexcraft.v2.weapon.rope.RubberRopeProjectileEntity;
import com.latexcraft.v2.weapon.rope.RubberStakeEntity;
import com.latexcraft.v2.weapon.rope.client.RubberRopeProjectileRenderer;
import com.latexcraft.v2.weapon.rope.client.RubberStakeRenderer;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.blockentity.BlockEntityRendererProvider;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.NoopRenderer;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Unified client-only initialization hook for LatexCraft v2.0 on MC 26.4 / NeoForge 26.4.
 *
 * <p>Invoked from {@link LatexCraft} strictly behind {@code FMLEnvironment.getDist().isClient()}
 * so dedicated servers never load client rendering classes.
 */
public final class LatexV2ClientSetup {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DependentDeferredRegister.BlockEntityRenderers BLOCK_ENTITY_RENDERERS =
            DependentDeferredRegister.createBlockEntityRenderers(ModIdsV2.MOD_ID);

    // Seat entity renderer (CrossSeatEntity is registered inside CrossPoseClientHandler)
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<VacbedSeatEntity>>
            VACBED_SEAT_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModVacbedV2.VACBED_SEAT,
                    NoopRenderer::new
            );

    // Restraint weapon projectiles & entities
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<RubberRopeProjectileEntity>>
            RUBBER_ROPE_PROJECTILE_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModRopeWeaponV2.RUBBER_ROPE_PROJECTILE,
                    RubberRopeProjectileRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<RubberStakeEntity>>
            RUBBER_STAKE_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModRopeWeaponV2.RUBBER_STAKE_ENTITY,
                    RubberStakeRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ChainBolasProjectileEntity>>
            CHAIN_BOLAS_PROJECTILE_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModBolasWeaponV2.CHAIN_BOLAS_PROJECTILE,
                    ChainBolasRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<RubberCageEntity>>
            RUBBER_CAGE_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModBolasWeaponV2.RUBBER_CAGE_ENTITY,
                    RubberCageRenderer::new
            );

    // Mobs & Boss renderers (LatexDroneRenderer is registered inside ModMobDroneV2Client)
    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<GooSlimeStalkerEntity>>
            GOO_SLIME_STALKER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobGooV2.GOO_SLIME_STALKER,
                    GooSlimeStalkerRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<LatexCultistEntity>>
            LATEX_CULTIST_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobCultistV2.LATEX_CULTIST,
                    LatexCultistRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<LatexLeviathanEntity>>
            LATEX_LEVIATHAN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModBossLeviathanV2.LATEX_LEVIATHAN,
                    LatexLeviathanRenderer::new
            );

    // Block entity renderer: animated glossy cylindrical liquid column inside tanks
    public static final DeferredHolder<BlockEntityRendererProvider<?, ?>, BlockEntityRendererProvider<LatexTankBlockEntity, LatexTankBlockEntityRenderer.TankRenderState>>
            LATEX_TANK_BE_RENDERER = BLOCK_ENTITY_RENDERERS.registerRenderer(
                    ModTanksV2.LATEX_TANK_BE,
                    LatexTankBlockEntityRenderer::new
            );

    // Block entity renderer: full-height animated glossy latex shower jet & floor splash puddle
    public static final DeferredHolder<BlockEntityRendererProvider<?, ?>, BlockEntityRendererProvider<LatexShowerBlockEntity, LatexShowerBlockEntityRenderer.ShowerRenderState>>
            LATEX_SHOWER_BE_RENDERER = BLOCK_ENTITY_RENDERERS.registerRenderer(
                    ModUtilityV2.LATEX_SHOWER_BE,
                    LatexShowerBlockEntityRenderer::new
            );

    private LatexV2ClientSetup() {}

    /**
     * Idempotent client initialization entry point for all LatexCraft v2.0 visual systems.
     */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }

        // 1. Entity & BlockEntity renderers (register DecorSeatRenderer BEFORE attaching ENTITY_RENDERERS!)
        DecorSeatRenderer.register(ENTITY_RENDERERS);
        ENTITY_RENDERERS.register(modEventBus);
        BLOCK_ENTITY_RENDERERS.register(modEventBus);

        // 2. Mob & Boss ModelLayerLocation definitions (LatexDroneModel registered in ModMobDroneV2Client)
        modEventBus.addListener(LatexV2ClientSetup::onRegisterLayerDefinitions);

        // 3. Dedicated v2 / v1.0.56 client sub-modules
        ModFluidsV2Client.registerClientEvents(modEventBus);
        ModMobDroneV2Client.register(modEventBus);
        ModMobProwlerV2Client.register(modEventBus);
        ModMobWeaverV2Client.register(modEventBus);
        ModMobSwooperV2Client.register(modEventBus);
        ModMobJuggernautV2Client.register(modEventBus);
        ModMobSentinelV2Client.register(modEventBus);
        ModMobHoundV2Client.register(modEventBus);
        ModEntityRenderersV3.register(modEventBus);
        ModEntityRenderersV4.register(modEventBus);
        ModEntityRenderersV5.register(modEventBus);
        ModEntityRenderersV6.register(modEventBus);
        ModEntityRenderersV7.register(modEventBus);
        ModEntityRenderersV8.register(modEventBus);
        ModEntityRenderersV9.register(modEventBus);
        CrossPoseClientHandler.initClient(modEventBus);
        LatexV2ClientFx.registerClientHooks(modEventBus);
        LatexCavernAmbienceFx.register();
        LatexDimensionAtmosphereV3Fx.register();
        LatexCelestialFxV9.register();

        LatexCraft.LOGGER.info("LatexCraft v2.0 client rendering, HUD & FX initialized");
    }

    private static void onRegisterLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(GooSlimeStalkerModel.LAYER_LOCATION, GooSlimeStalkerModel::createBodyLayer);
        event.registerLayerDefinition(LatexCultistModel.LAYER_LOCATION, LatexCultistModel::createBodyLayer);
        event.registerLayerDefinition(LatexLeviathanModel.LAYER_LOCATION, LatexLeviathanModel::createBodyLayer);
    }

    /** Returns {@code true} if {@link #initClient(IEventBus)} has already executed. */
    public static boolean isInitialized() {
        return INITIALIZED.get();
    }
}
