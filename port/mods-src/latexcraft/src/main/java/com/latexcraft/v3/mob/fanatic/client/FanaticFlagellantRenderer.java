package com.latexcraft.v3.mob.fanatic.client;

import com.latexcraft.v3.mob.fanatic.FanaticFlagellantEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_fanatic_flagellant} with emissive
 * amber-crimson respirator lenses, harness rune sigil, and whip-tip glow layer.
 */
public final class FanaticFlagellantRenderer
        extends MobRenderer<FanaticFlagellantEntity, FanaticFlagellantRenderState, FanaticFlagellantModel> {

    public static final Identifier TEXTURE = FanaticFlagellantModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = FanaticFlagellantModel.EMISSIVE_TEXTURE_LOCATION;

    public FanaticFlagellantRenderer(EntityRendererProvider.Context context) {
        super(context, new FanaticFlagellantModel(context.bakeLayer(FanaticFlagellantModel.LAYER_LOCATION)), 0.48F);
        final RenderType emissiveType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveType;
            }
        });
    }

    @Override
    public FanaticFlagellantRenderState createRenderState() {
        return new FanaticFlagellantRenderState();
    }

    @Override
    public void extractRenderState(
            FanaticFlagellantEntity entity, FanaticFlagellantRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.frenzyProgress = entity.getFrenzyProgress(partialTick);
        state.rightWhipProgress = entity.getRightWhipProgress(partialTick);
        state.leftWhipProgress = entity.getLeftWhipProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(FanaticFlagellantRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(FanaticFlagellantEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        return Math.max(base, entity.isFrenzied() ? 7 : 3);
    }
}
