package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.mob.v6.pack.ObsidianCaveCentipedeEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:obsidian_cave_centipede} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its amber-venom mandibles,
 * compound eyes, glowing dorsal spine seams, and lateral spiracle nodes across all 10 segments.
 */
public final class ObsidianCaveCentipedeRenderer
        extends MobRenderer<
                ObsidianCaveCentipedeEntity,
                ObsidianCaveCentipedeRenderState,
                ObsidianCaveCentipedeModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + ObsidianCaveCentipedeEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + ObsidianCaveCentipedeEntity.ENTITY_ID + "_emissive.png");

    public ObsidianCaveCentipedeRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new ObsidianCaveCentipedeModel(context.bakeLayer(ObsidianCaveCentipedeModel.LAYER_LOCATION)),
                0.72F
        );
        this.addLayer(new CentipedeEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public ObsidianCaveCentipedeRenderState createRenderState() {
        return new ObsidianCaveCentipedeRenderState();
    }

    @Override
    public void extractRenderState(
            ObsidianCaveCentipedeEntity entity,
            ObsidianCaveCentipedeRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.coilCharge = entity.getCoilCharge();
        state.biteProgress = entity.getBiteProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(ObsidianCaveCentipedeRenderState state) {
        return TEXTURE;
    }

    private static final class CentipedeEmissiveLayer
            extends EyesLayer<ObsidianCaveCentipedeRenderState, ObsidianCaveCentipedeModel> {
        private final RenderType cachedRenderType;

        private CentipedeEmissiveLayer(
                RenderLayerParent<ObsidianCaveCentipedeRenderState, ObsidianCaveCentipedeModel> parent,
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
