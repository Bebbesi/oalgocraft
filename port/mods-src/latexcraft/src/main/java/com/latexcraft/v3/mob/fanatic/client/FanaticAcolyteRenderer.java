package com.latexcraft.v3.mob.fanatic.client;

import com.latexcraft.v3.mob.fanatic.FanaticAcolyteEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_fanatic_acolyte} with emissive gas-mask
 * lenses, chest rune sigil, skirt hem runes, and ritual-blade edge glow layer.
 */
public final class FanaticAcolyteRenderer
        extends MobRenderer<FanaticAcolyteEntity, FanaticAcolyteRenderState, FanaticAcolyteModel> {

    public static final Identifier TEXTURE = FanaticAcolyteModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = FanaticAcolyteModel.EMISSIVE_TEXTURE_LOCATION;

    public FanaticAcolyteRenderer(EntityRendererProvider.Context context) {
        super(context, new FanaticAcolyteModel(context.bakeLayer(FanaticAcolyteModel.LAYER_LOCATION)), 0.48F);
        final RenderType emissiveType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveType;
            }
        });
    }

    @Override
    public FanaticAcolyteRenderState createRenderState() {
        return new FanaticAcolyteRenderState();
    }

    @Override
    public void extractRenderState(
            FanaticAcolyteEntity entity, FanaticAcolyteRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.attackProgress = entity.getAttackProgress(partialTick);
        state.ambushProgress = entity.getAmbushProgress(partialTick);
        state.lungeProgress = entity.getLungeProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(FanaticAcolyteRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(FanaticAcolyteEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        return Math.max(base, (entity.isAmbushing() || entity.isLunging()) ? 6 : 3);
    }
}
