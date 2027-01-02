package com.latexcraft.v3.mob.aqua.predators.client;

import com.latexcraft.v3.mob.aqua.predators.BiolumLatexSharkEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_biolum_latex_shark} with a
 * constructor-cached emissive {@link EyesLayer} lighting up its neon-cyan dorsal fin edge,
 * lateral gill stripes, eyes, hydrofoil leading edges, and tail stripes.
 */
public final class BiolumLatexSharkRenderer
        extends MobRenderer<
                BiolumLatexSharkEntity,
                BiolumLatexSharkRenderState,
                BiolumLatexSharkModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + BiolumLatexSharkEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + BiolumLatexSharkEntity.ENTITY_ID + "_emissive.png");

    public BiolumLatexSharkRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new BiolumLatexSharkModel(context.bakeLayer(BiolumLatexSharkModel.LAYER_LOCATION)),
                0.78F);
        this.addLayer(new BiolumSharkEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public BiolumLatexSharkRenderState createRenderState() {
        return new BiolumLatexSharkRenderState();
    }

    @Override
    public void extractRenderState(
            BiolumLatexSharkEntity entity,
            BiolumLatexSharkRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.darting = entity.isDarting();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.25, -0.55, 0.55);
        state.bankRoll = entity.getBankRoll();
        state.stripeCharge = entity.getStripeCharge();
        state.biteProgress = entity.getBiteProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(BiolumLatexSharkRenderState state) {
        return TEXTURE;
    }

    private static final class BiolumSharkEmissiveLayer
            extends EyesLayer<BiolumLatexSharkRenderState, BiolumLatexSharkModel> {
        private final RenderType cachedRenderType;

        private BiolumSharkEmissiveLayer(
                RenderLayerParent<BiolumLatexSharkRenderState, BiolumLatexSharkModel> parent,
                RenderType cachedRenderType) {
            super(parent);
            this.cachedRenderType = cachedRenderType;
        }

        @Override
        public RenderType renderType() {
            return this.cachedRenderType;
        }
    }
}
