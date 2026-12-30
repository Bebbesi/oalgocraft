package com.latexcraft.v2.mob.v8.mount.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v8.mount.ModMountsV8;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for both Wave {@code v1.0.66}
 * (V8) Rideable Latex Dimension Mounts ({@code obsidian_velvet_steed} and
 * {@code abyssal_manta_mount}). Strictly isolated inside {@code .client} for dedicated-server
 * side safety.
 */
public final class ModMountsV8Client {

    private ModMountsV8Client() {}

    /** Registers both V8 rideable mount {@link net.minecraft.client.model.geom.ModelLayerLocation}s. */
    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                ObsidianVelvetSteedModel.LAYER_LOCATION,
                ObsidianVelvetSteedModel::createBodyLayer
        );
        event.registerLayerDefinition(
                AbyssalMantaMountModel.LAYER_LOCATION,
                AbyssalMantaMountModel::createBodyLayer
        );
    }

    /** Registers both V8 mount renderers into caller-supplied {@link DependentDeferredRegister.EntityRenderers}. */
    public static void registerRenderers(
            DependentDeferredRegister.EntityRenderers entityRenderers,
            ModMountsV8.RegisteredMountsV8 registered
    ) {
        Objects.requireNonNull(entityRenderers, "entityRenderers must not be null");
        Objects.requireNonNull(registered, "registered V8 mount holders must not be null");
        entityRenderers.registerRenderer(registered.obsidianVelvetSteed(), ObsidianVelvetSteedRenderer::new);
        entityRenderers.registerRenderer(registered.abyssalMantaMount(), AbyssalMantaMountRenderer::new);
    }

    /** One-call client registration attaching renderer providers and layer definitions to {@code modEventBus}. */
    public static void register(IEventBus modEventBus, ModMountsV8.RegisteredMountsV8 registered) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        Objects.requireNonNull(registered, "registered V8 mount holders must not be null");
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);
        registerRenderers(renderers, registered);
        renderers.register(modEventBus);
        modEventBus.addListener(ModMountsV8Client::registerLayerDefinitions);
    }

    /** Convenience overload resolving the holders cached by {@link ModMountsV8#register}. */
    public static void register(IEventBus modEventBus) {
        ModMountsV8.RegisteredMountsV8 reg = ModMountsV8.getRegistered();
        if (reg == null) {
            throw new IllegalStateException(
                    "ModMountsV8.register(...) must be invoked before ModMountsV8Client.register(...)");
        }
        register(modEventBus, reg);
    }
}
