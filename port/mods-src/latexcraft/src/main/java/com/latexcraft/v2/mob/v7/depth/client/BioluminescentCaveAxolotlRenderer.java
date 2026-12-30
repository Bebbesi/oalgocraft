package com.latexcraft.v2.mob.v7.depth.client;

import com.latexcraft.v2.mob.v7.depth.BioluminescentCaveAxolotlEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.world.phys.Vec3;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:bioluminescent_cave_axolotl} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its feathery rose-magenta gill fronds,
 * cyan eyes, and glowing finned salamander tail.
 */
public final class BioluminescentCaveAxolotlRenderer
        extends MobRenderer<
                BioluminescentCaveAxolotlEntity,
                BioluminescentCaveAxolotlRenderState,
                BioluminescentCaveAxolotlModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + BioluminescentCaveAxolotlEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v7/" + BioluminescentCaveAxolotlEntity.ENTITY_ID + "_emissive.png");

    public BioluminescentCaveAxolotlRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new BioluminescentCaveAxolotlModel(context.bakeLayer(BioluminescentCaveAxolotlModel.LAYER_LOCATION)),
                0.38F
        );
        this.addLayer(new AxolotlEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public BioluminescentCaveAxolotlRenderState createRenderState() {
        return new BioluminescentCaveAxolotlRenderState();
    }

    @Override
    public void extractRenderState(
            BioluminescentCaveAxolotlEntity entity,
            BioluminescentCaveAxolotlRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.inLiquid = entity.isSyncedInLiquid();
        Vec3 vel = entity.getDeltaMovement();
        state.swimSpeed = (float) Math.clamp(Math.hypot(vel.x, vel.z) * 3.5, 0.0, 2.0);
        state.happyGlowing = entity.isHappyGlowing();
    }

    @Override
    public Identifier getTextureLocation(BioluminescentCaveAxolotlRenderState state) {
        return TEXTURE;
    }

    private static final class AxolotlEmissiveLayer
            extends EyesLayer<BioluminescentCaveAxolotlRenderState, BioluminescentCaveAxolotlModel> {
        private final RenderType cachedRenderType;

        private AxolotlEmissiveLayer(
                RenderLayerParent<BioluminescentCaveAxolotlRenderState, BioluminescentCaveAxolotlModel> parent,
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
