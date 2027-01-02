package com.latexcraft.v3.mob.cavern.client;

import com.latexcraft.v3.mob.cavern.CavernMobsIdsV3;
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
 * Articulated MC 26.4 transforming EntityModel for {@code latexcraft:v3_goo_mimic_chest} (128x128
 * strict zero-overlap Box-UV).
 *
 * <p>Sits completely flush at {@code Y=24.0} as a riveted glossy black-steel vault chest while
 * disguised, then hinges open its upper lid to expose upper/lower enamel fang racks, 3 glowing
 * interior eyes, a 2-segment lashing bioluminescent goo-tongue, and 4 articulated spider-tendril
 * legs that deploy smoothly underneath the vault base.
 */
public final class GooMimicChestModel extends EntityModel<GooMimicChestRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(CavernMobsIdsV3.id(CavernMobsIdsV3.GOO_MIMIC_CHEST), "main");

    public static final Identifier TEXTURE_LOCATION =
            CavernMobsIdsV3.id("textures/entity/" + CavernMobsIdsV3.GOO_MIMIC_CHEST + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            CavernMobsIdsV3.id("textures/entity/" + CavernMobsIdsV3.GOO_MIMIC_CHEST + "_emissive.png");

    private final ModelPart body;
    private final ModelPart lid;
    private final ModelPart tongueBase;
    private final ModelPart tongueTip;
    private final ModelPart legFL;
    private final ModelPart legFLLower;
    private final ModelPart legFR;
    private final ModelPart legFRLower;
    private final ModelPart legBL;
    private final ModelPart legBLLower;
    private final ModelPart legBR;
    private final ModelPart legBRLower;

    public GooMimicChestModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.lid = this.body.getChild("lid");
        this.tongueBase = this.body.getChild("tongue_base");
        this.tongueTip = this.tongueBase.getChild("tongue_tip");
        this.legFL = this.body.getChild("leg_fl");
        this.legFLLower = this.legFL.getChild("leg_fl_lower");
        this.legFR = this.body.getChild("leg_fr");
        this.legFRLower = this.legFR.getChild("leg_fr_lower");
        this.legBL = this.body.getChild("leg_bl");
        this.legBLLower = this.legBL.getChild("leg_bl_lower");
        this.legBR = this.body.getChild("leg_br");
        this.legBRLower = this.legBR.getChild("leg_br_lower");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Ground is Y=24.0; when disguised body rests flush on floor, when unfolded body rises 4.5 px onto legs
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, -9.0F, -7.0F, 14.0F, 9.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(58, 0).addBox(-7.0F, -9.0F, -7.0F, 14.0F, 2.0F, 14.0F, new CubeDeformation(0.28F))
                        .texOffs(0, 64).addBox(-5.0F, -8.5F, -5.0F, 10.0F, 2.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(0, 50).addBox(-5.0F, -10.5F, -6.2F, 10.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(26, 50).addBox(4.5F, -10.5F, -4.5F, 2.0F, 2.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(50, 50).addBox(-6.5F, -10.5F, -4.5F, 2.0F, 2.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 24.0F, 0.0F));

        // Hinged black-steel vault lid + chrome latch + upper fang rack + hidden glowing interior eyes
        body.addOrReplaceChild(
                "lid",
                CubeListBuilder.create()
                        .texOffs(0, 26).addBox(-7.0F, -5.0F, -14.0F, 14.0F, 5.0F, 14.0F, CubeDeformation.NONE)
                        .texOffs(58, 26).addBox(-1.0F, -1.5F, -15.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(68, 26).addBox(-5.0F, 0.0F, -13.2F, 10.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(94, 26).addBox(4.5F, 0.0F, -11.5F, 2.0F, 2.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(58, 38).addBox(-6.5F, 0.0F, -11.5F, 2.0F, 2.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(82, 38).addBox(-4.0F, -2.5F, -9.0F, 8.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -9.0F, 7.0F));

        // Coiled 2-segment glowing goo-tongue anchored inside maw
        PartDefinition tongueBase = body.addOrReplaceChild(
                "tongue_base",
                CubeListBuilder.create()
                        .texOffs(42, 64).addBox(-2.0F, -1.0F, -6.0F, 4.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -7.8F, 2.5F));
        tongueBase.addOrReplaceChild(
                "tongue_tip",
                CubeListBuilder.create()
                        .texOffs(64, 64).addBox(-1.5F, -1.0F, -5.0F, 3.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, -5.5F));

        // 4 Articulated spider-tendril legs (folded hidden when disguised, extended when active)
        PartDefinition legFL = body.addOrReplaceChild(
                "leg_fl",
                CubeListBuilder.create().texOffs(0, 80).addBox(-1.0F, -1.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.8F, -2.5F, -5.0F, -0.25F, -0.40F, -0.78F));
        legFL.addOrReplaceChild(
                "leg_fl_lower",
                CubeListBuilder.create().texOffs(40, 80).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.8F, 0.0F, 0.0F, 0.0F, 0.65F));

        PartDefinition legFR = body.addOrReplaceChild(
                "leg_fr",
                CubeListBuilder.create().texOffs(10, 80).addBox(-1.0F, -1.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.8F, -2.5F, -5.0F, -0.25F, 0.40F, 0.78F));
        legFR.addOrReplaceChild(
                "leg_fr_lower",
                CubeListBuilder.create().texOffs(50, 80).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.8F, 0.0F, 0.0F, 0.0F, -0.65F));

        PartDefinition legBL = body.addOrReplaceChild(
                "leg_bl",
                CubeListBuilder.create().texOffs(20, 80).addBox(-1.0F, -1.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.8F, -2.5F, 5.0F, 0.25F, 0.40F, -0.78F));
        legBL.addOrReplaceChild(
                "leg_bl_lower",
                CubeListBuilder.create().texOffs(60, 80).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.8F, 0.0F, 0.0F, 0.0F, 0.65F));

        PartDefinition legBR = body.addOrReplaceChild(
                "leg_br",
                CubeListBuilder.create().texOffs(30, 80).addBox(-1.0F, -1.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.8F, -2.5F, 5.0F, 0.25F, -0.40F, 0.78F));
        legBR.addOrReplaceChild(
                "leg_br_lower",
                CubeListBuilder.create().texOffs(70, 80).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 5.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 2.8F, 0.0F, 0.0F, 0.0F, -0.65F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(GooMimicChestRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float unfold = state.disguised
                ? 0.0F
                : (Float.isFinite(state.unfoldProgress) ? Math.clamp(state.unfoldProgress, 0.0F, 1.0F) : 1.0F);
        float chompNorm = Float.isFinite(state.chompProgress) ? Math.clamp(state.chompProgress, 0.0F, 1.0F) : 0.0F;
        float hopNorm = Float.isFinite(state.hopProgress) ? Math.clamp(state.hopProgress, 0.0F, 1.0F) : 0.0F;
        float deathFactor = state.deathTime > 0.0F ? Math.clamp(state.deathTime / 18.0F, 0.0F, 1.0F) : 0.0F;
        float alive = 1.0F - deathFactor;

        // Smooth ease-out unfold curve
        float unfoldEase = unfold * unfold * (3.0F - 2.0F * unfold);

        // Hide/reveal spider legs & tongue seamlessly between disguised vault and active mimic
        boolean showAppendages = unfoldEase > 0.04F;
        this.legFL.visible = showAppendages;
        this.legFR.visible = showAppendages;
        this.legBL.visible = showAppendages;
        this.legBR.visible = showAppendages;
        this.tongueBase.visible = showAppendages;

        if (!showAppendages) {
            // Completely flush, motionless vault chest with a barely-perceptible predatory tremor
            float subtleLidTick = Math.max(0.0F, Mth.sin(age * 0.045F) - 0.96F) * 1.2F * alive;
            this.lid.xRot = -subtleLidTick;
            return;
        }

        // Active mimic: hoist body onto deployed 4 spider legs + breathing heave
        float breath = Mth.sin(age * 0.22F) * 0.35F * unfoldEase * alive;
        float hopLift = Mth.sin(hopNorm * Mth.PI) * 3.0F * alive;
        this.body.y = 24.0F - (4.6F * unfoldEase) + breath - hopLift;
        this.body.xRot = -0.10F * hopLift / 3.0F;

        // Gaping toothed vault lid + rapid chomp snap animation
        float chompSnap = Mth.sin(chompNorm * Mth.PI) * alive;
        float baseGape = (0.72F + 0.16F * Mth.sin(age * 0.26F)) * unfoldEase * alive;
        float chompDelta = chompNorm < 0.45F ? (0.45F * chompSnap) : (-0.68F * chompSnap);
        this.lid.xRot = -Math.clamp(baseGape + chompDelta, 0.02F, 1.32F);

        // Lashing 2-segment glowing goo-tongue
        this.tongueBase.z = 2.5F - 3.6F * unfoldEase;
        this.tongueBase.xRot = (0.18F + 0.24F * Mth.sin(age * 0.34F)) * unfoldEase * alive;
        this.tongueBase.yRot = Mth.sin(age * 0.28F) * 0.30F * unfoldEase * alive;
        this.tongueTip.xRot = (0.28F * Mth.cos(age * 0.42F)) * unfoldEase * alive;
        this.tongueTip.yRot = Mth.sin(age * 0.36F - 0.9F) * 0.42F * unfoldEase * alive;

        // Scuttling spider-leg deployment & gait
        float stride = Mth.cos(walkPos * 0.85F) * 0.65F * walkSpeed * unfoldEase * alive;
        float foldZ = (1.0F - unfoldEase) * 1.15F;
        this.legFL.zRot -= foldZ;
        this.legFR.zRot += foldZ;
        this.legBL.zRot -= foldZ;
        this.legBR.zRot += foldZ;

        this.legFL.yRot += stride;
        this.legBR.yRot += stride;
        this.legFR.yRot -= stride;
        this.legBL.yRot -= stride;

        this.legFLLower.zRot += Math.abs(stride) * 0.32F;
        this.legFRLower.zRot -= Math.abs(stride) * 0.32F;
        this.legBLLower.zRot += Math.abs(stride) * 0.32F;
        this.legBRLower.zRot -= Math.abs(stride) * 0.32F;

        // Eased death slump (slams back down to floor with cracked lid)
        if (deathFactor > 0.001F) {
            float ease = deathFactor * deathFactor * (3.0F - 2.0F * deathFactor);
            this.body.y = Mth.lerp(ease, this.body.y, 24.0F);
            this.lid.xRot = Mth.lerp(ease, this.lid.xRot, -0.25F);
            this.legFL.zRot -= 0.75F * ease;
            this.legFR.zRot += 0.75F * ease;
            this.legBL.zRot -= 0.75F * ease;
            this.legBR.zRot += 0.75F * ease;
        }
    }
}
