package com.latexcraft.v2.mob.v5.abyss.client;

import com.latexcraft.v2.mob.v5.abyss.AbyssalAnglerLeviathanEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:abyssal_angler_leviathan} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its glowing lantern-lure orb,
 * abyssal eyes, flank nodes, and dorsal fin veins.
 */
public final class AbyssalAnglerLeviathanRenderer
        extends MobRenderer<
                AbyssalAnglerLeviathanEntity,
                AbyssalAnglerLeviathanRenderState,
                AbyssalAnglerLeviathanModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v5/" + AbyssalAnglerLeviathanEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v5/" + AbyssalAnglerLeviathanEntity.ENTITY_ID + "_emissive.png");

    public AbyssalAnglerLeviathanRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalAnglerLeviathanModel(context.bakeLayer(AbyssalAnglerLeviathanModel.LAYER_LOCATION)),
                0.68F
        );
        this.addLayer(new AbyssalAnglerEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public AbyssalAnglerLeviathanRenderState createRenderState() {
        return new AbyssalAnglerLeviathanRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalAnglerLeviathanEntity entity,
            AbyssalAnglerLeviathanRenderState state,
            float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.35, -0.55, 0.55);
        state.lureFlare = entity.getLureFlare();
        state.jawSnapProgress = entity.getJawSnapProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AbyssalAnglerLeviathanRenderState state) {
        return TEXTURE;
    }

    private static final class AbyssalAnglerEmissiveLayer
            extends EyesLayer<AbyssalAnglerLeviathanRenderState, AbyssalAnglerLeviathanModel> {
        private final RenderType cachedRenderType;

        private AbyssalAnglerEmissiveLayer(
                RenderLayerParent<AbyssalAnglerLeviathanRenderState, AbyssalAnglerLeviathanModel> parent,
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
