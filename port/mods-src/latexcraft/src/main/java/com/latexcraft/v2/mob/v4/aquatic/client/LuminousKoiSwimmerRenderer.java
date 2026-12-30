package com.latexcraft.v2.mob.v4.aquatic.client;

import com.latexcraft.v2.mob.v4.aquatic.LuminousKoiSwimmerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.BlockPos;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:luminous_koi_swimmer} with cached Bliss-safe
 * rose-gold/pearl emissive overlay layer.
 */
public class LuminousKoiSwimmerRenderer
        extends MobRenderer<LuminousKoiSwimmerEntity, LuminousKoiSwimmerRenderState, LuminousKoiSwimmerModel> {

    public static final Identifier TEXTURE = LuminousKoiSwimmerModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = LuminousKoiSwimmerModel.EMISSIVE_TEXTURE_LOCATION;

    public LuminousKoiSwimmerRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new LuminousKoiSwimmerModel(context.bakeLayer(LuminousKoiSwimmerModel.LAYER_LOCATION)),
                0.35F);
        this.addLayer(new LuminousKoiEmissiveLayer(this));
    }

    @Override
    public LuminousKoiSwimmerRenderState createRenderState() {
        return new LuminousKoiSwimmerRenderState();
    }

    @Override
    public void extractRenderState(
            LuminousKoiSwimmerEntity entity,
            LuminousKoiSwimmerRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.5, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.4, -0.55, 0.55);
        state.bankRoll = entity.getBankRoll();
    }

    @Override
    public Identifier getTextureLocation(LuminousKoiSwimmerRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(LuminousKoiSwimmerEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), 7);
    }

    public static final class LuminousKoiEmissiveLayer
            extends EyesLayer<LuminousKoiSwimmerRenderState, LuminousKoiSwimmerModel> {
        private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        public LuminousKoiEmissiveLayer(
                RenderLayerParent<LuminousKoiSwimmerRenderState, LuminousKoiSwimmerModel> parent) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return EMISSIVE_RENDER_TYPE;
        }
    }
}
