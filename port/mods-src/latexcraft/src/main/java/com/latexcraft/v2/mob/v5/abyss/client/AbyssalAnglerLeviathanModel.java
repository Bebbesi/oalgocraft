package com.latexcraft.v2.mob.v5.abyss.client;

import com.latexcraft.v2.mob.v5.abyss.AbyssalAnglerLeviathanEntity;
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
 * MC 26.4 articulated deep-abyss predator {@link EntityModel} for
 * {@code latexcraft:abyssal_angler_leviathan} (64x64 non-overlapping Box UV, zero Z-fighting,
 * zero per-frame allocations).
 *
 * <p>Features a bulky abyssal body, articulated snapping fanged jaw, 2-segment curving dorsal
 * lantern-lure stalk with glowing angler orb, twin rowing pectoral fins, and 2-segment propulsion tail.
 */
public class AbyssalAnglerLeviathanModel extends EntityModel<AbyssalAnglerLeviathanRenderState> {
    public static final ModelLayerLocation LAYER_LOCATION = new ModelLayerLocation(
            Identifier.fromNamespaceAndPath("latexcraft", AbyssalAnglerLeviathanEntity.ENTITY_ID), "main");

    private final ModelPart body;
    private final ModelPart upperHead;
    private final ModelPart lowerJaw;
    private final ModelPart lureStalkBase;
    private final ModelPart lureStalkTip;
    private final ModelPart lureLantern;
    private final ModelPart finRight;
    private final ModelPart finLeft;
    private final ModelPart tailMid;
    private final ModelPart tailFin;

    public AbyssalAnglerLeviathanModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.upperHead = this.body.getChild("upper_head");
        this.lowerJaw = this.body.getChild("lower_jaw");
        this.lureStalkBase = this.upperHead.getChild("lure_stalk_base");
        this.lureStalkTip = this.lureStalkBase.getChild("lure_stalk_tip");
        this.lureLantern = this.lureStalkTip.getChild("lure_lantern");
        this.finRight = this.body.getChild("fin_right");
        this.finLeft = this.body.getChild("fin_left");
        this.tailMid = this.body.getChild("tail_mid");
        this.tailFin = this.tailMid.getChild("tail_fin");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Main abyssal body centered cleanly at Y=16.0 (buoyant swimmer)
        PartDefinition body = root.addOrReplaceChild("body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-5.0F, -4.0F, -4.0F, 10.0F, 8.0F, 10.0F, CubeDeformation.NONE)
                        .texOffs(40, 0).addBox(-1.0F, -8.1F, -2.5F, 2.0F, 4.0F, 8.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 16.0F, 0.0F));

        // Heavy armored upper cranium + serrated upper fangs (0.15px clean seam from body)
        PartDefinition upperHead = body.addOrReplaceChild("upper_head",
                CubeListBuilder.create()
                        .texOffs(0, 18).addBox(-5.0F, -4.0F, -7.0F, 10.0F, 5.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(42, 36).addBox(-4.0F, 1.1F, -6.8F, 8.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -0.2F, -4.15F));

        // 2-segment curving dorsal angler lantern-lure stalk + glowing bioluminescent orb
        PartDefinition lureBase = upperHead.addOrReplaceChild("lure_stalk_base",
                CubeListBuilder.create()
                        .texOffs(42, 26).addBox(-1.0F, -6.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -4.1F, -3.5F, 0.58F, 0.0F, 0.0F));

        PartDefinition lureTip = lureBase.addOrReplaceChild("lure_stalk_tip",
                CubeListBuilder.create()
                        .texOffs(42, 26).addBox(-1.0F, -6.0F, -1.0F, 2.0F, 6.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -6.1F, 0.0F, 1.05F, 0.0F, 0.0F));

        lureTip.addOrReplaceChild("lure_lantern",
                CubeListBuilder.create()
                        .texOffs(50, 26).addBox(-1.5F, -1.5F, -1.5F, 3.0F, 3.0F, 3.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -7.6F, 0.0F));

        // Wide articulated snapping fanged lower jaw hinged cleanly below cranium
        body.addOrReplaceChild("lower_jaw",
                CubeListBuilder.create()
                        .texOffs(0, 30).addBox(-4.5F, 0.0F, -7.0F, 9.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(42, 40).addBox(-3.5F, -2.1F, -6.8F, 7.0F, 2.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 1.3F, -4.15F, 0.24F, 0.0F, 0.0F));

        // Twin rowing pectoral fins cleanly offset outside body sides (|x| >= 5.15)
        body.addOrReplaceChild("fin_right",
                CubeListBuilder.create()
                        .texOffs(34, 18).addBox(-6.0F, -1.0F, -2.5F, 6.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-5.15F, 1.2F, -1.0F, 0.0F, 0.25F, -0.22F));

        body.addOrReplaceChild("fin_left",
                CubeListBuilder.create()
                        .texOffs(34, 18).mirror().addBox(0.0F, -1.0F, -2.5F, 6.0F, 2.0F, 5.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(5.15F, 1.2F, -1.0F, 0.0F, -0.25F, 0.22F));

        // 2-segment sinusoidal propulsion tail cleanly behind body (z >= 6.15)
        PartDefinition tailMid = body.addOrReplaceChild("tail_mid",
                CubeListBuilder.create()
                        .texOffs(0, 40).addBox(-3.0F, -2.5F, 0.0F, 6.0F, 5.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.2F, 6.15F));

        tailMid.addOrReplaceChild("tail_fin",
                CubeListBuilder.create()
                        .texOffs(26, 40).addBox(-1.0F, -3.5F, 0.0F, 2.0F, 7.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 7.15F));

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(AbyssalAnglerLeviathanRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float speed = Float.isFinite(state.swimSpeed) ? Math.clamp(state.swimSpeed, 0.0F, 2.0F) : 0.0F;
        float pitch = Float.isFinite(state.verticalPitch) ? Math.clamp(state.verticalPitch, -0.55F, 0.55F) : 0.0F;
        float lureFlare = Float.isFinite(state.lureFlare) ? Math.clamp(state.lureFlare, 0.0F, 1.0F) : 0.0F;
        float jawSnap = Float.isFinite(state.jawSnapProgress) ? Math.clamp(state.jawSnapProgress, 0.0F, 1.0F) : 0.0F;

        float swimRate = (state.inLiquid ? 0.24F : 0.16F) + speed * 0.14F;
        float wave = age * swimRate;
        float amp = 0.16F + speed * 0.18F;

        // Buoyant body pitch & gentle lateral swim roll
        this.body.xRot += pitch;
        this.body.y += Mth.sin(age * 0.12F) * 0.45F;
        this.body.yRot += Mth.sin(wave) * amp * 0.35F;

        // 2-segment travelling-wave caudal tail sweep
        this.tailMid.yRot += Mth.sin(wave - 0.85F) * amp * 1.15F;
        this.tailFin.yRot += Mth.sin(wave - 1.65F) * amp * 1.65F;

        // Rhythmic pectoral fin rowing
        float finBeat = Mth.sin(age * 0.22F + speed * 1.2F);
        this.finRight.zRot += finBeat * 0.28F;
        this.finLeft.zRot -= finBeat * 0.28F;
        this.finRight.yRot += Mth.cos(age * 0.22F) * 0.18F;
        this.finLeft.yRot -= Mth.cos(age * 0.22F) * 0.18F;

        // Hypnotic swaying lantern-lure stalk + bright hunting flare bob
        float lureWave = Mth.sin(age * (0.18F + lureFlare * 0.22F));
        this.lureStalkBase.zRot += lureWave * (0.12F + lureFlare * 0.18F);
        this.lureStalkBase.xRot += Mth.cos(age * 0.15F) * 0.08F + lureFlare * 0.22F;
        this.lureStalkTip.xRot += Mth.sin(age * 0.24F) * 0.14F + lureFlare * 0.16F;
        this.lureLantern.yRot += age * 0.12F;

        // Menacing idle jaw breathing + wide open -> violent clamp bite snap!
        float idleGape = 0.08F * Mth.sin(age * 0.14F) + 0.24F * lureFlare;
        float snapAngle = 0.0F;
        if (jawSnap > 0.001F) {
            // Opens wide on first 45% of animation, then clamps violently shut!
            snapAngle = jawSnap < 0.45F
                    ? (jawSnap / 0.45F) * 0.72F
                    : (1.0F - (jawSnap - 0.45F) / 0.55F) * 0.72F - 0.20F;
        }
        this.lowerJaw.xRot += Math.clamp(idleGape + snapAngle, -0.22F, 0.92F);
        this.upperHead.xRot -= Math.max(0.0F, snapAngle) * 0.22F;
    }
}
