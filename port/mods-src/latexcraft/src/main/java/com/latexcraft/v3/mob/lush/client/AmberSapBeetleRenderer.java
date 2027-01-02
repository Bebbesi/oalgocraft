package com.latexcraft.v3.mob.lush.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.lush.AmberSapBeetleEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:v3_amber_sap_beetle} with a
 * constructor-cached subtle glowing amber-sac &amp; eye {@link EyesLayer}.
 */
public final class AmberSapBeetleRenderer
        extends MobRenderer<AmberSapBeetleEntity, AmberSapBeetleRenderState, AmberSapBeetleModel> {

    public static final Identifier TEXTURE =
            ModIds.id("textures/entity/" + AmberSapBeetleEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE =
            ModIds.id("textures/entity/" + AmberSapBeetleEntity.ENTITY_ID + "_emissive.png");

    public AmberSapBeetleRenderer(EntityRendererProvider.Context context) {
        super(
                context,
                new AmberSapBeetleModel(context.bakeLayer(AmberSapBeetleModel.LAYER_LOCATION)),
                0.52F
        );
        this.addLayer(new BeetleAmberEmissiveLayer(this, RenderTypes.eyes(EMISSIVE_TEXTURE)));
    }

    @Override
    public AmberSapBeetleRenderState createRenderState() {
        return new AmberSapBeetleRenderState();
    }

    @Override
    public void extractRenderState(
            AmberSapBeetleEntity entity,
            AmberSapBeetleRenderState state,
            float partialTick
    ) {
        super.extractRenderState(entity, state, partialTick);
        state.harvesting = entity.isHarvesting();
        state.startled = entity.isStartled();
        state.sapLevel = entity.getSapLevel();
    }

    @Override
    public Identifier getTextureLocation(AmberSapBeetleRenderState state) {
        return TEXTURE;
    }

    private static final class BeetleAmberEmissiveLayer
            extends EyesLayer<AmberSapBeetleRenderState, AmberSapBeetleModel> {
        private final RenderType cachedRenderType;

        private BeetleAmberEmissiveLayer(
                RenderLayerParent<AmberSapBeetleRenderState, AmberSapBeetleModel> parent,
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
