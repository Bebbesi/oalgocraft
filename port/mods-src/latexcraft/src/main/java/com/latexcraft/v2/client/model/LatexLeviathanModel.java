package com.latexcraft.v2.client.model;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.geom.ModelLayerLocation;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.util.Mth;

/**
 * Upgraded Dimensional Boss model for {@code latexcraft:latex_leviathan} (~4.5m tall, ~6.0m
 * tentacle span) using a dedicated non-overlapping 256x256 Box UV atlas plus fullbright emissive
 * overlay.
 *
 * <p>Features 6-eyed abyssal maw with glowing throat core &amp; articulated jaw fangs, fractured
 * glowing containment halo crown, pulsing pressurized chest core cage, 3 dorsal spine conduit fins,
 * horned riveted shoulders with dripping latex tendrils, dangling broken shackles, and 8
 * articulated 3-segment bio-veined tentacles tipped with luminous whip blades.
 */
public class LatexLeviathanModel<S extends LivingEntityRenderState> extends EntityModel<S> {
    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(ModIdsV2.id(ModIdsV2.LATEX_LEVIATHAN), "main");

    public static final Identifier TEXTURE =
            ModIdsV2.id("textures/entity/" + ModIdsV2.LATEX_LEVIATHAN + ".png");

    public static final Identifier EMISSIVE_TEXTURE =
            ModIdsV2.id("textures/entity/" + ModIdsV2.LATEX_LEVIATHAN + "_emissive.png");

    /**
     * Optional render-state contract implemented by {@code LatexLeviathanRenderState} so
     * {@link #setupAnim(LivingEntityRenderState)} automatically reads boss combat timers and phase.
     */
    public interface LeviathanAnimState {
        /** Active attack / slam timer in ticks ({@code 0.0F} when idle). */
        float getAttackTimer();

        /** Zero-based boss phase index ({@code 0} = Phase 1, {@code 1} = Phase 2, {@code 2} = Phase 3). */
        int getPhaseIndex();

        /** Optional roar progress {@code 0..1}. */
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
                PartPose.offset(0.0F, 24.0F, 0.0F));

        PartDefinition lowerAbdomen = root.addOrReplaceChild(
                "lower_abdomen",
                CubeListBuilder.create()
                        .texOffs(188, 21).addBox(-7.0F, 3.0F, -6.0F, 14.0F, 9.0F, 11.0F)
                        .texOffs(128, 0).addBox(-9.0F, -8.0F, -7.0F, 18.0F, 11.0F, 12.0F)
                        .texOffs(50, 65).addBox(-11.0F, -1.0F, -8.0F, 22.0F, 3.0F, 2.0F)
                        .texOffs(50, 65).addBox(-11.0F, -1.0F, 4.0F, 22.0F, 3.0F, 2.0F)
                        .texOffs(128, 23).addBox(-10.0F, -1.0F, -7.0F, 2.0F, 3.0F, 14.0F)
                        .texOffs(128, 23).addBox(8.0F, -1.0F, -7.0F, 2.0F, 3.0F, 14.0F)
                        .texOffs(72, 41).addBox(-2.0F, 12.0F, -2.0F, 4.0F, 7.0F, 4.0F)
                        .texOffs(150, 54).addBox(-6.0F, 12.0F, -3.0F, 3.0F, 5.0F, 3.0F)
                        .texOffs(150, 54).addBox(3.0F, 12.0F, -3.0F, 3.0F, 5.0F, 3.0F),
                PartPose.offset(0.0F, -20.0F, 2.0F));

        PartDefinition torso = lowerAbdomen.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-11.0F, -22.0F, -3.0F, 22.0F, 22.0F, 12.0F)
                        .texOffs(228, 0).addBox(-12.0F, -22.0F, -8.0F, 7.0F, 16.0F, 5.0F)
                        .texOffs(228, 0).mirror(true).addBox(5.0F, -22.0F, -8.0F, 7.0F, 16.0F, 5.0F)
                        .mirror(false)
                        .texOffs(0, 50).addBox(-10.0F, -6.0F, -8.0F, 20.0F, 6.0F, 5.0F)
                        .texOffs(50, 56).addBox(-11.0F, -23.0F, -8.0F, 22.0F, 4.0F, 5.0F)
                        // Containment steel bands
                        .texOffs(50, 65).addBox(-11.0F, -5.0F, -9.0F, 22.0F, 3.0F, 2.0F)
                        .texOffs(50, 65).addBox(-11.0F, -5.0F, 8.0F, 22.0F, 3.0F, 2.0F)
                        .texOffs(128, 23).addBox(-13.0F, -5.0F, -7.0F, 2.0F, 3.0F, 14.0F)
                        .texOffs(128, 23).addBox(11.0F, -5.0F, -7.0F, 2.0F, 3.0F, 14.0F)
                        .texOffs(50, 65).addBox(-11.0F, -19.0F, 8.0F, 22.0F, 3.0F, 2.0F)
                        .texOffs(128, 23).addBox(-13.0F, -19.0F, -7.0F, 2.0F, 3.0F, 14.0F)
                        .texOffs(128, 23).addBox(11.0F, -19.0F, -7.0F, 2.0F, 3.0F, 14.0F)
                        // 3 Layered bio-luminescent dorsal spine fins
                        .texOffs(52, 41).addBox(-2.0F, -23.5F, 9.0F, 4.0F, 7.0F, 6.0F)
                        .texOffs(52, 41).addBox(-2.0F, -15.5F, 9.0F, 4.0F, 7.0F, 6.0F)
                        .texOffs(52, 41).addBox(-2.0F, -7.5F, 8.5F, 4.0F, 7.0F, 6.0F),
                PartPose.offsetAndRotation(0.0F, -8.0F, -2.0F, -0.0698F, 0.0F, 0.0F));

        torso.addOrReplaceChild(
                "shoulder_left",
                CubeListBuilder.create()
                        .texOffs(188, 0).addBox(-7.0F, -4.0F, -6.0F, 8.0F, 9.0F, 12.0F)
                        .texOffs(128, 23).addBox(-8.2F, -1.0F, -7.0F, 2.0F, 3.0F, 14.0F)
                        .texOffs(216, 41).addBox(-9.5F, -9.5F, -4.5F, 4.0F, 7.0F, 4.0F)
                        .texOffs(216, 41).addBox(-8.5F, -8.5F, 1.5F, 4.0F, 7.0F, 4.0F)
                        .texOffs(150, 54).addBox(-6.5F, 5.0F, -2.0F, 3.0F, 5.0F, 3.0F),
                PartPose.offsetAndRotation(-12.0F, -19.0F, 1.0F, 0.0F, 0.0F, -0.3142F));

        torso.addOrReplaceChild(
                "shoulder_right",
                CubeListBuilder.create()
                        .texOffs(188, 0).mirror(true).addBox(-1.0F, -4.0F, -6.0F, 8.0F, 9.0F, 12.0F)
                        .mirror(false)
                        .texOffs(128, 23).addBox(6.2F, -1.0F, -7.0F, 2.0F, 3.0F, 14.0F)
                        .texOffs(216, 41).addBox(5.5F, -9.5F, -4.5F, 4.0F, 7.0F, 4.0F)
                        .texOffs(216, 41).addBox(4.5F, -8.5F, 1.5F, 4.0F, 7.0F, 4.0F)
                        .texOffs(150, 54).addBox(3.5F, 5.0F, -2.0F, 3.0F, 5.0F, 3.0F),
                PartPose.offsetAndRotation(12.0F, -19.0F, 1.0F, 0.0F, 0.0F, 0.3142F));

        // Exposed abyssal pulsing chest core + reinforced containment cage ribs
        torso.addOrReplaceChild(
                "chest_core",
                CubeListBuilder.create()
                        .texOffs(98, 40).addBox(-5.0F, -5.0F, -4.0F, 10.0F, 10.0F, 6.0F)
                        .texOffs(238, 21).addBox(-6.0F, -6.0F, -5.0F, 2.0F, 12.0F, 2.0F)
                        .texOffs(238, 21).addBox(4.0F, -6.0F, -5.0F, 2.0F, 12.0F, 2.0F)
                        .texOffs(178, 63).addBox(-6.0F, -6.0F, -5.0F, 12.0F, 2.0F, 2.0F)
                        .texOffs(178, 63).addBox(-6.0F, 4.0F, -5.0F, 12.0F, 2.0F, 2.0F),
                PartPose.offset(0.0F, -12.0F, -6.0F));

        PartDefinition collarRing = torso.addOrReplaceChild(
                "collar_ring",
                CubeListBuilder.create()
                        .texOffs(0, 61).addBox(-11.0F, -4.0F, -9.0F, 22.0F, 5.0F, 3.0F)
                        .texOffs(0, 61).addBox(-11.0F, -4.0F, 6.0F, 22.0F, 5.0F, 3.0F)
                        .texOffs(68, 24).addBox(-11.0F, -4.0F, -6.0F, 3.0F, 5.0F, 12.0F)
                        .texOffs(68, 24).addBox(8.0F, -4.0F, -6.0F, 3.0F, 5.0F, 12.0F)
                        .texOffs(246, 29).addBox(-10.0F, -4.0F, -11.0F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(8.0F, -4.0F, -11.0F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(-13.0F, -4.0F, -1.0F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(11.0F, -4.0F, -1.0F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(-10.0F, -4.0F, 9.0F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(8.0F, -4.0F, 9.0F, 2.0F, 3.0F, 2.0F),
                PartPose.offset(0.0F, -24.0F, 0.0F));

        collarRing.addOrReplaceChild(
                "shackle_left",
                CubeListBuilder.create()
                        .texOffs(246, 21).addBox(-1.5F, 0.0F, -1.0F, 3.0F, 6.0F, 2.0F)
                        .texOffs(246, 21).addBox(-2.0F, 5.5F, -1.0F, 3.0F, 6.0F, 2.0F)
                        .texOffs(246, 21).addBox(-1.5F, 11.0F, -1.0F, 3.0F, 6.0F, 2.0F),
                PartPose.offsetAndRotation(-11.0F, 0.0F, -4.0F, 0.0F, 0.0F, 0.2443F));

        collarRing.addOrReplaceChild(
                "shackle_right",
                CubeListBuilder.create()
                        .texOffs(246, 21).addBox(-1.5F, 0.0F, -1.0F, 3.0F, 6.0F, 2.0F)
                        .texOffs(246, 21).addBox(-1.0F, 5.5F, -1.0F, 3.0F, 6.0F, 2.0F)
                        .texOffs(246, 21).addBox(-1.5F, 11.0F, -1.0F, 3.0F, 6.0F, 2.0F),
                PartPose.offsetAndRotation(11.0F, 0.0F, -4.0F, 0.0F, 0.0F, -0.2443F));

        // 6-eyed abyssal boss head + glowing inner throat maw + riveted brow/cheek plates + fangs
        PartDefinition head = torso.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(68, 0).addBox(-8.0F, -13.0F, -9.0F, 16.0F, 10.0F, 14.0F)
                        .texOffs(104, 56).addBox(-9.0F, -14.0F, -10.0F, 18.0F, 4.0F, 5.0F)
                        .texOffs(160, 23).addBox(-10.0F, -10.0F, -8.0F, 2.0F, 7.0F, 10.0F)
                        .texOffs(160, 23).mirror(true).addBox(8.0F, -10.0F, -8.0F, 2.0F, 7.0F, 10.0F)
                        .mirror(false)
                        // Glowing inner throat/maw core revealed when roaring
                        .texOffs(150, 63).addBox(-5.0F, -5.0F, -6.5F, 10.0F, 4.0F, 4.0F)
                        // Upper fangs
                        .texOffs(246, 29).addBox(-6.5F, -3.2F, -9.2F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(4.5F, -3.2F, -9.2F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(-3.0F, -3.0F, -9.2F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(1.0F, -3.0F, -9.2F, 2.0F, 3.0F, 2.0F),
                PartPose.offset(0.0F, -28.0F, -1.0F));

        head.addOrReplaceChild(
                "jaw",
                CubeListBuilder.create()
                        .texOffs(0, 34).addBox(-7.0F, 1.0F, -9.0F, 14.0F, 4.0F, 12.0F)
                        .texOffs(130, 40).addBox(-9.0F, 0.0F, -8.0F, 2.0F, 5.0F, 9.0F)
                        .texOffs(130, 40).mirror(true).addBox(7.0F, 0.0F, -8.0F, 2.0F, 5.0F, 9.0F)
                        .mirror(false)
                        .texOffs(246, 29).addBox(-5.2F, -1.5F, -9.0F, 2.0F, 3.0F, 2.0F)
                        .texOffs(246, 29).addBox(3.2F, -1.5F, -9.0F, 2.0F, 3.0F, 2.0F),
                PartPose.offsetAndRotation(0.0F, -3.0F, 0.0F, -0.2094F, 0.0F, 0.0F));

        // Horned abyssal crown + glowing fractured cyan containment halo spikes
        head.addOrReplaceChild(
                "crest_crown",
                CubeListBuilder.create()
                        .texOffs(238, 35).addBox(-2.0F, -8.0F, -2.0F, 4.0F, 8.0F, 5.0F)
                        .texOffs(232, 48).addBox(-6.5F, -7.0F, -1.0F, 3.0F, 7.0F, 4.0F)
                        .texOffs(232, 48).addBox(3.5F, -7.0F, -1.0F, 3.0F, 7.0F, 4.0F)
                        .texOffs(216, 52).addBox(-11.5F, -6.0F, 0.5F, 3.0F, 6.0F, 3.0F)
                        .texOffs(216, 52).addBox(8.5F, -6.0F, 0.5F, 3.0F, 6.0F, 3.0F)
                        .texOffs(216, 52).addBox(-1.5F, -13.5F, 1.0F, 3.0F, 6.0F, 3.0F),
                PartPose.offsetAndRotation(0.0F, -13.0F, 0.0F, 0.2793F, 0.0F, 0.0F));

        // 8 Articulated 3-segment bio-veined tentacles with steel restraint cuffs & luminous blades
        addTentacle(torso, "tentacle_fl", true,  -12.0F, -8.0F, -2.0F, -0.1396F,  0.4887F, -0.3840F,  0.4189F,  0.4887F,  0.3142F,  0.3840F);
        addTentacle(torso, "tentacle_fr", false,  12.0F, -8.0F, -2.0F, -0.1396F, -0.4887F,  0.3840F, -0.4189F, -0.4887F, -0.3142F, -0.3840F);
        addTentacle(torso, "tentacle_ml", true,  -13.0F, -1.0F,  3.0F,  0.0000F,  0.1396F,  0.1745F,  0.2793F, -0.3840F,  0.2443F, -0.3142F);
        addTentacle(torso, "tentacle_mr", false,  13.0F, -1.0F,  3.0F,  0.0000F, -0.1396F, -0.1745F, -0.2793F,  0.3840F, -0.2443F,  0.3142F);
        addTentacle(lowerAbdomen, "tentacle_bl", true,  -9.0F,  1.0F, 2.0F, 0.0F, -0.2793F,  0.6283F,  0.2094F, -0.4538F,  0.3142F, -0.2094F);
        addTentacle(lowerAbdomen, "tentacle_br", false,  9.0F,  1.0F, 2.0F, 0.0F,  0.2793F, -0.6283F, -0.2094F,  0.4538F, -0.3142F,  0.2094F);
        addTentacle(lowerAbdomen, "tentacle_rl", true,  -6.0F, -4.0F, 6.0F, 0.0F, -1.1868F, -0.4189F, -0.2443F, -0.5236F, -0.1745F, -0.4887F);
        addTentacle(lowerAbdomen, "tentacle_rr", false,  6.0F, -4.0F, 6.0F, 0.0F,  1.1868F,  0.4189F,  0.2443F,  0.5236F,  0.1745F,  0.4887F);

        return LayerDefinition.create(meshDefinition, 256, 256);
    }

    private static void addTentacle(
            PartDefinition parent,
            String prefix,
            boolean leftSide,
            float bx, float by, float bz,
            float brx, float bry, float brz,
            float mry, float mrz,
            float tryRot, float trzRot) {
        float xBase = leftSide ? -16.0F : 0.0F;
        float xCuff1 = leftSide ? -15.0F : 11.0F;
        float xMidOff = leftSide ? -15.0F : 15.0F;
        float xMid = leftSide ? -14.0F : 0.0F;
        float xCuff2 = leftSide ? -13.0F : 10.0F;
        float xTipOff = leftSide ? -13.0F : 13.0F;
        float xTip = leftSide ? -11.0F : 0.0F;
        float xBlade = leftSide ? -17.0F : 11.0F;
        float xBarb = leftSide ? -15.0F : 11.0F;

        PartDefinition base = parent.addOrReplaceChild(
                prefix + "_base",
                CubeListBuilder.create()
                        .texOffs(172, 41).addBox(xBase, -3.0F, -3.0F, 16.0F, 6.0F, 6.0F)
                        .texOffs(98, 24).addBox(xCuff1, -4.0F, -4.0F, 4.0F, 8.0F, 8.0F),
                PartPose.offsetAndRotation(bx, by, bz, brx, bry, brz));

        PartDefinition mid = base.addOrReplaceChild(
                prefix + "_mid",
                CubeListBuilder.create()
                        .texOffs(172, 53).addBox(xMid, -3.0F, -2.0F, 14.0F, 5.0F, 5.0F)
                        .texOffs(152, 40).addBox(xCuff2, -4.0F, -3.0F, 3.0F, 7.0F, 7.0F),
                PartPose.offsetAndRotation(xMidOff, 0.0F, 0.0F, 0.0F, mry, mrz));

        mid.addOrReplaceChild(
                prefix + "_tip",
                CubeListBuilder.create()
                        .texOffs(210, 61).addBox(xTip, -2.0F, -2.0F, 11.0F, 4.0F, 4.0F)
                        .texOffs(52, 34).addBox(xBlade, -2.0F, -1.0F, 6.0F, 3.0F, 2.0F)
                        .texOffs(72, 52).addBox(xBarb, 1.0F, -1.0F, 4.0F, 2.0F, 2.0F),
                PartPose.offsetAndRotation(xTipOff, 0.0F, 0.0F, 0.0F, tryRot, trzRot));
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
                roarProgress,
                state.deathTime);
    }

    /** Backwards-compatible overload driving all serpent-boss coil, roar, and slam animations. */
    public void setupLeviathanAnim(
            float ageInTicks,
            float yRotDeg,
            float xRotDeg,
            float walkPos,
            float walkSpeed,
            float attackTimer,
            int phaseIndex,
            float roarProgress) {
        setupLeviathanAnim(ageInTicks, yRotDeg, xRotDeg, walkPos, walkSpeed, attackTimer, phaseIndex, roarProgress, 0.0F);
    }

    /**
     * Drives undulating serpent-boss spinal coil kinematics, dramatic cobra roar telegraph,
     * writhing 3-segment tentacle waves, pulsing chest core, dangling shackles, heavy slam pose,
     * and death coil collapse.
     */
    public void setupLeviathanAnim(
            float ageInTicks,
            float yRotDeg,
            float xRotDeg,
            float walkPos,
            float walkSpeedRaw,
            float attackTimerRaw,
            int phaseIndexRaw,
            float roarProgressRaw,
            float deathTime) {
        float age = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;
        float walkSpeed = Math.clamp(Float.isFinite(walkSpeedRaw) ? walkSpeedRaw : 0.0F, 0.0F, 1.0F);
        float attackTimer = Math.max(0.0F, Float.isFinite(attackTimerRaw) ? attackTimerRaw : 0.0F);
        int phaseIndex = Math.clamp(phaseIndexRaw, 0, 2);
        float roarProgress = Math.clamp(Float.isFinite(roarProgressRaw) ? roarProgressRaw : 0.0F, 0.0F, 1.0F);

        float phaseTempo = 1.0F + 0.35F * phaseIndex;
        float t = age * 0.12F * phaseTempo;
        float coilAmp = 1.0F + 0.25F * phaseIndex + 0.35F * walkSpeed;

        // Traveling S-curve undulating serpent-boss spinal coil (lowerAbdomen -> torso -> collar -> head)
        float coil0 = Mth.sin(t * 0.90F);
        float coil1 = Mth.sin(t * 0.90F - 0.75F);
        float coil2 = Mth.sin(t * 0.90F - 1.50F);

        this.lowerAbdomen.y += Mth.sin(t * 0.85F) * 1.55F;
        this.lowerAbdomen.x += coil0 * 1.4F * coilAmp;
        this.lowerAbdomen.zRot += coil0 * 0.065F * coilAmp;
        this.lowerAbdomen.yRot += Mth.cos(t * 0.70F) * 0.08F * coilAmp;

        this.torso.xRot += Mth.sin(t * 0.75F) * 0.055F + Mth.cos(walkPos * 0.35F) * 0.05F * walkSpeed;
        this.torso.zRot += coil1 * 0.075F * coilAmp;
        this.torso.yRot += Mth.cos(t * 0.70F - 0.7F) * 0.095F * coilAmp;
        this.collarRing.zRot += coil2 * 0.05F * coilAmp;

        // Head tracking + crest flare sway
        this.head.yRot += Math.clamp(yRotDeg, -45.0F, 45.0F) * Mth.DEG_TO_RAD * 0.75F + coil2 * 0.06F;
        this.head.xRot += Math.clamp(xRotDeg, -25.0F, 25.0F) * Mth.DEG_TO_RAD * 0.65F;
        this.crestCrown.xRot += Mth.sin(t * 1.3F) * 0.08F;

        // Pulsing exposed goo chest core (faster & more intense during roar/later phases)
        float corePulse = 1.0F + (0.06F + 0.035F * phaseIndex + roarProgress * 0.09F) * Mth.sin(t * 2.6F);
        this.chestCore.xScale = corePulse;
        this.chestCore.yScale = corePulse;
        this.chestCore.zScale = 1.0F + (0.12F + roarProgress * 0.14F) * Mth.sin(t * 2.6F);

        // Dangling broken shackles swing with torso inertia
        this.shackleLeft.zRot += Mth.sin(t * 1.4F + 0.4F) * 0.18F + coil1 * 0.08F;
        this.shackleRight.zRot -= Mth.sin(t * 1.4F + 1.2F) * 0.18F - coil1 * 0.08F;

        // Attack slam kinematics
        float slamWave = 0.0F;
        if (attackTimer > 0.0F) {
            float norm = Math.clamp(attackTimer / 20.0F, 0.0F, 1.0F);
            slamWave = Mth.sin(norm * Mth.PI);
            this.torso.xRot += slamWave * 0.30F;
            this.lowerAbdomen.y += slamWave * 2.4F;
        }

        // Cobra roar telegraph: spine rears high, jaw unhinges wide, crown & tentacles flare
        float jawOpen = Math.max(roarProgress, slamWave * 0.75F);
        this.jaw.xRot += 0.12F + 0.08F * Mth.sin(t * 1.8F) + jawOpen * 0.78F;
        if (roarProgress > 0.01F) {
            float roarTremor = Mth.sin(age * 1.6F) * 0.045F * roarProgress;
            this.lowerAbdomen.y -= roarProgress * 2.6F;
            this.torso.xRot -= roarProgress * 0.22F;
            this.head.xRot -= roarProgress * 0.34F + roarTremor;
            this.head.zRot += roarTremor;
            this.crestCrown.xRot -= roarProgress * 0.24F;
        }

        float amp = 0.18F + 0.06F * phaseIndex + 0.12F * walkSpeed;
        for (int i = 0; i < 8; i++) {
            float ph = i * 0.85F;
            float s = this.tentSign[i];
            if (!this.tentIsRear[i]) {
                float w0 = Mth.sin(t * 1.35F + ph);
                float w1 = Mth.sin(t * 1.35F + ph - 0.9F);
                float w2 = Mth.sin(t * 1.35F + ph - 1.8F);

                this.tentBase[i].yRot += s * w0 * amp * 0.85F - s * roarProgress * 0.28F;
                this.tentBase[i].zRot += s * Mth.cos(t * 1.1F + ph) * amp * 0.7F - s * roarProgress * 0.26F;

                this.tentMid[i].yRot += s * w1 * amp * 1.15F;
                this.tentMid[i].zRot += s * Mth.cos(t * 1.1F + ph - 0.9F) * amp * 0.95F - s * roarProgress * 0.18F;

                this.tentTip[i].yRot += s * w2 * amp * 1.45F;
                this.tentTip[i].zRot += s * Mth.cos(t * 1.1F + ph - 1.8F) * amp * 1.25F;

                if (slamWave > 0.001F && i < 4) {
                    this.tentBase[i].yRot += s * slamWave * 0.38F;
                    this.tentBase[i].zRot += s * slamWave * 0.46F;
                    this.tentMid[i].zRot += s * slamWave * 0.40F;
                    this.tentTip[i].zRot += s * slamWave * 0.30F;
                }
            } else {
                float w0 = Mth.sin(t * 1.45F + ph);
                float w1 = Mth.sin(t * 1.45F + ph - 1.0F);
                float w2 = Mth.sin(t * 1.45F + ph - 2.0F);

                this.tentBase[i].zRot += s * (w0 * amp * 0.9F + slamWave * 0.44F - roarProgress * 0.32F);
                this.tentBase[i].yRot += s * Mth.cos(t * 1.0F + ph) * amp * 0.55F;

                this.tentMid[i].zRot += s * (w1 * amp * 1.2F + slamWave * 0.36F);
                this.tentTip[i].zRot += s * (w2 * amp * 1.5F + slamWave * 0.26F);
            }
        }

        // Boss death collapse: downward serpentine slump & limp tentacles
        if (deathTime > 0.0F) {
            float d = Math.clamp(deathTime / 24.0F, 0.0F, 1.0F);
            this.lowerAbdomen.y += d * 12.0F;
            this.torso.xRot += d * 0.65F;
            this.head.xRot += d * 0.45F;
            this.jaw.xRot += d * 0.40F;
        }
    }

    public ModelPart getLowerAbdomen() {
        return this.lowerAbdomen;
    }

    public ModelPart getTorso() {
        return this.torso;
    }

    public ModelPart getChestCore() {
        return this.chestCore;
    }

    public ModelPart getJaw() {
        return this.jaw;
    }
}
