package com.latexcraft.v2.mob.v7.canopy.client;

import com.latexcraft.v2.mob.v7.canopy.VelvetMantaGliderEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:velvet_manta_glider} with a
 * constructor-cached emissive {@link EyesLayer}.
 */
public final class VelvetMantaGliderRenderer
        extends MobRenderer<
                VelvetMantaGliderEntity,
                VelvetMantaGliderRenderState,
                VelvetMantaGliderModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + VelvetMantaGliderEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + VelvetMantaGliderEntity.ENTITY_ID + "_emissive.png");

    public VelvetMantaGliderRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VelvetMantaGliderModel(context.bakeLayer(VelvetMantaGliderModel.LAYER_LOCATION)),
                0.78F
        );
        this.addLayer(new MantaEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public VelvetMantaGliderRenderState createRenderState() {
        return new VelvetMantaGliderRenderState();
    }

    @Override
    public void extractRenderState(
            VelvetMantaGliderEntity entity,
            VelvetMantaGliderRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.bankRoll = entity.getBankRoll();
        state.panicGliding = entity.isPanicGliding();
    }

    @Override
    public Identifier getTextureLocation(VelvetMantaGliderRenderState state) {
        return TEXTURE;
    }

    private static final class MantaEmissiveLayer
            extends EyesLayer<VelvetMantaGliderRenderState, VelvetMantaGliderModel> {
        private final RenderType cachedRenderType;

        private MantaEmissiveLayer(
                RenderLayerParent<VelvetMantaGliderRenderState, VelvetMantaGliderModel> parent,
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
