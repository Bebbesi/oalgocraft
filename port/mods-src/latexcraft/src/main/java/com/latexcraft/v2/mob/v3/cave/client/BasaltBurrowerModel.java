package com.latexcraft.v2.mob.v3.cave.client;

import com.latexcraft.v2.mob.v3.cave.BasaltBurrowerEntity;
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
 * MC 26.4 articulated 5-segment armored subterranean wyrm-beetle {@link EntityModel} for
 * {@code latexcraft:basalt_burrower} (64x64 non-overlapping Box UV, zero Z-fighting).
 *
 * <p>Features 5 sequentially chained body segments ({@code seg1_head}, {@code seg2_thorax},
 * {@code seg3_mid}, {@code seg4_rear}, {@code seg5_tail}) with glowing magma-pink dorsal vents,
 * 4 articulated drill mandibles, and 6 armored skittering legs.
 */
public class BasaltBurrowerModel extends EntityModel<BasaltBurrowerRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", BasaltBurrowerEntity.ENTITY_ID), "main");

    private final ModelPart seg2Thorax;
    private final ModelPart seg1Head;
    private final ModelPart mandibleTopRight;
    private final ModelPart mandibleTopLeft;
    private final ModelPart mandibleBotRight;
    private final ModelPart mandibleBotLeft;
    private final ModelPart seg3Mid;
    private final ModelPart seg4Rear;
    private final ModelPart seg5Tail;
    private final ModelPart legR1;
    private final ModelPart legL1;
    private final ModelPart legR2;
    private final ModelPart legL2;
    private final ModelPart legR3;
    private final ModelPart legL3;

    public BasaltBurrowerModel(ModelPart root) {
        super(root);
        this.seg2Thorax = root.getChild("seg2_thorax");
        this.seg1Head = this.seg2Thorax.getChild("seg1_head");
        this.mandibleTopRight = this.seg1Head.getChild("mandible_top_right");
        this.mandibleTopLeft = this.seg1Head.getChild("mandible_top_left");
        this.mandibleBotRight = this.seg1Head.getChild("mandible_bot_right");
        this.mandibleBotLeft = this.seg1Head.getChild("mandible_bot_left");
        this.seg3Mid = this.seg2Thorax.getChild("seg3_mid");
        this.seg4Rear = this.seg3Mid.getChild("seg4_rear");
        this.seg5Tail = this.seg4Rear.getChild("seg5_tail");
        this.legR1 = this.seg2Thorax.getChild("leg_r1");
        this.legL1 = this.seg2Thorax.getChild("leg_l1");
        this.legR2 = this.seg3Mid.getChild("leg_r2");
        this.legL2 = this.seg3Mid.getChild("leg_l2");
        this.legR3 = this.seg4Rear.getChild("leg_r3");
        this.legL3 = this.seg4Rear.getChild("leg_l3");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Segment 2 (Armored Thorax Anchor) — ground is Y=24.0; belly clears at Y=23.0, angled legs touch Y=24.0
        PartDefinition seg2 = root.addOrReplaceChild("seg2_thorax",
                CubeListBuilder.create()
                        .texOffs(0, 14).addBox(-4.5F, -3.5F, -3.5F, 9.0F, 7.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(32, 14).addBox(-2.5F, -5.6F, -2.0F, 5.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 19.5F, -4.0F));

        // Segment 1 (Armored Head & 4 Drill Mandibles, 0.2px clean joint gap from thorax -> zero Z-fighting!)
        PartDefinition seg1 = seg2.addOrReplaceChild("seg1_head",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -3.0F, -7.0F, 8.0F, 6.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(30, 0).addBox(-3.0F, -5.1F, -5.5F, 6.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.2F, -3.7F));

        seg1.addOrReplaceChild("mandible_top_right",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.4F, -1.5F, -7.2F, 0.14F, 0.18F, 0.0F));

        seg1.addOrReplaceChild("mandible_top_left",
                CubeListBuilder.create()
                        .texOffs(48, 0).mirror().addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.4F, -1.5F, -7.2F, 0.14F, -0.18F, 0.0F));

        seg1.addOrReplaceChild("mandible_bot_right",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-2.4F, 1.5F, -7.2F, -0.14F, 0.18F, 0.0F));

        seg1.addOrReplaceChild("mandible_bot_left",
                CubeListBuilder.create()
                        .texOffs(48, 0).mirror().addBox(-1.0F, -1.0F, -5.0F, 2.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(2.4F, 1.5F, -7.2F, -0.14F, -0.18F, 0.0F));

        // Segment 3 (Mid-Body Armored Ring + Magma-Pink Vent)
        PartDefinition seg3 = seg2.addOrReplaceChild("seg3_mid",
                CubeListBuilder.create()
                        .texOffs(0, 28).addBox(-4.0F, -3.0F, 0.0F, 8.0F, 6.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(30, 28).addBox(-2.0F, -5.1F, 1.5F, 4.0F, 2.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.3F, 3.7F));

        // Segment 4 (Rear Armored Ring + Magma-Pink Vent)
        PartDefinition seg4 = seg3.addOrReplaceChild("seg4_rear",
                CubeListBuilder.create()
                        .texOffs(0, 42).addBox(-3.0F, -2.5F, 0.0F, 6.0F, 5.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(24, 42).addBox(-2.0F, -4.6F, 1.5F, 4.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.4F, 7.2F));

        // Segment 5 (Tapered Wyrm Tail + Rear Burrow Pincer)
        seg4.addOrReplaceChild("seg5_tail",
                CubeListBuilder.create()
                        .texOffs(0, 53).addBox(-2.0F, -2.0F, 0.0F, 4.0F, 4.0F, 6.0F, CubeDeformation.NONE)
                        .texOffs(20, 53).addBox(-1.0F, -1.0F, 6.1F, 2.0F, 2.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.3F, 6.2F));

        // 6 Armored Beetle Legs (3 pairs mounted cleanly outside segments 2, 3, and 4)
        seg2.addOrReplaceChild("leg_r1",
                CubeListBuilder.create().texOffs(48, 42).addBox(-5.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.6F, 2.0F, -0.5F, 0.0F, 0.18F, -0.46F));
        seg2.addOrReplaceChild("leg_l1",
                CubeListBuilder.create().texOffs(48, 42).mirror().addBox(0.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.6F, 2.0F, -0.5F, 0.0F, -0.18F, 0.46F));

        seg3.addOrReplaceChild("leg_r2",
                CubeListBuilder.create().texOffs(48, 42).addBox(-5.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-4.1F, 1.8F, 3.5F, 0.0F, 0.0F, -0.44F));
        seg3.addOrReplaceChild("leg_l2",
                CubeListBuilder.create().texOffs(48, 42).mirror().addBox(0.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(4.1F, 1.8F, 3.5F, 0.0F, 0.0F, 0.44F));

        seg4.addOrReplaceChild("leg_r3",
                CubeListBuilder.create().texOffs(48, 42).addBox(-5.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.1F, 1.5F, 3.0F, 0.0F, -0.18F, -0.42F));
        seg4.addOrReplaceChild("leg_l3",
                CubeListBuilder.create().texOffs(48, 42).mirror().addBox(0.0F, -1.0F, -1.0F, 5.0F, 2.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.1F, 1.5F, 3.0F, 0.0F, 0.18F, 0.42F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(BasaltBurrowerRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkSpeed = Float.isFinite(state.walkAnimationSpeed)
                ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F)
                : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -60.0F, 60.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -35.0F, 35.0F) * Mth.DEG_TO_RAD : 0.0F;
        float drillCharge = Float.isFinite(state.drillCharge) ? Math.clamp(state.drillCharge, 0.0F, 1.0F) : 0.0F;
        float lungeProg = Float.isFinite(state.lungeProgress) ? Math.clamp(state.lungeProgress, 0.0F, 1.0F) : 0.0F;
        float biteProg = Float.isFinite(state.biteProgress) ? Math.clamp(state.biteProgress, 0.0F, 1.0F) : 0.0F;

        // 5-segment travelling-wave serpentine wyrm undulation (smooth idle + active crawl)
        float waveAmp = 0.05F + 0.20F * walkSpeed;
        float phase = age * 0.14F + walkPos * 0.72F;
        this.seg1Head.yRot += headYaw * 0.75F;
        this.seg1Head.xRot += headPitch * 0.60F;
        this.seg2Thorax.yRot += Mth.sin(phase) * waveAmp * 0.45F;
        this.seg3Mid.yRot += Mth.sin(phase - 0.85F) * waveAmp;
        this.seg4Rear.yRot += Mth.sin(phase - 1.70F) * waveAmp * 1.15F;
        this.seg5Tail.yRot += Mth.sin(phase - 2.55F) * waveAmp * 1.35F;
        this.seg5Tail.xRot += 0.06F * Mth.cos(age * 0.16F);

        // Alternating tripod armored beetle legs
        float stepA = Mth.sin(walkPos * 1.15F) * 0.34F * walkSpeed;
        float stepB = -stepA;
        this.legR1.yRot += stepA;
        this.legL2.yRot += stepA;
        this.legR3.yRot += stepA;
        this.legL1.yRot += stepB;
        this.legR2.yRot += stepB;
        this.legL3.yRot += stepB;

        this.legR1.zRot += Math.max(0.0F, stepA) * 0.35F;
        this.legL2.zRot -= Math.max(0.0F, stepA) * 0.35F;
        this.legR3.zRot += Math.max(0.0F, stepA) * 0.35F;
        this.legL1.zRot -= Math.max(0.0F, stepB) * 0.35F;
        this.legR2.zRot += Math.max(0.0F, stepB) * 0.35F;
        this.legL3.zRot -= Math.max(0.0F, stepB) * 0.35F;

        // Articulated 4-mandible drill idle twitch, high-speed rev, & snapping bite
        float idleClack = 0.05F * Mth.sin(age * 0.25F);
        float drillOsc = (state.drilling || drillCharge > 0.001F)
                ? Mth.sin(age * 1.85F) * (0.18F + 0.18F * drillCharge)
                : 0.0F;
        float spread = idleClack + 0.24F * drillCharge + drillOsc
                + 0.32F * Mth.sin(lungeProg * Mth.PI)
                - 0.28F * Mth.sin(biteProg * Mth.PI);

        this.mandibleTopRight.yRot += spread;
        this.mandibleTopLeft.yRot -= spread;
        this.mandibleBotRight.yRot += spread;
        this.mandibleBotLeft.yRot -= spread;

        this.mandibleTopRight.xRot -= spread * 0.55F;
        this.mandibleTopLeft.xRot -= spread * 0.55F;
        this.mandibleBotRight.xRot += spread * 0.55F;
        this.mandibleBotLeft.xRot += spread * 0.55F;

        if (drillCharge > 0.001F) {
            this.seg2Thorax.y += 0.85F * drillCharge;
            this.seg1Head.xRot -= 0.16F * drillCharge;
        }
        if (lungeProg > 0.001F) {
            float thrust = Mth.sin(lungeProg * Mth.PI);
            this.seg2Thorax.z -= 2.2F * thrust;
            this.seg1Head.xRot += 0.18F * thrust;
        }
    }
}
