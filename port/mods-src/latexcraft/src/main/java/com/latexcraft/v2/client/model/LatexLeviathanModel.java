package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * Dimensional Boss model for {@code latexcraft:latex_leviathan} (~4.5m tall, ~6.0m tentacle span).
 *
 * <p>Generated directly from {@code blockbench_models/w5/latex_leviathan.bbmodel} (128x128 Box UV)
 * with writhing 3-segment wave tentacle kinematics, maw-roar jaw animation, pulsing goo chest core,
 * dangling broken shackles, and tentacle-slam pose driven by {@code attackTimer} and {@code phase}.
 */
public class LatexLeviathanModel<S extends LivingEntityRenderState> extends EntityModel<S> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModIdsV2.LATEX_LEVIATHAN), "main");

    public static final Identifier TEXTURE =
            ModIdsV2.id("textures/entity/" + ModIdsV2.LATEX_LEVIATHAN + ".png");

    /**
     * Optional render-state contract implemented by {@code LatexLeviathanRenderState} so
     * {@link #setupAnim(LivingEntityRenderState)} automatically reads boss combat timers and phase.
     */
    public interface LeviathanAnimState {
        /** Active attack / slam timer in ticks ({@code 0.0F} when idle). */
        float getAttackTimer();

        /** Zero-based boss phase index ({@code 0} = Phase 1, {@code 1} = Phase 2, {@code 2} = Phase 3). */
        int getPhaseIndex();

        /** Optional roar progress {@code 0..1} (defaults to derived pulse from {@link #getAttackTimer()}). */
        default float getRoarProgress() {
            return 0.0F;
        }
    }

    private final ModelPart rootPart;
    private final ModelPart lowerAbdomen;
    private final ModelPart torso;
    private final ModelPart chestCore;
    private final ModelPart collarRing;
    private final ModelPart shackleLeft;
    private final ModelPart shackleRight;
    private final ModelPart head;
    private final ModelPart jaw;
    private final ModelPart crestCrown;

    // 6 primary + 2 rear articulated 3-segment tentacles (base -> mid -> tip)
    private final ModelPart[] tentBase;
    private final ModelPart[] tentMid;
    private final ModelPart[] tentTip;
    private final boolean[] tentIsRear;
    private final float[] tentSign;

    public LatexLeviathanModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.lowerAbdomen = this.rootPart.getChild("lower_abdomen");
        this.torso = this.lowerAbdomen.getChild("torso");
        this.chestCore = this.torso.getChild("chest_core");
        this.collarRing = this.torso.getChild("collar_ring");
        this.shackleLeft = this.collarRing.getChild("shackle_left");
        this.shackleRight = this.collarRing.getChild("shackle_right");
        this.head = this.torso.getChild("head");
        this.jaw = this.head.getChild("jaw");
        this.crestCrown = this.head.getChild("crest_crown");

        ModelPart flBase = this.torso.getChild("tentacle_fl_base");
        ModelPart frBase = this.torso.getChild("tentacle_fr_base");
        ModelPart mlBase = this.torso.getChild("tentacle_ml_base");
        ModelPart mrBase = this.torso.getChild("tentacle_mr_base");
        ModelPart blBase = this.lowerAbdomen.getChild("tentacle_bl_base");
        ModelPart brBase = this.lowerAbdomen.getChild("tentacle_br_base");
        ModelPart rlBase = this.lowerAbdomen.getChild("tentacle_rl_base");
        ModelPart rrBase = this.lowerAbdomen.getChild("tentacle_rr_base");

        this.tentBase = new ModelPart[] {
            flBase, frBase, mlBase, mrBase, blBase, brBase, rlBase, rrBase
        };
        String[] prefixes = {
            "tentacle_fl", "tentacle_fr", "tentacle_ml", "tentacle_mr",
            "tentacle_bl", "tentacle_br", "tentacle_rl", "tentacle_rr"
        };
        this.tentMid = new ModelPart[8];
        this.tentTip = new ModelPart[8];
        for (int i = 0; i < 8; i++) {
            this.tentMid[i] = this.tentBase[i].getChild(prefixes[i] + "_mid");
            this.tentTip[i] = this.tentMid[i].getChild(prefixes[i] + "_tip");
        }
        this.tentIsRear = new boolean[] {false, false, false, false, false, false, true, true};
        this.tentSign = new float[] {-1.0F, 1.0F, -1.0F, 1.0F, -1.0F, 1.0F, -1.0F, 1.0F};
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition meshDefinition = new MeshDefinition();
        PartDefinition partDefinition = meshDefinition.getRoot();

        PartDefinition root = partDefinition.addOrReplaceChild(
            "root",
            CubeListBuilder.create(),
            PartPose.offset(0.0F, 24.0F, 0.0F)
        );

        PartDefinition lower_abdomen = root.addOrReplaceChild(
            "lower_abdomen",
            CubeListBuilder.create()
                .texOffs(0, 34).addBox(-7.0F, 3.0F, -6.0F, 14.0F, 9.0F, 11.0F)
                .texOffs(68, 24).addBox(-9.0F, -8.0F, -7.0F, 18.0F, 11.0F, 12.0F)
                .texOffs(50, 47).addBox(-10.0F, -1.0F, -8.0F, 20.0F, 3.0F, 2.0F)
                .texOffs(50, 47).addBox(-10.0F, -1.0F, 4.0F, 20.0F, 3.0F, 2.0F)
                .texOffs(50, 47).addBox(-10.0F, -1.0F, -7.0F, 2.0F, 3.0F, 12.0F)
                .texOffs(50, 47).addBox(8.0F, -1.0F, -7.0F, 2.0F, 3.0F, 12.0F)
                .texOffs(50, 34).addBox(-2.0F, 12.0F, -2.0F, 4.0F, 7.0F, 4.0F)
                .texOffs(54, 111).addBox(-6.0F, 12.0F, -3.0F, 3.0F, 5.0F, 3.0F)
                .texOffs(54, 111).addBox(3.0F, 12.0F, -3.0F, 3.0F, 5.0F, 3.0F),
            PartPose.offset(0.0F, -20.0F, 2.0F)
        );

        PartDefinition torso = lower_abdomen.addOrReplaceChild(
            "torso",
            CubeListBuilder.create()
                .texOffs(0, 0).addBox(-11.0F, -22.0F, -3.0F, 22.0F, 22.0F, 12.0F)
                .texOffs(94, 81).addBox(-12.0F, -22.0F, -8.0F, 7.0F, 16.0F, 5.0F)
                .texOffs(94, 81).addBox(5.0F, -22.0F, -8.0F, 7.0F, 16.0F, 5.0F)
                .texOffs(0, 81).addBox(-10.0F, -6.0F, -8.0F, 20.0F, 6.0F, 5.0F)
                .texOffs(0, 93).addBox(-11.0F, -23.0F, -8.0F, 22.0F, 4.0F, 5.0F)
                .texOffs(50, 47).addBox(-12.0F, -5.0F, -9.0F, 24.0F, 3.0F, 2.0F)
                .texOffs(50, 47).addBox(-12.0F, -5.0F, 8.0F, 24.0F, 3.0F, 2.0F)
                .texOffs(50, 47).addBox(-13.0F, -5.0F, -7.0F, 2.0F, 3.0F, 15.0F)
                .texOffs(50, 47).addBox(11.0F, -5.0F, -7.0F, 2.0F, 3.0F, 15.0F)
                .texOffs(50, 47).addBox(-12.0F, -19.0F, 8.0F, 24.0F, 3.0F, 2.0F)
                .texOffs(50, 47).addBox(-13.0F, -19.0F, -7.0F, 2.0F, 3.0F, 15.0F)
                .texOffs(50, 47).addBox(11.0F, -19.0F, -7.0F, 2.0F, 3.0F, 15.0F)
                .texOffs(20, 102).addBox(-2.0F, -22.0F, 9.0F, 4.0F, 8.0F, 6.0F)
                .texOffs(20, 102).addBox(-2.0F, -13.0F, 9.0F, 4.0F, 8.0F, 6.0F),
            PartPose.offsetAndRotation(0.0F, -8.0F, -2.0F, -0.0698F, 0.0F, 0.0F)
        );

        PartDefinition shoulder_left = torso.addOrReplaceChild(
            "shoulder_left",
            CubeListBuilder.create()
                .texOffs(0, 54).addBox(-7.0F, -4.0F, -6.0F, 8.0F, 9.0F, 12.0F)
                .texOffs(50, 47).addBox(-8.0F, -1.0F, -6.0F, 2.0F, 3.0F, 12.0F)
                .texOffs(112, 102).addBox(-9.0F, -8.0F, -4.0F, 4.0F, 6.0F, 4.0F)
                .texOffs(112, 102).addBox(-8.0F, -7.0F, 2.0F, 4.0F, 6.0F, 4.0F),
            PartPose.offsetAndRotation(-12.0F, -19.0F, 1.0F, 0.0F, 0.0F, -0.3142F)
        );

        PartDefinition shoulder_right = torso.addOrReplaceChild(
            "shoulder_right",
            CubeListBuilder.create()
                .texOffs(0, 54).addBox(-1.0F, -4.0F, -6.0F, 8.0F, 9.0F, 12.0F)
                .texOffs(50, 47).addBox(6.0F, -1.0F, -6.0F, 2.0F, 3.0F, 12.0F)
                .texOffs(112, 102).addBox(5.0F, -8.0F, -4.0F, 4.0F, 6.0F, 4.0F)
                .texOffs(112, 102).addBox(4.0F, -7.0F, 2.0F, 4.0F, 6.0F, 4.0F),
            PartPose.offsetAndRotation(12.0F, -19.0F, 1.0F, 0.0F, 0.0F, 0.3142F)
        );

        PartDefinition chest_core = torso.addOrReplaceChild(
            "chest_core",
            CubeListBuilder.create()
                .texOffs(92, 65).addBox(-5.0F, -5.0F, -4.0F, 10.0F, 10.0F, 6.0F)
                .texOffs(50, 47).addBox(-6.0F, -6.0F, -5.0F, 2.0F, 12.0F, 2.0F)
                .texOffs(50, 47).addBox(4.0F, -6.0F, -5.0F, 2.0F, 12.0F, 2.0F)
                .texOffs(50, 47).addBox(-6.0F, -6.0F, -5.0F, 12.0F, 2.0F, 2.0F)
                .texOffs(50, 47).addBox(-6.0F, 4.0F, -5.0F, 12.0F, 2.0F, 2.0F),
            PartPose.offset(0.0F, -12.0F, -6.0F)
        );

        PartDefinition collar_ring = torso.addOrReplaceChild(
            "collar_ring",
            CubeListBuilder.create()
                .texOffs(50, 47).addBox(-11.0F, -4.0F, -9.0F, 22.0F, 5.0F, 3.0F)
                .texOffs(50, 47).addBox(-11.0F, -4.0F, 6.0F, 22.0F, 5.0F, 3.0F)
                .texOffs(50, 47).addBox(-11.0F, -4.0F, -6.0F, 3.0F, 5.0F, 12.0F)
                .texOffs(50, 47).addBox(8.0F, -4.0F, -6.0F, 3.0F, 5.0F, 12.0F)
                .texOffs(112, 102).addBox(-10.0F, -4.0F, -12.0F, 2.0F, 3.0F, 3.0F)
                .texOffs(112, 102).addBox(8.0F, -4.0F, -12.0F, 2.0F, 3.0F, 3.0F)
                .texOffs(112, 102).addBox(-14.0F, -4.0F, -1.0F, 3.0F, 3.0F, 2.0F)
                .texOffs(112, 102).addBox(11.0F, -4.0F, -1.0F, 3.0F, 3.0F, 2.0F)
                .texOffs(112, 102).addBox(-10.0F, -4.0F, 9.0F, 2.0F, 3.0F, 3.0F)
                .texOffs(112, 102).addBox(8.0F, -4.0F, 9.0F, 2.0F, 3.0F, 3.0F),
            PartPose.offset(0.0F, -24.0F, 0.0F)
        );

        PartDefinition shackle_left = collar_ring.addOrReplaceChild(
            "shackle_left",
            CubeListBuilder.create()
                .texOffs(50, 47).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 6.0F, 2.0F)
                .texOffs(50, 47).addBox(-2.0F, 6.0F, -1.0F, 3.0F, 5.0F, 2.0F)
                .texOffs(50, 47).addBox(-1.0F, 11.0F, -1.0F, 2.0F, 4.0F, 2.0F),
            PartPose.offsetAndRotation(-11.0F, 0.0F, -4.0F, 0.0F, 0.0F, 0.2443F)
        );

        PartDefinition shackle_right = collar_ring.addOrReplaceChild(
            "shackle_right",
            CubeListBuilder.create()
                .texOffs(50, 47).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 6.0F, 2.0F)
                .texOffs(50, 47).addBox(-1.0F, 6.0F, -1.0F, 3.0F, 5.0F, 2.0F)
                .texOffs(50, 47).addBox(-1.0F, 11.0F, -1.0F, 2.0F, 4.0F, 2.0F),
            PartPose.offsetAndRotation(11.0F, 0.0F, -4.0F, 0.0F, 0.0F, -0.2443F)
        );

        PartDefinition head = torso.addOrReplaceChild(
            "head",
            CubeListBuilder.create()
                .texOffs(68, 0).addBox(-8.0F, -13.0F, -9.0F, 16.0F, 10.0F, 14.0F)
                .texOffs(50, 47).addBox(-9.0F, -14.0F, -10.0F, 18.0F, 4.0F, 5.0F)
                .texOffs(50, 47).addBox(-10.0F, -10.0F, -8.0F, 2.0F, 7.0F, 11.0F)
                .texOffs(50, 47).addBox(8.0F, -10.0F, -8.0F, 2.0F, 7.0F, 11.0F)
                .texOffs(112, 102).addBox(-6.0F, -3.0F, -9.0F, 2.0F, 3.0F, 2.0F)
                .texOffs(112, 102).addBox(4.0F, -3.0F, -9.0F, 2.0F, 3.0F, 2.0F)
                .texOffs(112, 102).addBox(-3.0F, -3.0F, -9.0F, 2.0F, 2.0F, 2.0F)
                .texOffs(112, 102).addBox(1.0F, -3.0F, -9.0F, 2.0F, 2.0F, 2.0F),
            PartPose.offset(0.0F, -28.0F, -1.0F)
        );

        PartDefinition jaw = head.addOrReplaceChild(
            "jaw",
            CubeListBuilder.create()
                .texOffs(40, 65).addBox(-7.0F, 1.0F, -9.0F, 14.0F, 4.0F, 12.0F)
                .texOffs(50, 47).addBox(-9.0F, 0.0F, -8.0F, 2.0F, 5.0F, 9.0F)
                .texOffs(50, 47).addBox(7.0F, 0.0F, -8.0F, 2.0F, 5.0F, 9.0F)
                .texOffs(112, 102).addBox(-5.0F, -1.0F, -9.0F, 2.0F, 2.0F, 2.0F)
                .texOffs(112, 102).addBox(3.0F, -1.0F, -9.0F, 2.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(0.0F, -3.0F, 0.0F, -0.2094F, 0.0F, 0.0F)
        );

        PartDefinition crest_crown = head.addOrReplaceChild(
            "crest_crown",
            CubeListBuilder.create()
                .texOffs(92, 102).addBox(-2.0F, -7.0F, -2.0F, 4.0F, 7.0F, 6.0F)
                .texOffs(40, 111).addBox(-6.0F, -6.0F, -1.0F, 3.0F, 7.0F, 4.0F)
                .texOffs(40, 111).addBox(3.0F, -6.0F, -1.0F, 3.0F, 7.0F, 4.0F)
                .texOffs(70, 103).addBox(-11.0F, -4.0F, 0.0F, 4.0F, 6.0F, 4.0F)
                .texOffs(70, 103).addBox(7.0F, -4.0F, 0.0F, 4.0F, 6.0F, 4.0F),
            PartPose.offsetAndRotation(0.0F, -13.0F, 0.0F, 0.2793F, 0.0F, 0.0F)
        );

        PartDefinition tentacle_fl_base = torso.addOrReplaceChild(
            "tentacle_fl_base",
            CubeListBuilder.create()
                .texOffs(50, 81).addBox(-16.0F, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                .texOffs(102, 47).addBox(-15.0F, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
            PartPose.offsetAndRotation(-12.0F, -8.0F, -2.0F, -0.1396F, 0.4887F, -0.384F)
        );

        PartDefinition tentacle_fl_mid = tentacle_fl_base.addOrReplaceChild(
            "tentacle_fl_mid",
            CubeListBuilder.create()
                .texOffs(54, 93).addBox(-14.0F, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                .texOffs(0, 102).addBox(-13.0F, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
            PartPose.offsetAndRotation(-15.0F, 0.0F, 0.0F, 0.0F, 0.4189F, 0.4887F)
        );

        PartDefinition tentacle_fl_tip = tentacle_fl_mid.addOrReplaceChild(
            "tentacle_fl_tip",
            CubeListBuilder.create()
                .texOffs(40, 103).addBox(-11.0F, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                .texOffs(0, 75).addBox(-17.0F, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                .texOffs(16, 75).addBox(-15.0F, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(-13.0F, 0.0F, 0.0F, 0.0F, 0.3142F, 0.384F)
        );

        PartDefinition tentacle_fr_base = torso.addOrReplaceChild(
            "tentacle_fr_base",
            CubeListBuilder.create()
                .texOffs(50, 81).addBox(0.0F, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                .texOffs(102, 47).addBox(11.0F, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
            PartPose.offsetAndRotation(12.0F, -8.0F, -2.0F, -0.1396F, -0.4887F, 0.384F)
        );

        PartDefinition tentacle_fr_mid = tentacle_fr_base.addOrReplaceChild(
            "tentacle_fr_mid",
            CubeListBuilder.create()
                .texOffs(54, 93).addBox(0.0F, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                .texOffs(0, 102).addBox(10.0F, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
            PartPose.offsetAndRotation(15.0F, 0.0F, 0.0F, 0.0F, -0.4189F, -0.4887F)
        );

        PartDefinition tentacle_fr_tip = tentacle_fr_mid.addOrReplaceChild(
            "tentacle_fr_tip",
            CubeListBuilder.create()
                .texOffs(40, 103).addBox(0.0F, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                .texOffs(0, 75).addBox(11.0F, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                .texOffs(16, 75).addBox(11.0F, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(13.0F, 0.0F, 0.0F, 0.0F, -0.3142F, -0.384F)
        );

        PartDefinition tentacle_ml_base = torso.addOrReplaceChild(
            "tentacle_ml_base",
            CubeListBuilder.create()
                .texOffs(50, 81).addBox(-16.0F, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                .texOffs(102, 47).addBox(-15.0F, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
            PartPose.offsetAndRotation(-13.0F, -1.0F, 3.0F, 0.0F, 0.1396F, 0.1745F)
        );

        PartDefinition tentacle_ml_mid = tentacle_ml_base.addOrReplaceChild(
            "tentacle_ml_mid",
            CubeListBuilder.create()
                .texOffs(54, 93).addBox(-14.0F, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                .texOffs(0, 102).addBox(-13.0F, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
            PartPose.offsetAndRotation(-15.0F, 0.0F, 0.0F, 0.0F, 0.2793F, -0.384F)
        );

        PartDefinition tentacle_ml_tip = tentacle_ml_mid.addOrReplaceChild(
            "tentacle_ml_tip",
            CubeListBuilder.create()
                .texOffs(40, 103).addBox(-11.0F, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                .texOffs(0, 75).addBox(-17.0F, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                .texOffs(16, 75).addBox(-15.0F, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(-13.0F, 0.0F, 0.0F, 0.0F, 0.2443F, -0.3142F)
        );

        PartDefinition tentacle_mr_base = torso.addOrReplaceChild(
            "tentacle_mr_base",
            CubeListBuilder.create()
                .texOffs(50, 81).addBox(0.0F, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                .texOffs(102, 47).addBox(11.0F, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
            PartPose.offsetAndRotation(13.0F, -1.0F, 3.0F, 0.0F, -0.1396F, -0.1745F)
        );

        PartDefinition tentacle_mr_mid = tentacle_mr_base.addOrReplaceChild(
            "tentacle_mr_mid",
            CubeListBuilder.create()
                .texOffs(54, 93).addBox(0.0F, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                .texOffs(0, 102).addBox(10.0F, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
            PartPose.offsetAndRotation(15.0F, 0.0F, 0.0F, 0.0F, -0.2793F, 0.384F)
        );

        PartDefinition tentacle_mr_tip = tentacle_mr_mid.addOrReplaceChild(
            "tentacle_mr_tip",
            CubeListBuilder.create()
                .texOffs(40, 103).addBox(0.0F, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                .texOffs(0, 75).addBox(11.0F, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                .texOffs(16, 75).addBox(11.0F, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(13.0F, 0.0F, 0.0F, 0.0F, -0.2443F, 0.3142F)
        );

        PartDefinition tentacle_bl_base = lower_abdomen.addOrReplaceChild(
            "tentacle_bl_base",
            CubeListBuilder.create()
                .texOffs(50, 81).addBox(-16.0F, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                .texOffs(102, 47).addBox(-15.0F, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
            PartPose.offsetAndRotation(-9.0F, 1.0F, 2.0F, 0.0F, -0.2793F, 0.6283F)
        );

        PartDefinition tentacle_bl_mid = tentacle_bl_base.addOrReplaceChild(
            "tentacle_bl_mid",
            CubeListBuilder.create()
                .texOffs(54, 93).addBox(-14.0F, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                .texOffs(0, 102).addBox(-13.0F, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
            PartPose.offsetAndRotation(-15.0F, 0.0F, 0.0F, 0.0F, 0.2094F, -0.4538F)
        );

        PartDefinition tentacle_bl_tip = tentacle_bl_mid.addOrReplaceChild(
            "tentacle_bl_tip",
            CubeListBuilder.create()
                .texOffs(40, 103).addBox(-11.0F, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                .texOffs(0, 75).addBox(-17.0F, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                .texOffs(16, 75).addBox(-15.0F, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(-13.0F, 0.0F, 0.0F, 0.0F, 0.3142F, -0.2094F)
        );

        PartDefinition tentacle_br_base = lower_abdomen.addOrReplaceChild(
            "tentacle_br_base",
            CubeListBuilder.create()
                .texOffs(50, 81).addBox(0.0F, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                .texOffs(102, 47).addBox(11.0F, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
            PartPose.offsetAndRotation(9.0F, 1.0F, 2.0F, 0.0F, 0.2793F, -0.6283F)
        );

        PartDefinition tentacle_br_mid = tentacle_br_base.addOrReplaceChild(
            "tentacle_br_mid",
            CubeListBuilder.create()
                .texOffs(54, 93).addBox(0.0F, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                .texOffs(0, 102).addBox(10.0F, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
            PartPose.offsetAndRotation(15.0F, 0.0F, 0.0F, 0.0F, -0.2094F, 0.4538F)
        );

        PartDefinition tentacle_br_tip = tentacle_br_mid.addOrReplaceChild(
            "tentacle_br_tip",
            CubeListBuilder.create()
                .texOffs(40, 103).addBox(0.0F, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                .texOffs(0, 75).addBox(11.0F, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                .texOffs(16, 75).addBox(11.0F, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(13.0F, 0.0F, 0.0F, 0.0F, -0.3142F, 0.2094F)
        );

        PartDefinition tentacle_rl_base = lower_abdomen.addOrReplaceChild(
            "tentacle_rl_base",
            CubeListBuilder.create()
                .texOffs(50, 81).addBox(-16.0F, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                .texOffs(102, 47).addBox(-15.0F, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
            PartPose.offsetAndRotation(-6.0F, -4.0F, 6.0F, 0.0F, -1.1868F, -0.4189F)
        );

        PartDefinition tentacle_rl_mid = tentacle_rl_base.addOrReplaceChild(
            "tentacle_rl_mid",
            CubeListBuilder.create()
                .texOffs(54, 93).addBox(-14.0F, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                .texOffs(0, 102).addBox(-13.0F, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
            PartPose.offsetAndRotation(-15.0F, 0.0F, 0.0F, 0.0F, -0.2443F, -0.5236F)
        );

        PartDefinition tentacle_rl_tip = tentacle_rl_mid.addOrReplaceChild(
            "tentacle_rl_tip",
            CubeListBuilder.create()
                .texOffs(40, 103).addBox(-11.0F, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                .texOffs(0, 75).addBox(-17.0F, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                .texOffs(16, 75).addBox(-15.0F, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(-13.0F, 0.0F, 0.0F, 0.0F, -0.1745F, -0.4887F)
        );

        PartDefinition tentacle_rr_base = lower_abdomen.addOrReplaceChild(
            "tentacle_rr_base",
            CubeListBuilder.create()
                .texOffs(50, 81).addBox(0.0F, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                .texOffs(102, 47).addBox(11.0F, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
            PartPose.offsetAndRotation(6.0F, -4.0F, 6.0F, 0.0F, 1.1868F, 0.4189F)
        );

        PartDefinition tentacle_rr_mid = tentacle_rr_base.addOrReplaceChild(
            "tentacle_rr_mid",
            CubeListBuilder.create()
                .texOffs(54, 93).addBox(0.0F, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                .texOffs(0, 102).addBox(10.0F, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
            PartPose.offsetAndRotation(15.0F, 0.0F, 0.0F, 0.0F, 0.2443F, 0.5236F)
        );

        PartDefinition tentacle_rr_tip = tentacle_rr_mid.addOrReplaceChild(
            "tentacle_rr_tip",
            CubeListBuilder.create()
                .texOffs(40, 103).addBox(0.0F, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                .texOffs(0, 75).addBox(11.0F, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                .texOffs(16, 75).addBox(11.0F, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
            PartPose.offsetAndRotation(13.0F, 0.0F, 0.0F, 0.0F, 0.1745F, 0.4887F)
        );

        return LayerDefinition.create(meshDefinition, 128, 128);
    }

    @Override
    public void setupAnim(S state) {
        this.resetPose();
        float attackTimer = 0.0F;
        int phaseIndex = 0;
        float roarProgress = 0.0F;
        if (state instanceof LeviathanAnimState anim) {
            attackTimer = Math.max(0.0F, anim.getAttackTimer());
            phaseIndex = Math.clamp(anim.getPhaseIndex(), 0, 2);
            roarProgress = Math.clamp(anim.getRoarProgress(), 0.0F, 1.0F);
        }
        setupLeviathanAnim(
                state.ageInTicks,
                state.yRot,
                state.xRot,
                state.walkAnimationPos,
                state.walkAnimationSpeed,
                attackTimer,
                phaseIndex,
                roarProgress
        );
    }

    /**
     * Drives writhing 3-segment tentacle wave kinematics, maw-roar jaw opening, pulsing chest core,
     * dangling shackles, and heavy slam pose from boss combat state.
     */
    public void setupLeviathanAnim(
            float ageInTicks,
            float yRotDeg,
            float xRotDeg,
            float walkPos,
            float walkSpeed,
            float attackTimer,
            int phaseIndex,
            float roarProgress
    ) {
        float phaseTempo = 1.0F + 0.35F * Math.clamp(phaseIndex, 0, 2);
        float t = ageInTicks * 0.12F * phaseTempo;

        // Subtle menacing hover & breathing sway
        this.lowerAbdomen.y += Mth.sin(t * 0.85F) * 1.4F;
        this.torso.xRot += Mth.sin(t * 0.7F) * 0.045F + Mth.cos(walkPos * 0.35F) * 0.05F * walkSpeed;
        this.torso.zRot += Mth.cos(t * 0.55F) * 0.035F;

        // Head tracking + crest sway
        this.head.yRot += Math.clamp(yRotDeg, -45.0F, 45.0F) * Mth.DEG_TO_RAD * 0.75F;
        this.head.xRot += Math.clamp(xRotDeg, -25.0F, 25.0F) * Mth.DEG_TO_RAD * 0.65F;
        this.crestCrown.xRot += Mth.sin(t * 1.3F) * 0.08F;

        // Pulsing exposed goo chest core (faster & more intense in later phases)
        float corePulse = 1.0F + (0.06F + 0.03F * phaseIndex) * Mth.sin(t * 2.4F);
        this.chestCore.xScale = corePulse;
        this.chestCore.yScale = corePulse;
        this.chestCore.zScale = 1.0F + 0.12F * Mth.sin(t * 2.4F);

        // Dangling broken shackles swing with torso inertia
        this.shackleLeft.zRot += Mth.sin(t * 1.4F + 0.4F) * 0.16F;
        this.shackleRight.zRot -= Mth.sin(t * 1.4F + 1.2F) * 0.16F;

        // Attack slam & maw-roar kinematics driven by attackTimer / roarProgress
        float slamWave = 0.0F;
        if (attackTimer > 0.0F) {
            // 20-tick slam cycle: windup (raise) -> violent downward slam -> recovery
            float norm = Math.clamp(attackTimer / 20.0F, 0.0F, 1.0F);
            slamWave = Mth.sin(norm * Mth.PI);
            this.torso.xRot += slamWave * 0.28F;
            this.lowerAbdomen.y += slamWave * 2.2F;
        }

        float jawOpen = Math.max(roarProgress, slamWave * 0.75F);
        // Idle menacing breathing chomp + full wide maw-roar opening
        this.jaw.xRot += 0.12F + 0.08F * Mth.sin(t * 1.8F) + jawOpen * 0.68F;
        if (roarProgress > 0.01F) {
            this.head.xRot -= roarProgress * 0.26F;
            this.torso.xRot -= roarProgress * 0.14F;
        }

        // 8 Articulated 3-segment tentacles: propagating travelling wave (base -> mid -> tip)
        float amp = 0.18F + 0.06F * phaseIndex + 0.12F * walkSpeed;
        for (int i = 0; i < 8; i++) {
            float ph = i * 0.85F;
            float s = this.tentSign[i];
            if (!this.tentIsRear[i]) {
                float w0 = Mth.sin(t * 1.35F + ph);
                float w1 = Mth.sin(t * 1.35F + ph - 0.9F);
                float w2 = Mth.sin(t * 1.35F + ph - 1.8F);

                this.tentBase[i].yRot += s * w0 * amp * 0.85F;
                this.tentBase[i].zRot += s * Mth.cos(t * 1.1F + ph) * amp * 0.7F;

                this.tentMid[i].yRot += s * w1 * amp * 1.15F;
                this.tentMid[i].zRot += s * Mth.cos(t * 1.1F + ph - 0.9F) * amp * 0.95F;

                this.tentTip[i].yRot += s * w2 * amp * 1.45F;
                this.tentTip[i].zRot += s * Mth.cos(t * 1.1F + ph - 1.8F) * amp * 1.25F;

                // Slam pose: front & mid tentacles whip forward and smash downward!
                if (slamWave > 0.001F && i < 4) {
                    this.tentBase[i].yRot += s * slamWave * 0.35F;
                    this.tentBase[i].zRot += s * slamWave * 0.42F;
                    this.tentMid[i].zRot += s * slamWave * 0.38F;
                    this.tentTip[i].zRot += s * slamWave * 0.28F;
                }
            } else {
                // Rear scorpion-whip tentacles curl over the back and strike forward during slam
                float w0 = Mth.sin(t * 1.45F + ph);
                float w1 = Mth.sin(t * 1.45F + ph - 1.0F);
                float w2 = Mth.sin(t * 1.45F + ph - 2.0F);

                this.tentBase[i].zRot += s * (w0 * amp * 0.9F + slamWave * 0.42F);
                this.tentBase[i].yRot += s * Mth.cos(t * 1.0F + ph) * amp * 0.55F;

                this.tentMid[i].zRot += s * (w1 * amp * 1.2F + slamWave * 0.35F);
                this.tentTip[i].zRot += s * (w2 * amp * 1.5F + slamWave * 0.25F);
            }
        }
    }
}
