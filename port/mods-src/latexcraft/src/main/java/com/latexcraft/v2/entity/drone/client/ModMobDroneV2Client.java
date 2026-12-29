package com.latexcraft.v2.entity.drone.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.LatexDroneModel;
import com.latexcraft.v2.entity.drone.LatexDroneEntity;
import com.latexcraft.v2.entity.drone.ModMobDroneV2;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer &amp; model layer registration for {@code latexcraft:latex_drone} (MC 26.4).
 *
 * <p>Wired on {@code Dist.CLIENT} by {@code w5-int-registries} via {@link #register(IEventBus)}.
 */
public final class ModMobDroneV2Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<LatexDroneEntity>>
            LATEX_DRONE_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModMobDroneV2.LATEX_DRONE,
                    LatexDroneRenderer::new
            );

    private ModMobDroneV2Client() {}

    /** Registers {@link LatexDroneModel#LAYER_LOCATION} with {@link LatexDroneModel#createBodyLayer()}. */
    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(LatexDroneModel.LAYER_LOCATION, LatexDroneModel::createBodyLayer);
    }

    /** Attaches client renderer and model layer registrations to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModMobDroneV2Client::registerLayerDefinitions);
    }
}
