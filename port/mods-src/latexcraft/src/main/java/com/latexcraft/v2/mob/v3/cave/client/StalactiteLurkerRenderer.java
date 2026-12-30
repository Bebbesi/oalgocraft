package com.latexcraft.v2.mob.v3.cave.client;

import com.latexcraft.v2.mob.v3.cave.StalactiteLurkerEntity;

import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:stalactite_lurker} with glowing emissive eyes,
 * crystal carapace spines, and mandible fang overlay.
 */
public class StalactiteLurkerRenderer
        extends MobRenderer<StalactiteLurkerEntity, StalactiteLurkerRenderState, StalactiteLurkerModel> {

    public static final Identifier TEXTURE = StalactiteLurkerModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = StalactiteLurkerModel.EMISSIVE_TEXTURE_LOCATION;

    public StalactiteLurkerRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new StalactiteLurkerModel(context.bakeLayer(StalactiteLurkerModel.LAYER_LOCATION)),
                0.68F);
        final RenderType emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveRenderType;
            }
        });
    }

    @Override
    public StalactiteLurkerRenderState createRenderState() {
        return new StalactiteLurkerRenderState();
    }

    @Override
    public void extractRenderState(
            StalactiteLurkerEntity entity,
            StalactiteLurkerRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.climbing = entity.isClimbing();
        state.ambushProgress = entity.getAmbushProgress(partialTick);
        state.snapProgress = entity.getSnapProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(StalactiteLurkerRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(StalactiteLurkerEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        return Math.max(base, entity.getAmbushTimerTicks() > 0 ? 8 : 5);
    }
}
