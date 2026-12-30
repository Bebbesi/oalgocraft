package com.latexcraft.v2.mob.v3.cave.client;

import com.latexcraft.v2.mob.v3.cave.CavernSporeStalkerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:cavern_spore_stalker} with bioluminescent
 * mushroom-cap, gill, and eye emissive layer.
 */
public final class CavernSporeStalkerRenderer
        extends MobRenderer<CavernSporeStalkerEntity, CavernSporeStalkerRenderState, CavernSporeStalkerModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + CavernSporeStalkerEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + CavernSporeStalkerEntity.ENTITY_ID + "_emissive.png");

    public CavernSporeStalkerRenderer(EntityRendererProvider.Context context) {
        super(context, new CavernSporeStalkerModel(context.bakeLayer(CavernSporeStalkerModel.LAYER_LOCATION)), 0.55F);
        this.addLayer(new SporeStalkerGlowLayer(this));
    }

    @Override
    public CavernSporeStalkerRenderState createRenderState() {
        return new CavernSporeStalkerRenderState();
    }

    @Override
    public void extractRenderState(
            CavernSporeStalkerEntity entity, CavernSporeStalkerRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.burstCharge = entity.getBurstCharge();
        state.burstProgress = entity.getBurstProgress(partialTick);
        state.slashProgress = entity.getSlashProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(CavernSporeStalkerRenderState state) {
        return TEXTURE;
    }

    private static final class SporeStalkerGlowLayer
            extends EyesLayer<CavernSporeStalkerRenderState, CavernSporeStalkerModel> {
        private static final RenderType GLOW_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        private SporeStalkerGlowLayer(
                RenderLayerParent<CavernSporeStalkerRenderState, CavernSporeStalkerModel> parent) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return GLOW_TYPE;
        }
    }
}
