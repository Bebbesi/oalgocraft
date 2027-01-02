package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.CinderEmberWispEntity;
import com.latexcraft.v3.mob.volcanic.ModVolcanicMobsV3;
import com.latexcraft.v3.mob.volcanic.MoltenLatexStriderEntity;
import com.latexcraft.v3.mob.volcanic.ObsidianSpireGolemEntity;
import com.latexcraft.v3.mob.volcanic.VolcanicMagmaSlimeEntity;
import com.latexcraft.v3.mob.volcanic.VolcanicMobsIds;
import java.util.Objects;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.registries.DeferredHolder;

/**
 * Client-only renderer and {@code LayerDefinition} registration for all 4 LatexCraft V3 Volcanic
 * &amp; Emissive-Spire Biome Creatures.
 *
 * <p>Lives strictly inside {@code .client.} and is invoked via {@code ModV3ClientBootstrap} behind
 * {@code FMLEnvironment.getDist().isClient()}.
 */
public final class ModVolcanicMobsV3Client {

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(VolcanicMobsIds.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<MoltenLatexStriderEntity>>
            MOLTEN_LATEX_STRIDER_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModVolcanicMobsV3.V3_MOLTEN_LATEX_STRIDER,
                    MoltenLatexStriderRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<ObsidianSpireGolemEntity>>
            OBSIDIAN_SPIRE_GOLEM_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModVolcanicMobsV3.V3_OBSIDIAN_SPIRE_GOLEM,
                    ObsidianSpireGolemRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<VolcanicMagmaSlimeEntity>>
            VOLCANIC_MAGMA_SLIME_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModVolcanicMobsV3.V3_VOLCANIC_MAGMA_SLIME,
                    VolcanicMagmaSlimeRenderer::new
            );

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CinderEmberWispEntity>>
            CINDER_EMBER_WISP_RENDERER = ENTITY_RENDERERS.registerRenderer(
                    ModVolcanicMobsV3.V3_CINDER_EMBER_WISP,
                    CinderEmberWispRenderer::new
            );

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    private ModVolcanicMobsV3Client() {}

    /** Registers all 4 volcanic entity model layers. */
    public static void registerLayerDefinitions(EntityRenderersEvent.RegisterLayerDefinitions event) {
        event.registerLayerDefinition(
                MoltenLatexStriderModel.LAYER_LOCATION,
                MoltenLatexStriderModel::createBodyLayer
        );
        event.registerLayerDefinition(
                ObsidianSpireGolemModel.LAYER_LOCATION,
                ObsidianSpireGolemModel::createBodyLayer
        );
        event.registerLayerDefinition(
                VolcanicMagmaSlimeModel.LAYER_LOCATION,
                VolcanicMagmaSlimeModel::createBodyLayer
        );
        event.registerLayerDefinition(
                CinderEmberWispModel.LAYER_LOCATION,
                CinderEmberWispModel::createBodyLayer
        );
    }

    /** Idempotently attaches volcanic client entity renderers and model layer definitions. */
    public static void initClient(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        if (!INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(ModVolcanicMobsV3Client::registerLayerDefinitions);
    }
}
