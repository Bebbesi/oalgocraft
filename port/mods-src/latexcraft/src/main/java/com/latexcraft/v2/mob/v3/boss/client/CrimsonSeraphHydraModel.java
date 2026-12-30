package com.latexcraft.v2.mob.v3.boss.client;

import com.latexcraft.v2.mob.v3.boss.CrimsonSeraphHydraMath;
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
 * Articulated MC 26.4 {@link EntityModel} for Boss 4: {@code latexcraft:crimson_seraph_hydra}
 * using a dedicated non-overlapping {@code 128×128} Box UV atlas plus Bliss-calibrated emissive
 * overlay.
 *
 * <p>Anatomy:
 * <ul>
 *   <li>Glossy-obsidian &amp; crimson seraphic armored pelvis/torso with pulsing ruby chest core
 *       and rotating radiant crimson seraph halo.</li>
 *   <li><b>3 articulated multi-segment serpent-seraph necks &amp; heads</b> (left, center alpha,
 *       right: {@code base -> mid -> head -> jaw}, 12 head/neck/jaw bones) with crimson horns.</li>
 *   <li><b>Twin articulated 3-segment feathered-crimson wings</b> ({@code base -> mid -> tip}
 *       left/right, 6 wing bones) with layered feather plumes for wing gusts &amp; hovering dives.</li>
 *   <li><b>6 articulated 3-segment trailing whip-tentacles</b> (18 tentacle bones) trailing from
 *       the lower pelvis with phase-offset sinusoidal traveling waves.</li>
 * </ul>
 */
public class CrimsonSeraphHydraModel<S extends LivingEntityRenderState> extends EntityModel<S> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(Identifier.fromNamespaceAndPath("latexcraft", "crimson_seraph_hydra"), "main");

    public static final Identifier TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/crimson_seraph_hydra.png");

    public static final Identifier EMISSIVE_TEXTURE =
            Identifier.fromNamespaceAndPath("latexcraft", "textures/entity/v3/crimson_seraph_hydra_emissive.png");

    public interface HydraAnimState {
        int getPhaseIndex();

        int getActionState();

        float getActionProgress();

        int getActiveHeadSlot();

        float getRoarProgress();

        float getHoverBlend();
    }

    private final ModelPart rootPart;
    private final ModelPart pelvis;
    private final ModelPart torso;
    private final ModelPart chestCore;
    private final ModelPart seraphHalo;

    // 3 articulated multi-segment serpent necks + heads + jaws (0=left, 1=center, 2=right)
    private final ModelPart[] neckBase = new ModelPart[3];
    private final ModelPart[] neckMid = new ModelPart[3];
    private final ModelPart[] head = new ModelPart[3];
    private final ModelPart[] jaw = new ModelPart[3];

    // Twin 3-segment feathered-crimson wings (0=left, 1=right)
    private final ModelPart wingLeftBase;
    private final ModelPart wingLeftMid;
    private final ModelPart wingLeftTip;
    private final ModelPart wingRightBase;
    private final ModelPart wingRightMid;
    private final ModelPart wingRightTip;

    // 6 articulated 3-segment trailing whip-tentacles (18 bones)
    private final ModelPart[] whipBase = new ModelPart[6];
    private final ModelPart[] whipMid = new ModelPart[6];
    private final ModelPart[] whipTip = new ModelPart[6];
    private final float[] whipSideSign = {-1.0F, 1.0F, -1.0F, 1.0F, -1.0F, 1.0F};

    public CrimsonSeraphHydraModel(ModelPart root) {
        super(root);
        this.rootPart = root.getChild("root");
        this.pelvis = this.rootPart.getChild("pelvis");
        this.torso = this.pelvis.getChild("torso");
        this.chestCore = this.torso.getChild("chest_core");
        this.seraphHalo = this.torso.getChild("seraph_halo");

        String[] headTags = {"left", "center", "right"};
        for (int i = 0; i < 3; i++) {
            this.neckBase[i] = this.torso.getChild("neck_" + headTags[i] + "_base");
            this.neckMid[i] = this.neckBase[i].getChild("neck_" + headTags[i] + "_mid");
            this.head[i] = this.neckMid[i].getChild("head_" + headTags[i]);
            this.jaw[i] = this.head[i].getChild("jaw_" + headTags[i]);
        }

        this.wingLeftBase = this.torso.getChild("wing_left_base");
        this.wingLeftMid = this.wingLeftBase.getChild("wing_left_mid");
        this.wingLeftTip = this.wingLeftMid.getChild("wing_left_tip");

        this.wingRightBase = this.torso.getChild("wing_right_base");
        this.wingRightMid = this.wingRightBase.getChild("wing_right_mid");
        this.wingRightTip = this.wingRightMid.getChild("wing_right_tip");

        for (int i = 0; i < 6; i++) {
            String pfx = "whip_" + (i + 1);
            this.whipBase[i] = this.pelvis.getChild(pfx + "_base");
            this.whipMid[i] = this.whipBase[i].getChild(pfx + "_mid");
            this.whipTip[i] = this.whipMid[i].getChild(pfx + "_tip");
        }
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition partDef = mesh.getRoot();

        PartDefinition root = partDef.addOrReplaceChild(
                "root",
                CubeListBuilder.create(),
                PartPose.offset(0.0F, 24.0F, 0.0F)
        );

        // Lower seraphic serpentine pelvis & obsidian skirt plates (non-overlapping UV regions)
        PartDefinition pelvis = root.addOrReplaceChild(
                "pelvis",
                CubeListBuilder.create()
                        .texOffs(48, 0).addBox(-6.0F, -10.0F, -4.0F, 12.0F, 10.0F, 8.0F)
                        .texOffs(80, 68).addBox(-4.0F, 0.0F, -2.0F, 8.0F, 8.0F, 4.0F),
                PartPose.offset(0.0F, -16.0F, 0.0F)
        );

        // Armored glossy-obsidian & crimson seraph torso + dorsal spine crest fins
        PartDefinition torso = pelvis.addOrReplaceChild(
                "torso",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-7.0F, -14.0F, -5.0F, 14.0F, 14.0F, 10.0F)
                        .texOffs(48, 18).addBox(-11.0F, -14.5F, -3.5F, 6.0F, 6.0F, 6.0F)
                        .texOffs(48, 18).mirror(true).addBox(5.0F, -14.5F, -3.5F, 6.0F, 6.0F, 6.0F)
                        .mirror(false)
                        .texOffs(64, 68).addBox(-1.0F, -13.0F, 5.2F, 2.0F, 6.0F, 5.0F)
                        .texOffs(64, 68).addBox(-1.0F, -6.5F, 5.2F, 2.0F, 6.0F, 5.0F),
                PartPose.offsetAndRotation(0.0F, -10.0F, 0.0F, 0.06F, 0.0F, 0.0F)
        );

        // Pulsing crimson heart core framed cleanly in front of sternum (zero Z-fighting with torso)
        torso.addOrReplaceChild(
                "chest_core",
                CubeListBuilder.create()
                        .texOffs(88, 0).addBox(-3.0F, -3.0F, -2.0F, 6.0F, 6.0F, 4.0F)
                        .texOffs(108, 0).addBox(-5.1F, -4.0F, -1.0F, 2.0F, 8.0F, 2.0F)
                        .texOffs(108, 0).addBox(3.1F, -4.0F, -1.0F, 2.0F, 8.0F, 2.0F),
                PartPose.offset(0.0F, -8.0F, -5.4F)
        );

        // Radiant crimson seraph halo ring hovering cleanly behind upper back
        torso.addOrReplaceChild(
                "seraph_halo",
                CubeListBuilder.create()
                        .texOffs(88, 10).addBox(-5.0F, -9.0F, -1.0F, 10.0F, 2.0F, 2.0F)
                        .texOffs(88, 10).addBox(-5.0F, 7.0F, -1.0F, 10.0F, 2.0F, 2.0F)
                        .texOffs(108, 0).addBox(-9.0F, -4.0F, -1.0F, 2.0F, 8.0F, 2.0F)
                        .texOffs(108, 0).addBox(7.0F, -4.0F, -1.0F, 2.0F, 8.0F, 2.0F)
                        // 4 radiant crown spikes around halo
                        .texOffs(36, 68).addBox(-1.0F, -14.2F, -1.0F, 2.0F, 5.0F, 2.0F)
                        .texOffs(36, 68).addBox(-1.0F, 9.2F, -1.0F, 2.0F, 5.0F, 2.0F)
                        .texOffs(36, 68).addBox(-11.2F, -2.5F, -1.0F, 2.0F, 5.0F, 2.0F)
                        .texOffs(36, 68).addBox(9.2F, -2.5F, -1.0F, 2.0F, 5.0F, 2.0F),
                PartPose.offset(0.0F, -17.0F, 7.8F)
        );

        // 3 Articulated Serpent-Seraph Necks + Heads + Jaws (Left, Center Alpha, Right)
        addSerpentHead(torso, "left", -6.2F, -13.5F, -1.5F, 0.14F, 0.36F, -0.34F, false);
        addSerpentHead(torso, "center", 0.0F, -14.2F, -2.0F, 0.05F, 0.0F, 0.0F, true);
        addSerpentHead(torso, "right", 6.2F, -13.5F, -1.5F, 0.14F, -0.36F, 0.34F, false);

        // Twin Articulated 3-Segment Feathered-Crimson Wings
        addFeatheredWing(torso, true);
        addFeatheredWing(torso, false);

        // 6 Articulated 3-Segment Trailing Whip-Tentacles (18 bones) anchored around lower pelvis
        addWhipTentacle(pelvis, "whip_1", -5.2F, -1.0F, -2.2F,  0.32F,  0.35F,  0.42F);
        addWhipTentacle(pelvis, "whip_2",  5.2F, -1.0F, -2.2F,  0.32F, -0.35F, -0.42F);
        addWhipTentacle(pelvis, "whip_3", -5.5F, -2.0F,  1.8F,  0.52F,  0.18F,  0.34F);
        addWhipTentacle(pelvis, "whip_4",  5.5F, -2.0F,  1.8F,  0.52F, -0.18F, -0.34F);
        addWhipTentacle(pelvis, "whip_5", -2.8F, -2.5F,  4.2F,  0.74F,  0.08F,  0.16F);
        addWhipTentacle(pelvis, "whip_6",  2.8F, -2.5F,  4.2F,  0.74F, -0.08F, -0.16F);

        return LayerDefinition.create(mesh, 128, 128);
    }

    private static void addSerpentHead(
            PartDefinition torso,
            String tag,
            float bx, float by, float bz,
            float brx, float bry, float brz,
            boolean isCenterAlpha
    ) {
        PartDefinition nBase = torso.addOrReplaceChild(
                "neck_" + tag + "_base",
                CubeListBuilder.create()
                        .texOffs(72, 24).addBox(-2.5F, -10.0F, -2.5F, 5.0F, 10.0F, 5.0F),
                PartPose.offsetAndRotation(bx, by, bz, brx, bry, brz)
        );

        PartDefinition nMid = nBase.addOrReplaceChild(
                "neck_" + tag + "_mid",
                CubeListBuilder.create()
                        .texOffs(92, 24).addBox(-2.0F, -9.0F, -2.0F, 4.0F, 9.0F, 4.0F),
                PartPose.offsetAndRotation(0.0F, -9.5F, 0.0F, 0.16F, 0.0F, -brz * 0.45F)
        );

        CubeListBuilder headCubes = CubeListBuilder.create()
                .texOffs(0, 24).addBox(-4.0F, -6.0F, -7.5F, 8.0F, 6.0F, 10.0F)
                .texOffs(72, 18).addBox(-2.5F, -1.8F, -6.2F, 5.0F, 2.0F, 4.0F)
                // Twin swept crimson horns
                .texOffs(36, 24).addBox(-4.4F, -11.6F, -1.0F, 2.0F, 6.0F, 2.0F)
                .texOffs(36, 24).addBox(2.4F, -11.6F, -1.0F, 2.0F, 6.0F, 2.0F);
        if (isCenterAlpha) {
            // Center alpha head wears an elevated crimson seraph diadem crest
            headCubes.texOffs(48, 68).addBox(-2.0F, -12.8F, -3.2F, 4.0F, 7.0F, 3.0F);
        }

        PartDefinition headPart = nMid.addOrReplaceChild(
                "head_" + tag,
                headCubes,
                PartPose.offsetAndRotation(0.0F, -8.5F, -0.5F, -0.22F, 0.0F, -brz * 0.40F)
        );

        headPart.addOrReplaceChild(
                "jaw_" + tag,
                CubeListBuilder.create()
                        .texOffs(0, 40).addBox(-3.5F, 0.0F, -7.0F, 7.0F, 3.0F, 9.0F),
                PartPose.offsetAndRotation(0.0F, -0.2F, 0.2F, 0.14F, 0.0F, 0.0F)
        );
    }

    private static void addFeatheredWing(PartDefinition torso, boolean left) {
        String side = left ? "left" : "right";
        float s = left ? -1.0F : 1.0F;

        PartDefinition wBase = torso.addOrReplaceChild(
                "wing_" + side + "_base",
                CubeListBuilder.create()
                        .texOffs(0, 52).mirror(!left).addBox(left ? -14.0F : 0.0F, -4.0F, -1.0F, 14.0F, 10.0F, 2.0F)
                        .mirror(false)
                        // Lower secondary feather tier offset in Z to guarantee zero coplanar Z-fighting
                        .texOffs(100, 52).mirror(!left).addBox(left ? -12.0F : 2.0F, 5.2F, 0.6F, 10.0F, 6.0F, 1.0F)
                        .mirror(false),
                PartPose.offsetAndRotation(s * 6.8F, -11.5F, 4.4F, 0.10F, s * 0.34F, s * 0.24F)
        );

        PartDefinition wMid = wBase.addOrReplaceChild(
                "wing_" + side + "_mid",
                CubeListBuilder.create()
                        .texOffs(32, 52).mirror(!left).addBox(left ? -16.0F : 0.0F, -5.0F, -1.0F, 16.0F, 12.0F, 2.0F)
                        .mirror(false)
                        .texOffs(100, 52).mirror(!left).addBox(left ? -14.0F : 4.0F, 6.2F, 0.6F, 10.0F, 6.0F, 1.0F)
                        .mirror(false),
                PartPose.offsetAndRotation(s * 13.6F, -0.5F, 0.0F, 0.0F, s * -0.22F, s * -0.18F)
        );

        wMid.addOrReplaceChild(
                "wing_" + side + "_tip",
                CubeListBuilder.create()
                        .texOffs(68, 52).mirror(!left).addBox(left ? -14.0F : 0.0F, -4.0F, -1.0F, 14.0F, 10.0F, 2.0F)
                        .mirror(false),
                PartPose.offsetAndRotation(s * 15.6F, -0.8F, 0.0F, 0.0F, s * -0.16F, s * -0.22F)
        );
    }

    private static void addWhipTentacle(
            PartDefinition pelvis,
            String prefix,
            float bx, float by, float bz,
            float brx, float bry, float brz
    ) {
        PartDefinition base = pelvis.addOrReplaceChild(
                prefix + "_base",
                CubeListBuilder.create()
                        .texOffs(0, 68).addBox(-2.0F, 0.0F, -2.0F, 4.0F, 12.0F, 4.0F),
                PartPose.offsetAndRotation(bx, by, bz, brx, bry, brz)
        );

        PartDefinition mid = base.addOrReplaceChild(
                prefix + "_mid",
                CubeListBuilder.create()
                        .texOffs(16, 68).addBox(-1.5F, 0.0F, -1.5F, 3.0F, 11.0F, 3.0F),
                PartPose.offsetAndRotation(0.0F, 11.4F, 0.0F, 0.24F, 0.0F, 0.0F)
        );

        mid.addOrReplaceChild(
                prefix + "_tip",
                CubeListBuilder.create()
                        .texOffs(28, 68).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 10.0F, 2.0F),
                PartPose.offsetAndRotation(0.0F, 10.4F, 0.0F, 0.28F, 0.0F, 0.0F)
        );
    }

    @Override
    public void setupAnim(S state) {
        this.resetPose();
        int phaseIndex = 0;
        int actionState = CrimsonSeraphHydraMath.ACTION_IDLE;
        float actionProgress = 0.0F;
        int activeHead = 0;
        float roarProgress = 0.0F;
        float hoverBlend = 0.0F;
        if (state instanceof HydraAnimState anim) {
            phaseIndex = Math.clamp(anim.getPhaseIndex(), 0, 1);
            actionState = anim.getActionState();
            actionProgress = Math.clamp(anim.getActionProgress(), 0.0F, 1.0F);
            activeHead = Math.clamp(anim.getActiveHeadSlot(), 0, 3);
            roarProgress = Math.clamp(anim.getRoarProgress(), 0.0F, 1.0F);
            hoverBlend = Math.clamp(anim.getHoverBlend(), 0.0F, 1.0F);
        }
        setupHydraAnim(
                state.ageInTicks,
                state.yRot,
                state.xRot,
                state.walkAnimationPos,
                state.walkAnimationSpeed,
                phaseIndex,
                actionState,
                actionProgress,
                activeHead,
                roarProgress,
                hoverBlend,
                state.deathTime
        );
    }

    /**
     * Pure deterministic kinematic driver for all 3 articulated necks/heads/jaws, twin feathered
     * wings, rotating seraph halo, pulsing crimson core, and 6 trailing 3-segment whip-tentacles.
     */
    public void setupHydraAnim(
            float ageInTicks,
            float yRotDeg,
            float xRotDeg,
            float walkPos,
            float walkSpeedRaw,
            int phaseIndexRaw,
            int actionState,
            float actionProgressRaw,
            int activeHeadSlot,
            float roarProgressRaw,
            float hoverBlendRaw,
            float deathTimeRaw
    ) {
        float age = Float.isFinite(ageInTicks) ? ageInTicks : 0.0F;
        float walkSpeed = Math.clamp(Float.isFinite(walkSpeedRaw) ? walkSpeedRaw : 0.0F, 0.0F, 1.0F);
        int phase = Math.clamp(phaseIndexRaw, 0, 1);
        float actionProg = Math.clamp(Float.isFinite(actionProgressRaw) ? actionProgressRaw : 0.0F, 0.0F, 1.0F);
        float roar = Math.clamp(Float.isFinite(roarProgressRaw) ? roarProgressRaw : 0.0F, 0.0F, 1.0F);
        float hover = Math.clamp(Float.isFinite(hoverBlendRaw) ? hoverBlendRaw : 0.0F, 0.0F, 1.0F);
        float deathTime = Math.max(0.0F, Float.isFinite(deathTimeRaw) ? deathTimeRaw : 0.0F);

        float aliveScale = deathTime > 0.0F ? Math.clamp(1.0F - deathTime / 20.0F, 0.0F, 1.0F) : 1.0F;
        float tempo = (1.0F + 0.32F * phase + 0.45F * hover) * aliveScale;
        float t = age * 0.13F * Math.max(0.1F, tempo);

        // Serpentine hover/levitation bob + spinal sway
        float hoverLift = hover * 3.8F + Mth.sin(t * 0.95F) * (1.2F + 0.6F * hover) * aliveScale;
        this.pelvis.y -= hoverLift;
        this.pelvis.zRot += Mth.sin(t * 0.72F) * 0.055F * aliveScale;
        this.torso.xRot += Mth.sin(t * 0.85F) * 0.05F * aliveScale + (actionState == CrimsonSeraphHydraMath.ACTION_DIVE_STRIKE ? 0.48F : 0.0F);
        this.torso.yRot += Mth.cos(t * 0.65F) * 0.06F * aliveScale;

        // Rotating radiant seraph halo (spins rapidly in Phase 2 / Crimson Nova)
        float haloSpinRate = 0.04F + 0.05F * phase
                + (actionState == CrimsonSeraphHydraMath.ACTION_CRIMSON_NOVA ? 0.18F : 0.0F);
        this.seraphHalo.zRot = (age * haloSpinRate) * aliveScale;
        float haloScale = 1.0F + (0.06F * phase + (actionState == CrimsonSeraphHydraMath.ACTION_CRIMSON_NOVA ? 0.22F * Mth.sin(actionProg * Mth.PI) : 0.0F));
        this.seraphHalo.xScale = haloScale;
        this.seraphHalo.yScale = haloScale;

        // Pulsing crimson heart core
        float corePulse = 1.0F + (0.07F + 0.05F * phase + 0.10F * roar) * Mth.sin(t * 2.5F) * aliveScale;
        this.chestCore.xScale = corePulse;
        this.chestCore.yScale = corePulse;
        this.chestCore.zScale = 1.0F + (0.10F + 0.12F * roar) * Mth.sin(t * 2.5F) * aliveScale;

        // 3 Independent Articulated Serpent-Seraph Necks, Heads & Jaws (0=left, 1=center, 2=right)
        float clampedYaw = Math.clamp(Float.isFinite(yRotDeg) ? yRotDeg : 0.0F, -50.0F, 50.0F) * Mth.DEG_TO_RAD;
        float clampedPitch = Math.clamp(Float.isFinite(xRotDeg) ? xRotDeg : 0.0F, -30.0F, 30.0F) * Mth.DEG_TO_RAD;
        int[] slotMap = {1, 2, 3}; // maps array idx 0->slot1(L), 1->slot2(C), 2->slot3(R)

        for (int i = 0; i < 3; i++) {
            float phaseOff = i * 2.1F;
            float sway0 = Mth.sin(t * 1.05F + phaseOff) * aliveScale;
            float sway1 = Mth.sin(t * 1.05F + phaseOff - 0.85F) * aliveScale;

            boolean isLunging = (actionState == CrimsonSeraphHydraMath.ACTION_TRIPLE_BITE)
                    && (activeHeadSlot == slotMap[i]);
            float lungePulse = isLunging ? Mth.sin((actionProg * 3.0F % 1.0F) * Mth.PI) : 0.0F;

            this.neckBase[i].xRot += sway0 * 0.10F + lungePulse * 0.42F - roar * 0.22F;
            this.neckBase[i].yRot += Mth.cos(t * 0.82F + phaseOff) * 0.11F * aliveScale + clampedYaw * 0.22F;

            this.neckMid[i].xRot += sway1 * 0.14F + lungePulse * 0.34F - roar * 0.18F;
            this.neckMid[i].zRot += sway0 * 0.08F;

            this.head[i].yRot += clampedYaw * 0.55F + sway1 * 0.10F;
            this.head[i].xRot += clampedPitch * 0.55F - lungePulse * 0.22F - roar * 0.26F;

            float jawSnap = 0.08F + 0.07F * Mth.sin(t * 1.7F + phaseOff) * aliveScale
                    + Math.max(roar * 0.72F, lungePulse * 0.84F);
            this.jaw[i].xRot += jawSnap;
        }

        // Twin Articulated 3-Segment Feathered-Crimson Wings
        float wingFreq = 1.15F + 0.35F * phase + 0.95F * hover;
        float wingBeat = Mth.sin(t * wingFreq) * aliveScale;
        float wingLag = Mth.sin(t * wingFreq - 0.75F) * aliveScale;
        float wingTipLag = Mth.sin(t * wingFreq - 1.45F) * aliveScale;

        float gustSpread = 0.0F;
        float gustSweep = 0.0F;
        if (actionState == CrimsonSeraphHydraMath.ACTION_WING_GUST) {
            if (actionProg < 0.62F) {
                gustSpread = Mth.sin((actionProg / 0.62F) * (Mth.PI * 0.5F));
            } else {
                float p = (actionProg - 0.62F) / 0.38F;
                gustSweep = Mth.sin(p * Mth.PI);
            }
        }
        float diveTuck = (actionState == CrimsonSeraphHydraMath.ACTION_DIVE_STRIKE) ? 0.65F : 0.0F;
        float flapAmp = 0.24F + 0.18F * hover + 0.08F * phase + 0.08F * walkSpeed;

        // Left wing (-X side)
        this.wingLeftBase.yRot += -wingBeat * flapAmp - gustSpread * 0.55F + gustSweep * 0.95F - diveTuck * 0.55F;
        this.wingLeftBase.zRot += wingBeat * (flapAmp * 0.65F) - gustSpread * 0.35F - roar * 0.25F;
        this.wingLeftMid.yRot += -wingLag * (flapAmp * 1.15F) + gustSweep * 0.45F;
        this.wingLeftMid.zRot += wingLag * (flapAmp * 0.55F);
        this.wingLeftTip.yRot += -wingTipLag * (flapAmp * 1.35F) + gustSweep * 0.35F;

        // Right wing (+X side, clean mirror symmetry)
        this.wingRightBase.yRot += wingBeat * flapAmp + gustSpread * 0.55F - gustSweep * 0.95F + diveTuck * 0.55F;
        this.wingRightBase.zRot += -wingBeat * (flapAmp * 0.65F) + gustSpread * 0.35F + roar * 0.25F;
        this.wingRightMid.yRot += wingLag * (flapAmp * 1.15F) - gustSweep * 0.45F;
        this.wingRightMid.zRot += -wingLag * (flapAmp * 0.55F);
        this.wingRightTip.yRot += wingTipLag * (flapAmp * 1.35F) - gustSweep * 0.35F;

        // 6 Articulated 3-Segment Trailing Whip-Tentacles (multi-harmonic traveling waves)
        float whipAmp = (0.20F + 0.09F * phase + 0.14F * walkSpeed + 0.12F * hover) * aliveScale;
        float novaFlare = (actionState == CrimsonSeraphHydraMath.ACTION_CRIMSON_NOVA)
                ? Mth.sin(actionProg * Mth.PI) * 0.48F : 0.0F;
        for (int i = 0; i < 6; i++) {
            float ph = i * 1.05F;
            float s = this.whipSideSign[i];
            float w0 = Mth.sin(t * 1.40F + ph);
            float w1 = Mth.sin(t * 1.40F + ph - 0.95F);
            float w2 = Mth.sin(t * 1.40F + ph - 1.90F);

            this.whipBase[i].xRot += w0 * whipAmp * 0.85F + hover * 0.32F + novaFlare;
            this.whipBase[i].zRot += s * Mth.cos(t * 1.10F + ph) * whipAmp * 0.70F - s * novaFlare * 0.5F;

            this.whipMid[i].xRot += w1 * whipAmp * 1.15F;
            this.whipMid[i].zRot += s * Mth.cos(t * 1.10F + ph - 0.95F) * whipAmp * 0.95F;

            this.whipTip[i].xRot += w2 * whipAmp * 1.45F;
            this.whipTip[i].zRot += s * Mth.cos(t * 1.10F + ph - 1.90F) * whipAmp * 1.25F;
        }

        // Death collapse: wings fold inward, 3 necks droop cleanly
        if (deathTime > 0.0F) {
            float d = Math.clamp(deathTime / 24.0F, 0.0F, 1.0F);
            this.pelvis.y += d * 10.0F;
            this.torso.xRot += d * 0.58F;
            for (int i = 0; i < 3; i++) {
                this.neckBase[i].xRot += d * 0.45F;
                this.jaw[i].xRot += d * 0.35F;
            }
        }
    }

    public ModelPart getPelvis() {
        return this.pelvis;
    }

    public ModelPart getTorso() {
        return this.torso;
    }

    public ModelPart getSeraphHalo() {
        return this.seraphHalo;
    }

    public ModelPart getHead(int idx) {
        return this.head[idx];
    }

    public ModelPart getJaw(int idx) {
        return this.jaw[idx];
    }

    public ModelPart getWingLeftBase() {
        return this.wingLeftBase;
    }

    public ModelPart getWingRightBase() {
        return this.wingRightBase;
    }

    public ModelPart getWhipBase(int idx) {
        return this.whipBase[idx];
    }
}
