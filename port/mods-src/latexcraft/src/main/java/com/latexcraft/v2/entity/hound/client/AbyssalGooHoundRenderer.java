package com.latexcraft.v2.entity.hound.client;

import com.latexcraft.v2.client.model.AbyssalGooHoundModel;
import com.latexcraft.v2.entity.hound.AbyssalGooHoundEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:abyssal_goo_hound} with glowing predator eyes,
 * maw, and dorsal spine vein emissive layer.
 */
public class AbyssalGooHoundRenderer
        extends MobRenderer<
                AbyssalGooHoundEntity,
                AbyssalGooHoundRenderState,
                AbyssalGooHoundModel<AbyssalGooHoundRenderState>> {

    public static final Identifier TEXTURE = AbyssalGooHoundModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = AbyssalGooHoundModel.EMISSIVE_TEXTURE_LOCATION;

    public AbyssalGooHoundRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalGooHoundModel<>(context.bakeLayer(AbyssalGooHoundModel.LAYER_LOCATION)),
                0.55F);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return RenderTypes.eyes(EMISSIVE_TEXTURE);
            }
        });
    }

    @Override
    public AbyssalGooHoundRenderState createRenderState() {
        return new AbyssalGooHoundRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalGooHoundEntity entity,
            AbyssalGooHoundRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.biteProgress = entity.getBiteProgress(partialTick);
        state.howlProgress = entity.getHowlProgress(partialTick);
        state.leaping = entity.isLeaping();
        state.hunting = entity.isHunting();
    }

    @Override
    public Identifier getTextureLocation(AbyssalGooHoundRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(AbyssalGooHoundEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        return Math.max(base, entity.isLeaping() ? 6 : 3);
    }
}
