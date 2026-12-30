package com.latexcraft.v2.mob.v7.depth.client;

import com.latexcraft.v2.mob.v7.depth.CavernObsidianBeetleTitanEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:cavern_obsidian_beetle_titan} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its rose-quartz crystal dorsal ridge,
 * glowing rhinoceros horn tip, and cavernous eyes.
 */
public final class CavernObsidianBeetleTitanRenderer
        extends MobRenderer<
                CavernObsidianBeetleTitanEntity,
                CavernObsidianBeetleTitanRenderState,
                CavernObsidianBeetleTitanModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + CavernObsidianBeetleTitanEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + CavernObsidianBeetleTitanEntity.ENTITY_ID + "_emissive.png");

    public CavernObsidianBeetleTitanRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CavernObsidianBeetleTitanModel(context.bakeLayer(CavernObsidianBeetleTitanModel.LAYER_LOCATION)),
                0.85F
        );
        this.addLayer(new BeetleEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public CavernObsidianBeetleTitanRenderState createRenderState() {
        return new CavernObsidianBeetleTitanRenderState();
    }

    @Override
    public void extractRenderState(
            CavernObsidianBeetleTitanEntity entity,
            CavernObsidianBeetleTitanRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.ramCharge = entity.getRamCharge();
        state.hornGoreProgress = entity.getHornGoreProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(CavernObsidianBeetleTitanRenderState state) {
        return TEXTURE;
    }

    private static final class BeetleEmissiveLayer
            extends EyesLayer<CavernObsidianBeetleTitanRenderState, CavernObsidianBeetleTitanModel> {
        private final RenderType cachedRenderType;

        private BeetleEmissiveLayer(
                RenderLayerParent<CavernObsidianBeetleTitanRenderState, CavernObsidianBeetleTitanModel> parent,
                RenderType cachedRenderType
        ) {
            super(parent);
            this.cachedRenderType = cachedRenderType;
        }

        @Override
        public RenderType renderType() {
            return this.cachedRenderType;
        }
    }
}
