package com.latexcraft.v2.mob.v3.aquatic.client;

import com.latexcraft.v2.mob.v3.aquatic.LatexMantaRayEntity;

import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:latex_manta_ray} with bioluminescent cyan and
 * magenta emissive markings layer.
 */
public final class LatexMantaRayRenderer
        extends MobRenderer<LatexMantaRayEntity, LatexMantaRayRenderState, LatexMantaRayModel> {

    public static final Identifier TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/latex_manta_ray.png");

    public static final Identifier EMISSIVE_TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/latex_manta_ray_emissive.png");

    public LatexMantaRayRenderer(EntityRendererProvider.Context context) {
        super(context, new LatexMantaRayModel(context.bakeLayer(LatexMantaRayModel.LAYER_LOCATION)), 0.72F);
        this.addLayer(new LatexMantaRayEmissiveLayer(this));
    }

    @Override
    public LatexMantaRayRenderState createRenderState() {
        return new LatexMantaRayRenderState();
    }

    @Override
    public void extractRenderState(
            LatexMantaRayEntity entity, LatexMantaRayRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.2, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.4, -0.55, 0.55);
        state.bankRoll = entity.getBankRoll();
        state.tailWhipProgress = entity.getTailWhipProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(LatexMantaRayRenderState state) {
        return TEXTURE;
    }

    /** Fullbright bioluminescent eyes, cyan/magenta wing stripes, dorsal ridge, and whip barb overlay. */
    public static final class LatexMantaRayEmissiveLayer
            extends EyesLayer<LatexMantaRayRenderState, LatexMantaRayModel> {
        private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        public LatexMantaRayEmissiveLayer(
                RenderLayerParent<LatexMantaRayRenderState, LatexMantaRayModel> parent) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return EMISSIVE_RENDER_TYPE;
        }
    }
}
