package com.latexcraft.v2.mob.v4.sky.client;

import com.latexcraft.v2.mob.v4.sky.ChromeHummingbirdEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:chrome_hummingbird} with cached iridescent
 * gorget, eye, and forked tail-tip emissive overlay layer.
 */
public final class ChromeHummingbirdRenderer
        extends MobRenderer<ChromeHummingbirdEntity, ChromeHummingbirdRenderState, ChromeHummingbirdModel> {

    public static final Identifier TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v4/chrome_hummingbird.png");

    public static final Identifier EMISSIVE_TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v4/chrome_hummingbird_emissive.png");

    public ChromeHummingbirdRenderer(EntityRendererProvider.Context context) {
        super(context, new ChromeHummingbirdModel(context.bakeLayer(ChromeHummingbirdModel.LAYER_LOCATION)), 0.22F);
        this.addLayer(new ChromeHummingbirdEmissiveLayer(this));
    }

    @Override
    public ChromeHummingbirdRenderState createRenderState() {
        return new ChromeHummingbirdRenderState();
    }

    @Override
    public void extractRenderState(
            ChromeHummingbirdEntity entity, ChromeHummingbirdRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.hovering = entity.isHovering();
        state.sipping = entity.isSipping();
        Vec3 vel = entity.getDeltaMovement();
        state.dartSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 4.5, 0.0, 2.0);
    }

    @Override
    public Identifier getTextureLocation(ChromeHummingbirdRenderState state) {
        return TEXTURE;
    }

    /** Cached fullbright iridescent throat gorget, eye glint, and forked tail tip glow layer. */
    public static final class ChromeHummingbirdEmissiveLayer
            extends EyesLayer<ChromeHummingbirdRenderState, ChromeHummingbirdModel> {
        private final RenderType emissiveRenderType;

        public ChromeHummingbirdEmissiveLayer(
                RenderLayerParent<ChromeHummingbirdRenderState, ChromeHummingbirdModel> parent) {
            super(parent);
            this.emissiveRenderType = RenderTypes.eyes(EMISSIVE_TEXTURE);
        }

        @Override
        public RenderType renderType() {
            return this.emissiveRenderType;
        }
    }
}
