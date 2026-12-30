package com.latexcraft.v2.mob.v4.aquatic.client;

import com.latexcraft.v2.mob.v4.aquatic.CavernCrystalWispEntity;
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
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:cavern_crystal_wisp} with cached Bliss-safe
 * violet-cyan glowing lantern emissive overlay.
 */
public class CavernCrystalWispRenderer
        extends MobRenderer<CavernCrystalWispEntity, CavernCrystalWispRenderState, CavernCrystalWispModel> {

    public static final Identifier TEXTURE = CavernCrystalWispModel.TEXTURE_LOCATION;
    public static final Identifier EMISSIVE_TEXTURE = CavernCrystalWispModel.EMISSIVE_TEXTURE_LOCATION;

    public CavernCrystalWispRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CavernCrystalWispModel(context.bakeLayer(CavernCrystalWispModel.LAYER_LOCATION)),
                0.28F);
        this.addLayer(new CavernCrystalWispEmissiveLayer(this));
    }

    @Override
    public CavernCrystalWispRenderState createRenderState() {
        return new CavernCrystalWispRenderState();
    }

    @Override
    public void extractRenderState(
            CavernCrystalWispEntity entity,
            CavernCrystalWispRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.excited = entity.isExcited();
        Vec3 vel = entity.getDeltaMovement();
        state.driftSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 2.0);
    }

    @Override
    public Identifier getTextureLocation(CavernCrystalWispRenderState state) {
        return TEXTURE;
    }

    @Override
    protected int getBlockLightLevel(CavernCrystalWispEntity entity, BlockPos pos) {
        return Math.max(super.getBlockLightLevel(entity, pos), entity.isExcited() ? 14 : 12);
    }

    public static final class CavernCrystalWispEmissiveLayer
            extends EyesLayer<CavernCrystalWispRenderState, CavernCrystalWispModel> {
        private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        public CavernCrystalWispEmissiveLayer(
                RenderLayerParent<CavernCrystalWispRenderState, CavernCrystalWispModel> parent) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return EMISSIVE_RENDER_TYPE;
        }
    }
}
