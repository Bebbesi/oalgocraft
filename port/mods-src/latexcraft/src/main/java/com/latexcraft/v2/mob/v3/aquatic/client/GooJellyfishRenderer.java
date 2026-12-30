package com.latexcraft.v2.mob.v3.aquatic.client;

import com.latexcraft.v2.mob.v3.aquatic.GooJellyfishEntity;

import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:goo_jellyfish} with translucent gelatinous bell
 * rendering and bioluminescent emissive core/rim/tentacle glow layer.
 */
public final class GooJellyfishRenderer
        extends MobRenderer<GooJellyfishEntity, GooJellyfishRenderState, GooJellyfishModel> {

    public static final Identifier TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/goo_jellyfish.png");

    public static final Identifier EMISSIVE_TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/goo_jellyfish_emissive.png");

    public GooJellyfishRenderer(EntityRendererProvider.Context context) {
        super(context, new GooJellyfishModel(context.bakeLayer(GooJellyfishModel.LAYER_LOCATION)), 0.50F);
        this.addLayer(new GooJellyfishEmissiveLayer(this));
    }

    @Override
    public GooJellyfishRenderState createRenderState() {
        return new GooJellyfishRenderState();
    }

    @Override
    public void extractRenderState(
            GooJellyfishEntity entity, GooJellyfishRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.pulseIntensity = entity.getPulseIntensity();
        state.stingProgress = entity.getStingProgress(partialTick);
        Vec3 vel = entity.getDeltaMovement();
        state.driftSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 1.5);
        state.tiltX = (float) Math.clamp(vel.z * 1.1, -0.35, 0.35);
        state.tiltZ = (float) Math.clamp(-vel.x * 1.1, -0.35, 0.35);
    }

    @Override
    public Identifier getTextureLocation(GooJellyfishRenderState state) {
        return TEXTURE;
    }

    /** Fullbright bioluminescent inner nucleus, fluted bell rim, and tentacle node glow layer. */
    public static final class GooJellyfishEmissiveLayer
            extends EyesLayer<GooJellyfishRenderState, GooJellyfishModel> {
        private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        public GooJellyfishEmissiveLayer(
                RenderLayerParent<GooJellyfishRenderState, GooJellyfishModel> parent) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return EMISSIVE_RENDER_TYPE;
        }
    }
}
