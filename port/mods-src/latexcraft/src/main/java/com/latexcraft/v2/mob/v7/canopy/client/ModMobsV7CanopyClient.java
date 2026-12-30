package com.latexcraft.v2.mob.v7.canopy.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v7.canopy.ModMobsV7Canopy;
import java.util.Objects;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 3 Wave v1.0.65 (V7)
 * Tentacled &amp; Sky Canopy Creatures. Strictly isolated inside {@code .client} for
 * dedicated-server side safety.
 */
public final class ModMobsV7CanopyClient {

    private ModMobsV7CanopyClient() {}

    /** Registers all 3 V7 canopy creature {@link net.minecraft.client.model.geom.ModelLayerLocation}s. */
    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                CrimsonTendrilWeaverModel.LAYER_LOCATION,
                CrimsonTendrilWeaverModel::createBodyLayer
        );
        event.registerLayerDefinition(
                VelvetMantaGliderModel.LAYER_LOCATION,
                VelvetMantaGliderModel::createBodyLayer
        );
        event.registerLayerDefinition(
                PrismaticCrystalWraithModel.LAYER_LOCATION,
                PrismaticCrystalWraithModel::createBodyLayer
        );
    }

    /** Registers all 3 V7 canopy creature renderers into caller-supplied EntityRenderers register. */
    public static void registerRenderers(
            DependentDeferredRegister.EntityRenderers entityRenderers,
            ModMobsV7Canopy.RegisteredMobsV7Canopy registered
    ) {
        Objects.requireNonNull(entityRenderers, "entityRenderers must not be null");
        Objects.requireNonNull(registered, "registered V7 canopy mob holders must not be null");
        entityRenderers.registerRenderer(registered.crimsonTendrilWeaver(), CrimsonTendrilWeaverRenderer::new);
        entityRenderers.registerRenderer(registered.velvetMantaGlider(), VelvetMantaGliderRenderer::new);
        entityRenderers.registerRenderer(registered.prismaticCrystalWraith(), PrismaticCrystalWraithRenderer::new);
    }

    /** One-call client registration attaching renderer providers and layer definitions to modEventBus. */
    public static void register(IEventBus modEventBus, ModMobsV7Canopy.RegisteredMobsV7Canopy registered) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        Objects.requireNonNull(registered, "registered V7 canopy mob holders must not be null");
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);
        registerRenderers(renderers, registered);
        renderers.register(modEventBus);
        modEventBus.addListener(ModMobsV7CanopyClient::registerLayerDefinitions);
    }

    /** Convenience overload resolving the holders cached by {@link ModMobsV7Canopy#register}. */
    public static void register(IEventBus modEventBus) {
        ModMobsV7Canopy.RegisteredMobsV7Canopy reg = ModMobsV7Canopy.getRegistered();
        if (reg == null) {
            throw new IllegalStateException(
                    "ModMobsV7Canopy.register(...) must be invoked before ModMobsV7CanopyClient.register(...)");
        }
        register(modEventBus, reg);
    }
}
