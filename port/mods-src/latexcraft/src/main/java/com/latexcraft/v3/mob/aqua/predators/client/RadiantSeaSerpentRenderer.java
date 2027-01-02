package com.latexcraft.v3.mob.aqua.predators.client;

import com.latexcraft.v3.mob.aqua.predators.RadiantSeaSerpentEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_radiant_sea_serpent} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its electro-crest horns, luminous
 * eyes, cheek barbels, 9-segment bio-electric shock-coil photophores, dorsal sails, and twin-plume
 * caudal fan.
 */
public final class RadiantSeaSerpentRenderer
        extends MobRenderer<
                RadiantSeaSerpentEntity,
                RadiantSeaSerpentRenderState,
                RadiantSeaSerpentModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + RadiantSeaSerpentEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + RadiantSeaSerpentEntity.ENTITY_ID + "_emissive.png");

    public RadiantSeaSerpentRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new RadiantSeaSerpentModel(context.bakeLayer(RadiantSeaSerpentModel.LAYER_LOCATION)),
                0.82F);
        this.addLayer(new RadiantSerpentEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public RadiantSeaSerpentRenderState createRenderState() {
        return new RadiantSeaSerpentRenderState();
    }

    @Override
    public void extractRenderState(
            RadiantSeaSerpentEntity entity,
            RadiantSeaSerpentRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.shockActive = entity.isShockActive();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.25, -0.55, 0.55);
        state.coilCharge = entity.getCoilCharge();
        state.shockProgress = entity.getShockProgress(partialTick);
        state.biteProgress = entity.getBiteProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(RadiantSeaSerpentRenderState state) {
        return TEXTURE;
    }

    private static final class RadiantSerpentEmissiveLayer
            extends EyesLayer<RadiantSeaSerpentRenderState, RadiantSeaSerpentModel> {
        private final RenderType cachedRenderType;

        private RadiantSerpentEmissiveLayer(
                RenderLayerParent<RadiantSeaSerpentRenderState, RadiantSeaSerpentModel> parent,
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
