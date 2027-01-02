package com.latexcraft.v3.mob.aqua.pelagic.client;

import com.latexcraft.v3.mob.aqua.pelagic.PelagicAquaIdsV3;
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
import net.minecraft.util.Mth;

/**
 * MC 26.4 articulated {@link EntityModel} for {@code latexcraft:v3_luminous_manta_ray}
 * (128x64 strictly non-overlapping integer Box UV, 19 articulated parts).
 *
 * <p>Features a sculpted hydrofoil disc with dorsal crest and ventral gill keel, broad cephalic
 * head with lateral eye ridges and twin curving cephalic fins, wide symmetric <strong>4-segment
 * sweeping pectoral wings</strong> ({@code root -> inner -> outer -> tip}, 48 model units total
 * wingspan) driven by oceanic travelling-wave undulation, pelvic stabilizers, and an articulated
 * 3-segment luminous ribbon tail.
 */
public class LuminousMantaRayV3Model extends EntityModel<LuminousMantaRayV3RenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(PelagicAquaIdsV3.id(PelagicAquaIdsV3.LUMINOUS_MANTA_RAY), "main");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart cephalicFinRight;
    private final ModelPart cephalicFinLeft;
    private final ModelPart wingRightRoot;
    private final ModelPart wingRightInner;
    private final ModelPart wingRightOuter;
    private final ModelPart wingRightTip;
    private final ModelPart wingLeftRoot;
    private final ModelPart wingLeftInner;
    private final ModelPart wingLeftOuter;
    private final ModelPart wingLeftTip;
    private final ModelPart pelvicRight;
    private final ModelPart pelvicLeft;
    private final ModelPart tailBase;
    private final ModelPart tailMid;
    private final ModelPart tailTip;

    public LuminousMantaRayV3Model(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.cephalicFinRight = this.head.getChild("cephalic_fin_right");
        this.cephalicFinLeft = this.head.getChild("cephalic_fin_left");
        this.wingRightRoot = this.body.getChild("wing_right_root");
        this.wingRightInner = this.wingRightRoot.getChild("wing_right_inner");
        this.wingRightOuter = this.wingRightInner.getChild("wing_right_outer");
        this.wingRightTip = this.wingRightOuter.getChild("wing_right_tip");
        this.wingLeftRoot = this.body.getChild("wing_left_root");
        this.wingLeftInner = this.wingLeftRoot.getChild("wing_left_inner");
        this.wingLeftOuter = this.wingLeftInner.getChild("wing_left_outer");
        this.wingLeftTip = this.wingLeftOuter.getChild("wing_left_tip");
        this.pelvicRight = this.body.getChild("pelvic_right");
        this.pelvicLeft = this.body.getChild("pelvic_left");
        this.tailBase = this.body.getChild("tail_base");
        this.tailMid = this.tailBase.getChild("tail_mid");
        this.tailTip = this.tailMid.getChild("tail_tip");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Central hydrofoil disc (0,0) + dorsal crest (40,0) + ventral gill keel (66,0)
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -2.0F, -5.0F, 10.0F, 3.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(40, 0).addBox(-2.0F, -3.0F, -4.0F, 4.0F, 1.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(66, 0).addBox(-3.0F, 1.0F, -4.0F, 6.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 18.0F, 0.0F)
        );

        // Broad cephalic head (94,0) + lateral eye ridges (116,0) & (122,0)
        PartDefinition head = body.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(94, 0).addBox(-4.0F, -1.0F, -3.0F, 8.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(116, 0).addBox(-5.0F, -1.0F, -2.0F, 1.0F, 1.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(122, 0).addBox(4.0F, -1.0F, -2.0F, 1.0F, 1.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -5.0F)
        );

        head.addOrReplaceChild(
                "cephalic_fin_right",
                CubeListBuilder.create()
                        .texOffs(94, 5).addBox(-1.0F, -0.5F, -5.0F, 2.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.2F, 0.25F, -3.0F, 0.05F, -0.22F, 0.0F)
        );

        head.addOrReplaceChild(
                "cephalic_fin_left",
                CubeListBuilder.create()
                        .texOffs(108, 5).addBox(-1.0F, -0.5F, -5.0F, 2.0F, 1.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.2F, 0.25F, -3.0F, 0.05F, 0.22F, 0.0F)
        );

        // Right 4-segment wide sweeping pectoral wing (-X)
        PartDefinition wingRightRoot = body.addOrReplaceChild(
                "wing_right_root",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-5.0F, -1.0F, -5.0F, 5.0F, 2.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(-5.0F, -0.5F, 0.0F)
        );

        PartDefinition wingRightInner = wingRightRoot.addOrReplaceChild(
                "wing_right_inner",
                CubeListBuilder.create()
                        .texOffs(30, 14).addBox(-5.0F, -1.0F, -4.0F, 5.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(-5.0F, 0.0F, 0.5F)
        );

        PartDefinition wingRightOuter = wingRightInner.addOrReplaceChild(
                "wing_right_outer",
                CubeListBuilder.create()
                        .texOffs(56, 14).addBox(-5.0F, -0.5F, -3.0F, 5.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(-5.0F, 0.25F, 0.75F)
        );

        wingRightOuter.addOrReplaceChild(
                "wing_right_tip",
                CubeListBuilder.create()
                        .texOffs(78, 14).addBox(-4.0F, -0.5F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-5.0F, 0.0F, 0.75F)
        );

        // Left 4-segment wide sweeping pectoral wing (+X)
        PartDefinition wingLeftRoot = body.addOrReplaceChild(
                "wing_left_root",
                CubeListBuilder.create()
                        .texOffs(0, 27).addBox(0.0F, -1.0F, -5.0F, 5.0F, 2.0F, 10.0F, CubeDeformation.NONE),
                PartPose.offset(5.0F, -0.5F, 0.0F)
        );

        PartDefinition wingLeftInner = wingLeftRoot.addOrReplaceChild(
                "wing_left_inner",
                CubeListBuilder.create()
                        .texOffs(30, 27).addBox(0.0F, -1.0F, -4.0F, 5.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(5.0F, 0.0F, 0.5F)
        );

        PartDefinition wingLeftOuter = wingLeftInner.addOrReplaceChild(
                "wing_left_outer",
                CubeListBuilder.create()
                        .texOffs(56, 27).addBox(0.0F, -0.5F, -3.0F, 5.0F, 1.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(5.0F, 0.25F, 0.75F)
        );

        wingLeftOuter.addOrReplaceChild(
                "wing_left_tip",
                CubeListBuilder.create()
                        .texOffs(78, 27).addBox(0.0F, -0.5F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(5.0F, 0.0F, 0.75F)
        );

        // Rear pelvic stabilizer fins
        body.addOrReplaceChild(
                "pelvic_right",
                CubeListBuilder.create()
                        .texOffs(96, 14).addBox(-2.0F, -0.5F, 0.0F, 3.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.0F, 0.25F, 5.0F, 0.0F, -0.16F, 0.0F)
        );

        body.addOrReplaceChild(
                "pelvic_left",
                CubeListBuilder.create()
                        .texOffs(96, 20).addBox(-1.0F, -0.5F, 0.0F, 3.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.0F, 0.25F, 5.0F, 0.0F, 0.16F, 0.0F)
        );

        // Articulated 3-segment luminous ribbon tail (+Z)
        PartDefinition tailBase = body.addOrReplaceChild(
                "tail_base",
                CubeListBuilder.create()
                        .texOffs(0, 40).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 5.0F)
        );

        PartDefinition tailMid = tailBase.addOrReplaceChild(
                "tail_mid",
                CubeListBuilder.create()
                        .texOffs(18, 40).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.0F)
        );

        tailMid.addOrReplaceChild(
                "tail_tip",
                CubeListBuilder.create()
                        .texOffs(36, 40).addBox(-0.5F, -0.5F, 0.0F, 1.0F, 1.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(52, 40).addBox(-2.0F, -0.5F, 4.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.0F)
        );

        return LayerDefinition.create(mesh, 128, 64);
    }

    public List<ModelPart> articulatedParts() {
        return List.of(
                this.body,
                this.head,
                this.cephalicFinRight,
                this.cephalicFinLeft,
                this.wingRightRoot,
                this.wingRightInner,
                this.wingRightOuter,
                this.wingRightTip,
                this.wingLeftRoot,
                this.wingLeftInner,
                this.wingLeftOuter,
                this.wingLeftTip,
                this.pelvicRight,
                this.pelvicLeft,
                this.tailBase,
                this.tailMid,
                this.tailTip
        );
    }

    @Override
    public void setupAnim(LuminousMantaRayV3RenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float roll = Float.isFinite(state.bankRoll) ? Math.clamp(state.bankRoll, -0.55F, 0.55F) : 0.0F;
        float lashNorm = Float.isFinite(state.tailLashProgress)
                ? Math.clamp(state.tailLashProgress, 0.0F, 1.0F)
                : 0.0F;
        float deathFactor = Float.isFinite(state.deathTime) && state.deathTime > 0.0F
                ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F)
                : 0.0F;
        float alive = 1.0F - deathFactor;

        // 4-segment oceanic manta travelling wave with progressive phase lag
        float cadence = (state.inLiquid ? 0.145F : 0.24F) + speed * 0.10F + (state.provoked ? 0.04F : 0.0F);
        float phase = age * cadence;
        float ampBoost = 1.0F + speed * 0.25F + (state.provoked ? 0.15F : 0.0F);

        float rootWave = Mth.sin(phase) * 0.24F * ampBoost * alive;
        float innerWave = Mth.sin(phase - 0.55F) * 0.34F * ampBoost * alive;
        float outerWave = Mth.sin(phase - 1.10F) * 0.44F * ampBoost * alive;
        float tipWave = Mth.sin(phase - 1.65F) * 0.54F * ampBoost * alive;

        // Buoyant glide heave + banking roll
        this.body.y += Mth.cos(phase) * (state.inLiquid ? 0.85F : 0.35F) * alive;
        this.body.xRot = (pitch + Mth.sin(phase - 0.30F) * 0.055F) * alive;
        this.body.zRot = (roll + Mth.sin(age * 0.065F) * 0.04F) * alive;

        // Gentle head tracking and curving cephalic filter-feeding fins
        float headYaw = Float.isFinite(state.yRot)
                ? Math.clamp(state.yRot, -32.0F, 32.0F) * Mth.DEG_TO_RAD * 0.40F
                : 0.0F;
        this.head.yRot = headYaw * alive;
        float finFlex = Mth.sin(phase + 0.4F) * 0.12F * alive;
        this.cephalicFinRight.yRot = -0.22F - finFlex;
        this.cephalicFinLeft.yRot = 0.22F + finFlex;
        this.cephalicFinRight.xRot = 0.05F + Mth.cos(phase) * 0.07F * alive;
        this.cephalicFinLeft.xRot = 0.05F + Mth.cos(phase) * 0.07F * alive;

        // Wide 4-segment symmetric sweeping wings
        this.wingRightRoot.zRot = rootWave;
        this.wingRightInner.zRot = innerWave;
        this.wingRightOuter.zRot = outerWave;
        this.wingRightTip.zRot = tipWave;
        this.wingRightRoot.yRot = Mth.cos(phase) * 0.06F * alive;

        this.wingLeftRoot.zRot = -rootWave;
        this.wingLeftInner.zRot = -innerWave;
        this.wingLeftOuter.zRot = -outerWave;
        this.wingLeftTip.zRot = -tipWave;
        this.wingLeftRoot.yRot = -Mth.cos(phase) * 0.06F * alive;

        // Rear pelvic stabilizers counter-phase slightly
        float pelvicWave = Mth.sin(phase - 1.15F) * 0.15F * alive;
        this.pelvicRight.zRot = pelvicWave;
        this.pelvicLeft.zRot = -pelvicWave;

        // 3-segment graceful ribbon tail + defensive lash arc
        float lashSnap = Mth.sin(lashNorm * Mth.PI) * alive;
        float lashWhip = Mth.sin(lashNorm * Mth.TWO_PI) * alive;
        this.tailBase.xRot = (Mth.sin(phase - 0.80F) * 0.14F - lashSnap * 0.36F) * alive;
        this.tailMid.xRot = (Mth.sin(phase - 1.45F) * 0.20F - lashSnap * 0.32F) * alive;
        this.tailTip.xRot = (Mth.sin(phase - 2.10F) * 0.26F + lashSnap * 0.44F) * alive;

        this.tailBase.yRot = (Mth.cos(age * 0.10F) * 0.12F + lashWhip * 0.42F) * alive;
        this.tailMid.yRot = (Mth.cos(age * 0.10F - 0.70F) * 0.18F + lashWhip * 0.54F) * alive;
        this.tailTip.yRot = (Mth.cos(age * 0.10F - 1.40F) * 0.24F + lashWhip * 0.64F) * alive;

        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y += 4.0F * ease;
            this.body.xRot += 0.22F * ease;
            this.wingRightRoot.zRot -= 0.36F * ease;
            this.wingRightInner.zRot -= 0.28F * ease;
            this.wingLeftRoot.zRot += 0.36F * ease;
            this.wingLeftInner.zRot += 0.28F * ease;
            this.tailBase.xRot += 0.26F * ease;
        }
    }
}
