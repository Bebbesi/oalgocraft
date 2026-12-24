package com.oalgocraft.client.adastra;

import java.util.List;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.world.entity.EquipmentSlot;
import net.neoforged.neoforge.client.ClientHooks;

/** One piece of a suit, in the pose of the model that wears it. */
final class SpaceSuitModel<S extends HumanoidRenderState> extends HumanoidModel<S> {
    private final HumanoidModel<S> wearer;

    /** @param root a new copy of the model, because only the parts of this piece stay visible */
    SpaceSuitModel(ModelPart root, EquipmentSlot slot, HumanoidModel<S> wearer) {
        super(SuitParts.arrange(root, slot), RenderTypes::entityTranslucent);
        this.wearer = wearer;
    }

    @Override
    public void setupAnim(S state) {
        this.wearer.setupAnim(state);
        ClientHooks.copyModelProperties(this.wearer, this);
        for (ModelPart part : List.of(this.head, this.body, this.rightArm, this.leftArm, this.rightLeg, this.leftLeg)) {
            part.visible = true;
        }
    }
}
