package com.latexcraft.v3.mob.volcanic.client;

import com.latexcraft.v3.mob.volcanic.VolcanicMobsIds;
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
 * Bespoke MC 26.4 {@link EntityModel} for {@code latexcraft:v3_molten_latex_strider} (64x64
 * zero-overlap Box-UV, 21 cubes).
 *
 * <p>Long-legged glossy obsidian carapace strider with dorsal lava-vein crest, heat-dissipating
 * lateral gill fins, articulated arched neck and horned snout, 4 two-joint stilt legs with wide
 * molten-skimming hoof pads, and a counterbalance molten-tipped whip tail.
 */
public final class MoltenLatexStriderModel extends EntityModel<MoltenLatexStriderRenderState> {

    public static final ModelLayerLocation LAYER_LOCATION =
            new ModelLayerLocation(VolcanicMobsIds.id(VolcanicMobsIds.V3_MOLTEN_LATEX_STRIDER), "main");

    public static final Identifier TEXTURE_LOCATION =
            VolcanicMobsIds.id("textures/entity/v3/" + VolcanicMobsIds.V3_MOLTEN_LATEX_STRIDER + ".png");

    public static final Identifier EMISSIVE_TEXTURE_LOCATION =
            VolcanicMobsIds.id("textures/entity/v3/" + VolcanicMobsIds.V3_MOLTEN_LATEX_STRIDER + "_emissive.png");

    private final ModelPart body;
    private final ModelPart neck;
    private final ModelPart head;
    private final ModelPart tail1;
    private final ModelPart tail2;
    private final ModelPart legFL;
    private final ModelPart shinFL;
    private final ModelPart legFR;
    private final ModelPart shinFR;
    private final ModelPart legBL;
    private final ModelPart shinBL;
    private final ModelPart legBR;
    private final ModelPart shinBR;

    public MoltenLatexStriderModel(ModelPart root) {
        super(root);
        this.body = root.getChild("body");
        this.neck = this.body.getChild("neck");
        this.head = this.neck.getChild("head");
        this.tail1 = this.body.getChild("tail_1");
        this.tail2 = this.tail1.getChild("tail_2");
        this.legFL = this.body.getChild("leg_fl");
        this.shinFL = this.legFL.getChild("shin_fl");
        this.legFR = this.body.getChild("leg_fr");
        this.shinFR = this.legFR.getChild("shin_fr");
        this.legBL = this.body.getChild("leg_bl");
        this.shinBL = this.legBL.getChild("shin_bl");
        this.legBR = this.body.getChild("leg_br");
        this.shinBR = this.legBR.getChild("shin_br");
    }

    public static LayerDefinition createBodyLayer() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();

        // Elevated glossy obsidian carapace suspended atop long stilt legs
        PartDefinition body = root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-4.0F, -3.0F, -6.0F, 8.0F, 5.0F, 12.0F, CubeDeformation.NONE)
                        .texOffs(40, 0).addBox(-1.5F, -5.5F, -4.0F, 3.0F, 3.0F, 9.0F, CubeDeformation.NONE)
                        .texOffs(0, 17).addBox(3.8F, -1.5F, -3.5F, 2.0F, 3.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(18, 17).addBox(-5.8F, -1.5F, -3.5F, 2.0F, 3.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 7.0F, 0.0F)
        );

        // Articulated arched neck + horned volcanic head with molten barbels
        PartDefinition neck = body.addOrReplaceChild(
                "neck",
                CubeListBuilder.create()
                        .texOffs(36, 17).addBox(-2.0F, -6.0F, -2.5F, 4.0F, 7.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -1.5F, -5.5F, 0.22F, 0.0F, 0.0F)
        );

        neck.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        .texOffs(0, 28).addBox(-3.0F, -3.5F, -6.0F, 6.0F, 4.0F, 7.0F, CubeDeformation.NONE)
                        .texOffs(26, 28).addBox(2.0F, -6.0F, -2.0F, 1.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(36, 28).addBox(-3.0F, -6.0F, -2.0F, 1.0F, 3.0F, 4.0F, CubeDeformation.NONE)
                        .texOffs(52, 17).addBox(-2.5F, 0.5F, -5.0F, 1.0F, 3.0F, 1.0F, CubeDeformation.NONE)
                        .texOffs(56, 17).addBox(1.5F, 0.5F, -5.0F, 1.0F, 3.0F, 1.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, -5.8F, -1.0F)
        );

        // Two-segment glossy whip tail with incandescent molten tip
        PartDefinition tail1 = body.addOrReplaceChild(
                "tail_1",
                CubeListBuilder.create()
                        .texOffs(0, 39).addBox(-1.5F, -1.0F, 0.0F, 3.0F, 2.0F, 7.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, -0.5F, 5.8F, -0.18F, 0.0F, 0.0F)
        );

        tail1.addOrReplaceChild(
                "tail_2",
                CubeListBuilder.create()
                        .texOffs(20, 39).addBox(-1.0F, -1.0F, 0.0F, 2.0F, 2.0F, 6.0F, CubeDeformation.NONE),
                PartPose.offset(0.0F, 0.0F, 6.8F)
        );

        // 4 Long articulated obsidian stilt legs + flat heat-skimming hoof pads grounded at Y=24.0
        PartDefinition legFL = body.addOrReplaceChild(
                "leg_fl",
                CubeListBuilder.create()
                        .texOffs(46, 28).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.6F, 1.5F, -4.0F, -0.06F, 0.0F, -0.08F)
        );
        legFL.addOrReplaceChild(
                "shin_fl",
                CubeListBuilder.create()
                        .texOffs(54, 28).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(36, 39).addBox(-2.0F, 6.5F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.0F, 0.0F, 0.06F, 0.0F, 0.08F)
        );

        PartDefinition legFR = body.addOrReplaceChild(
                "leg_fr",
                CubeListBuilder.create()
                        .texOffs(0, 48).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.6F, 1.5F, -4.0F, -0.06F, 0.0F, 0.08F)
        );
        legFR.addOrReplaceChild(
                "shin_fr",
                CubeListBuilder.create()
                        .texOffs(8, 48).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(36, 44).addBox(-2.0F, 6.5F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.0F, 0.0F, 0.06F, 0.0F, -0.08F)
        );

        PartDefinition legBL = body.addOrReplaceChild(
                "leg_bl",
                CubeListBuilder.create()
                        .texOffs(16, 48).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(3.6F, 1.5F, 4.0F, 0.06F, 0.0F, -0.08F)
        );
        legBL.addOrReplaceChild(
                "shin_bl",
                CubeListBuilder.create()
                        .texOffs(24, 48).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(36, 49).addBox(-2.0F, 6.5F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.0F, 0.0F, -0.06F, 0.0F, 0.08F)
        );

        PartDefinition legBR = body.addOrReplaceChild(
                "leg_br",
                CubeListBuilder.create()
                        .texOffs(52, 44).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 8.0F, 2.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(-3.6F, 1.5F, 4.0F, 0.06F, 0.0F, 0.08F)
        );
        legBR.addOrReplaceChild(
                "shin_br",
                CubeListBuilder.create()
                        .texOffs(52, 54).addBox(-1.0F, 0.0F, -1.0F, 2.0F, 7.0F, 2.0F, CubeDeformation.NONE)
                        .texOffs(36, 54).addBox(-2.0F, 6.5F, -2.0F, 4.0F, 1.0F, 4.0F, CubeDeformation.NONE),
                PartPose.offsetAndRotation(0.0F, 8.0F, 0.0F, -0.06F, 0.0F, -0.08F)
        );

        return LayerDefinition.create(mesh, 64, 64);
    }

    @Override
    public void setupAnim(MoltenLatexStriderRenderState state) {
        super.setupAnim(state);
        this.resetPose();

        float age = Float.isFinite(state.ageInTicks) ? state.ageInTicks : 0.0F;
        float walkPos = Float.isFinite(state.walkAnimationPos) ? state.walkAnimationPos : 0.0F;
        float walkAmt = Float.isFinite(state.walkAnimationSpeed) ? Math.clamp(state.walkAnimationSpeed, 0.0F, 1.0F) : 0.0F;
        float headYaw = Float.isFinite(state.yRot) ? Math.clamp(state.yRot, -50.0F, 50.0F) * Mth.DEG_TO_RAD : 0.0F;
        float headPitch = Float.isFinite(state.xRot) ? Math.clamp(state.xRot, -30.0F, 30.0F) * Mth.DEG_TO_RAD : 0.0F;

        float glideBob = Mth.sin(age * (state.stridingOnMolten ? 0.16F : 0.10F)) * 0.42F;
        this.body.y += glideBob + (state.stridingOnMolten ? 0.45F : 0.0F);
        this.body.zRot = Mth.sin(walkPos * 0.55F) * 0.06F * walkAmt;

        // Graceful sweeping stilt-leg stride with articulated shin knee flex
        float swing = Mth.cos(walkPos * 0.55F) * 0.62F * walkAmt;
        float kneeLiftA = Math.max(0.0F, Mth.sin(walkPos * 0.55F)) * 0.42F * walkAmt;
        float kneeLiftB = Math.max(0.0F, -Mth.sin(walkPos * 0.55F)) * 0.42F * walkAmt;

        this.legFL.xRot += swing;
        this.shinFL.xRot += kneeLiftA;
        this.legBR.xRot += swing;
        this.shinBR.xRot += kneeLiftA;

        this.legFR.xRot -= swing;
        this.shinFR.xRot += kneeLiftB;
        this.legBL.xRot -= swing;
        this.shinBL.xRot += kneeLiftB;

        // Arched neck & head tracking; lowers aggressively when agitated
        float neckBias = state.agitated ? 0.26F : 0.0F;
        this.neck.xRot += neckBias + Mth.sin(age * 0.12F) * 0.05F;
        this.head.yRot = headYaw;
        this.head.xRot = headPitch - neckBias * 0.55F;

        // Fluid counterbalance tail wave
        float tailRate = state.agitated ? 0.28F : 0.13F;
        this.tail1.yRot = Mth.sin(age * tailRate + walkPos * 0.45F) * 0.20F;
        this.tail2.yRot = Mth.sin(age * tailRate + walkPos * 0.45F - 0.9F) * 0.30F;
    }
}
