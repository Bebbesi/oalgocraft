package com.latexcraft.v2.mob.v4.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v4.ModEntitiesV4;
import com.latexcraft.v2.mob.v4.aquatic.CavernCrystalWispEntity;
import com.latexcraft.v2.mob.v4.aquatic.LuminousKoiSwimmerEntity;
import com.latexcraft.v2.mob.v4.aquatic.client.CavernCrystalWispModel;
import com.latexcraft.v2.mob.v4.aquatic.client.CavernCrystalWispRenderer;
import com.latexcraft.v2.mob.v4.aquatic.client.LuminousKoiSwimmerModel;
import com.latexcraft.v2.mob.v4.aquatic.client.LuminousKoiSwimmerRenderer;
import com.latexcraft.v2.mob.v4.land.AmethystCrystalBeetleEntity;
import com.latexcraft.v2.mob.v4.land.RubberSlimePupEntity;
import com.latexcraft.v2.mob.v4.land.client.AmethystCrystalBeetleModel;
import com.latexcraft.v2.mob.v4.land.client.AmethystCrystalBeetleRenderer;
import com.latexcraft.v2.mob.v4.land.client.RubberSlimePupModel;
import com.latexcraft.v2.mob.v4.land.client.RubberSlimePupRenderer;
import com.latexcraft.v2.mob.v4.sky.ChromeHummingbirdEntity;
import com.latexcraft.v2.mob.v4.sky.VelvetGlowMothEntity;
import com.latexcraft.v2.mob.v4.sky.client.ChromeHummingbirdModel;
import com.latexcraft.v2.mob.v4.sky.client.ChromeHummingbirdRenderer;
import com.latexcraft.v2.mob.v4.sky.client.VelvetGlowMothModel;
import com.latexcraft.v2.mob.v4.sky.client.VelvetGlowMothRenderer;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registry for all 6 Track K (V4) living wildlife
 * species. Strictly isolated under {@code .client} for dedicated-server side safety.
 */
public final class ModEntityRenderersV4 {
    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<VelvetGlowMothEntity>>
            VELVET_GLOW_MOTH_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV4.VELVET_GLOW_MOTH, VelvetGlowMothRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ChromeHummingbirdEntity>>
            CHROME_HUMMINGBIRD_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV4.CHROME_HUMMINGBIRD, ChromeHummingbirdRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<RubberSlimePupEntity>>
            RUBBER_SLIME_PUP_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV4.RUBBER_SLIME_PUP, RubberSlimePupRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<AmethystCrystalBeetleEntity>>
            AMETHYST_CRYSTAL_BEETLE_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV4.AMETHYST_CRYSTAL_BEETLE, AmethystCrystalBeetleRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<LuminousKoiSwimmerEntity>>
            LUMINOUS_KOI_SWIMMER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV4.LUMINOUS_KOI_SWIMMER, LuminousKoiSwimmerRenderer::new);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CavernCrystalWispEntity>>
            CAVERN_CRYSTAL_WISP_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModEntitiesV4.CAVERN_CRYSTAL_WISP, CavernCrystalWispRenderer::new);

    private ModEntityRenderersV4() {}

    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(VelvetGlowMothModel.LAYER_LOCATION, VelvetGlowMothModel::createBodyLayer);
        event.registerLayerDefinition(ChromeHummingbirdModel.LAYER_LOCATION, ChromeHummingbirdModel::createBodyLayer);
        event.registerLayerDefinition(RubberSlimePupModel.LAYER_LOCATION, RubberSlimePupModel::createBodyLayer);
        event.registerLayerDefinition(AmethystCrystalBeetleModel.LAYER_LOCATION, AmethystCrystalBeetleModel::createBodyLayer);
        event.registerLayerDefinition(LuminousKoiSwimmerModel.LAYER_LOCATION, LuminousKoiSwimmerModel::createBodyLayer);
        event.registerLayerDefinition(CavernCrystalWispModel.LAYER_LOCATION, CavernCrystalWispModel::createBodyLayer);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModEntityRenderersV4::registerLayerDefinitions);
    }
}
