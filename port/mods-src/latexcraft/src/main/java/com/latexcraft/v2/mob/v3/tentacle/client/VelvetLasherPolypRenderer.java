package com.latexcraft.v2.mob.v3.tentacle.client;

import com.latexcraft.v2.mob.v3.tentacle.VelvetLasherPolypEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:velvet_lasher_polyp} with Bliss-calibrated
 * emissive maw core, inner petal glow, and luminous whip-tip overlay.
 */
public class VelvetLasherPolypRenderer
        extends MobRenderer<
                VelvetLasherPolypEntity,
                VelvetLasherPolypRenderState,
                VelvetLasherPolypModel> {

    public static final Identifier TEXTURE = VelvetLasherPolypModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = VelvetLasherPolypModel.EMISSIVE_TEXTURE_LOCATION;

    public VelvetLasherPolypRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new VelvetLasherPolypModel(context.bakeLayer(VelvetLasherPolypModel.LAYER_LOCATION)),
                0.65F);
        final RenderType emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        this.addLayer(new EyesLayer<>(this) {
            @Override
            public RenderType renderType() {
                return emissiveRenderType;
            }
        });
    }

    @Override
    public VelvetLasherPolypRenderState createRenderState() {
        return new VelvetLasherPolypRenderState();
    }

    @Override
    public void extractRenderState(
            VelvetLasherPolypEntity entity,
            VelvetLasherPolypRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.coiled = entity.isCoiled();
        state.lashChargeProgress = entity.getLashChargeProgress(partialTick);
        state.lashStrikeProgress = entity.getLashStrikeProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(VelvetLasherPolypRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(VelvetLasherPolypEntity entity, BlockPos pos) {
        int base = super.getBlockLightLevel(entity, pos);
        int floor = entity.isCoiled() ? 4 : 9;
        return Math.max(base, floor);
    }
}
