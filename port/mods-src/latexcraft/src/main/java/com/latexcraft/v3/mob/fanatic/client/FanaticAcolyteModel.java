package com.latexcraft.v3.mob.fanatic.client;

import com.latexcraft.ModIds;
import com.latexcraft.v3.mob.fanatic.ModMobFanaticsV3;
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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_fanatic_acolyte} (128x128 Box
 * UV + emissive gas-mask/blade overlay).
 *
 * <p>Features a pointed glossy obsidian latex ritual hood with forward cowl brim, sculpted
 * dual-canister gas-mask with glowing crimson-violet lenses, breathing hose, strapped harness
 * chest sigil, split pleated latex habit skirt, right-arm curved latex ritual blade, left-arm
 * parry-fin gauntlet, and buckled thigh boots.
 */
public class FanaticAcolyteModel extends EntityModel<FanaticAcolyteRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIds.id(ModMobFanaticsV3.V3_FANATIC_ACOLYTE), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIds.id("textures/entity/" + ModMobFanaticsV3.V3_FANATIC_ACOLYTE + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            ModIds.id("textures/entity/" + ModMobFanaticsV3.V3_FANATIC_ACOLYTE + "_emissive.png");

    private final ModelPart head;
    private final ModelPart body;
    private final ModelPart skirtBack;
    private final ModelPart skirtLeft;
    private final ModelPart skirtRight;
    private final ModelPart rightArm;
    private final ModelPart ritualBlade;
    private final ModelPart leftArm;
    private final ModelPart rightLeg;
    private final ModelPart leftLeg;

    public FanaticAcolyteModel(ModelPart root) {
        super(root);
        this.head = root.getChild("head");
        this.body = root.getChild("body");
        this.skirtBack = this.body.getChild("skirt_back");
        this.skirtLeft = this.body.getChild("skirt_left");
        this.skirtRight = this.body.getChild("skirt_right");
        this.rightArm = root.getChild("right_arm");
        this.ritualBlade = this.rightArm.getChild("ritual_blade");
        this.leftArm = root.getChild("left_arm");
        this.rightLeg = root.getChild("right_leg");
        this.leftLeg = root.getChild("left_leg");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // HEAD: pointed ritual hood + brim + sculpted dual-canister gas-mask + glowing ocular lenses
        root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -8.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-4.5F, -10.2F, -4.2F, 9.0F, 3.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(68, 0).addBox(-2.5F, -11.5F, 3.5F, 5.0F, 5.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(88, 0).addBox(-4.5F, -8.5F, -5.5F, 9.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(88, 5).addBox(-3.5F, -5.6F, -4.9F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(98, 5).addBox(0.5F, -5.6F, -4.9F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(88, 10).addBox(-2.0F, -3.5F, -6.4F, 4.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(104, 10).addBox(2.0F, -2.8F, -6.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(115, 10).addBox(-4.0F, -2.8F, -6.0F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(68, 11).addBox(-1.0F, -0.8F, -5.2F, 2.0F, 3.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        // BODY: glossy catsuit torso + crimson-trimmed mantle + glowing chest sigil + belted habit skirt
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-4.0F, 0.0F, -2.0F, 8.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(26, 18).addBox(-5.0F, -1.2F, -3.4F, 10.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(62, 18).addBox(-3.0F, 2.2F, -2.6F, 6.0F, 5.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(62, 25).addBox(-4.5F, 9.5F, -2.5F, 9.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "skirt_back",
                CubeListBuilder.create()
                        .texOffs(92, 18).addBox(-4.0F, 0.0F, 0.0F, 8.0F, 9.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 11.0F, 2.0F));

        body.addOrReplaceChild(
                "skirt_left",
                CubeListBuilder.create()
                        .texOffs(92, 30).addBox(0.0F, 0.0F, -2.5F, 1.0F, 8.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(4.0F, 11.0F, 0.0F));

        body.addOrReplaceChild(
                "skirt_right",
                CubeListBuilder.create()
                        .texOffs(106, 30).addBox(-1.0F, 0.0F, -2.5F, 1.0F, 8.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(-4.0F, 11.0F, 0.0F));

        // RIGHT ARM: glossy sleeve + spaulder + gauntlet + curved latex ritual blade
        PartDefinition rightArm = root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 36).addBox(-3.0F, -2.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 36).addBox(-4.2F, -2.8F, -2.8F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(42, 36).addBox(-3.2F, 5.0F, -2.2F, 4.0F, 5.0F, 4.0F, new CubeDeformation(0.25F)),
                PartPose.offset(-5.0F, 2.0F, 0.0F));

        rightArm.addOrReplaceChild(
                "ritual_blade",
                CubeListBuilder.create()
                        .texOffs(60, 36).addBox(-0.8F, -1.5F, -1.5F, 2.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(72, 36).addBox(-1.5F, -2.2F, -3.2F, 3.0F, 4.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(0, 56).addBox(-0.5F, -1.8F, -12.5F, 1.0F, 3.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(24, 56).addBox(-0.5F, -1.2F, -16.0F, 1.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-1.0F, 9.5F, -1.5F));

        // LEFT ARM: glossy sleeve + spaulder + forearm parry-fin gauntlet
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(0, 72).addBox(-1.0F, -2.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 72).addBox(-0.8F, -2.8F, -2.8F, 5.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(42, 72).addBox(-1.0F, 5.0F, -2.2F, 4.0F, 5.0F, 4.0F, new CubeDeformation(0.25F))
                        .texOffs(60, 72).addBox(2.8F, 4.0F, -1.5F, 1.0F, 6.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(5.0F, 2.0F, 0.0F));

        // LEGS & BUCKLED THIGH BOOTS
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 92).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 92).addBox(-2.0F, 5.0F, -2.0F, 4.0F, 7.0F, 4.0F, new CubeDeformation(0.30F)),
                PartPose.offset(-2.0F, 12.0F, 0.0F));

        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(38, 92).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(56, 92).addBox(-2.0F, 5.0F, -2.0F, 4.0F, 7.0F, 4.0F, new CubeDeformation(0.30F)),
                PartPose.offset(2.0F, 12.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(FanaticAcolyteRenderState state) {
        this.resetPose();

        float age = safe(state.ageInTicks);
        float walkPos = safe(state.walkAnimationPos);
        float walkSpeed = Math.clamp(safe(state.walkAnimationSpeed), 0.0F, 1.5F);
        float attack = Math.clamp(safe(state.attackProgress), 0.0F, 1.0F);
        float ambush = Math.clamp(safe(state.ambushProgress), 0.0F, 1.0F);
        float lunge = Math.clamp(safe(state.lungeProgress), 0.0F, 1.0F);

        this.head.yRot = safe(state.yRot) * Mth.DEG_TO_RAD;
        this.head.xRot = safe(state.xRot) * Mth.DEG_TO_RAD;

        float legSwing = Mth.cos(walkPos * 0.6662F) * 1.15F * walkSpeed;
        this.rightLeg.xRot = legSwing;
        this.leftLeg.xRot = -legSwing;

        float breath = Mth.sin(age * 0.10F);
        this.rightArm.xRot = Mth.cos(walkPos * 0.6662F + Mth.PI) * 0.65F * walkSpeed - 0.25F;
        this.leftArm.xRot = Mth.cos(walkPos * 0.6662F) * 0.65F * walkSpeed - 0.18F;
        this.rightArm.zRot = 0.08F + breath * 0.03F;
        this.leftArm.zRot = -0.10F - breath * 0.03F;

        float billow = Math.min(1.0F, walkSpeed) * 0.36F;
        this.skirtBack.xRot = 0.12F + billow + Math.abs(legSwing) * 0.18F;
        this.skirtLeft.zRot = -0.08F - billow * 0.28F;
        this.skirtRight.zRot = 0.08F + billow * 0.28F;

        // Crouched stealth-ambush coil
        if (ambush > 0.001F) {
            float drop = 2.6F * ambush;
            this.head.y += drop;
            this.body.y += drop;
            this.rightArm.y += drop;
            this.leftArm.y += drop;
            this.body.xRot += 0.38F * ambush;
            this.head.xRot -= 0.15F * ambush;
            this.rightArm.xRot = Mth.lerp(ambush, this.rightArm.xRot, -0.95F);
            this.rightArm.yRot = -0.35F * ambush;
            this.leftArm.xRot = Mth.lerp(ambush, this.leftArm.xRot, -0.80F);
            this.leftArm.yRot = 0.35F * ambush;
            this.ritualBlade.xRot = -0.25F * ambush;
        }

        // Flanking ambush rush lean
        if (lunge > 0.001F) {
            this.body.xRot += 0.26F * lunge;
            this.rightArm.xRot = Mth.lerp(lunge, this.rightArm.xRot, -1.35F);
            this.leftArm.xRot = Mth.lerp(lunge, this.leftArm.xRot, 0.45F);
            this.skirtBack.xRot += 0.42F * lunge;
        }

        // Overhead ritual-blade slash
        if (attack > 0.001F) {
            float slash = Mth.sin(attack * Mth.PI);
            this.body.yRot = Mth.sin(attack * Mth.TWO_PI) * 0.26F;
            this.rightArm.xRot = -1.95F * slash + 0.35F * (1.0F - slash);
            this.rightArm.yRot = -0.45F * slash;
            this.ritualBlade.xRot = 0.42F * slash;
            this.leftArm.xRot = -0.55F * slash;
        }

        if (state.deathTime > 0.0F) {
            float d = Math.clamp(safe(state.deathTime) / 16.0F, 0.0F, 1.0F);
            this.head.y += d * 4.5F;
            this.body.y += d * 4.5F;
            this.rightArm.y += d * 4.5F;
            this.leftArm.y += d * 4.5F;
            this.body.xRot += d * 0.78F;
        }
    }

    private static float safe(float v) {
        return Float.isFinite(v) ? v : 0.0F;
    }

    public ModelPart getHead() {
        return this.head;
    }

    public ModelPart getBody() {
        return this.body;
    }

    public ModelPart getRightArm() {
        return this.rightArm;
    }

    public ModelPart getRitualBlade() {
        return this.ritualBlade;
    }

    public ModelPart getLeftArm() {
        return this.leftArm;
    }
}
