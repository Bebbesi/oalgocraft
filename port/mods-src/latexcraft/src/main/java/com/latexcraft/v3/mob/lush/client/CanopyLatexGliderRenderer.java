package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.CanopyLatexGliderEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_canopy_latex_glider} with a
 * constructor-cached subtle glowing eye &amp; membrane-accent {@link EyesLayer}.
 */
public final class CanopyLatexGliderRenderer
        extends MobRenderer<CanopyLatexGliderEntity, CanopyLatexGliderRenderState, CanopyLatexGliderModel> {

    public static final Identifier TEXTURE =
            ModIds.id("textures/entity/" + CanopyLatexGliderEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE =
            ModIds.id("textures/entity/" + CanopyLatexGliderEntity.ENTITY_ID + "_emissive.png");

    public CanopyLatexGliderRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new CanopyLatexGliderModel(context.bakeLayer(CanopyLatexGliderModel.LAYER_LOCATION)),
                0.42F
        );
        this.addLayer(new GliderEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public CanopyLatexGliderRenderState createRenderState() {
        return new CanopyLatexGliderRenderState();
    }

    @Override
    public void extractRenderState(
            CanopyLatexGliderEntity entity,
            CanopyLatexGliderRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.bankRoll = entity.getBankRoll();
        state.gliding = entity.isGliding();
        state.swooping = entity.isSwooping();
        state.swoopProgress = entity.getSwoopProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(CanopyLatexGliderRenderState state) {
        return TEXTURE;
    }

    private static final class GliderEmissiveLayer
            extends EyesLayer<CanopyLatexGliderRenderState, CanopyLatexGliderModel> {
        private final RenderType cachedRenderType;

        private GliderEmissiveLayer(
                RenderLayerParent<CanopyLatexGliderRenderState, CanopyLatexGliderModel> parent,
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
