package com.oalgocraft.client.adastra;

import java.util.function.BiConsumer;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.state.EntityRenderState;

/** A model whose animation is a function of its root part and the render state. */
final class PartModel<S extends EntityRenderState> extends EntityModel<S> {
    private final BiConsumer<ModelPart, S> animation;

    PartModel(ModelPart root, BiConsumer<ModelPart, S> animation) {
        super(root);
        this.animation = animation;
    }

    @Override
    public void setupAnim(S state) {
        super.setupAnim(state);
        this.animation.accept(this.root(), state);
    }
}
