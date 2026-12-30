package com.latexcraft.v2.mob.v6.pack.client;

import com.latexcraft.v2.mob.v6.pack.CrystalMantisStalkerEntity;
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
 * MC 26.4 articulated crystalline praying-mantis {@link EntityModel} for
 * {@code latexcraft:crystal_mantis_stalker} (64x64 non-overlapping Box UV, 22 cubes,
 * zero Z-fighting, zero per-frame allocations).
 *
 * <p>Features an armored amethyst-obsidian abdomen with buzzing crystal wing-cases, tall slender
 * upright prothorax, swiveling triangular compound-eye head with twin antennae, 4 articulated
 * 2-segment stalker legs, and twin massive 2-segment crystalline scythe forelimbs.
 */
public class CrystalMantisStalkerModel extends EntityModel<CrystalMantisStalkerRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CrystalMantisStalkerEntity.ENTITY_ID), "main");

    private final ModelPart abdomenHub;
    private final ModelPart wingRight;
    private final ModelPart wingLeft;
    private final ModelPart thorax;
    private final ModelPart head;
    private final ModelPart antennaRight;
    private final ModelPart antennaLeft;
    private final ModelPart armRight;
    private final ModelPart scytheRight;
    private final ModelPart armLeft;
    private final ModelPart scytheLeft;
    private final ModelPart legR1;
    private final ModelPart legR1Shin;
    private final ModelPart legR2;
    private final ModelPart legR2Shin;
    private final ModelPart legL1;
    private final ModelPart legL1Shin;
    private final ModelPart legL2;
    private final ModelPart legL2Shin;

    public CrystalMantisStalkerModel(ModelPart root) {
        super(root);
        this.abdomenHub = root.getChild("abdomen_hub");
        this.wingRight = this.abdomenHub.getChild("wing_right");
        this.wingLeft = this.abdomenHub.getChild("wing_left");
        this.thorax = this.abdomenHub.getChild("thorax");
        this.head = this.thorax.getChild("head");
        this.antennaRight = this.head.getChild("antenna_right");
        this.antennaLeft = this.head.getChild("antenna_left");
        this.armRight = this.thorax.getChild("arm_right");
        this.scytheRight = this.armRight.getChild("scythe_right");
        this.armLeft = this.thorax.getChild("arm_left");
        this.scytheLeft = this.armLeft.getChild("scythe_left");

        this.legR1 = this.abdomenHub.getChild("leg_r1");
        this.legR1Shin = this.legR1.getChild("leg_r1_shin");
        this.legR2 = this.abdomenHub.getChild("leg_r2");
        this.legR2Shin = this.legR2.getChild("leg_r2_shin");
        this.legL1 = this.abdomenHub.getChild("leg_l1");
        this.legL1Shin = this.legL1.getChild("leg_l1_shin");
        this.legL2 = this.abdomenHub.getChild("leg_l2");
        this.legL2Shin = this.legL2.getChild("leg_l2_shin");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Armored amethyst-obsidian abdomen hub elevated at Y=14.5 so 2-segment legs ground cleanly at Y=24
        PartDefinition abdomenHub = root.addOrReplaceChild("abdomen_hub",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-3.0F, -2.5F, 0.0F, 6.0F, 5.0F, 9.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 14.5F, 2.0F));

        // Twin folded crystalline wing-cases
        abdomenHub.addOrReplaceChild("wing_right",
                CubeListBuilder.create()
                        .texOffs(30, 0).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.6F, -2.6F, 0.4F, 0.14F, -0.10F, -0.12F));

        abdomenHub.addOrReplaceChild("wing_left",
                CubeListBuilder.create()
                        .texOffs(30, 9).addBox(-1.0F, -0.5F, 0.0F, 2.0F, 1.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.6F, -2.6F, 0.4F, 0.14F, 0.10F, 0.12F));

        // Tall upright predatory mantis prothorax + dorsal crystal ridge
        PartDefinition thorax = abdomenHub.addOrReplaceChild("thorax",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-2.0F, -11.0F, -2.0F, 4.0F, 11.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(16, 14).addBox(-1.0F, -9.5F, 2.1F, 2.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.6F, -0.2F, 0.34F, 0.0F, 0.0F));

        // Wide triangular mantis head + protruding compound eye pods + twin antennae
        PartDefinition head = thorax.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(-3.0F, -3.0F, -3.0F, 6.0F, 3.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(18, 30).addBox(-4.1F, -3.2F, -2.8F, 1.0F, 2.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(24, 30).addBox(3.1F, -3.2F, -2.8F, 1.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -11.2F, -0.2F, -0.30F, 0.0F, 0.0F));

        head.addOrReplaceChild("antenna_right",
                CubeListBuilder.create()
                        .texOffs(50, 0).addBox(-0.5F, -5.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-1.4F, -3.1F, -2.5F, -0.45F, 0.25F, -0.20F));

        head.addOrReplaceChild("antenna_left",
                CubeListBuilder.create()
                        .texOffs(54, 0).addBox(-0.5F, -5.0F, -0.5F, 1.0F, 5.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(1.4F, -3.1F, -2.5F, -0.45F, -0.25F, 0.20F));

        // Twin massive 2-segment crystalline scythe forelimbs
        PartDefinition armRight = thorax.addOrReplaceChild("arm_right",
                CubeListBuilder.create()
                        .texOffs(0, 38).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.2F, -9.2F, -1.2F, -0.68F, 0.16F, 0.18F));

        armRight.addOrReplaceChild("scythe_right",
                CubeListBuilder.create()
                        .texOffs(8, 38).addBox(-0.5F, 0.0F, -2.5F, 1.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.1F, 0.0F, -1.05F, 0.0F, 0.0F));

        PartDefinition armLeft = thorax.addOrReplaceChild("arm_left",
                CubeListBuilder.create()
                        .texOffs(16, 38).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.2F, -9.2F, -1.2F, -0.68F, -0.16F, -0.18F));

        armLeft.addOrReplaceChild("scythe_left",
                CubeListBuilder.create()
                        .texOffs(24, 38).addBox(-0.5F, 0.0F, -2.5F, 1.0F, 10.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.1F, 0.0F, -1.05F, 0.0F, 0.0F));

        // 4 articulated 2-segment stalker walking legs
        addStalkerLeg(abdomenHub, "leg_r1", -3.15F, 1.2F, 1.5F, 30, -0.26F, 0.72F, -0.52F);
        addStalkerLeg(abdomenHub, "leg_r2", -3.15F, 1.2F, 5.5F, 34, 0.28F, 0.72F, -0.52F);
        addStalkerLeg(abdomenHub, "leg_l1",  3.15F, 1.2F, 1.5F, 38, -0.26F, -0.72F, 0.52F);
        addStalkerLeg(abdomenHub, "leg_l2",  3.15F, 1.2F, 5.5F, 42, 0.28F, -0.72F, 0.52F);

        return LayerDefinition.create(mesh, 64, 64);
    }

    private static void addStalkerLeg(
            PartDefinition parent,
            String name,
            float x,
            float y,
            float z,
            int u,
            float xRot,
            float femurZRot,
            float shinZRot
    ) {
        PartDefinition femur = parent.addOrReplaceChild(name,
                CubeListBuilder.create()
                        .texOffs(u, 20).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 7.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(x, y, z, xRot, 0.0F, femurZRot));

        femur.addOrReplaceChild(name + "_shin",
                CubeListBuilder.create()
                        .texOffs(u, 29).addBox(-0.5F, 0.0F, -0.5F, 1.0F, 6.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 7.1F, 0.0F, 0.0F, 0.0F, shinZRot));
    }

    @Override
    public void setupAnim(CrystalMantisStalkerRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.5F) : 0.0F;
        float leap = Float.isFinite(state.leapCharge) ? Math.clamp(state.leapCharge, 0.0F, 1.0F) : 0.0F;
        float slash = Float.isFinite(state.slashProgress) ? Math.clamp(state.slashProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -60.0F, 60.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -40.0F, 40.0F) * Mth.DEG_TO_RAD : 0.0F;

        float slashArc = Mth.sin(slash * Mth.PI);

        // Coiled predator crouch during leap charge
        this.abdomenHub.y += leap * 2.1F;
        this.abdomenHub.xRot += -leap * 0.20F + Mth.sin(age * 0.14F) * 0.03F;

        // Crystalline wing-case threat buzz when charging leap or cleaving
        float wingBuzz = (leap * 0.45F + slashArc * 0.30F) + Mth.sin(age * 1.10F) * leap * 0.18F;
        this.wingRight.xRot += wingBuzz;
        this.wingRight.yRot -= leap * 0.28F;
        this.wingLeft.xRot += wingBuzz;
        this.wingLeft.yRot += leap * 0.28F;

        // Tall upright prothorax sways & snaps forward on cleave
        this.thorax.xRot += -leap * 0.26F + slashArc * 0.36F + Mth.sin(age * 0.14F) * 0.04F;

        // Razor-sharp mantis head tracking + twitching antennae
        this.head.yRot += headYaw * 0.85F;
        this.head.xRot += headPitch * 0.70F + leap * 0.22F;
        float antFlick = Mth.sin(age * 0.28F) * 0.16F;
        this.antennaRight.xRot += antFlick;
        this.antennaLeft.xRot -= antFlick;

        // Twin 2-segment crystalline scythe forelimbs: rear wide on leapCharge, razor cleave on slash
        float armLift = -leap * 0.92F + slashArc * 1.25F + Mth.sin(age * 0.16F) * 0.06F;
        float armSpread = leap * 0.34F - slashArc * 0.42F;
        float bladeUnfold = leap * 0.58F - slashArc * 0.48F;

        this.armRight.xRot += armLift;
        this.armRight.yRot -= armSpread;
        this.scytheRight.xRot += bladeUnfold;

        this.armLeft.xRot += armLift;
        this.armLeft.yRot += armSpread;
        this.scytheLeft.xRot += bladeUnfold;

        // Crisp alternating 2-segment quadruped mantis stride
        float strideA = Mth.sin(walkPos * 0.85F) * walkSpeed * 0.58F;
        float strideB = Mth.sin(walkPos * 0.85F + Mth.PI) * walkSpeed * 0.58F;
        float kneeA = Math.max(0.0F, Mth.cos(walkPos * 0.85F)) * walkSpeed * 0.32F;
        float kneeB = Math.max(0.0F, Mth.cos(walkPos * 0.85F + Mth.PI)) * walkSpeed * 0.32F;

        this.legR1.xRot += strideA;
        this.legR1Shin.xRot -= kneeA;
        this.legL2.xRot += strideA;
        this.legL2Shin.xRot -= kneeA;

        this.legL1.xRot += strideB;
        this.legL1Shin.xRot -= kneeB;
        this.legR2.xRot += strideB;
        this.legR2Shin.xRot -= kneeB;
    }
}
