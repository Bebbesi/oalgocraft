package com.latexcraft.v3.mob.aqua.ambient.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.aqua.ambient.AbyssalStarJellyEntity;
import com.latexcraft.v3.mob.aqua.ambient.CaveAquiferNewtEntity;
import com.latexcraft.v3.mob.aqua.ambient.ModAquaAmbientMobsV3;
import com.latexcraft.v3.mob.aqua.ambient.OpalescentKoiShoalEntity;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registration for the 3 V3 Bioluminescent
 * Ambient Aquatic &amp; Cave-Aquifer species.
 *
 * <p>Strictly isolated inside {@code com.latexcraft.v3.mob.aqua.ambient.client} and invoked by
 * {@code ModV3ClientBootstrap} behind {@code FMLEnvironment.getDist().isClient()}.
 */
public final class ModAquaAmbientMobsV3Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<OpalescentKoiShoalEntity>>
            V3_OPALESCENT_KOI_SHOAL_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaAmbientMobsV3.V3_OPALESCENT_KOI_SHOAL, OpalescentKoiShoalRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalStarJellyEntity>>
            V3_ABYSSAL_STAR_JELLY_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaAmbientMobsV3.V3_ABYSSAL_STAR_JELLY, AbyssalStarJellyRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CaveAquiferNewtEntity>>
            V3_CAVE_AQUIFER_NEWT_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaAmbientMobsV3.V3_CAVE_AQUIFER_NEWT, CaveAquiferNewtRenderer::new);

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    private ModAquaAmbientMobsV3Client() {}

    /** Idempotently attaches entity renderers and model layer definitions on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModAquaAmbientMobsV3Client::registerLayerDefinitions);
    }

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                OpalescentKoiShoalModel.LAYER_LOCATION, OpalescentKoiShoalModel::createBodyLayer);
        event.registerLayerDefinition(
                AbyssalStarJellyModel.LAYER_LOCATION, AbyssalStarJellyModel::createBodyLayer);
        event.registerLayerDefinition(
                CaveAquiferNewtModel.LAYER_LOCATION, CaveAquiferNewtModel::createBodyLayer);
    }
}
