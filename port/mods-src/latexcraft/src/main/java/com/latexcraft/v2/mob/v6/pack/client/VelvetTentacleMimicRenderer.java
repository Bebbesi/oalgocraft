package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.mob.v6.pack.VelvetTentacleMimicEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:velvet_tentacle_mimic} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its rose-magenta abyssal eye core,
 * inner velvet petal veins, and glowing snare-tendril suction rings.
 */
public final class VelvetTentacleMimicRenderer
        extends MobRenderer<
                VelvetTentacleMimicEntity,
                VelvetTentacleMimicRenderState,
                VelvetTentacleMimicModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + VelvetTentacleMimicEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + VelvetTentacleMimicEntity.ENTITY_ID + "_emissive.png");

    public VelvetTentacleMimicRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VelvetTentacleMimicModel(context.bakeLayer(VelvetTentacleMimicModel.LAYER_LOCATION)),
                0.62F
        );
        this.addLayer(new MimicEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public VelvetTentacleMimicRenderState createRenderState() {
        return new VelvetTentacleMimicRenderState();
    }

    @Override
    public void extractRenderState(
            VelvetTentacleMimicEntity entity,
            VelvetTentacleMimicRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.unfurlRatio = entity.getUnfurlRatio();
        state.lashProgress = entity.getLashProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(VelvetTentacleMimicRenderState state) {
        return TEXTURE;
    }

    private static final class MimicEmissiveLayer
            extends EyesLayer<VelvetTentacleMimicRenderState, VelvetTentacleMimicModel> {
        private final RenderType cachedRenderType;

        private MimicEmissiveLayer(
                RenderLayerParent<VelvetTentacleMimicRenderState, VelvetTentacleMimicModel> parent,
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
