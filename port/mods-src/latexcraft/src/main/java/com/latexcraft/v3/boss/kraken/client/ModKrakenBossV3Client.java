package com.latexcraft.v3.boss.kraken.client;

import com.latexcraft.v3.boss.kraken.AbyssalKrakenEmpressEntity;
import com.latexcraft.v3.boss.kraken.KrakenPhosphorOrbEntity;
import com.latexcraft.v3.boss.kraken.ModKrakenBossV3;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; model layer bootstrap for Giant Boss #3: **Abyssal Bioluminescent
 * Kraken-Empress** ({@code latexcraft:v3_abyssal_kraken_empress}) and its Phosphor Orb projectile.
 *
 * <p>Strictly isolated inside {@code .client} for dedicated-server side safety.
 */
public final class ModKrakenBossV3Client {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModKrakenBossV3.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AbyssalKrakenEmpressEntity>>
            ABYSSAL_KRAKEN_EMPRESS_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModKrakenBossV3.ABYSSAL_KRAKEN_EMPRESS, AbyssalKrakenEmpressRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<KrakenPhosphorOrbEntity>>
            KRAKEN_PHOSPHOR_ORB_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModKrakenBossV3.KRAKEN_PHOSPHOR_ORB, KrakenPhosphorOrbRenderer::new);

    private ModKrakenBossV3Client() {}

    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModKrakenBossV3Client::registerLayerDefinitions);
    }

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                AbyssalKrakenEmpressModel.LAYER_LOCATION,
                AbyssalKrakenEmpressModel::createBodyLayer
        );
    }
}
