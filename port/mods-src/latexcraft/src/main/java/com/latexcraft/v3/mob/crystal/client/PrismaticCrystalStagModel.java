package com.latexcraft.v3.mob.crystal.client;

import com.latexcraft.v3.mob.crystal.CrystalMobsV3Ids;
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
 * Articulated MC 26.4 model for {@code latexcraft:v3_prismatic_crystal_stag} (128x128 strict
 * zero-overlap Box-UV, 22 cubes: graceful elongated crystalline quadruped body, faceted dorsal
 * ridge spires, tall upright neck, sculpted stag head &amp; ears, grand multi-tined branching
 * prismatic antlers with floating crystal shards, 4 slender grounded legs, and faceted crystal
 * tail).
 */
public final class PrismaticCrystalStagModel extends EntityModel<PrismaticCrystalStagRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            CrystalMobsV3Ids.id(CrystalMobsV3Ids.PRISMATIC_CRYSTAL_STAG), "main");

    public static final Identifier TEXTURE_LOCATION = CrystalMobsV3Ids.id(
            "textures/entity/v3/" + CrystalMobsV3Ids.PRISMATIC_CRYSTAL_STAG + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION = CrystalMobsV3Ids.id(
            "textures/entity/v3/" + CrystalMobsV3Ids.PRISMATIC_CRYSTAL_STAG + "_emissive.png");

    private final ModelPart body;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart tail;
    private final ModelPart antlerLeftPrism;
    private final ModelPart antlerRightPrism;
    private final ModelPart legFL;
    private final ModelPart legFR;
    private final ModelPart legBL;
    private final ModelPart legBR;

    public PrismaticCrystalStagModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.neck = this.body.getChild("neck");
        this.head = this.neck.getChild("head");
        this.tail = this.body.getChild("tail");
        this.antlerLeftPrism = this.head.getChild("antler_l_main").getChild("antler_l_prism");
        this.antlerRightPrism = this.head.getChild("antler_r_main").getChild("antler_r_prism");
        this.legFL = root.getChild("leg_fl");
        this.legFR = root.getChild("leg_fr");
        this.legBL = root.getChild("leg_bl");
        this.legBR = root.getChild("leg_br");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Sleek elongated body suspended at Y = 10.0 above 12px tall slender legs (grounded Y = 24.0)
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -4.0F, -9.0F, 8.0F, 8.0F, 18.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 10.0F, 0.0F));

        body.addOrReplaceChild(
                "chest_crest",
                CubeListBuilder.create()
                        .texOffs(52, 0).addBox(-4.5F, -3.5F, -10.5F, 9.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        // Faceted dorsal crystal spine ridges
        body.addOrReplaceChild(
                "back_crystal_1",
                CubeListBuilder.create()
                        .texOffs(52, 11).addBox(-1.5F, -7.0F, -4.0F, 3.0F, 4.0F, 5.0F, CubeDeformation.NONE),
                PartPose.rotation(-0.12F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "back_crystal_2",
                CubeListBuilder.create()
                        .texOffs(68, 11).addBox(-1.0F, -7.0F, 2.0F, 2.0F, 4.0F, 4.0F, CubeDeformation.NONE),
                PartPose.rotation(-0.18F, 0.0F, 0.0F));

        body.addOrReplaceChild(
                "tail",
                CubeListBuilder.create()
                        .texOffs(80, 0).addBox(-1.5F, -2.0F, 0.0F, 3.0F, 3.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -2.0F, 9.0F, -0.35F, 0.0F, 0.0F));

        // Tall graceful neck rising upright from chest
        PartDefinition neck = body.addOrReplaceChild(
                "neck",
                CubeListBuilder.create()
                        .texOffs(0, 26).addBox(-2.5F, -11.0F, -2.5F, 5.0F, 12.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -2.5F, -8.5F, 0.24F, 0.0F, 0.0F));

        // Sculpted cervine head, tapered snout & alert crystal ears
        PartDefinition head = neck.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(20, 26).addBox(-3.0F, -4.0F, -5.0F, 6.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -10.5F, -0.5F, -0.18F, 0.0F, 0.0F));

        head.addOrReplaceChild(
                "snout",
                CubeListBuilder.create()
                        .texOffs(46, 26).addBox(-2.0F, -2.0F, -9.0F, 4.0F, 3.0F, 4.0F, CubeDeformation.NONE),
                PartPose.ZERO);

        head.addOrReplaceChild(
                "ear_left",
                CubeListBuilder.create()
                        .texOffs(62, 26).addBox(2.5F, -5.5F, 0.5F, 3.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.rotation(0.0F, -0.25F, -0.35F));

        head.addOrReplaceChild(
                "ear_right",
                CubeListBuilder.create()
                        .texOffs(72, 26).addBox(-5.5F, -5.5F, 0.5F, 3.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.rotation(0.0F, 0.25F, 0.35F));

        // Left Grand Branching Prismatic Antler + Floating Crystal Shard
        PartDefinition antlerL = head.addOrReplaceChild(
                "antler_l_main",
                CubeListBuilder.create()
                        .texOffs(0, 44).addBox(-1.0F, -10.0F, -1.0F, 2.0F, 10.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.0F, -3.8F, -0.6F, -0.26F, 0.14F, 0.42F));

        antlerL.addOrReplaceChild(
                "antler_l_brow",
                CubeListBuilder.create()
                        .texOffs(8, 44).addBox(-1.0F, -6.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.4F, -4.5F, -0.5F, 0.72F, 0.12F, 0.22F));

        antlerL.addOrReplaceChild(
                "antler_l_crown",
                CubeListBuilder.create()
                        .texOffs(16, 44).addBox(-1.0F, -7.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.6F, -9.0F, 0.2F, 0.18F, -0.15F, 0.32F));

        antlerL.addOrReplaceChild(
                "antler_l_prism",
                CubeListBuilder.create()
                        .texOffs(24, 44).addBox(-1.5F, -4.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, -11.5F, -0.8F, 0.0F, 0.65F, -0.25F));

        // Right Grand Branching Prismatic Antler + Floating Crystal Shard
        PartDefinition antlerR = head.addOrReplaceChild(
                "antler_r_main",
                CubeListBuilder.create()
                        .texOffs(36, 44).addBox(-1.0F, -10.0F, -1.0F, 2.0F, 10.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.0F, -3.8F, -0.6F, -0.26F, -0.14F, -0.42F));

        antlerR.addOrReplaceChild(
                "antler_r_brow",
                CubeListBuilder.create()
                        .texOffs(44, 44).addBox(-1.0F, -6.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.4F, -4.5F, -0.5F, 0.72F, -0.12F, -0.22F));

        antlerR.addOrReplaceChild(
                "antler_r_crown",
                CubeListBuilder.create()
                        .texOffs(52, 44).addBox(-1.0F, -7.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-0.6F, -9.0F, 0.2F, 0.18F, 0.15F, -0.32F));

        antlerR.addOrReplaceChild(
                "antler_r_prism",
                CubeListBuilder.create()
                        .texOffs(60, 44).addBox(-1.5F, -4.0F, -1.5F, 3.0F, 4.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, -11.5F, -0.8F, 0.0F, -0.65F, 0.25F));

        // 4 Tall Slender Grounded Legs (Y = 12 + 12 = 24.0)
        root.addOrReplaceChild(
                "leg_fl",
                CubeListBuilder.create()
                        .texOffs(0, 58).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 12.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(2.6F, 12.0F, -6.5F));

        root.addOrReplaceChild(
                "leg_fr",
                CubeListBuilder.create()
                        .texOffs(12, 58).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 12.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-2.6F, 12.0F, -6.5F));

        root.addOrReplaceChild(
                "leg_bl",
                CubeListBuilder.create()
                        .texOffs(24, 58).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 12.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(2.6F, 12.0F, 6.5F));

        root.addOrReplaceChild(
                "leg_br",
                CubeListBuilder.create()
                        .texOffs(36, 58).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 12.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(-2.6F, 12.0F, 6.5F));

        return LayerDefinition.create(mesh, 128, 128);
    }

    @Override
    public void setupAnim(PrismaticCrystalStagRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkAmt = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? state.yRot * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? state.xRot * Mth.DEG_TO_RAD : 0.0F;

        this.head.yRot = Math.clamp(headYaw, -0.75F, 0.75F);
        this.head.xRot += Math.clamp(headPitch, -0.40F, 0.45F);

        // Graceful bounding quadrupedal gait
        float stride = Mth.cos(walkPos * 0.72F) * 0.68F * walkAmt;
        this.legFL.xRot = stride;
        this.legBR.xRot = stride;
        this.legFR.xRot = -stride;
        this.legBL.xRot = -stride;

        this.body.y += Mth.sin(walkPos * 1.44F) * 0.42F * walkAmt;
        this.tail.yRot = Mth.sin(age * 0.16F) * 0.18F;

        // Floating prismatic shards gently orbit-bob around the crown antlers
        float prismSpeed = state.antlerResonating ? 0.24F : 0.11F;
        float prismBob = Mth.sin(age * prismSpeed) * (state.antlerResonating ? 1.15F : 0.50F);
        this.antlerLeftPrism.y += prismBob;
        this.antlerRightPrism.y -= prismBob;
        this.antlerLeftPrism.yRot += age * (state.antlerResonating ? 0.08F : 0.03F);
        this.antlerRightPrism.yRot -= age * (state.antlerResonating ? 0.08F : 0.03F);

        if (state.charging) {
            // Lower majestic antlers forward into a charging gore stance
            this.neck.xRot += 0.48F;
            this.head.xRot += 0.36F;
        } else if (state.antlerResonating) {
            // Lift head serenely while antlers chime
            this.neck.xRot -= 0.14F;
        }
    }
}
