package com.latexcraft.v3.mob.aqua.pelagic.client;

import com.latexcraft.v3.mob.aqua.pelagic.LuminousMantaRayV3Entity;
import com.latexcraft.v3.mob.aqua.pelagic.ModAquaPelagicMobsV3;
import com.latexcraft.v3.mob.aqua.pelagic.NeonJellyfishDrifterV3Entity;
import com.latexcraft.v3.mob.aqua.pelagic.PelagicAquaIdsV3;
import com.latexcraft.v3.mob.aqua.pelagic.PhantomCombJellyV3Entity;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registry for all 3 V3 Bioluminescent Pelagic
 * Aquatic species. Strictly isolated under {@code .client} for dedicated-server side safety and
 * wired via {@code tools/v3_fragments/lc2_aqua_manta_jelly.json} ({@code order: 60}).
 */
public final class ModAquaPelagicMobsV3Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(PelagicAquaIdsV3.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<LuminousMantaRayV3Entity>>
            LUMINOUS_MANTA_RAY_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaPelagicMobsV3.LUMINOUS_MANTA_RAY,
                    LuminousMantaRayV3Renderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<NeonJellyfishDrifterV3Entity>>
            NEON_JELLYFISH_DRIFTER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaPelagicMobsV3.NEON_JELLYFISH_DRIFTER,
                    NeonJellyfishDrifterV3Renderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<PhantomCombJellyV3Entity>>
            PHANTOM_COMB_JELLY_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModAquaPelagicMobsV3.PHANTOM_COMB_JELLY,
                    PhantomCombJellyV3Renderer::new
            );

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModAquaPelagicMobsV3Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                LuminousMantaRayV3Model.LAYER_LOCATION,
                LuminousMantaRayV3Model::createBodyLayer
        );
        event.registerLayerDefinition(
                NeonJellyfishDrifterV3Model.LAYER_LOCATION,
                NeonJellyfishDrifterV3Model::createBodyLayer
        );
        event.registerLayerDefinition(
                PhantomCombJellyV3Model.LAYER_LOCATION,
                PhantomCombJellyV3Model::createBodyLayer
        );
    }

    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModAquaPelagicMobsV3Client::registerLayerDefinitions);
    }
}
