package com.latexcraft.v3.mob.aqua.pelagic.client;

import com.latexcraft.v3.mob.aqua.pelagic.PelagicAquaIdsV3;
import com.latexcraft.v3.mob.aqua.pelagic.PhantomCombJellyV3Entity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_phantom_comb_jelly} with translucent
 * iridescent ctenophore body and glowing rainbow-cyan comb-cilia emissive layer.
 */
public final class PhantomCombJellyV3Renderer
        extends MobRenderer<PhantomCombJellyV3Entity, PhantomCombJellyV3RenderState, PhantomCombJellyV3Model> {

    public static final Identifier TEXTURE = PelagicAquaIdsV3.id(
            "textures/entity/v3/" + PelagicAquaIdsV3.PHANTOM_COMB_JELLY + ".png");

    public static final Identifier EMISSIVE_TEXTURE = PelagicAquaIdsV3.id(
            "textures/entity/v3/" + PelagicAquaIdsV3.PHANTOM_COMB_JELLY + "_emissive.png");

    public PhantomCombJellyV3Renderer(EntityRendererProvider.Context context) {
        super(
                context,
                new PhantomCombJellyV3Model(context.bakeLayer(PhantomCombJellyV3Model.LAYER_LOCATION)),
                0.38F
        );
        this.addLayer(new PhantomCombEmissiveLayer(this));
    }

    @Override
    public PhantomCombJellyV3RenderState createRenderState() {
        return new PhantomCombJellyV3RenderState();
    }

    @Override
    public void extractRenderState(
            PhantomCombJellyV3Entity entity,
            PhantomCombJellyV3RenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.startled = entity.isStartled();
        Vec3 vel = entity.getDeltaMovement();
        state.driftSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 1.5);
        state.tiltX = (float) Math.clamp(vel.z * 1.1, -0.32, 0.32);
        state.tiltZ = (float) Math.clamp(-vel.x * 1.1, -0.32, 0.32);
    }

    @Override
    public Identifier getTextureLocation(PhantomCombJellyV3RenderState state) {
        return TEXTURE;
    }

    /** Fullbright rainbow-cyan bioluminescent comb-cilia bands, inner prism core, and tentilla beads. */
    public static final class PhantomCombEmissiveLayer
            extends EyesLayer<PhantomCombJellyV3RenderState, PhantomCombJellyV3Model> {

        private static final RenderType EMISSIVE_RENDER_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        public PhantomCombEmissiveLayer(
                RenderLayerParent<PhantomCombJellyV3RenderState, PhantomCombJellyV3Model> parent
        ) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return EMISSIVE_RENDER_TYPE;
        }
    }
}
