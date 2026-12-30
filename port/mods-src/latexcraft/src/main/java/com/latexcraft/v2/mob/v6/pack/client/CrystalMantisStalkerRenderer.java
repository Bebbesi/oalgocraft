package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.mob.v6.pack.CrystalMantisStalkerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:crystal_mantis_stalker} with a
 * constructor-cached emissive {@link EyesLayer} illuminating its faceted compound eye pods,
 * prismatic amethyst-cyan scythe blade edges, and crystal wing-case veins.
 */
public final class CrystalMantisStalkerRenderer
        extends MobRenderer<
                CrystalMantisStalkerEntity,
                CrystalMantisStalkerRenderState,
                CrystalMantisStalkerModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + CrystalMantisStalkerEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v6/" + CrystalMantisStalkerEntity.ENTITY_ID + "_emissive.png");

    public CrystalMantisStalkerRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CrystalMantisStalkerModel(context.bakeLayer(CrystalMantisStalkerModel.LAYER_LOCATION)),
                0.58F
        );
        this.addLayer(new MantisEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public CrystalMantisStalkerRenderState createRenderState() {
        return new CrystalMantisStalkerRenderState();
    }

    @Override
    public void extractRenderState(
            CrystalMantisStalkerEntity entity,
            CrystalMantisStalkerRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.leapCharge = entity.getLeapCharge();
        state.slashProgress = entity.getSlashProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(CrystalMantisStalkerRenderState state) {
        return TEXTURE;
    }

    private static final class MantisEmissiveLayer
            extends EyesLayer<CrystalMantisStalkerRenderState, CrystalMantisStalkerModel> {
        private final RenderType cachedRenderType;

        private MantisEmissiveLayer(
                RenderLayerParent<CrystalMantisStalkerRenderState, CrystalMantisStalkerModel> parent,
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
