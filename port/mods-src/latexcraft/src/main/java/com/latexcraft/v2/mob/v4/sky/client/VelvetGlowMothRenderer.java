package com.latexcraft.v2.mob.v4.sky.client;

import com.latexcraft.v2.mob.v4.sky.VelvetGlowMothEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:velvet_glow_moth} with cached Bliss-safe
 * bioluminescent emissive overlay layer.
 */
public final class VelvetGlowMothRenderer
        extends MobRenderer<VelvetGlowMothEntity, VelvetGlowMothRenderState, VelvetGlowMothModel> {

    public static final Identifier TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v4/velvet_glow_moth.png");

    public static final Identifier EMISSIVE_TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v4/velvet_glow_moth_emissive.png");

    public VelvetGlowMothRenderer(EntityRendererProvider.Context context) {
        super(context, new VelvetGlowMothModel(context.bakeLayer(VelvetGlowMothModel.LAYER_LOCATION)), 0.32F);
        this.addLayer(new VelvetGlowMothEmissiveLayer(this));
    }

    @Override
    public VelvetGlowMothRenderState createRenderState() {
        return new VelvetGlowMothRenderState();
    }

    @Override
    public void extractRenderState(
            VelvetGlowMothEntity entity, VelvetGlowMothRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.orbitingLight = entity.isOrbitingLight();
        Vec3 vel = entity.getDeltaMovement();
        state.flightSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 4.0, 0.0, 1.5);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.4, -0.42, 0.42);
    }

    @Override
    public Identifier getTextureLocation(VelvetGlowMothRenderState state) {
        return TEXTURE;
    }

    /** Cached fullbright bioluminescent eyespots, wing veins, and plumed antennae tip glow layer. */
    public static final class VelvetGlowMothEmissiveLayer
            extends EyesLayer<VelvetGlowMothRenderState, VelvetGlowMothModel> {
        private final RenderType emissiveRenderType;

        public VelvetGlowMothEmissiveLayer(
                RenderLayerParent<VelvetGlowMothRenderState, VelvetGlowMothModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
