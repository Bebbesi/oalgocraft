package team.lodestar.lodestone.systems.model;

import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;
import net.minecraft.world.entity.EquipmentSlot;

/** Compile-only stub of a class in Lodestone. */
public class LodestoneArmorModel extends HumanoidModel<HumanoidRenderState> {
    public EquipmentSlot slot;
    public ModelPart leftFoot;
    public ModelPart rightFoot;

    public LodestoneArmorModel(ModelPart root) {
        super(root);
    }

    public void updateSlotVisibility() {
        throw new UnsupportedOperationException();
    }
}
