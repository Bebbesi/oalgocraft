package com.latexcraft.v2.entity.weaver.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.client.model.RubberWeaverModel;
import com.latexcraft.v2.entity.weaver.ModMobWeaverV2;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.EyesLayer;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;

/**
 * Emissive 6-eye cluster, glowing venom mandibles, and pressurized abdomen ooze-sac layer for
 * {@code latexcraft:rubber_weaver}.
 */
public class RubberWeaverEyesLayer extends EyesLayer<RubberWeaverRenderState, RubberWeaverModel> {
    private static final RenderType EYES_RENDER_TYPE =
            RenderTypes.eyes(ModIdsV2.id("textures/entity/" + ModMobWeaverV2.ENTITY_ID + "_eyes.png"));

    public RubberWeaverEyesLayer(RenderLayerParent<RubberWeaverRenderState, RubberWeaverModel> parent) {
        super(parent);
    }

    @Override
    public RenderType renderType() {
        return EYES_RENDER_TYPE;
    }
}
