package com.latexcraft.v2.mob.v7.depth.client;

import com.latexcraft.v2.mob.v7.depth.AbyssalRibbonLeviathanEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:abyssal_ribbon_leviathan} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its glowing rose-cyan crown plumes,
 * eyes, and 7-segment bioluminescent oarfish ribbon fins.
 */
public final class AbyssalRibbonLeviathanRenderer
        extends MobRenderer<
                AbyssalRibbonLeviathanEntity,
                AbyssalRibbonLeviathanRenderState,
                AbyssalRibbonLeviathanModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + AbyssalRibbonLeviathanEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + AbyssalRibbonLeviathanEntity.ENTITY_ID + "_emissive.png");

    public AbyssalRibbonLeviathanRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AbyssalRibbonLeviathanModel(context.bakeLayer(AbyssalRibbonLeviathanModel.LAYER_LOCATION)),
                0.65F
        );
        this.addLayer(new RibbonEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public AbyssalRibbonLeviathanRenderState createRenderState() {
        return new AbyssalRibbonLeviathanRenderState();
    }

    @Override
    public void extractRenderState(
            AbyssalRibbonLeviathanEntity entity,
            AbyssalRibbonLeviathanRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.0, 0.0, 2.0);
        state.verticalPitch = (float) Math.clamp(-vel.y * 1.35, -0.55, 0.55);
        state.finFlare = entity.getFinFlare();
        state.surgeProgress = entity.getSurgeProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(AbyssalRibbonLeviathanRenderState state) {
        return TEXTURE;
    }

    private static final class RibbonEmissiveLayer
            extends EyesLayer<AbyssalRibbonLeviathanRenderState, AbyssalRibbonLeviathanModel> {
        private final RenderType cachedRenderType;

        private RibbonEmissiveLayer(
                RenderLayerParent<AbyssalRibbonLeviathanRenderState, AbyssalRibbonLeviathanModel> parent,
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
