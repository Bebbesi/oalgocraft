package com.latexcraft.v3.mob.crystal.client;

import com.latexcraft.v3.mob.crystal.CrystalMobsV3Ids;
import com.latexcraft.v3.mob.crystal.ModCrystalMobsV3;
import java.util.concurrent.atomic.AtomicBoolean;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 3 V3 Crystalline &amp;
 * Chrome-Industrial creatures. Strictly isolated inside {@code .client} for dedicated-server
 * side safety and wired via {@code tools/v3_fragments/lc2_mob_crystal.json}.
 */
public final class ModCrystalMobsV3Client {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    private ModCrystalMobsV3Client() {}

    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        DependentDeferredRegister.EntityRenderers renderers =
                DependentDeferredRegister.createEntityRenderers(CrystalMobsV3Ids.MOD_ID);
        renderers.registerRenderer(ModCrystalMobsV3.FERRO_POLYMER_SENTINEL, FerroPolymerSentinelRenderer::new);
        renderers.registerRenderer(ModCrystalMobsV3.PRISMATIC_CRYSTAL_STAG, PrismaticCrystalStagRenderer::new);
        renderers.registerRenderer(ModCrystalMobsV3.CHROME_DRONE_AUTOMATON, ChromeDroneAutomatonRenderer::new);
        renderers.register(modEventBus);
        modEventBus.addListener(ModCrystalMobsV3Client::registerLayerDefinitions);
    }

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                FerroPolymerSentinelModel.LAYER_LOCATION,
                FerroPolymerSentinelModel::createBodyLayer
        );
        event.registerLayerDefinition(
                PrismaticCrystalStagModel.LAYER_LOCATION,
                PrismaticCrystalStagModel::createBodyLayer
        );
        event.registerLayerDefinition(
                ChromeDroneAutomatonModel.LAYER_LOCATION,
                ChromeDroneAutomatonModel::createBodyLayer
        );
    }
}
