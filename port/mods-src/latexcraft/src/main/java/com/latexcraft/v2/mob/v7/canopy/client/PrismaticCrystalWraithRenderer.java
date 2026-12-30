package com.latexcraft.v2.mob.v7.canopy.client;

import com.latexcraft.v2.mob.v7.canopy.PrismaticCrystalWraithEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:prismatic_crystal_wraith} with a
 * constructor-cached emissive {@link EyesLayer}.
 */
public final class PrismaticCrystalWraithRenderer
        extends MobRenderer<
                PrismaticCrystalWraithEntity,
                PrismaticCrystalWraithRenderState,
                PrismaticCrystalWraithModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + PrismaticCrystalWraithEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + PrismaticCrystalWraithEntity.ENTITY_ID + "_emissive.png");

    public PrismaticCrystalWraithRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new PrismaticCrystalWraithModel(context.bakeLayer(PrismaticCrystalWraithModel.LAYER_LOCATION)),
                0.56F
        );
        this.addLayer(new WraithEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public PrismaticCrystalWraithRenderState createRenderState() {
        return new PrismaticCrystalWraithRenderState();
    }

    @Override
    public void extractRenderState(
            PrismaticCrystalWraithEntity entity,
            PrismaticCrystalWraithRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.pulseCharge = entity.getPulseCharge();
    }

    @Override
    public Identifier getTextureLocation(PrismaticCrystalWraithRenderState state) {
        return TEXTURE;
    }

    private static final class WraithEmissiveLayer
            extends EyesLayer<PrismaticCrystalWraithRenderState, PrismaticCrystalWraithModel> {
        private final RenderType cachedRenderType;

        private WraithEmissiveLayer(
                RenderLayerParent<PrismaticCrystalWraithRenderState, PrismaticCrystalWraithModel> parent,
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
