package com.latexcraft.v3.client.goo;

import com.latexcraft.v2.cross.client.CrossPoseClientHandler;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;

/**
 * Immutable pre-baked {@link HumanoidModel} goo coating shells for non-FBX (vanilla) players and
 * humanoid mobs.
 *
 * <p>Unlike naive whole-model {@code PoseStack.scale(...)} inflation (which pulls limbs sideways
 * and gets buried inside worn vanilla armor), these dedicated region models hug bare skin/outer
 * player layers tightly ({@code +0.42..0.46} model units) AND expand seamlessly over worn vanilla
 * helmet, chestplate, leggings, and boots ({@code +0.74..1.16} model units) with zero per-frame
 * allocations and full {@link CrossPoseClientHandler} pose parity.
 */
public final class VanillaGooShellModels {
    private static final CubeDeformation BARE_HEAD_DEF = new CubeDeformation(0.46f);
    private static final CubeDeformation BARE_BODY_DEF = new CubeDeformation(0.42f);
    private static final CubeDeformation BARE_LIMB_DEF = new CubeDeformation(0.42f);

    private static final CubeDeformation ARMOR_HEAD_DEF = new CubeDeformation(1.16f);
    private static final CubeDeformation ARMOR_CHEST_DEF = new CubeDeformation(1.16f);
    private static final CubeDeformation ARMOR_LEGS_DEF = new CubeDeformation(0.74f);
    private static final CubeDeformation ARMOR_BOOTS_DEF = new CubeDeformation(1.16f);

    private static final class Shared {
        static final HumanoidModel<HumanoidRenderState> BARE_HEAD = buildHeadOnly(BARE_HEAD_DEF);
        static final HumanoidModel<HumanoidRenderState> ARMOR_HEAD = buildHeadOnly(ARMOR_HEAD_DEF);

        static final HumanoidModel<HumanoidRenderState> BARE_TORSO_WIDE = buildTorsoAndArms(BARE_BODY_DEF, BARE_LIMB_DEF, false);
        static final HumanoidModel<HumanoidRenderState> BARE_TORSO_SLIM = buildTorsoAndArms(BARE_BODY_DEF, BARE_LIMB_DEF, true);
        static final HumanoidModel<HumanoidRenderState> ARMOR_TORSO_WIDE = buildTorsoAndArms(ARMOR_CHEST_DEF, ARMOR_CHEST_DEF, false);
        static final HumanoidModel<HumanoidRenderState> ARMOR_TORSO_SLIM = buildTorsoAndArms(ARMOR_CHEST_DEF, ARMOR_CHEST_DEF, true);

        static final HumanoidModel<HumanoidRenderState> BARE_LEGS = buildUpperLegs(BARE_LIMB_DEF);
        static final HumanoidModel<HumanoidRenderState> ARMOR_LEGS = buildUpperLegs(ARMOR_LEGS_DEF);

        static final HumanoidModel<HumanoidRenderState> BARE_BOOTS = buildLowerLegsAndFeet(BARE_LIMB_DEF);
        static final HumanoidModel<HumanoidRenderState> ARMOR_BOOTS = buildLowerLegsAndFeet(ARMOR_BOOTS_DEF);
    }

    private VanillaGooShellModels() {}

    public static HumanoidModel<HumanoidRenderState> headShell(boolean armored) {
        return armored ? Shared.ARMOR_HEAD : Shared.BARE_HEAD;
    }

    public static HumanoidModel<HumanoidRenderState> torsoAndArmsShell(boolean slim, boolean armored) {
        if (armored) {
            return slim ? Shared.ARMOR_TORSO_SLIM : Shared.ARMOR_TORSO_WIDE;
        }
        return slim ? Shared.BARE_TORSO_SLIM : Shared.BARE_TORSO_WIDE;
    }

    public static HumanoidModel<HumanoidRenderState> legsShell(boolean armored) {
        return armored ? Shared.ARMOR_LEGS : Shared.BARE_LEGS;
    }

    public static HumanoidModel<HumanoidRenderState> bootsShell(boolean armored) {
        return armored ? Shared.ARMOR_BOOTS : Shared.BARE_BOOTS;
    }

    private static MeshDefinition createEmptyHumanoid() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild("head", CubeListBuilder.create(), PartPose.ZERO);
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        root.addOrReplaceChild("body", CubeListBuilder.create(), PartPose.ZERO);
        root.addOrReplaceChild("right_arm", CubeListBuilder.create(), PartPose.offset(-5.0f, 2.0f, 0.0f));
        root.addOrReplaceChild("left_arm", CubeListBuilder.create(), PartPose.offset(5.0f, 2.0f, 0.0f));
        root.addOrReplaceChild("right_leg", CubeListBuilder.create(), PartPose.offset(-1.9f, 12.0f, 0.0f));
        root.addOrReplaceChild("left_leg", CubeListBuilder.create(), PartPose.offset(1.9f, 12.0f, 0.0f));
        return mesh;
    }

    private static HumanoidModel<HumanoidRenderState> bake(MeshDefinition mesh) {
        ModelPart root = LayerDefinition.create(mesh, 64, 64).bakeRoot();
        return new GooHumanoidShellModel(root);
    }

    private static HumanoidModel<HumanoidRenderState> buildHeadOnly(CubeDeformation def) {
        MeshDefinition mesh = createEmptyHumanoid();
        PartDefinition head = mesh.getRoot().addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0)
                        .addBox(-4.0f, -8.0f, -4.0f, 8.0f, 8.0f, 8.0f, def),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bake(mesh);
    }

    private static HumanoidModel<HumanoidRenderState> buildTorsoAndArms(
            CubeDeformation bodyDef,
            CubeDeformation armDef,
            boolean slim
    ) {
        MeshDefinition mesh = createEmptyHumanoid();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(16, 16)
                        .addBox(-4.0f, 0.0f, -2.0f, 8.0f, 12.0f, 4.0f, bodyDef),
                PartPose.ZERO
        );
        float armW = slim ? 3.0f : 4.0f;
        float rightX = slim ? -2.0f : -3.0f;
        root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(40, 16)
                        .addBox(rightX, -2.0f, -2.0f, armW, 12.0f, 4.0f, armDef),
                PartPose.offset(-5.0f, 2.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(32, 48)
                        .addBox(-1.0f, -2.0f, -2.0f, armW, 12.0f, 4.0f, armDef),
                PartPose.offset(5.0f, 2.0f, 0.0f)
        );
        return bake(mesh);
    }

    private static HumanoidModel<HumanoidRenderState> buildUpperLegs(CubeDeformation def) {
        MeshDefinition mesh = createEmptyHumanoid();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 16)
                        .addBox(-2.0f, 0.0f, -2.0f, 4.0f, 7.0f, 4.0f, def),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(16, 48)
                        .addBox(-2.0f, 0.0f, -2.0f, 4.0f, 7.0f, 4.0f, def),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bake(mesh);
    }

    private static HumanoidModel<HumanoidRenderState> buildLowerLegsAndFeet(CubeDeformation def) {
        MeshDefinition mesh = createEmptyHumanoid();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 23)
                        .addBox(-2.0f, 6.5f, -2.0f, 4.0f, 5.5f, 4.0f, def),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(16, 55)
                        .addBox(-2.0f, 6.5f, -2.0f, 4.0f, 5.5f, 4.0f, def),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bake(mesh);
    }

    private static final class GooHumanoidShellModel extends HumanoidModel<HumanoidRenderState> {
        GooHumanoidShellModel(ModelPart root) {
            super(root);
        }

        @Override
        public void setupAnim(HumanoidRenderState state) {
            super.setupAnim(state);
            if (state instanceof AvatarRenderState avatarState) {
                CrossPoseClientHandler.applyHumanoidCrossPose(this, avatarState);
            }
        }
    }
}
