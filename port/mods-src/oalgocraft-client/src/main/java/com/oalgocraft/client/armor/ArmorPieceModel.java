package com.oalgocraft.client.armor;

import net.minecraft.client.model.Model;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;
import net.minecraft.world.entity.EquipmentSlot;
import team.lodestar.lodestone.systems.model.LodestoneArmorModel;

/**
 * One piece of a Malum armor. All four pieces share one model and hide the parts of the others. Minecraft draws models
 * later than the mod expects, so the parts have to be hidden right before each piece is drawn.
 */
public final class ArmorPieceModel extends Model<HumanoidRenderState> {
    private final LodestoneArmorModel armor;
    private final EquipmentSlot slot;

    public ArmorPieceModel(LodestoneArmorModel armor, EquipmentSlot slot) {
        super(armor.root(), armor::renderType);
        this.armor = armor;
        this.slot = slot;
    }

    public boolean isFor(LodestoneArmorModel armor) {
        return this.armor == armor;
    }

    @Override
    public void setupAnim(HumanoidRenderState state) {
        this.armor.slot = this.slot;
        this.armor.setupAnim(state);
        this.armor.updateSlotVisibility();
        // Lodestone moves the leggings to the legs, but leaves the boots at the waist.
        this.armor.leftFoot.loadPose(this.armor.leftLeg.storePose());
        this.armor.rightFoot.loadPose(this.armor.rightLeg.storePose());
    }
}
