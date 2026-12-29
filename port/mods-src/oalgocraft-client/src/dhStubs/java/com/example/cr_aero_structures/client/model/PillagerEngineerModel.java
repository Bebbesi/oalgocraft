package com.example.cr_aero_structures.client.model;

import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;

/**
 * Compile-only stub for Create Aeronautics Structures' {@code PillagerEngineerModel} so
 * {@code PillagerEngineerModelMixin} can reference it without bundling Create-Suite at compile
 * time. Excluded from the packaged {@code oalgocraft-client} jar.
 */
public class PillagerEngineerModel extends EntityModel<LivingEntityRenderState> {
    public PillagerEngineerModel(ModelPart root) {
        super(root);
    }

    public static LayerDefinition createBodyLayer() {
        throw new AssertionError("compile-only stub");
    }
}
