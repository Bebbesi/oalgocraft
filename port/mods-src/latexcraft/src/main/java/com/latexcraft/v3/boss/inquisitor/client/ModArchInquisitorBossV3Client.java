package com.latexcraft.v3.boss.inquisitor.client;

import com.latexcraft.v3.boss.inquisitor.ArchInquisitorBossMath;
import com.latexcraft.v3.boss.inquisitor.ModArchInquisitorBossV3;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} bootstrap for Giant Boss #2
 * {@code latexcraft:v3_arch_inquisitor}.
 *
 * <p>Strictly isolated inside {@code .client} for dedicated-server side safety; invoked from
 * {@code ModV3ClientBootstrap} on {@code Dist.CLIENT}.
 */
public final class ModArchInquisitorBossV3Client {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    private ModArchInquisitorBossV3Client() {}

    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(ArchInquisitorBossMath.MOD_ID);
        renderers.registerRenderer(ModArchInquisitorBossV3.ARCH_INQUISITOR, ArchInquisitorRenderer::new);
        renderers.register(modEventBus);
        modEventBus.addListener(ModArchInquisitorBossV3Client::registerLayerDefinitions);
    }

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                ArchInquisitorModel.LAYER_LOCATION,
                ArchInquisitorModel::createBodyLayer
        );
    }
}
