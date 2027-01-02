package com.latexcraft.v3.mob.aqua.pelagic.client;

import com.latexcraft.v3.mob.aqua.pelagic.NeonJellyfishDrifterV3Entity;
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
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_neon_jellyfish_drifter} with translucent
 * pulsing bell geometry and vivid Bliss-safe cyan-magenta bioluminescent emissive layer.
 */
public final class NeonJellyfishDrifterV3Renderer
        extends MobRenderer<NeonJellyfishDrifterV3Entity, NeonJellyfishDrifterV3RenderState, NeonJellyfishDrifterV3Model> {

    public static final Identifier TEXTURE = PelagicAquaIdsV3.id(
            "textures/entity/v3/" + PelagicAquaIdsV3.NEON_JELLYFISH_DRIFTER + ".png");

    public static final Identifier EMISSIVE_TEXTURE = PelagicAquaIdsV3.id(
            "textures/entity/v3/" + PelagicAquaIdsV3.NEON_JELLYFISH_DRIFTER + "_emissive.png");

    public NeonJellyfishDrifterV3Renderer(EntityRendererProvider.Context context) {
        super(
                context,
                new NeonJellyfishDrifterV3Model(context.bakeLayer(NeonJellyfishDrifterV3Model.LAYER_LOCATION)),
                0.48F
        );
        this.addLayer(new NeonJellyfishEmissiveLayer(this));
    }

    @Override
    public NeonJellyfishDrifterV3RenderState createRenderState() {
        return new NeonJellyfishDrifterV3RenderState();
    }

    @Override
    public void extractRenderState(
            NeonJellyfishDrifterV3Entity entity,
            NeonJellyfishDrifterV3RenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.pulseIntensity = entity.getPulseIntensity();
        state.stingProgress = entity.getStingProgress(partialTick);
        state.defensiveGlow = entity.isDefensiveGlow();
        Vec3 vel = entity.getDeltaMovement();
        state.driftSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 1.5);
        state.tiltX = (float) Math.clamp(vel.z * 1.1, -0.35, 0.35);
        state.tiltZ = (float) Math.clamp(-vel.x * 1.1, -0.35, 0.35);
    }

    @Override
    public Identifier getTextureLocation(NeonJellyfishDrifterV3RenderState state) {
        return TEXTURE;
    }

    /** Fullbright neon bell rim, radial canals, inner nucleus, and beaded tendril glow layer. */
    public static final class NeonJellyfishEmissiveLayer
            extends EyesLayer<NeonJellyfishDrifterV3RenderState, NeonJellyfishDrifterV3Model> {

        private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        public NeonJellyfishEmissiveLayer(
                RenderLayerParent<NeonJellyfishDrifterV3RenderState, NeonJellyfishDrifterV3Model> parent
        ) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return EMISSIVE_RENDER_TYPE;
        }
    }
}
