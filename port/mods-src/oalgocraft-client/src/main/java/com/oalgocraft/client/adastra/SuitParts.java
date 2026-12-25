package com.oalgocraft.client.adastra;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.world.entity.EquipmentSlot;

/**
 * Puts the parts of the suit model where {@code HumanoidModel} looks for them. The model of the mod has the visor, the
 * belt and the boots next to the head, the body and the legs. Here they are inside, so they move with them.
 */
final class SuitParts {
    private static final List<String> LIMBS = List.of("body", "right_arm", "left_arm", "right_leg", "left_leg");

    private SuitParts() {}

    static ModelPart arrange(ModelPart root, EquipmentSlot slot) {
        Map<String, ModelPart> parts = new HashMap<>();
        for (String limb : LIMBS) parts.put(limb, limb(root, limb));
        ModelPart head = new ModelPart(List.of(), slot == EquipmentSlot.HEAD
                ? Map.of("hat", empty(), "suit", at0(root, "head"), "visor", at0(root, "visor"))
                : Map.of("hat", empty()));
        parts.put("head", head);
        switch (slot) {
            case CHEST -> {
                for (String limb : List.of("body", "right_arm", "left_arm")) parts.put(limb, filled(root, limb, limb));
            }
            case LEGS -> {
                parts.put("body", filled(root, "body", "belt"));
                for (String limb : List.of("right_leg", "left_leg")) parts.put(limb, filled(root, limb, limb));
            }
            case FEET -> {
                parts.put("right_leg", filled(root, "right_leg", "right_boot"));
                parts.put("left_leg", filled(root, "left_leg", "left_boot"));
            }
            default -> { }
        }
        return new ModelPart(List.of(), parts);
    }

    private static ModelPart empty() {
        return new ModelPart(List.of(), Map.of());
    }

    private static ModelPart limb(ModelPart root, String limb) {
        ModelPart part = empty();
        part.setInitialPose(root.getChild(limb).getInitialPose());
        return part;
    }

    private static ModelPart filled(ModelPart root, String limb, String content) {
        ModelPart part = new ModelPart(List.of(), Map.of("suit", at0(root, content)));
        part.setInitialPose(root.getChild(limb).getInitialPose());
        return part;
    }

    private static ModelPart at0(ModelPart root, String name) {
        ModelPart part = root.getChild(name);
        part.setInitialPose(PartPose.ZERO);
        part.resetPose();
        return part;
    }
}
