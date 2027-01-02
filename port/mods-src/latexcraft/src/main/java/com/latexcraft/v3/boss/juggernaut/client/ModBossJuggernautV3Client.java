package com.latexcraft.v3.boss.juggernaut.client;

import com.latexcraft.v3.boss.juggernaut.FerroPolymerJuggernautEntity;
import com.latexcraft.v3.boss.juggernaut.JuggernautBossIds;
import com.latexcraft.v3.boss.juggernaut.ModBossJuggernautV3;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; {@code LayerDefinition} bootstrap for Giant Boss #4
 * {@code latexcraft:v3_ferro_juggernaut}. Strictly isolated under {@code .client} for dedicated
 * server side safety.
 */
public final class ModBossJuggernautV3Client {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(JuggernautBossIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<FerroPolymerJuggernautEntity>>
            FERRO_POLYMER_JUGGERNAUT_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModBossJuggernautV3.FERRO_POLYMER_JUGGERNAUT, FerroPolymerJuggernautRenderer::new);

    private ModBossJuggernautV3Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                FerroPolymerJuggernautModel.LAYER_LOCATION,
                FerroPolymerJuggernautModel::createBodyLayer);
    }

    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModBossJuggernautV3Client::registerLayerDefinitions);
    }
}
