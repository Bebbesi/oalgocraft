package com.latexcraft.v3.mob.aqua.predators.client;

import com.latexcraft.v3.mob.aqua.predators.AbyssalAnglerEelEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_abyssal_angler_eel} with a
 * constructor-cached emissive {@link EyesLayer} illuminating the glowing esca orb, stalk veins,
 * abyssal eyes, dorsal crest filaments, and lateral photophores.
 */
public final class AbyssalAnglerEelRenderer
        extends MobRenderer<
                AbyssalAnglerEelEntity,
                AbyssalAnglerEelRenderState,
                AbyssalAnglerEelModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + AbyssalAnglerEelEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + AbyssalAnglerEelEntity.ENTITY_ID + "_emissive.png");

    public AbyssalAnglerEelRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalAnglerEelModel(context.bakeLayer(AbyssalAnglerEelModel.LAYER_LOCATION)),
                0.62F);
        this.addLayer(new AnglerEelEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public AbyssalAnglerEelRenderState createRenderState() {
        return new AbyssalAnglerEelRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalAnglerEelEntity entity,
            AbyssalAnglerEelRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        state.lunging = entity.isLunging();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.35, -0.55, 0.55);
        state.lureFlicker = entity.getLureFlicker();
        state.jawSnapProgress = entity.getJawSnapProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AbyssalAnglerEelRenderState state) {
        return TEXTURE;
    }

    private static final class AnglerEelEmissiveLayer
            extends EyesLayer<AbyssalAnglerEelRenderState, AbyssalAnglerEelModel> {
        private final RenderType cachedRenderType;

        private AnglerEelEmissiveLayer(
                RenderLayerParent<AbyssalAnglerEelRenderState, AbyssalAnglerEelModel> parent,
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
