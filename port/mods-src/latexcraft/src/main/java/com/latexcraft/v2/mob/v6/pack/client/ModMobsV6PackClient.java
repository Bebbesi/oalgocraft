package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v6.pack.ModMobsV6Pack;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 4 Wave v1.0.64 (V6)
 * Dimension Creatures. Strictly isolated inside {@code .client} for dedicated-server side safety.
 */
public final class ModMobsV6PackClient {

    private ModMobsV6PackClient() {}

    /**
     * Registers all 4 V6 creature {@link net.minecraft.client.model.geom.ModelLayerLocation}s.
     */
    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                AbyssalSeahorseDrakeModel.LAYER_LOCATION,
                AbyssalSeahorseDrakeModel::createBodyLayer
        );
        event.registerLayerDefinition(
                ObsidianCaveCentipedeModel.LAYER_LOCATION,
                ObsidianCaveCentipedeModel::createBodyLayer
        );
        event.registerLayerDefinition(
                VelvetTentacleMimicModel.LAYER_LOCATION,
                VelvetTentacleMimicModel::createBodyLayer
        );
        event.registerLayerDefinition(
                CrystalMantisStalkerModel.LAYER_LOCATION,
                CrystalMantisStalkerModel::createBodyLayer
        );
    }

    /**
     * Registers all 4 V6 creature renderers into a caller-supplied
     * {@link DependentDeferredRegister.EntityRenderers} using the registered entity holders.
     */
    public static void registerRenderers(
            DependentDeferredRegister.EntityRenderers entityRenderers,
            ModMobsV6Pack.RegisteredMobsV6Pack registered
    ) {
        Objects.requireNonNull(entityRenderers, "entityRenderers must not be null");
        Objects.requireNonNull(registered, "registered V6 mob holders must not be null");
        entityRenderers.registerRenderer(registered.abyssalSeahorseDrake(), AbyssalSeahorseDrakeRenderer::new);
        entityRenderers.registerRenderer(registered.obsidianCaveCentipede(), ObsidianCaveCentipedeRenderer::new);
        entityRenderers.registerRenderer(registered.velvetTentacleMimic(), VelvetTentacleMimicRenderer::new);
        entityRenderers.registerRenderer(registered.crystalMantisStalker(), CrystalMantisStalkerRenderer::new);
    }

    /**
     * Convenience one-call client registration attaching both renderer providers and layer
     * definitions to {@code modEventBus}.
     */
    public static void register(IEventBus modEventBus, ModMobsV6Pack.RegisteredMobsV6Pack registered) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        Objects.requireNonNull(registered, "registered V6 mob holders must not be null");
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);
        registerRenderers(renderers, registered);
        renderers.register(modEventBus);
        modEventBus.addListener(ModMobsV6PackClient::registerLayerDefinitions);
    }

    /**
     * Convenience overload resolving the holders cached by
     * {@link ModMobsV6Pack#register(net.neoforged.neoforge.registries.DeferredRegister.Entities)}.
     */
    public static void register(IEventBus modEventBus) {
        ModMobsV6Pack.RegisteredMobsV6Pack reg = ModMobsV6Pack.getRegistered();
        if (reg == null) {
            throw new IllegalStateException(
                    "ModMobsV6Pack.register(...) must be invoked before ModMobsV6PackClient.register(...)");
        }
        register(modEventBus, reg);
    }
}
