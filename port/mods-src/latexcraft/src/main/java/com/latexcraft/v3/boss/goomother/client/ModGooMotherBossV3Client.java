package com.latexcraft.v3.boss.goomother.client;

import com.latexcraft.v3.boss.goomother.GooMotherIds;
import com.latexcraft.v3.boss.goomother.ModGooMotherBossV3;
import com.latexcraft.v3.boss.goomother.PrimordialGooMotherEntity;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; model layer bootstrap for Giant Boss #6 —
 * <b>The Primordial Goo-Mother Hive</b> ({@code latexcraft:v3_primordial_goomother}).
 *
 * <p>Strictly isolated under {@code com.latexcraft.v3.boss.goomother.client} so dedicated servers
 * never load any Minecraft client or Blaze3D classes. Invoked from {@code ModV3ClientBootstrap}
 * via {@code tools/v3_fragments/lc2_boss_goomother.json}.
 */
public final class ModGooMotherBossV3Client {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(GooMotherIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<PrimordialGooMotherEntity>>
            PRIMORDIAL_GOOMOTHER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModGooMotherBossV3.PRIMORDIAL_GOOMOTHER,
                    PrimordialGooMotherRenderer::new
            );

    private ModGooMotherBossV3Client() {}

    /** Idempotently attaches entity renderer &amp; model layer definitions on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        if (!INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModGooMotherBossV3Client::registerLayerDefinitions);
    }

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                PrimordialGooMotherModel.LAYER_LOCATION,
                PrimordialGooMotherModel::createBodyLayer
        );
    }
}
