package com.latexcraft.v3.mob.fanatic.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.fanatic.FanaticAcolyteEntity;
import com.latexcraft.v3.mob.fanatic.FanaticCenobiteWardenEntity;
import com.latexcraft.v3.mob.fanatic.FanaticChoristerEntity;
import com.latexcraft.v3.mob.fanatic.FanaticFlagellantEntity;
import com.latexcraft.v3.mob.fanatic.ModMobFanaticsV3;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; {@code ModelLayerLocation} bootstrap for all 4 Latex Fanatic Cultist
 * mobs (MC 26.4).
 *
 * <p>Wired via {@code tools/v3_fragments/lc2_mob_fanatics.json -> "client_modules"} into
 * {@code ModV3ClientBootstrap} strictly on {@code Dist.CLIENT}.
 */
public final class ModMobFanaticsV3Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<FanaticAcolyteEntity>>
            FANATIC_ACOLYTE_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobFanaticsV3.FANATIC_ACOLYTE,
                    FanaticAcolyteRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<FanaticFlagellantEntity>>
            FANATIC_FLAGELLANT_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobFanaticsV3.FANATIC_FLAGELLANT,
                    FanaticFlagellantRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<FanaticCenobiteWardenEntity>>
            FANATIC_CENOBITE_WARDEN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobFanaticsV3.FANATIC_CENOBITE_WARDEN,
                    FanaticCenobiteWardenRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<FanaticChoristerEntity>>
            FANATIC_CHORISTER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobFanaticsV3.FANATIC_CHORISTER,
                    FanaticChoristerRenderer::new);

    private ModMobFanaticsV3Client() {}

    /** Registers all 4 Fanatic {@code ModelLayerLocation} geometry definitions. */
    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                FanaticAcolyteModel.LAYER_LOCATION, FanaticAcolyteModel::createBodyLayer);
        event.registerLayerDefinition(
                FanaticFlagellantModel.LAYER_LOCATION, FanaticFlagellantModel::createBodyLayer);
        event.registerLayerDefinition(
                FanaticCenobiteWardenModel.LAYER_LOCATION, FanaticCenobiteWardenModel::createBodyLayer);
        event.registerLayerDefinition(
                FanaticChoristerModel.LAYER_LOCATION, FanaticChoristerModel::createBodyLayer);
    }

    /** Attaches client renderer and model layer registrations on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModMobFanaticsV3Client::registerLayerDefinitions);
    }
}
