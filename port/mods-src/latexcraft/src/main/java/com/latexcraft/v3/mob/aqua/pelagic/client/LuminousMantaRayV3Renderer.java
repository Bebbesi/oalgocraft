package com.latexcraft.v3.mob.aqua.pelagic.client;

import com.latexcraft.v3.mob.aqua.pelagic.LuminousMantaRayV3Entity;
import com.latexcraft.v3.mob.aqua.pelagic.PelagicAquaIdsV3;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_luminous_manta_ray} with vivid Bliss-safe
 * cyan-violet bioluminescent emissive overlay.
 */
public final class LuminousMantaRayV3Renderer
        extends MobRenderer<LuminousMantaRayV3Entity, LuminousMantaRayV3RenderState, LuminousMantaRayV3Model> {

    public static final Identifier TEXTURE = PelagicAquaIdsV3.id(
            "textures/entity/v3/" + PelagicAquaIdsV3.LUMINOUS_MANTA_RAY + ".png");

    public static final Identifier EMISSIVE_TEXTURE = PelagicAquaIdsV3.id(
            "textures/entity/v3/" + PelagicAquaIdsV3.LUMINOUS_MANTA_RAY + "_emissive.png");

    public LuminousMantaRayV3Renderer(EntityRendererProvider.Context context) {
        super(context, new LuminousMantaRayV3Model(context.bakeLayer(LuminousMantaRayV3Model.LAYER_LOCATION)), 0.80F);
        this.addLayer(new LuminousMantaEmissiveLayer(this));
    }

    @Override
    public LuminousMantaRayV3RenderState createRenderState() {
        return new LuminousMantaRayV3RenderState();
    }

    @Override
    public void extractRenderState(
            LuminousMantaRayV3Entity entity,
            LuminousMantaRayV3RenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.4, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.4, -0.55, 0.55);
        state.bankRoll = entity.getBankRoll();
        state.tailLashProgress = entity.getTailLashProgress(partialTick);
        state.provoked = entity.isProvoked();
    }

    @Override
    public Identifier getTextureLocation(LuminousMantaRayV3RenderState state) {
        return TEXTURE;
    }

    /** Fullbright cyan-violet wing-edge veins, dorsal crest, eyes, and ribbon tail glow overlay. */
    public static final class LuminousMantaEmissiveLayer
            extends EyesLayer<LuminousMantaRayV3RenderState, LuminousMantaRayV3Model> {

        private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        public LuminousMantaEmissiveLayer(
                RenderLayerParent<LuminousMantaRayV3RenderState, LuminousMantaRayV3Model> parent
        ) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return EMISSIVE_RENDER_TYPE;
        }
    }
}
