package com.latexcraft.v2.mob.v7.depth.client;

import com.latexcraft.v2.mob.v7.depth.CavernObsidianBeetleTitanEntity;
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
 * MC 26.4 articulated armored rose-quartz rhinoceros beetle {@link EntityModel} for
 * {@code latexcraft:cavern_obsidian_beetle_titan} (128x128 non-overlapping Box UV, 0 allocs).
 */
public class CavernObsidianBeetleTitanModel extends EntityModel<CavernObsidianBeetleTitanRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", CavernObsidianBeetleTitanEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart thorax;
    private final ModelPart head;
    private final ModelPart legR1, legR2, legR3;
    private final ModelPart legL1, legL2, legL3;

    public CavernObsidianBeetleTitanModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.thorax = this.body.getChild("thorax");
        this.head = this.thorax.getChild("head");
        this.legR1 = this.body.getChild("leg_r1");
        this.legR2 = this.body.getChild("leg_r2");
        this.legR3 = this.body.getChild("leg_r3");
        this.legL1 = this.body.getChild("leg_l1");
        this.legL2 = this.body.getChild("leg_l2");
        this.legL3 = this.body.getChild("leg_l3");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Heavy domed obsidian elytra carapace + upper dome
        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, -9.0F, -8.0F, 14.0F, 9.0F, 16.0F, CubeDeformation.NONE)
                        .texOffs(62, 0).addBox(-5.0F, -12.1F, -6.0F, 10.0F, 3.0F, 12.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 17.5F, 2.0F));

        // Sculpted glowing rose-quartz dorsal crystal plates crowning the carapace
        body.addOrReplaceChild("crystal_ridge_c",
                CubeListBuilder.create()
                        .texOffs(62, 17).addBox(-2.0F, -6.0F, -2.0F, 4.0F, 6.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -12.2F, 0.5F, -0.22F, 0.785F, 0.0F));

        body.addOrReplaceChild("crystal_ridge_r",
                CubeListBuilder.create()
                        .texOffs(80, 17).addBox(-1.5F, -5.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.2F, -11.2F, 2.0F, -0.18F, 0.35F, -0.32F));

        body.addOrReplaceChild("crystal_ridge_l",
                CubeListBuilder.create()
                        .texOffs(94, 17).addBox(-1.5F, -5.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.2F, -11.2F, 2.0F, -0.18F, -0.35F, 0.32F));

        // Armored pronotum thorax shield
        PartDefinition thorax = body.addOrReplaceChild("thorax",
                CubeListBuilder.create()
                        .texOffs(0, 28).addBox(-5.5F, -7.0F, -7.0F, 11.0F, 7.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -8.1F));

        // Head capsule + sweeping curved rose-quartz rhinoceros horn + twin mandibles
        thorax.addOrReplaceChild("head",
                CubeListBuilder.create()
                        .texOffs(38, 28).addBox(-4.0F, -6.0F, -6.0F, 8.0F, 6.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(68, 28).addBox(-1.5F, -3.5F, -13.1F, 3.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(90, 28).addBox(-1.0F, -9.6F, -14.2F, 2.0F, 6.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(102, 28).addBox(-4.2F, -2.0F, -10.1F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(115, 28).addBox(2.2F, -2.0F, -10.1F, 2.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.5F, -7.1F));

        // 6 Articulated armored beetle legs (tripod gait)
        addLeg(body, "leg_r1", -7.2F, -2.0F, -6.0F, 0, 46, 14, 46, -1.0F);
        addLeg(body, "leg_r2", -7.2F, -2.0F, 0.0F, 24, 46, 38, 46, -1.0F);
        addLeg(body, "leg_r3", -7.2F, -2.0F, 6.0F, 48, 46, 62, 46, -1.0F);
        addLeg(body, "leg_l1", 7.2F, -2.0F, -6.0F, 0, 58, 14, 58, 1.0F);
        addLeg(body, "leg_l2", 7.2F, -2.0F, 0.0F, 24, 58, 38, 58, 1.0F);
        addLeg(body, "leg_l3", 7.2F, -2.0F, 6.0F, 48, 58, 62, 58, 1.0F);

        return LayerDefinition.create(mesh, 128, 128);
    }

    private static void addLeg(
            PartDefinition body, String name,
            float ox, float oy, float oz,
            int u1, int v1, int u2, int v2,
            float sideSign
    ) {
        body.addOrReplaceChild(name,
                CubeListBuilder.create()
                        .texOffs(u1, v1).addBox(sideSign < 0 ? -3.0F : 0.0F, 0.0F, -1.5F, 3.0F, 5.0F, 3.0F, CubeDeformation.NONE)
                        .texOffs(u2, v2).addBox(sideSign < 0 ? -4.1F : 2.1F, 4.2F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(ox, oy, oz, 0.0F, 0.0F, sideSign * -0.18F));
    }

    @Override
    public void setupAnim(CavernObsidianBeetleTitanRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpd = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.2F) : 0.0F;
        float charge = Float.isFinite(state.ramCharge) ? Math.clamp(state.ramCharge, 0.0F, 1.0F) : 0.0F;
        float gore = Float.isFinite(state.hornGoreProgress) ? Math.clamp(state.hornGoreProgress, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;

        // Heavy charge crouch & upward horn gore toss
        float goreFlick = Mth.sin(gore * Mth.PI);
        this.body.y += charge * 1.4F;
        this.body.xRot += charge * 0.14F - goreFlick * 0.16F;
        this.thorax.xRot += charge * 0.18F - goreFlick * 0.22F;
        this.head.xRot += charge * 0.26F - goreFlick * 0.55F;
        this.head.yRot += headYaw * 0.55F;

        // Alternating 6-leg insect tripod gait
        float stride = Mth.cos(walkPos * 0.72F) * 0.52F * walkSpd;
        this.legR1.xRot += stride;
        this.legL2.xRot += stride;
        this.legR3.xRot += stride;
        this.legL1.xRot -= stride;
        this.legR2.xRot -= stride;
        this.legL3.xRot -= stride;
    }
}
