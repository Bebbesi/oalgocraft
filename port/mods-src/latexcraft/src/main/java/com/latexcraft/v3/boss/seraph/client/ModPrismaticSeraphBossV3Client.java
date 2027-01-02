package com.latexcraft.v3.boss.seraph.client;

import com.latexcraft.v3.boss.seraph.ModPrismaticSeraphBossV3;
import com.latexcraft.v3.boss.seraph.PrismaticSeraphEntity;
import com.latexcraft.v3.boss.seraph.PrismaticSeraphIds;
import com.latexcraft.v3.boss.seraph.PrismaticShardProjectile;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; {@code LayerDefinition} bootstrap module for Giant Boss #5:
 * {@code latexcraft:v3_prismatic_seraph} and its crystalline shard projectile
 * ({@code latexcraft:v3_seraph_shard}). Strictly isolated inside {@code .client}.
 */
public final class ModPrismaticSeraphBossV3Client {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(PrismaticSeraphIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<PrismaticSeraphEntity>>
            PRISMATIC_SERAPH_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModPrismaticSeraphBossV3.PRISMATIC_SERAPH,
                    PrismaticSeraphRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<PrismaticShardProjectile>>
            PRISMATIC_SHARD_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModPrismaticSeraphBossV3.PRISMATIC_SHARD,
                    PrismaticShardRenderer::new
            );

    private ModPrismaticSeraphBossV3Client() {}

    /** Idempotently invoked on {@code Dist.CLIENT} by {@code ModV3ClientBootstrap}. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModPrismaticSeraphBossV3Client::registerLayerDefinitions);
    }

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                PrismaticSeraphModel.LAYER_LOCATION,
                PrismaticSeraphModel::createBodyLayer
        );
    }
}
