package com.latexcraft.v2.mob.v7.depth.client;

import com.latexcraft.v2.mob.v7.depth.BioluminescentCaveAxolotlEntity;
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
 * MC 26.4 articulated glowing salamander {@link EntityModel} for
 * {@code latexcraft:bioluminescent_cave_axolotl} (64x64 non-overlapping Box UV, 0 allocs).
 */
public class BioluminescentCaveAxolotlModel extends EntityModel<BioluminescentCaveAxolotlRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", BioluminescentCaveAxolotlEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart head;
    private final ModelPart gillR1, gillR2, gillR3;
    private final ModelPart gillL1, gillL2, gillL3;
    private final ModelPart legFR, legFL, legBR, legBL;
    private final ModelPart tail1, tail2;

    public BioluminescentCaveAxolotlModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.head = this.body.getChild("head");
        this.gillR1 = this.head.getChild("gill_r1");
        this.gillR2 = this.head.getChild("gill_r2");
        this.gillR3 = this.head.getChild("gill_r3");
        this.gillL1 = this.head.getChild("gill_l1");
        this.gillL2 = this.head.getChild("gill_l2");
        this.gillL3 = this.head.getChild("gill_l3");
        this.legFR = this.body.getChild("leg_fr");
        this.legFL = this.body.getChild("leg_fl");
        this.legBR = this.body.getChild("leg_br");
        this.legBL = this.body.getChild("leg_bl");
        this.tail1 = this.body.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Sleek pearlescent salamander torso + bioluminescent dorsal fin crest
        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.0F, -4.5F, 6.0F, 4.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(32, 0).addBox(-0.5F, -4.1F, -4.0F, 1.0F, 2.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 20.0F, 0.0F));

        // Cute wide salamander head
        PartDefinition head = body.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 15).addBox(-4.0F, -2.5F, -6.0F, 8.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.3F, -4.6F));

        // 6 Feathery bioluminescent rose-magenta external axolotl gill fronds
        head.addOrReplaceChild("gill_r1",
                CubeListBuilder.create().texOffs(30, 15).addBox(-3.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.1F, -1.6F, -1.2F, 0.0F, 0.25F, 0.38F));
        head.addOrReplaceChild("gill_r2",
                CubeListBuilder.create().texOffs(39, 15).addBox(-3.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.1F, -0.2F, -1.0F, 0.0F, 0.28F, 0.02F));
        head.addOrReplaceChild("gill_r3",
                CubeListBuilder.create().texOffs(48, 15).addBox(-3.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.1F, 1.2F, -1.2F, 0.0F, 0.25F, -0.34F));

        head.addOrReplaceChild("gill_l1",
                CubeListBuilder.create().texOffs(30, 19).addBox(0.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.1F, -1.6F, -1.2F, 0.0F, -0.25F, -0.38F));
        head.addOrReplaceChild("gill_l2",
                CubeListBuilder.create().texOffs(39, 19).addBox(0.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.1F, -0.2F, -1.0F, 0.0F, -0.28F, -0.02F));
        head.addOrReplaceChild("gill_l3",
                CubeListBuilder.create().texOffs(48, 19).addBox(0.0F, -0.5F, -0.5F, 3.0F, 1.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.1F, 1.2F, -1.2F, 0.0F, -0.25F, 0.34F));

        // 4 Webbed paddling salamander legs
        body.addOrReplaceChild("leg_fr",
                CubeListBuilder.create().texOffs(0, 28).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.2F, 1.2F, -2.6F, 0.0F, 0.0F, 0.45F));
        body.addOrReplaceChild("leg_fl",
                CubeListBuilder.create().texOffs(10, 28).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.2F, 1.2F, -2.6F, 0.0F, 0.0F, -0.45F));
        body.addOrReplaceChild("leg_br",
                CubeListBuilder.create().texOffs(20, 28).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.2F, 1.2F, 2.8F, 0.0F, 0.0F, 0.45F));
        body.addOrReplaceChild("leg_bl",
                CubeListBuilder.create().texOffs(30, 28).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 4.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.2F, 1.2F, 2.8F, 0.0F, 0.0F, -0.45F));

        // 2-segment glowing finned salamander tail
        PartDefinition tail1 = body.addOrReplaceChild("tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 36).addBox(-1.5F, -1.5F, 0.0F, 3.0F, 3.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(20, 36).addBox(-0.5F, -2.5F, 0.2F, 1.0F, 5.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 4.6F));

        tail1.addOrReplaceChild("tail_2",
                CubeListBuilder.create()
                        .texOffs(36, 36).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE)
                        .texOffs(0, 48).addBox(-0.5F, -2.0F, 0.5F, 1.0F, 4.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.1F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(BioluminescentCaveAxolotlRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD : 0.0F;

        float wiggleRate = 0.28F + speed * 0.22F + (state.happyGlowing ? 0.12F : 0.0F);
        this.body.y += state.inLiquid ? Mth.sin(age * 0.18F) * 0.55F : 0.0F;
        this.head.yRot += headYaw * 0.72F;
        this.head.xRot += headPitch * 0.65F;

        // Fluttering feathery gill fronds
        float gillWave = Mth.sin(age * 0.30F) * (state.happyGlowing ? 0.26F : 0.14F);
        this.gillR1.yRot += gillWave;
        this.gillR2.yRot += gillWave * 0.9F;
        this.gillR3.yRot += gillWave * 0.8F;
        this.gillL1.yRot -= gillWave;
        this.gillL2.yRot -= gillWave * 0.9F;
        this.gillL3.yRot -= gillWave * 0.8F;

        // Paddling webbed legs (tucked slightly back while swimming)
        float legSweep = Mth.sin(age * wiggleRate) * (0.28F + speed * 0.20F);
        float swimTuck = state.inLiquid ? 0.65F : 0.0F;
        this.legFR.xRot += swimTuck + legSweep;
        this.legBL.xRot += swimTuck + legSweep;
        this.legFL.xRot += swimTuck - legSweep;
        this.legBR.xRot += swimTuck - legSweep;

        // Fluid 2-segment salamander tail swish
        float tailAmp = (state.inLiquid ? 0.30F : 0.18F) + speed * 0.14F;
        this.tail1.yRot += Mth.sin(age * wiggleRate) * tailAmp;
        this.tail2.yRot += Mth.sin(age * wiggleRate - 0.85F) * tailAmp * 1.30F;
    }
}
