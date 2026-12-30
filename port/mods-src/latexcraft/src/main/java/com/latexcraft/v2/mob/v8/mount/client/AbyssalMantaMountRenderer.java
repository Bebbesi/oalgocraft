package com.latexcraft.v2.mob.v8.mount.client;

import com.latexcraft.v2.mob.v8.mount.AbyssalMantaMountEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:abyssal_manta_mount} with a
 * constructor-cached emissive {@link EyesLayer} (zero per-frame {@code RenderType} churn).
 */
public final class AbyssalMantaMountRenderer
        extends MobRenderer<
                AbyssalMantaMountEntity,
                AbyssalMantaMountRenderState,
                AbyssalMantaMountModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + AbyssalMantaMountEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v8/" + AbyssalMantaMountEntity.ENTITY_ID + "_emissive.png");

    public AbyssalMantaMountRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalMantaMountModel(context.bakeLayer(AbyssalMantaMountModel.LAYER_LOCATION)),
                0.92F
        );
        this.addLayer(new MantaMountEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public AbyssalMantaMountRenderState createRenderState() {
        return new AbyssalMantaMountRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalMantaMountEntity entity,
            AbyssalMantaMountRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.gliding = entity.isGliding();
        state.sprinting = entity.isMountSprinting();
        state.ridden = entity.hasControllingPassenger();
        state.bankRoll = entity.getBankRoll();
        state.pitchTilt = entity.getPitchTilt();
    }

    @Override
    public Identifier getTextureLocation(AbyssalMantaMountRenderState state) {
        return TEXTURE;
    }

    private static final class MantaMountEmissiveLayer
            extends EyesLayer<AbyssalMantaMountRenderState, AbyssalMantaMountModel> {
        private final RenderType cachedRenderType;

        private MantaMountEmissiveLayer(
                RenderLayerParent<AbyssalMantaMountRenderState, AbyssalMantaMountModel> parent,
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
