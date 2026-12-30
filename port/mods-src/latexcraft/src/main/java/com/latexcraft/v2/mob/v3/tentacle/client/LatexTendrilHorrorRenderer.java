package com.latexcraft.v2.mob.v3.tentacle.client;

import com.latexcraft.v2.mob.v3.tentacle.LatexTendrilHorrorEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:latex_tendril_horror} with Bliss-calibrated
 * emissive eyes, abyssal chest slit, and luminous tentacle-tip overlay.
 */
public class LatexTendrilHorrorRenderer
        extends MobRenderer<
                LatexTendrilHorrorEntity,
                LatexTendrilHorrorRenderState,
                LatexTendrilHorrorModel> {

    public static final Identifier TEXTURE = LatexTendrilHorrorModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = LatexTendrilHorrorModel.EMISSIVE_TEXTURE_LOCATION;

    public LatexTendrilHorrorRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new LatexTendrilHorrorModel(context.bakeLayer(LatexTendrilHorrorModel.LAYER_LOCATION)),
                0.55F);
        final RenderType emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveRenderType;
            }
        });
    }

    @Override
    public LatexTendrilHorrorRenderState createRenderState() {
        return new LatexTendrilHorrorRenderState();
    }

    @Override
    public void extractRenderState(
            LatexTendrilHorrorEntity entity,
            LatexTendrilHorrorRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.grabProgress = entity.getGrabProgress(partialTick);
        state.strikeProgress = entity.getStrikeProgress(partialTick);
        state.grabbing = entity.isGrabbing();
    }

    @Override
    public Identifier getTextureLocation(LatexTendrilHorrorRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(LatexTendrilHorrorEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int floor = entity.isGrabbing() ? 10 : 5;
        return Math.max(base, floor);
    }
}
