package com.latexcraft.v2.mob.v3.cave.client;

import com.latexcraft.v2.mob.v3.cave.BasaltBurrowerEntity;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.MobRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;

/**
 * MC 26.4 {@link MobRenderer} for {@code latexcraft:basalt_burrower} with glowing magma-pink
 * dorsal vent, visor eye, and heated drill-tip emissive layer.
 */
public final class BasaltBurrowerRenderer
        extends MobRenderer<BasaltBurrowerEntity, BasaltBurrowerRenderState, BasaltBurrowerModel> {

    public static final Identifier TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + BasaltBurrowerEntity.ENTITY_ID + ".png");
    public static final Identifier EMISSIVE_TEXTURE = Identifier.fromNamespaceAndPath(
            "latexcraft", "textures/entity/v3/" + BasaltBurrowerEntity.ENTITY_ID + "_emissive.png");

    public BasaltBurrowerRenderer(EntityRendererProvider.Context context) {
        super(context, new BasaltBurrowerModel(context.bakeLayer(BasaltBurrowerModel.LAYER_LOCATION)), 0.68F);
        this.addLayer(new BasaltBurrowerGlowLayer(this));
    }

    @Override
    public BasaltBurrowerRenderState createRenderState() {
        return new BasaltBurrowerRenderState();
    }

    @Override
    public void extractRenderState(
            BasaltBurrowerEntity entity, BasaltBurrowerRenderState state, float partialTick) {
        super.extractRenderState(entity, state, partialTick);
        state.drilling = entity.isDrilling();
        state.drillCharge = entity.getDrillCharge();
        state.lungeProgress = entity.getLungeProgress(partialTick);
        state.biteProgress = entity.getBiteProgress(partialTick);
    }

    @Override
    public Identifier getTextureLocation(BasaltBurrowerRenderState state) {
        return TEXTURE;
    }

    private static final class BasaltBurrowerGlowLayer
            extends EyesLayer<BasaltBurrowerRenderState, BasaltBurrowerModel> {
        private static final RenderType GLOW_TYPE = RenderTypes.eyes(EMISSIVE_TEXTURE);

        private BasaltBurrowerGlowLayer(
                RenderLayerParent<BasaltBurrowerRenderState, BasaltBurrowerModel> parent) {
            super(parent);
        }

        @Override
        public RenderType renderType() {
            return GLOW_TYPE;
        }
    }
}
