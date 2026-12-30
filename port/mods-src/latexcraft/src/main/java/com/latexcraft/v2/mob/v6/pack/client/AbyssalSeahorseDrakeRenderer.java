package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.mob.v6.pack.AbyssalSeahorseDrakeEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:abyssal_seahorse_drake} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its cyan-violet dorsal fin crest,
 * glowing drake eyes, wing membranes, and curled prehensile tail rings.
 */
public final class AbyssalSeahorseDrakeRenderer
        extends MobRenderer<
                AbyssalSeahorseDrakeEntity,
                AbyssalSeahorseDrakeRenderState,
                AbyssalSeahorseDrakeModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + AbyssalSeahorseDrakeEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + AbyssalSeahorseDrakeEntity.ENTITY_ID + "_emissive.png");

    public AbyssalSeahorseDrakeRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalSeahorseDrakeModel(context.bakeLayer(AbyssalSeahorseDrakeModel.LAYER_LOCATION)),
                0.55F
        );
        this.addLayer(new SeahorseEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public AbyssalSeahorseDrakeRenderState createRenderState() {
        return new AbyssalSeahorseDrakeRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalSeahorseDrakeEntity entity,
            AbyssalSeahorseDrakeRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.35, -0.55, 0.55);
        state.crestFlare = entity.getCrestFlare();
        state.surgeProgress = entity.getSurgeProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AbyssalSeahorseDrakeRenderState state) {
        return TEXTURE;
    }

    private static final class SeahorseEmissiveLayer
            extends EyesLayer<AbyssalSeahorseDrakeRenderState, AbyssalSeahorseDrakeModel> {
        private final RenderType cachedRenderType;

        private SeahorseEmissiveLayer(
                RenderLayerParent<AbyssalSeahorseDrakeRenderState, AbyssalSeahorseDrakeModel> parent,
                RenderType cachedRenderType
        ) {
            super(parent);
            this.cachedRenderType = cachedRenderType;
        }

        @Override
        public RenderType renderType() {
            return this.cachedRenderType;
        }
    }
}
