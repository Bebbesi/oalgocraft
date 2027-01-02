package com.latexcraft.v3.boss.leviathan.client;

import com.latexcraft.v3.boss.leviathan.ModObsidianLeviathanV3;
import com.latexcraft.v3.boss.leviathan.ObsidianLatexLeviathanEntity;
import com.latexcraft.v3.boss.leviathan.ObsidianLeviathanIds;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; model-layer initializer for Giant Boss #1:
 * {@code latexcraft:v3_obsidian_leviathan}.
 *
 * <p>Lives strictly inside {@code .client} and is invoked by {@code ModV3ClientBootstrap} behind
 * {@code FMLEnvironment.getDist().isClient()} for 100% dedicated-server safety.
 */
public final class ModObsidianLeviathanV3Client {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ObsidianLeviathanIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ObsidianLatexLeviathanEntity>>
            OBSIDIAN_LEVIATHAN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModObsidianLeviathanV3.OBSIDIAN_LEVIATHAN,
                    ObsidianLatexLeviathanRenderer::new
            );

    private ModObsidianLeviathanV3Client() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                ObsidianLatexLeviathanModel.LAYER_LOCATION,
                ObsidianLatexLeviathanModel::createBodyLayer
        );
    }

    /** Invoked by {@code ModV3ClientBootstrap} strictly on {@code Dist.CLIENT}. */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModObsidianLeviathanV3Client::registerLayerDefinitions);
    }
}
