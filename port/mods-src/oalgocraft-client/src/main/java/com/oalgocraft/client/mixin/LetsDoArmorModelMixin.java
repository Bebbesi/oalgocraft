package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.ModifyReturnValue;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Let's Do armor models were made for a Minecraft that copied the position of each limb from the wearer and never drew
 * the root part. Minecraft now starts from the model's own positions and hides everything when the root is hidden.
 */
@Pseudo
@Mixin(targets = "net.satisfy.foundation.client.armor.ArmorModels", remap = false)
abstract class LetsDoArmorModelMixin {
    @Unique
    private static final PartPose OALGOCRAFT$RIGHT_ARM = PartPose.offset(-5, 2, 0);
    @Unique
    private static final PartPose OALGOCRAFT$LEFT_ARM = PartPose.offset(5, 2, 0);
    @Unique
    private static final PartPose OALGOCRAFT$RIGHT_LEG = PartPose.offset(-1.9F, 12, 0);
    @Unique
    private static final PartPose OALGOCRAFT$LEFT_LEG = PartPose.offset(1.9F, 12, 0);

    @ModifyReturnValue(method = "getModel", at = @At("RETURN"))
    private static HumanoidModel<?> oalgocraft$fitWearer(HumanoidModel<?> model, ItemStack stack, EquipmentSlot slot,
                                                         HumanoidModel<?> wearer) {
        if (model == null) return null;
        model.root().visible = true;
        model.head.setInitialPose(PartPose.ZERO);
        model.body.setInitialPose(PartPose.ZERO);
        model.rightArm.setInitialPose(OALGOCRAFT$RIGHT_ARM);
        model.leftArm.setInitialPose(OALGOCRAFT$LEFT_ARM);
        model.rightLeg.setInitialPose(OALGOCRAFT$RIGHT_LEG);
        model.leftLeg.setInitialPose(OALGOCRAFT$LEFT_LEG);
        if (slot == EquipmentSlot.HEAD) {
            model.body.visible = false;
            model.rightArm.visible = false;
            model.leftArm.visible = false;
            model.rightLeg.visible = false;
            model.leftLeg.visible = false;
        }
        return model;
    }
}
