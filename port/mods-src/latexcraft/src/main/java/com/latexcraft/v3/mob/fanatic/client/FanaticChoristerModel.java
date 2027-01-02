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
 * Articulated MC 26.4 {@link EntityModel} for {@code latexcraft:v3_fanatic_chorister} (128x128 Box
 * UV + emissive lenses/stole-runes/censer-ember overlay).
 *
 * <p>Tall liturgical caster wearing a gothic mitre-hood, sculpted choir respirator mask with
 * glowing magenta-crimson lenses &amp; acoustic grille, wide draped choir sleeves, glowing runic
 * stole &amp; split liturgical robes, and an articulated chained crimson censer in its left hand.
 */
public class FanaticChoristerModel extends EntityModel<FanaticChoristerRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIds.id(ModMobFanaticsV3.V3_FANATIC_CHORISTER), "main");

    public static final Identifier TEXTURE_LOCATION =
            ModIds.id("textures/entity/" + ModMobFanaticsV3.V3_FANATIC_CHORISTER + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            ModIds.id("textures/entity/" + ModMobFanaticsV3.V3_FANATIC_CHORISTER + "_emissive.png");

    private final ModelPart head;
    private final ModelPart body;
    private final ModelPart robeFrontTabard;
    private final ModelPart robeBack;
    private final ModelPart robeLeft;
    private final ModelPart robeRight;
    private final ModelPart rightArm;
    private final ModelPart leftArm;
    private final ModelPart censerChain;
    private final ModelPart censerBell;
    private final ModelPart rightLeg;
    private final ModelPart leftLeg;

    public FanaticChoristerModel(ModelPart root) {
        super(root);
        this.head = root.getChild("head");
        this.body = root.getChild("body");
        this.robeFrontTabard = this.body.getChild("robe_front_tabard");
        this.robeBack = this.body.getChild("robe_back");
        this.robeLeft = this.body.getChild("robe_left");
        this.robeRight = this.body.getChild("robe_right");
        this.rightArm = root.getChild("right_arm");
        this.leftArm = root.getChild("left_arm");
        this.censerChain = this.leftArm.getChild("censer_chain");
        this.censerBell = this.censerChain.getChild("censer_bell");
        this.rightLeg = root.getChild("right_leg");
        this.leftLeg = root.getChild("left_leg");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // HEAD: gothic mitre-hood + cathedral peak + choir respirator mask + glowing lenses & grille
        root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -8.0F, -4.0F, 8.0F, 8.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(34, 0).addBox(-4.2F, -12.5F, -4.0F, 8.0F, 5.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(68, 0).addBox(-2.0F, -15.5F, -2.5F, 4.0F, 4.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(88, 0).addBox(-3.4F, -5.4F, -4.8F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(98, 0).addBox(0.4F, -5.4F, -4.8F, 3.0F, 2.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(88, 5).addBox(-2.0F, -3.4F, -6.0F, 4.0F, 3.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(102, 5).addBox(-1.5F, -1.0F, -5.4F, 3.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -2.0F, 0.0F));

        // BODY: tall robed torso + broad choir mantle + glowing stole + split liturgical robes
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-4.0F, 0.0F, -2.5F, 8.0F, 13.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(28, 18).addBox(-6.0F, -1.2F, -3.8F, 12.0F, 4.0F, 8.0F, CubeDeformation.NONE)
                        .texOffs(70, 18).addBox(-2.5F, 2.5F, -3.1F, 5.0F, 8.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -2.0F, 0.0F));

        body.addOrReplaceChild(
                "robe_front_tabard",
                CubeListBuilder.create()
                        .texOffs(84, 18).addBox(-2.5F, 0.0F, -0.5F, 5.0F, 11.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 12.0F, -2.6F));

        body.addOrReplaceChild(
                "robe_back",
                CubeListBuilder.create()
                        .texOffs(98, 18).addBox(-4.5F, 0.0F, 0.0F, 9.0F, 12.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 12.0F, 2.5F));

        body.addOrReplaceChild(
                "robe_left",
                CubeListBuilder.create()
                        .texOffs(98, 33).addBox(0.0F, 0.0F, -2.5F, 1.0F, 10.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(4.0F, 12.0F, 0.0F));

        body.addOrReplaceChild(
                "robe_right",
                CubeListBuilder.create()
                        .texOffs(112, 33).addBox(-1.0F, 0.0F, -2.5F, 1.0F, 10.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offset(-4.0F, 12.0F, 0.0F));

        // RIGHT ARM: draped invocation sleeve + glowing runic cuff
        root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(-3.0F, -2.0F, -2.0F, 4.0F, 13.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 38).addBox(-3.8F, 5.0F, -2.8F, 5.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(-5.5F, 0.0F, 0.0F));

        // LEFT ARM: draped sleeve + articulated swinging liturgical crimson censer
        PartDefinition leftArm = root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(0, 58).addBox(-1.0F, -2.0F, -2.0F, 4.0F, 13.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(18, 58).addBox(-1.2F, 5.0F, -2.8F, 5.0F, 6.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(5.5F, 0.0F, 0.0F));

        PartDefinition censerChain = leftArm.addOrReplaceChild(
                "censer_chain",
                CubeListBuilder.create()
                        .texOffs(44, 58).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(1.0F, 10.5F, -1.0F));

        censerChain.addOrReplaceChild(
                "censer_bell",
                CubeListBuilder.create()
                        .texOffs(50, 58).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(68, 58).addBox(-1.8F, 2.0F, -1.8F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(86, 58).addBox(-1.0F, 5.0F, -1.0F, 2.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 5.5F, 0.0F));

        // LEGS
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 80).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 13.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(-2.0F, 11.0F, 0.0F));

        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(20, 80).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 13.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(2.0F, 11.0F, 0.0F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(FanaticChoristerRenderState state) {
        this.resetPose();

        float age = safe(state.ageInTicks);
        float walkPos = safe(state.walkAnimationPos);
        float walkSpeed = Math.clamp(safe(state.walkAnimationSpeed), 0.0F, 1.5F);
        float hymn = Math.clamp(safe(state.hymnProgress), 0.0F, 1.0F);
        float orb = Math.clamp(safe(state.orbProgress), 0.0F, 1.0F);
        float swing = Math.clamp(safe(state.censerSwingProgress), 0.0F, 1.0F);

        this.head.yRot = safe(state.yRot) * Mth.DEG_TO_RAD;
        this.head.xRot = safe(state.xRot) * Mth.DEG_TO_RAD;

        float legSwing = Mth.cos(walkPos * 0.6662F) * 0.90F * walkSpeed;
        this.rightLeg.xRot = legSwing;
        this.leftLeg.xRot = -legSwing;

        // Graceful liturgical gliding stride & constant censer pendulum
        float billow = Math.min(1.0F, walkSpeed) * 0.30F;
        this.robeBack.xRot = 0.08F + billow + Mth.sin(age * 0.14F) * 0.04F;
        this.robeFrontTabard.xRot = -0.06F - billow * 0.35F;
        this.robeLeft.zRot = -0.08F - billow * 0.25F;
        this.robeRight.zRot = 0.08F + billow * 0.25F;

        this.rightArm.xRot = -0.30F + Mth.sin(age * 0.09F) * 0.06F;
        this.leftArm.xRot = -0.58F + Mth.cos(age * 0.12F) * 0.10F;
        this.censerChain.xRot = 0.55F + Mth.sin(age * 0.16F) * 0.24F;
        this.censerBell.zRot = Mth.cos(age * 0.16F) * 0.16F;

        // Hymn of the Lattice: eerie hover + arms outstretched + vigorous censer pendulum
        if (hymn > 0.001F) {
            float hover = (2.2F + Mth.sin(age * 0.22F) * 0.65F) * hymn;
            this.head.y -= hover;
            this.body.y -= hover;
            this.rightArm.y -= hover;
            this.leftArm.y -= hover;
            this.rightLeg.y -= hover;
            this.leftLeg.y -= hover;

            float chantSway = Mth.sin(age * 0.28F);
            this.head.xRot = Mth.lerp(hymn, this.head.xRot, -0.26F);
            this.rightArm.xRot = Mth.lerp(hymn, this.rightArm.xRot, -2.35F + chantSway * 0.14F);
            this.rightArm.zRot = 0.38F * hymn;
            this.leftArm.xRot = Mth.lerp(hymn, this.leftArm.xRot, -1.75F - chantSway * 0.22F);
            this.leftArm.zRot = -0.28F * hymn;
            this.censerChain.xRot = 1.25F + chantSway * 0.55F;
            this.robeBack.xRot += 0.28F * hymn;
            this.robeLeft.zRot -= 0.24F * hymn;
            this.robeRight.zRot += 0.24F * hymn;
        }

        // Crimson Goo Orb lob windup
        if (orb > 0.001F) {
            this.rightArm.xRot = Mth.lerp(orb, this.rightArm.xRot, -1.65F);
            this.leftArm.xRot = Mth.lerp(orb, this.leftArm.xRot, -1.15F);
            this.censerChain.xRot += 0.45F * orb;
        }

        // Censer cast release arc
        if (swing > 0.001F) {
            float arc = Mth.sin(swing * Mth.PI);
            this.leftArm.xRot -= 0.65F * arc;
            this.censerChain.xRot += 0.85F * arc;
            this.censerBell.xRot = 0.40F * arc;
        }

        if (state.deathTime > 0.0F) {
            float d = Math.clamp(safe(state.deathTime) / 18.0F, 0.0F, 1.0F);
            this.head.y += d * 5.0F;
            this.body.y += d * 5.0F;
            this.rightArm.y += d * 5.0F;
            this.leftArm.y += d * 5.0F;
            this.body.xRot += d * 0.76F;
        }
    }

    private static float safe(float v) {
        return Float.isFinite(v) ? v : 0.0F;
    }

    public ModelPart getLeftArm() {
        return this.leftArm;
    }

    public ModelPart getCenserChain() {
        return this.censerChain;
    }

    public ModelPart getCenserBell() {
        return this.censerBell;
    }
}
