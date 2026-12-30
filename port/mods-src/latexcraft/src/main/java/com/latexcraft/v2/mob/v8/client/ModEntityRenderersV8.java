package com.latexcraft.v2.mob.v8.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v8.ModEntitiesV8;
import com.latexcraft.v2.mob.v8.boss.ObsidianEclipseArchonEntity;
import com.latexcraft.v2.mob.v8.boss.VelvetAbyssHydraQueenEntity;
import com.latexcraft.v2.mob.v8.boss.client.ObsidianEclipseArchonModel;
import com.latexcraft.v2.mob.v8.boss.client.ObsidianEclipseArchonRenderer;
import com.latexcraft.v2.mob.v8.boss.client.VelvetAbyssHydraQueenModel;
import com.latexcraft.v2.mob.v8.boss.client.VelvetAbyssHydraQueenRenderer;
import com.latexcraft.v2.mob.v8.mount.client.ModMountsV8Client;
import com.latexcraft.v2.mob.v8.pack.client.ModMobsV8PackClient;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registry for all 8 Wave v1.0.66 (V8) entities:
 * Boss 9 ({@code obsidian_eclipse_archon}), Boss 10 ({@code velvet_abyss_hydra_queen}), 2 Rideable
 * Mounts ({@link ModMountsV8Client}), and 4 V8 Dimension Creatures ({@link ModMobsV8PackClient}).
 * Strictly isolated under {@code .client} for dedicated-server side safety.
 */
public final class ModEntityRenderersV8 {
    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ObsidianEclipseArchonEntity>>
            OBSIDIAN_ECLIPSE_ARCHON_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV8.OBSIDIAN_ECLIPSE_ARCHON, ObsidianEclipseArchonRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<VelvetAbyssHydraQueenEntity>>
            VELVET_ABYSS_HYDRA_QUEEN_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV8.VELVET_ABYSS_HYDRA_QUEEN, VelvetAbyssHydraQueenRenderer::new);

    private ModEntityRenderersV8() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                ObsidianEclipseArchonModel.LAYER_LOCATION,
                ObsidianEclipseArchonModel::createBodyLayer
        );
        event.registerLayerDefinition(
                VelvetAbyssHydraQueenModel.LAYER_LOCATION,
                VelvetAbyssHydraQueenModel::createBodyLayer
        );
        ModMountsV8Client.registerLayerDefinitions(event);
        ModMobsV8PackClient.registerLayerDefinitions(event);
    }

    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        // Register all V8 mount & creature renderers BEFORE attaching ENTITY_RENDERERS to modEventBus
        ModMountsV8Client.registerRenderers(ENTITY_RENDERERS, ModEntitiesV8.V8_MOUNTS);
        ModMobsV8PackClient.registerRenderers(ENTITY_RENDERERS, ModEntitiesV8.V8_PACK);
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModEntityRenderersV8::registerLayerDefinitions);
    }
}
