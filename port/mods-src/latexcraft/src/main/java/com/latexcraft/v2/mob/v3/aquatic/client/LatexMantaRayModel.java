package com.latexcraft.v2.mob.v3.aquatic.client;

import java.util.List;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * MC 26.4 {@link EntityModel} for {@code latexcraft:latex_manta_ray} (64x64 non-overlapping Box UV).
 *
 * <p>Features a streamlined hydrofoil disc with dorsal glowing ridge and ventral gill keel,
 * twin articulated cephalic feeding horns, symmetric 3-segment sweeping wings
 * ({@code inner -> mid -> tip}) driven by travelling-wave phase lag, rear pelvic fins, and an
 * articulated 3-segment barbed whip tail.
 */
public class LatexMantaRayModel extends EntityModel<LatexMantaRayRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "latex_manta_ray"), "main");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart hornRight;
    private final ModelPart hornLeft;
    private final ModelPart wingRightInner;
    private final ModelPart wingRightMid;
    private final ModelPart wingRightTip;
    private final ModelPart wingLeftInner;
    private final ModelPart wingLeftMid;
    private final ModelPart wingLeftTip;
    private final ModelPart pelvicRight;
    private final ModelPart pelvicLeft;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailTip;

    public LatexMantaRayModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.hornRight = this.head.getChild("horn_right");
        this.hornLeft = this.head.getChild("horn_left");
        this.wingRightInner = this.body.getChild("wing_right_inner");
        this.wingRightMid = this.wingRightInner.getChild("wing_right_mid");
        this.wingRightTip = this.wingRightMid.getChild("wing_right_tip");
        this.wingLeftInner = this.body.getChild("wing_left_inner");
        this.wingLeftMid = this.wingLeftInner.getChild("wing_left_mid");
        this.wingLeftTip = this.wingLeftMid.getChild("wing_left_tip");
        this.pelvicRight = this.body.getChild("pelvic_right");
        this.pelvicLeft = this.body.getChild("pelvic_left");
        this.tailBase = this.body.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailTip = this.tailMid.getChild("tail_tip");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Central streamlined hydrofoil torso + non-coplanar dorsal ridge & ventral gill keel
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -1.5F, -5.0F, 8.0F, 3.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(36, 0).addBox(-1.5F, -2.5F, -3.5F, 3.0F, 1.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(0, 13).addBox(-2.5F, 1.5F, -3.5F, 5.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 18.0F, 0.0F));

        // Broad hydrodynamic cephalic head + twin forward-curving cephalic feeding horns
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(24, 13).addBox(-3.5F, -1.0F, -3.0F, 7.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -5.0F));

        head.addOrReplaceChild(
                "horn_right",
                CubeListBuilder.create()
                        .texOffs(44, 13).addBox(-1.0F, -0.5F, -4.0F, 2.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.8F, 0.25F, -2.8F, 0.04F, -0.18F, 0.0F));

        head.addOrReplaceChild(
                "horn_left",
                CubeListBuilder.create()
                        .texOffs(44, 18).addBox(-1.0F, -0.5F, -4.0F, 2.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.8F, 0.25F, -2.8F, 0.04F, 0.18F, 0.0F));

        // Right 3-segment sweeping pectoral wing (-X)
        PartDefinition wingRightInner = body.addOrReplaceChild(
                "wing_right_inner",
                CubeListBuilder.create()
                        .texOffs(0, 21).addBox(-6.0F, -1.0F, -4.5F, 6.0F, 2.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(-4.0F, 0.0F, 0.0F));

        PartDefinition wingRightMid = wingRightInner.addOrReplaceChild(
                "wing_right_mid",
                CubeListBuilder.create()
                        .texOffs(30, 23).addBox(-6.0F, -0.5F, -3.5F, 6.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(-6.0F, 0.0F, 0.5F));

        wingRightMid.addOrReplaceChild(
                "wing_right_tip",
                CubeListBuilder.create()
                        .texOffs(0, 32).addBox(-5.0F, -0.5F, -2.0F, 5.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-6.0F, 0.0F, 0.5F));

        // Left 3-segment sweeping pectoral wing (+X)
        PartDefinition wingLeftInner = body.addOrReplaceChild(
                "wing_left_inner",
                CubeListBuilder.create()
                        .texOffs(0, 37).addBox(0.0F, -1.0F, -4.5F, 6.0F, 2.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(4.0F, 0.0F, 0.0F));

        PartDefinition wingLeftMid = wingLeftInner.addOrReplaceChild(
                "wing_left_mid",
                CubeListBuilder.create()
                        .texOffs(30, 31).addBox(0.0F, -0.5F, -3.5F, 6.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(6.0F, 0.0F, 0.5F));

        wingLeftMid.addOrReplaceChild(
                "wing_left_tip",
                CubeListBuilder.create()
                        .texOffs(30, 39).addBox(0.0F, -0.5F, -2.0F, 5.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(6.0F, 0.0F, 0.5F));

        // Rear pelvic stabilizer fins
        body.addOrReplaceChild(
                "pelvic_right",
                CubeListBuilder.create()
                        .texOffs(48, 39).addBox(-1.5F, -0.5F, 0.0F, 3.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.75F, 0.25F, 5.0F, 0.0F, -0.14F, 0.0F));

        body.addOrReplaceChild(
                "pelvic_left",
                CubeListBuilder.create()
                        .texOffs(48, 43).addBox(-1.5F, -0.5F, 0.0F, 3.0F, 1.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.75F, 0.25F, 5.0F, 0.0F, 0.14F, 0.0F));

        // Articulated 3-segment barbed whip tail (+Z)
        PartDefinition tailBase = body.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(0, 48).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.0F));

        PartDefinition tailMid = tailBase.addOrReplaceChild(
                "tail_mid",
                CubeListBuilder.create()
                        .texOffs(14, 48).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.0F));

        tailMid.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(28, 48).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(40, 48).addBox(-1.5F, -0.5F, 5.0F, 3.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.0F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    public List<ModelPart> articulatedParts() {
        return List.of(
                this.body,
                this.head,
                this.hornRight,
                this.hornLeft,
                this.wingRightInner,
                this.wingRightMid,
                this.wingRightTip,
                this.wingLeftInner,
                this.wingLeftMid,
                this.wingLeftTip,
                this.pelvicRight,
                this.pelvicLeft,
                this.tailBase,
                this.tailMid,
                this.tailTip
        );
    }

    @Override
    public void setupAnim(LatexMantaRayRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.6F, 0.6F) : 0.0F;
        float roll = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.6F, 0.6F) : 0.0F;
        float whipNorm = Float.isFinite(state.tailWhipProgress) ? Math.clamp(state.tailWhipProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        // Graceful oceanic manta ray 3-segment travelling-wave undulation
        float cadence = (state.inLiquid ? 0.16F : 0.23F) + speed * 0.12F;
        float phase = age * cadence;
        float ampBoost = 1.0F + speed * 0.28F;

        float innerWave = Mth.sin(phase) * 0.34F * ampBoost * alive;
        float midWave = Mth.sin(phase - 0.68F) * 0.44F * ampBoost * alive;
        float tipWave = Mth.sin(phase - 1.36F) * 0.54F * ampBoost * alive;

        // Subtle vertical buoyancy bob & glide banking
        this.body.y += Mth.cos(phase) * 0.90F * alive;
        this.body.xRot = (pitch + Mth.sin(phase - 0.35F) * 0.06F) * alive;
        this.body.zRot = (roll + Mth.sin(age * 0.07F) * 0.05F) * alive;

        // Subtle cephalic fin breathing & head tracking
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD * 0.45F : 0.0F;
        this.head.yRot = headYaw * alive;
        float hornFlex = Mth.sin(phase + 0.5F) * 0.10F * alive;
        this.hornRight.yRot = -0.18F - hornFlex;
        this.hornLeft.yRot = 0.18F + hornFlex;
        this.hornRight.xRot = 0.04F + Mth.cos(phase) * 0.06F * alive;
        this.hornLeft.xRot = 0.04F + Mth.cos(phase) * 0.06F * alive;

        // Symmetric 3-segment sweeping wings with subtle fore-aft sweep
        this.wingRightInner.zRot = innerWave;
        this.wingRightMid.zRot = midWave;
        this.wingRightTip.zRot = tipWave;
        this.wingRightInner.yRot = Mth.cos(phase) * 0.07F * alive;

        this.wingLeftInner.zRot = -innerWave;
        this.wingLeftMid.zRot = -midWave;
        this.wingLeftTip.zRot = -tipWave;
        this.wingLeftInner.yRot = -Mth.cos(phase) * 0.07F * alive;

        // Rear pelvic stabilizers counter-phase slightly
        float pelvicWave = Mth.sin(phase - 1.1F) * 0.16F * alive;
        this.pelvicRight.zRot = pelvicWave;
        this.pelvicLeft.zRot = -pelvicWave;

        // 3-segment articulated whip tail: smooth glide trail + sharp lateral/vertical lash on attack
        float whipSnap = Mth.sin(whipNorm * Mth.PI) * alive;
        float whipFlick = Mth.sin(whipNorm * Mth.TWO_PI) * alive;
        this.tailBase.xRot = (Mth.sin(phase - 0.85F) * 0.16F - whipSnap * 0.42F) * alive;
        this.tailMid.xRot = (Mth.sin(phase - 1.55F) * 0.22F - whipSnap * 0.36F) * alive;
        this.tailTip.xRot = (Mth.sin(phase - 2.25F) * 0.28F + whipSnap * 0.52F) * alive;

        this.tailBase.yRot = (Mth.cos(age * 0.11F) * 0.14F + whipFlick * 0.46F) * alive;
        this.tailMid.yRot = (Mth.cos(age * 0.11F - 0.75F) * 0.20F + whipFlick * 0.58F) * alive;
        this.tailTip.yRot = (Mth.cos(age * 0.11F - 1.50F) * 0.26F + whipFlick * 0.68F) * alive;

        // Gentle limp wing-droop death collapse
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 4.2F * ease;
            this.body.xRot += 0.24F * ease;
            this.wingRightInner.zRot -= 0.48F * ease;
            this.wingRightMid.zRot -= 0.36F * ease;
            this.wingLeftInner.zRot += 0.48F * ease;
            this.wingLeftMid.zRot += 0.36F * ease;
            this.tailBase.xRot += 0.30F * ease;
        }
    }
}
