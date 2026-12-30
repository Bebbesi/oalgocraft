package com.latexcraft.client.render;

import com.latexcraft.ModDataComponents;
import com.latexcraft.client.fbx.FbxSkinsBridge;
import com.latexcraft.client.fbx.FbxWearableLayer;
import com.latexcraft.client.fbx.FbxWearableRenderData;
import com.latexcraft.client.fbx.FbxWearableSlot;
import com.latexcraft.client.fbx.polish.FbxPolishHooks;
import com.latexcraft.config.LatexClientConfig;
import com.latexcraft.v2.cross.client.CrossPoseClientHandler;
import com.mojang.blaze3d.ProjectionType;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.client.model.geom.PartPose;
import net.minecraft.client.model.geom.builders.CubeDeformation;
import net.minecraft.client.model.geom.builders.CubeListBuilder;
import net.minecraft.client.model.geom.builders.LayerDefinition;
import net.minecraft.client.model.geom.builders.MeshDefinition;
import net.minecraft.client.model.geom.builders.PartDefinition;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.player.AvatarRenderer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.util.ARGB;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.world.entity.player.PlayerModelType;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import org.jetbrains.annotations.Nullable;

/**
 * Fallback vanilla glossy latex &amp; rubber-steel overlay {@link RenderLayer} for players (and
 * mannequins) not using an {@code fbxskins} 3D avatar (or when {@code fbxskins} is not installed).
 *
 * <p>Covers all 13 canonical wearable slots ({@link FbxWearableSlot}):
 * {@code CATSUIT}, {@code BOOTS}, {@code HEELS}, {@code HARNESS}, {@code GLOVES},
 * {@code GAS_MASK}, {@code TACTICAL_GAS_MASK} (with glowing cyan NV optic rings),
 * {@code COLLAR}, {@code REINFORCED_COLLAR}, and {@code RUBBER_STEEL_{HELMET,CHESTPLATE,LEGGINGS,BOOTS}}.
 *
 * <p>Automatically skips any individual wearable slot already rendered by {@link FbxWearableLayer},
 * hides all head pieces ({@code GAS_MASK}, {@code TACTICAL_GAS_MASK}, {@code RUBBER_STEEL_HELMET})
 * on the local player in first person, uses dedicated immutable per-slot {@link HumanoidModel}s
 * (safe for MC 26.4's deferred {@link SubmitNodeCollector}), and performs zero per-frame heap
 * allocations on the render hot path.
 */
public final class LatexArmorLayer extends RenderLayer<AvatarRenderState, PlayerModel> {
    /** Slightly lifted obsidian-black base so MC entity shading + specular streaks gleam cleanly. */
    public static final int DEFAULT_VANILLA_LATEX_ARGB = 0xFF1F232A;

    /** Bright electric cyan ARGB used when {@code tactical_gas_mask} night vision is enabled. */
    public static final int NV_OPTIC_ACTIVE_ARGB = 0xFF28F4FF;

    /** Muted dark slate-cyan ARGB used on {@code tactical_gas_mask} optic rings when NV is off. */
    public static final int NV_OPTIC_INACTIVE_ARGB = 0xFF1A4B58;

    /** Full-bright packed light coords matching {@link LightCoordsUtil#FULL_BRIGHT}. */
    public static final int NV_OPTIC_FULL_BRIGHT = 0x00F000F0;

    private static final int STEEL_TINT_ARGB = 0xFFE6ECF4;
    private static final int VISOR_TINT_ARGB = 0xE8FFFFFF;

    // Dedicated immutable models per piece (avoids shared mutable visibility in deferred submits).
    private final HumanoidModel<AvatarRenderState> gasMaskBase;
    private final HumanoidModel<AvatarRenderState> gasMaskHardware;
    private final HumanoidModel<AvatarRenderState> gasMaskVisor;

    private final HumanoidModel<AvatarRenderState> tacticalGasMaskBase;
    private final HumanoidModel<AvatarRenderState> tacticalGasMaskHardware;
    private final HumanoidModel<AvatarRenderState> tacticalGasMaskVisor;
    private final HumanoidModel<AvatarRenderState> tacticalGasMaskNvOptics;

    private final HumanoidModel<AvatarRenderState> catsuitChest;
    private final HumanoidModel<AvatarRenderState> catsuitLegs;
    private final HumanoidModel<AvatarRenderState> harnessBase;
    private final HumanoidModel<AvatarRenderState> harnessHardware;
    private final HumanoidModel<AvatarRenderState> glovesBase;
    private final HumanoidModel<AvatarRenderState> glovesHardware;
    private final HumanoidModel<AvatarRenderState> bootsBase;
    private final HumanoidModel<AvatarRenderState> heelsBase;
    private final HumanoidModel<AvatarRenderState> heelsHardware;

    private final HumanoidModel<AvatarRenderState> collarBase;
    private final HumanoidModel<AvatarRenderState> collarHardware;
    private final HumanoidModel<AvatarRenderState> reinforcedCollarBase;
    private final HumanoidModel<AvatarRenderState> reinforcedCollarHardware;

    private final HumanoidModel<AvatarRenderState> rubberSteelHelmetBase;
    private final HumanoidModel<AvatarRenderState> rubberSteelHelmetHardware;
    private final HumanoidModel<AvatarRenderState> rubberSteelHelmetVisor;
    private final HumanoidModel<AvatarRenderState> rubberSteelChestBase;
    private final HumanoidModel<AvatarRenderState> rubberSteelChestHardware;
    private final HumanoidModel<AvatarRenderState> rubberSteelLegsBase;
    private final HumanoidModel<AvatarRenderState> rubberSteelLegsHardware;
    private final HumanoidModel<AvatarRenderState> rubberSteelBootsBase;
    private final HumanoidModel<AvatarRenderState> rubberSteelBootsHardware;

    /** Shared immutable models that do not vary by slim vs wide arm width (baked once, not 4x). */
    private static final class SharedModels {
        static final HumanoidModel<AvatarRenderState> GAS_MASK_BASE = buildGasMaskBaseModel();
        static final HumanoidModel<AvatarRenderState> GAS_MASK_HARDWARE = buildGasMaskHardwareModel();
        static final HumanoidModel<AvatarRenderState> GAS_MASK_VISOR = buildGasMaskVisorModel();
        static final HumanoidModel<AvatarRenderState> TACTICAL_GAS_MASK_BASE = buildTacticalGasMaskBaseModel();
        static final HumanoidModel<AvatarRenderState> TACTICAL_GAS_MASK_HARDWARE = buildTacticalGasMaskHardwareModel();
        static final HumanoidModel<AvatarRenderState> TACTICAL_GAS_MASK_VISOR = buildTacticalGasMaskVisorModel();
        static final HumanoidModel<AvatarRenderState> TACTICAL_GAS_MASK_NV_OPTICS = buildTacticalGasMaskNvOpticsModel();
        static final HumanoidModel<AvatarRenderState> CATSUIT_LEGS = buildCatsuitLegsModel();
        static final HumanoidModel<AvatarRenderState> HARNESS_BASE = buildHarnessBaseModel();
        static final HumanoidModel<AvatarRenderState> HARNESS_HARDWARE = buildHarnessHardwareModel();
        static final HumanoidModel<AvatarRenderState> BOOTS_BASE = buildBootsBaseModel();
        static final HumanoidModel<AvatarRenderState> HEELS_BASE = buildHeelsBaseModel();
        static final HumanoidModel<AvatarRenderState> HEELS_HARDWARE = buildHeelsHardwareModel();
        static final HumanoidModel<AvatarRenderState> COLLAR_BASE = buildCollarBaseModel();
        static final HumanoidModel<AvatarRenderState> COLLAR_HARDWARE = buildCollarHardwareModel();
        static final HumanoidModel<AvatarRenderState> REINFORCED_COLLAR_BASE = buildReinforcedCollarBaseModel();
        static final HumanoidModel<AvatarRenderState> REINFORCED_COLLAR_HARDWARE = buildReinforcedCollarHardwareModel();
        static final HumanoidModel<AvatarRenderState> RUBBER_STEEL_HELMET_BASE = buildRubberSteelHelmetBaseModel();
        static final HumanoidModel<AvatarRenderState> RUBBER_STEEL_HELMET_HARDWARE = buildRubberSteelHelmetHardwareModel();
        static final HumanoidModel<AvatarRenderState> RUBBER_STEEL_HELMET_VISOR = buildRubberSteelHelmetVisorModel();
        static final HumanoidModel<AvatarRenderState> RUBBER_STEEL_LEGS_BASE = buildRubberSteelLegsBaseModel();
        static final HumanoidModel<AvatarRenderState> RUBBER_STEEL_LEGS_HARDWARE = buildRubberSteelLegsHardwareModel();
        static final HumanoidModel<AvatarRenderState> RUBBER_STEEL_BOOTS_BASE = buildRubberSteelBootsBaseModel();
        static final HumanoidModel<AvatarRenderState> RUBBER_STEEL_BOOTS_HARDWARE = buildRubberSteelBootsHardwareModel();
    }

    public LatexArmorLayer(RenderLayerParent<AvatarRenderState, PlayerModel> parent, boolean slim) {
        super(parent);
        this.gasMaskBase = SharedModels.GAS_MASK_BASE;
        this.gasMaskHardware = SharedModels.GAS_MASK_HARDWARE;
        this.gasMaskVisor = SharedModels.GAS_MASK_VISOR;

        this.tacticalGasMaskBase = SharedModels.TACTICAL_GAS_MASK_BASE;
        this.tacticalGasMaskHardware = SharedModels.TACTICAL_GAS_MASK_HARDWARE;
        this.tacticalGasMaskVisor = SharedModels.TACTICAL_GAS_MASK_VISOR;
        this.tacticalGasMaskNvOptics = SharedModels.TACTICAL_GAS_MASK_NV_OPTICS;

        this.catsuitChest = buildCatsuitChestModel(slim);
        this.catsuitLegs = SharedModels.CATSUIT_LEGS;
        this.harnessBase = SharedModels.HARNESS_BASE;
        this.harnessHardware = SharedModels.HARNESS_HARDWARE;
        this.glovesBase = buildGlovesBaseModel(slim);
        this.glovesHardware = buildGlovesHardwareModel(slim);
        this.bootsBase = SharedModels.BOOTS_BASE;
        this.heelsBase = SharedModels.HEELS_BASE;
        this.heelsHardware = SharedModels.HEELS_HARDWARE;

        this.collarBase = SharedModels.COLLAR_BASE;
        this.collarHardware = SharedModels.COLLAR_HARDWARE;
        this.reinforcedCollarBase = SharedModels.REINFORCED_COLLAR_BASE;
        this.reinforcedCollarHardware = SharedModels.REINFORCED_COLLAR_HARDWARE;

        this.rubberSteelHelmetBase = SharedModels.RUBBER_STEEL_HELMET_BASE;
        this.rubberSteelHelmetHardware = SharedModels.RUBBER_STEEL_HELMET_HARDWARE;
        this.rubberSteelHelmetVisor = SharedModels.RUBBER_STEEL_HELMET_VISOR;
        this.rubberSteelChestBase = buildRubberSteelChestBaseModel(slim);
        this.rubberSteelChestHardware = buildRubberSteelChestHardwareModel(slim);
        this.rubberSteelLegsBase = SharedModels.RUBBER_STEEL_LEGS_BASE;
        this.rubberSteelLegsHardware = SharedModels.RUBBER_STEEL_LEGS_HARDWARE;
        this.rubberSteelBootsBase = SharedModels.RUBBER_STEEL_BOOTS_BASE;
        this.rubberSteelBootsHardware = SharedModels.RUBBER_STEEL_BOOTS_HARDWARE;
    }

    /**
     * Attaches {@link LatexArmorLayer} to all vanilla player and mannequin {@link AvatarRenderer}s.
     */
    public static void onAddLayers(EntityRenderersEvent.AddLayers event) {
        for (PlayerModelType skinType : event.getSkins()) {
            boolean slim = skinType == PlayerModelType.SLIM;
            AvatarRenderer<?> playerRenderer = event.getPlayerRenderer(skinType);
            if (playerRenderer != null) {
                addLayerUnchecked(playerRenderer, slim);
            }
            AvatarRenderer<?> mannequinRenderer = event.getMannequinRenderer(skinType);
            if (mannequinRenderer != null) {
                addLayerUnchecked(mannequinRenderer, slim);
            }
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static void addLayerUnchecked(AvatarRenderer<?> renderer, boolean slim) {
        AvatarRenderer raw = renderer;
        raw.addLayer(new LatexArmorLayer(raw, slim));
    }

    @Override
    public void submit(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int packedLight,
            AvatarRenderState state,
            float yRot,
            float xRot
    ) {
        if (state.isInvisible && state.isInvisibleToPlayer) {
            return;
        }

        FbxWearableRenderData equipped = state.getRenderData(FbxWearableRenderData.KEY);
        if (equipped == null) {
            equipped = FbxWearableRenderData.extractFallbackFromState(state);
        }
        if (equipped == null || !equipped.hasAnyEquipped()) {
            return;
        }

        ProceduralLatexTextures.ensureRegistered();

        int overlay = LivingEntityRenderer.getOverlayCoords(state, 0.0f);
        boolean shadowPass = FbxSkinsBridge.isIrisShadowPass() || FbxPolishHooks.shouldSkipShadowPass();
        boolean hideHeadFp = !isGuiPaperdoll(state)
                && isLocalFirstPerson(state)
                && LatexClientConfig.firstPersonHideHeadWearables();
        boolean hasFbx = FbxWearableLayer.hasActiveFbxAvatar(state);
        float glossBoost = LatexClientConfig.glossSpecularBoost();

        // Non-overlapping SubmitNodeCollector order strides (base, specular, hardware, visor, NV optics)
        // so steel plates never collide with underlying latex specular passes.

        // 1. Catsuit (inner glossy body layer: chest + leggings independently tintable)
        if (equipped.isEquipped(FbxWearableSlot.CATSUIT)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.CATSUIT)) {
            if (equipped.isCatsuitChestEquipped()) {
                submitGlossyPiece(
                        poseStack, collector, catsuitChest, state,
                        equipped.catsuitChestTint(), equipped.catsuitChestGloss(), glossBoost,
                        packedLight, overlay, shadowPass, 1
                );
            }
            if (equipped.isCatsuitLeggingsEquipped()) {
                submitGlossyPiece(
                        poseStack, collector, catsuitLegs, state,
                        equipped.catsuitLeggingsTint(), equipped.catsuitLeggingsGloss(), glossBoost,
                        packedLight, overlay, shadowPass, 1
                );
            }
        }

        // 2. Rubber-Steel Chestplate & Leggings (glossy molded rubber compression + beveled steel armor)
        if (equipped.isEquipped(FbxWearableSlot.RUBBER_STEEL_CHESTPLATE)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.RUBBER_STEEL_CHESTPLATE)) {
            submitGlossyPiece(
                    poseStack, collector, rubberSteelChestBase, state,
                    equipped.tintArgb(FbxWearableSlot.RUBBER_STEEL_CHESTPLATE),
                    equipped.gloss(FbxWearableSlot.RUBBER_STEEL_CHESTPLATE), glossBoost,
                    packedLight, overlay, shadowPass, 3
            );
            submitHardwarePiece(poseStack, collector, rubberSteelChestHardware, state, packedLight, overlay, 5);
        }

        if (equipped.isEquipped(FbxWearableSlot.RUBBER_STEEL_LEGGINGS)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.RUBBER_STEEL_LEGGINGS)) {
            submitGlossyPiece(
                    poseStack, collector, rubberSteelLegsBase, state,
                    equipped.tintArgb(FbxWearableSlot.RUBBER_STEEL_LEGGINGS),
                    equipped.gloss(FbxWearableSlot.RUBBER_STEEL_LEGGINGS), glossBoost,
                    packedLight, overlay, shadowPass, 3
            );
            submitHardwarePiece(poseStack, collector, rubberSteelLegsHardware, state, packedLight, overlay, 5);
        }

        // 3. Footwear: Boots, Heels, and Rubber-Steel Armored Boots
        if (equipped.isEquipped(FbxWearableSlot.BOOTS)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.BOOTS)) {
            submitGlossyPiece(
                    poseStack, collector, bootsBase, state,
                    equipped.tintArgb(FbxWearableSlot.BOOTS), equipped.gloss(FbxWearableSlot.BOOTS), glossBoost,
                    packedLight, overlay, shadowPass, 6
            );
        }

        if (equipped.isEquipped(FbxWearableSlot.HEELS)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.HEELS)) {
            submitGlossyPiece(
                    poseStack, collector, heelsBase, state,
                    equipped.tintArgb(FbxWearableSlot.HEELS), equipped.gloss(FbxWearableSlot.HEELS), glossBoost,
                    packedLight, overlay, shadowPass, 6
            );
            submitHardwarePiece(poseStack, collector, heelsHardware, state, packedLight, overlay, 8);
        }

        if (equipped.isEquipped(FbxWearableSlot.RUBBER_STEEL_BOOTS)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.RUBBER_STEEL_BOOTS)) {
            submitGlossyPiece(
                    poseStack, collector, rubberSteelBootsBase, state,
                    equipped.tintArgb(FbxWearableSlot.RUBBER_STEEL_BOOTS),
                    equipped.gloss(FbxWearableSlot.RUBBER_STEEL_BOOTS), glossBoost,
                    packedLight, overlay, shadowPass, 6
            );
            submitHardwarePiece(poseStack, collector, rubberSteelBootsHardware, state, packedLight, overlay, 8);
        }

        // 4. Harness (raised X-straps & belt riding cleanly outside catsuit + chrome buckles)
        if (equipped.isEquipped(FbxWearableSlot.HARNESS)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.HARNESS)) {
            submitGlossyPiece(
                    poseStack, collector, harnessBase, state,
                    equipped.tintArgb(FbxWearableSlot.HARNESS), equipped.gloss(FbxWearableSlot.HARNESS), glossBoost,
                    packedLight, overlay, shadowPass, 9
            );
            submitHardwarePiece(poseStack, collector, harnessHardware, state, packedLight, overlay, 11);
        }

        // 5. Gloves (glossy opera-length forearms/hands + twin steel wrist bands)
        if (equipped.isEquipped(FbxWearableSlot.GLOVES)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.GLOVES)) {
            submitGlossyPiece(
                    poseStack, collector, glovesBase, state,
                    equipped.tintArgb(FbxWearableSlot.GLOVES), equipped.gloss(FbxWearableSlot.GLOVES), glossBoost,
                    packedLight, overlay, shadowPass, 9
            );
            submitHardwarePiece(poseStack, collector, glovesHardware, state, packedLight, overlay, 11);
        }

        // 6. Collars: Standard Latex Collar & Reinforced Armored Posture Collar
        if (equipped.isEquipped(FbxWearableSlot.COLLAR)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.COLLAR)) {
            submitGlossyPiece(
                    poseStack, collector, collarBase, state,
                    equipped.tintArgb(FbxWearableSlot.COLLAR), equipped.gloss(FbxWearableSlot.COLLAR), glossBoost,
                    packedLight, overlay, shadowPass, 12
            );
            submitHardwarePiece(poseStack, collector, collarHardware, state, packedLight, overlay, 14);
        }

        if (equipped.isEquipped(FbxWearableSlot.REINFORCED_COLLAR)
                && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.REINFORCED_COLLAR)) {
            submitGlossyPiece(
                    poseStack, collector, reinforcedCollarBase, state,
                    equipped.tintArgb(FbxWearableSlot.REINFORCED_COLLAR),
                    equipped.gloss(FbxWearableSlot.REINFORCED_COLLAR), glossBoost,
                    packedLight, overlay, shadowPass, 12
            );
            submitHardwarePiece(poseStack, collector, reinforcedCollarHardware, state, packedLight, overlay, 14);
        }

        // 7. Headpieces (hidden in local first person: GAS_MASK, TACTICAL_GAS_MASK, RUBBER_STEEL_HELMET)
        if (!hideHeadFp) {
            if (equipped.isEquipped(FbxWearableSlot.GAS_MASK)
                    && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.GAS_MASK)) {
                submitGlossyPiece(
                        poseStack, collector, gasMaskBase, state,
                        equipped.tintArgb(FbxWearableSlot.GAS_MASK), equipped.gloss(FbxWearableSlot.GAS_MASK), glossBoost,
                        packedLight, overlay, shadowPass, 15
                );
                submitHardwarePiece(poseStack, collector, gasMaskHardware, state, packedLight, overlay, 17);
                if (!shadowPass) {
                    submitVisorPiece(poseStack, collector, gasMaskVisor, state, packedLight, overlay, 18);
                }
            }

            if (equipped.isEquipped(FbxWearableSlot.TACTICAL_GAS_MASK)
                    && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.TACTICAL_GAS_MASK)) {
                submitGlossyPiece(
                        poseStack, collector, tacticalGasMaskBase, state,
                        equipped.tintArgb(FbxWearableSlot.TACTICAL_GAS_MASK),
                        equipped.gloss(FbxWearableSlot.TACTICAL_GAS_MASK), glossBoost,
                        packedLight, overlay, shadowPass, 15
                );
                submitHardwarePiece(poseStack, collector, tacticalGasMaskHardware, state, packedLight, overlay, 17);
                if (!shadowPass) {
                    submitVisorPiece(poseStack, collector, tacticalGasMaskVisor, state, packedLight, overlay, 18);
                    submitTacticalNvOptics(
                            poseStack,
                            collector,
                            tacticalGasMaskNvOptics,
                            state,
                            packedLight,
                            overlay,
                            equipped.isTacticalNightVisionActive(),
                            19
                    );
                }
            }

            if (equipped.isEquipped(FbxWearableSlot.RUBBER_STEEL_HELMET)
                    && !FbxWearableLayer.isSlotSuppressedOnFbxAvatar(hasFbx, FbxWearableSlot.RUBBER_STEEL_HELMET)) {
                submitGlossyPiece(
                        poseStack, collector, rubberSteelHelmetBase, state,
                        equipped.tintArgb(FbxWearableSlot.RUBBER_STEEL_HELMET),
                        equipped.gloss(FbxWearableSlot.RUBBER_STEEL_HELMET), glossBoost,
                        packedLight, overlay, shadowPass, 15
                );
                submitHardwarePiece(poseStack, collector, rubberSteelHelmetHardware, state, packedLight, overlay, 17);
                if (!shadowPass) {
                    submitVisorPiece(poseStack, collector, rubberSteelHelmetVisor, state, packedLight, overlay, 18);
                }
            }
        }
    }

    private static void submitGlossyPiece(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            HumanoidModel<AvatarRenderState> model,
            AvatarRenderState state,
            int renderDataTint,
            float gloss,
            float glossBoost,
            int packedLight,
            int overlay,
            boolean shadowPass,
            int order
    ) {
        int baseArgb = resolveVanillaLatexTint(renderDataTint);
        collector.order(order).submitModel(
                model,
                state,
                poseStack,
                RenderTypes.armorCutoutNoCull(ProceduralLatexTextures.ARMOR_BASE),
                packedLight,
                overlay,
                baseArgb,
                null,
                state.outlineColor
        );

        if (!shadowPass) {
            int specAlpha = computeSpecularPassAlpha(gloss, glossBoost);
            if (specAlpha > 0) {
                int specArgb = ARGB.color(specAlpha, 255, 255, 255);
                collector.order(order + 1).submitModel(
                        model,
                        state,
                        poseStack,
                        RenderTypes.entityTranslucent(ProceduralLatexTextures.ARMOR_SPECULAR),
                        packedLight,
                        overlay,
                        specArgb,
                        null,
                        0
                );
            }
        }
    }

    private static void submitHardwarePiece(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            HumanoidModel<AvatarRenderState> model,
            AvatarRenderState state,
            int packedLight,
            int overlay,
            int order
    ) {
        collector.order(order).submitModel(
                model,
                state,
                poseStack,
                RenderTypes.armorCutoutNoCull(ProceduralLatexTextures.HARDWARE_STEEL),
                packedLight,
                overlay,
                STEEL_TINT_ARGB,
                null,
                0
        );
    }

    private static void submitVisorPiece(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            HumanoidModel<AvatarRenderState> model,
            AvatarRenderState state,
            int packedLight,
            int overlay,
            int order
    ) {
        collector.order(order).submitModel(
                model,
                state,
                poseStack,
                RenderTypes.entityTranslucent(ProceduralLatexTextures.VISOR_TINT),
                packedLight,
                overlay,
                VISOR_TINT_ARGB,
                null,
                0
        );
    }

    private static void submitTacticalNvOptics(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            HumanoidModel<AvatarRenderState> model,
            AvatarRenderState state,
            int packedLight,
            int overlay,
            boolean nightVisionActive,
            int order
    ) {
        int opticArgb = resolveTacticalNvOpticArgb(nightVisionActive);
        int opticLight = nightVisionActive ? LightCoordsUtil.FULL_BRIGHT : packedLight;
        collector.order(order).submitModel(
                model,
                state,
                poseStack,
                nightVisionActive
                        ? RenderTypes.entityTranslucentEmissive(ProceduralLatexTextures.ARMOR_BASE)
                        : RenderTypes.armorCutoutNoCull(ProceduralLatexTextures.ARMOR_BASE),
                opticLight,
                overlay,
                opticArgb,
                null,
                0
        );
    }

    // -------------------------------------------------------------------------
    // Pure-Java tint, gloss, and NV optic helpers (unit-testable without Minecraft)
    // -------------------------------------------------------------------------

    /**
     * Converts {@link FbxWearableRenderData}'s tint (where {@code 0xFFFFFFFF} means undyed default
     * obsidian latex on pre-darkened FBX textures) into the concrete opaque ARGB tint for neutral
     * white vanilla fallback overlays.
     */
    public static int resolveVanillaLatexTint(int renderDataTint) {
        int norm = (renderDataTint & 0xFF000000) == 0 ? (0xFF000000 | renderDataTint) : renderDataTint;
        if (norm == FbxWearableRenderData.UNTINTED_WHITE || norm == ModDataComponents.DEFAULT_LATEX_COLOR) {
            return DEFAULT_VANILLA_LATEX_ARGB;
        }
        return norm;
    }

    /**
     * Computes alpha {@code [0..220]} for the un-tinted glossy specular highlight pass from
     * normalized {@code LATEX_GLOSS} in {@code [0..1]}.
     */
    public static int computeSpecularPassAlpha(float gloss) {
        return computeSpecularPassAlpha(gloss, 1.0f);
    }

    /**
     * Computes alpha {@code [0..220]} for the un-tinted glossy specular highlight pass incorporating
     * client {@code glossSpecularBoost} in {@code [0..2]}.
     */
    public static int computeSpecularPassAlpha(float gloss, float specularBoost) {
        float clamped = Float.isFinite(gloss)
                ? Math.max(0.0f, Math.min(1.0f, gloss))
                : ModDataComponents.DEFAULT_LATEX_GLOSS;
        float boost = LatexClientConfig.clampGlossSpecularBoost(specularBoost);
        return Math.max(0, Math.min(220, Math.round(clamped * boost * 205.0f)));
    }

    /**
     * Resolves the ARGB tint for {@code tactical_gas_mask} NV optic rings (bright electric cyan
     * when Night Vision is active, muted dark slate-cyan when inactive).
     */
    public static int resolveTacticalNvOpticArgb(boolean nightVisionActive) {
        return nightVisionActive ? NV_OPTIC_ACTIVE_ARGB : NV_OPTIC_INACTIVE_ARGB;
    }

    /**
     * Resolves the packed light coordinates for {@code tactical_gas_mask} NV optic rings:
     * full-bright {@link #NV_OPTIC_FULL_BRIGHT} when Night Vision is active, otherwise {@code packedLight}.
     */
    public static int resolveTacticalNvOpticLight(int packedLight, boolean nightVisionActive) {
        return nightVisionActive ? NV_OPTIC_FULL_BRIGHT : packedLight;
    }

    /**
     * Returns {@code true} iff {@code slot} is a head wearable hidden on the local player in
     * first-person camera view ({@code GAS_MASK}, {@code TACTICAL_GAS_MASK}, {@code RUBBER_STEEL_HELMET}).
     */
    public static boolean isHeadSlotHiddenInFirstPerson(@Nullable FbxWearableSlot slot) {
        return slot != null && slot.hideInLocalFirstPerson();
    }

    // -------------------------------------------------------------------------
    // Camera / paperdoll checks
    // -------------------------------------------------------------------------

    private static boolean isGuiPaperdoll(AvatarRenderState state) {
        if (RenderSystem.getProjectionType() == ProjectionType.ORTHOGRAPHIC) {
            return true;
        }
        return state.x == 0.0 && state.y == 0.0 && state.z == 0.0 && state.distanceToCameraSq == 0.0;
    }

    private static boolean isLocalFirstPerson(AvatarRenderState state) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null || state.id != mc.player.getId()) {
            return false;
        }
        return mc.options.getCameraType().isFirstPerson();
    }

    // -------------------------------------------------------------------------
    // Sculpted per-piece HumanoidModel builders (immutable, zero runtime alloc)
    // -------------------------------------------------------------------------

    private static MeshDefinition createEmptyHumanoidMesh() {
        MeshDefinition mesh = new MeshDefinition();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild("head", CubeListBuilder.create(), PartPose.ZERO);
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        root.addOrReplaceChild("body", CubeListBuilder.create(), PartPose.ZERO);
        root.addOrReplaceChild("right_arm", CubeListBuilder.create(), PartPose.offset(-5.0f, 2.0f, 0.0f));
        root.addOrReplaceChild("left_arm", CubeListBuilder.create(), PartPose.offset(5.0f, 2.0f, 0.0f));
        root.addOrReplaceChild("right_leg", CubeListBuilder.create(), PartPose.offset(-1.9f, 12.0f, 0.0f));
        root.addOrReplaceChild("left_leg", CubeListBuilder.create(), PartPose.offset(1.9f, 12.0f, 0.0f));
        return mesh;
    }

    /**
     * Dedicated {@link HumanoidModel} subclass shared by all 13 vanilla {@link LatexArmorLayer}
     * wearables so St. Andrew's Cross limb poses mirror cleanly onto every overlay piece on
     * non-FBX players with zero per-frame allocations.
     */
    static final class CrossAwareHumanoidModel extends HumanoidModel<AvatarRenderState> {
        CrossAwareHumanoidModel(ModelPart root) {
            super(root);
        }

        @Override
        public void setupAnim(AvatarRenderState state) {
            super.setupAnim(state);
            CrossPoseClientHandler.applyHumanoidCrossPose(this, state);
        }
    }

    private static HumanoidModel<AvatarRenderState> bakeHumanoid(MeshDefinition mesh, int texW, int texH) {
        ModelPart root = LayerDefinition.create(mesh, texW, texH).bakeRoot();
        return new CrossAwareHumanoidModel(root);
    }

    // --- Standard Gas Mask ---------------------------------------------------

    private static HumanoidModel<AvatarRenderState> buildGasMaskBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Contoured lower facepiece + head harness straps
                        .texOffs(0, 0)
                        .addBox(-4.0f, -5.2f, -4.3f, 8.0f, 5.2f, 8.3f, new CubeDeformation(0.38f))
                        // Top elastic harness crown band
                        .texOffs(0, 0)
                        .addBox(-4.1f, -8.1f, -1.4f, 8.2f, 2.8f, 2.8f, new CubeDeformation(0.28f))
                        // Snout/respirator nose bridge housing
                        .texOffs(0, 0)
                        .addBox(-2.0f, -3.4f, -5.5f, 4.0f, 3.0f, 1.8f, new CubeDeformation(0.10f)),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildGasMaskHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Left & right ribbed side filter canisters
                        .texOffs(0, 0)
                        .addBox(-5.8f, -3.2f, -4.6f, 2.2f, 2.4f, 2.4f, new CubeDeformation(0.05f))
                        .addBox(3.6f, -3.2f, -4.6f, 2.2f, 2.4f, 2.4f, new CubeDeformation(0.05f))
                        // Front voice diaphragm grille bezel
                        .addBox(-1.4f, -2.8f, -5.9f, 2.8f, 2.0f, 0.7f)
                        // Dual goggle bezel frames
                        .addBox(-3.6f, -5.4f, -4.9f, 3.1f, 2.3f, 0.7f)
                        .addBox(0.5f, -5.4f, -4.9f, 3.1f, 2.3f, 0.7f),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildGasMaskVisorModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Dual tinted glossy goggle lenses
                        .texOffs(0, 0)
                        .addBox(-3.3f, -5.1f, -5.15f, 2.5f, 1.7f, 0.35f)
                        .addBox(0.8f, -5.1f, -5.15f, 2.5f, 1.7f, 0.35f),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, ProceduralLatexTextures.VISOR_TINT_SIZE, ProceduralLatexTextures.VISOR_TINT_SIZE);
    }

    // --- Tactical Gas Mask (with glowing cyan NV optic visor rings) ----------

    private static HumanoidModel<AvatarRenderState> buildTacticalGasMaskBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Aggressive stealth lower respirator shroud
                        .texOffs(0, 0)
                        .addBox(-4.0f, -5.6f, -4.4f, 8.0f, 5.6f, 8.4f, new CubeDeformation(0.42f))
                        // Contoured ballistic brow & crown spider cradle
                        .texOffs(0, 0)
                        .addBox(-4.1f, -8.2f, -4.1f, 8.2f, 2.8f, 8.2f, new CubeDeformation(0.32f))
                        // Angular armored respirator snout housing
                        .texOffs(0, 0)
                        .addBox(-2.2f, -3.5f, -5.75f, 4.4f, 3.2f, 2.0f, new CubeDeformation(0.12f)),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildTacticalGasMaskHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Twin heavy ribbed side filter canisters + steel end caps
                        .texOffs(0, 0)
                        .addBox(-6.2f, -3.4f, -4.9f, 2.5f, 2.6f, 2.7f, new CubeDeformation(0.06f))
                        .addBox(-6.45f, -3.0f, -5.1f, 0.7f, 1.8f, 2.3f)
                        .addBox(3.7f, -3.4f, -4.9f, 2.5f, 2.6f, 2.7f, new CubeDeformation(0.06f))
                        .addBox(5.75f, -3.0f, -5.1f, 0.7f, 1.8f, 2.3f)
                        // Armored front voice diaphragm grille
                        .addBox(-1.6f, -2.9f, -6.15f, 3.2f, 2.2f, 0.75f)
                        // Angular armored brow & lower optic frame rails
                        .addBox(-4.1f, -5.85f, -5.1f, 8.2f, 0.75f, 1.1f)
                        .addBox(-3.9f, -3.4f, -5.05f, 7.8f, 0.55f, 0.9f)
                        // Side tactical micro-sensor rail pod
                        .addBox(-4.95f, -5.7f, -3.8f, 0.75f, 1.5f, 3.6f),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildTacticalGasMaskVisorModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Wide recessed dark smoked panoramic tactical visor shield
                        .texOffs(0, 0)
                        .addBox(-3.75f, -5.2f, -5.08f, 7.5f, 1.85f, 0.35f),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, ProceduralLatexTextures.VISOR_TINT_SIZE, ProceduralLatexTextures.VISOR_TINT_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildTacticalGasMaskNvOpticsModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Left NV optical ring (4 crisp frame bars projecting slightly ahead of visor)
                        .texOffs(0, 0)
                        .addBox(-3.35f, -5.05f, -5.30f, 2.4f, 0.30f, 0.22f)
                        .addBox(-3.35f, -3.65f, -5.30f, 2.4f, 0.30f, 0.22f)
                        .addBox(-3.35f, -4.75f, -5.30f, 0.30f, 1.10f, 0.22f)
                        .addBox(-1.25f, -4.75f, -5.30f, 0.30f, 1.10f, 0.22f)
                        // Right NV optical ring (mirrored)
                        .addBox(0.95f, -5.05f, -5.30f, 2.4f, 0.30f, 0.22f)
                        .addBox(0.95f, -3.65f, -5.30f, 2.4f, 0.30f, 0.22f)
                        .addBox(0.95f, -4.75f, -5.30f, 0.30f, 1.10f, 0.22f)
                        .addBox(3.05f, -4.75f, -5.30f, 0.30f, 1.10f, 0.22f)
                        // Side tactical micro-sensor HUD LED beacon
                        .addBox(-5.12f, -5.35f, -3.65f, 0.28f, 0.50f, 0.55f),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, 64, 32);
    }

    // --- Catsuit, Harness, Gloves, Boots & Heels -----------------------------

    private static HumanoidModel<AvatarRenderState> buildCatsuitChestModel(boolean slim) {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation suit = new CubeDeformation(0.32f);
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create().texOffs(16, 16).addBox(-4.0f, 0.0f, -2.0f, 8.0f, 12.0f, 4.0f, suit),
                PartPose.ZERO
        );
        float armW = slim ? 3.0f : 4.0f;
        float rightX = slim ? -2.0f : -3.0f;
        root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create().texOffs(40, 16).addBox(rightX, -2.0f, -2.0f, armW, 10.0f, 4.0f, suit),
                PartPose.offset(-5.0f, 2.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create().texOffs(40, 16).mirror().addBox(-1.0f, -2.0f, -2.0f, armW, 10.0f, 4.0f, suit),
                PartPose.offset(5.0f, 2.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildCatsuitLegsModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation legs = new CubeDeformation(0.28f);
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create().texOffs(16, 16).addBox(-4.0f, 9.0f, -2.0f, 8.0f, 3.0f, 4.0f, legs),
                PartPose.ZERO
        );
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create().texOffs(0, 16).addBox(-2.0f, 0.0f, -2.0f, 4.0f, 11.0f, 4.0f, legs),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create().texOffs(0, 16).mirror().addBox(-2.0f, 0.0f, -2.0f, 4.0f, 11.0f, 4.0f, legs),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildHarnessBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation overCatsuit = new CubeDeformation(0.55f);
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        // Waist cinch belt
                        .texOffs(16, 16).addBox(-4.0f, 8.6f, -2.0f, 8.0f, 1.8f, 4.0f, overCatsuit)
                        // Upper chest band
                        .texOffs(16, 16).addBox(-4.0f, 3.4f, -2.0f, 8.0f, 1.4f, 4.0f, overCatsuit)
                        // Left & right vertical shoulder straps
                        .texOffs(16, 16).addBox(-3.3f, 0.0f, -2.0f, 1.5f, 9.2f, 4.0f, overCatsuit)
                        .texOffs(16, 16).addBox(1.8f, 0.0f, -2.0f, 1.5f, 9.2f, 4.0f, overCatsuit),
                PartPose.ZERO
        );
        // Upper thigh garter straps
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create().texOffs(0, 16).addBox(-2.0f, 1.8f, -2.0f, 4.0f, 1.3f, 4.0f, overCatsuit),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create().texOffs(0, 16).mirror().addBox(-2.0f, 1.8f, -2.0f, 4.0f, 1.3f, 4.0f, overCatsuit),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildHarnessHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        // Center chest chrome O-ring & back ring
                        .texOffs(0, 0).addBox(-1.2f, 3.2f, -2.85f, 2.4f, 2.2f, 0.5f)
                        .addBox(-1.2f, 3.2f, 2.35f, 2.4f, 2.2f, 0.5f)
                        // Front waist buckle clasp
                        .addBox(-1.4f, 8.4f, -2.85f, 2.8f, 2.0f, 0.5f),
                PartPose.ZERO
        );
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildGlovesBaseModel(boolean slim) {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation glove = new CubeDeformation(0.42f);
        float armW = slim ? 3.0f : 4.0f;
        float rightX = slim ? -2.0f : -3.0f;
        root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create().texOffs(40, 16).addBox(rightX, 2.6f, -2.0f, armW, 7.4f, 4.0f, glove),
                PartPose.offset(-5.0f, 2.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create().texOffs(40, 16).mirror().addBox(-1.0f, 2.6f, -2.0f, armW, 7.4f, 4.0f, glove),
                PartPose.offset(5.0f, 2.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildGlovesHardwareModel(boolean slim) {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation band = new CubeDeformation(0.54f);
        float armW = slim ? 3.0f : 4.0f;
        float rightX = slim ? -2.0f : -3.0f;
        root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create().texOffs(0, 0).addBox(rightX, 6.4f, -2.0f, armW, 1.0f, 4.0f, band),
                PartPose.offset(-5.0f, 2.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create().texOffs(0, 0).addBox(-1.0f, 6.4f, -2.0f, armW, 1.0f, 4.0f, band),
                PartPose.offset(5.0f, 2.0f, 0.0f)
        );
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildBootsBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation boot = new CubeDeformation(0.48f);
        CubeDeformation sole = new CubeDeformation(0.56f);
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-2.0f, 4.2f, -2.0f, 4.0f, 7.8f, 4.0f, boot)
                        .texOffs(0, 16).addBox(-2.0f, 10.6f, -2.4f, 4.0f, 1.4f, 4.6f, sole),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(0, 16).mirror().addBox(-2.0f, 4.2f, -2.0f, 4.0f, 7.8f, 4.0f, boot)
                        .texOffs(0, 16).mirror().addBox(-2.0f, 10.6f, -2.4f, 4.0f, 1.4f, 4.6f, sole),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildHeelsBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation heelBoot = new CubeDeformation(0.45f);
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        // Ankle-to-calf sculpted glossy bootie + pointed toe
                        .texOffs(0, 16).addBox(-2.0f, 6.2f, -2.0f, 4.0f, 5.4f, 4.0f, heelBoot)
                        .texOffs(0, 16).addBox(-1.6f, 10.4f, -3.1f, 3.2f, 1.5f, 2.0f, new CubeDeformation(0.20f))
                        // Sculpted stiletto heel spike
                        .texOffs(0, 16).addBox(-0.65f, 10.0f, 1.4f, 1.3f, 2.4f, 1.2f),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(0, 16).mirror().addBox(-2.0f, 6.2f, -2.0f, 4.0f, 5.4f, 4.0f, heelBoot)
                        .texOffs(0, 16).mirror().addBox(-1.6f, 10.4f, -3.1f, 3.2f, 1.5f, 2.0f, new CubeDeformation(0.20f))
                        .texOffs(0, 16).mirror().addBox(-0.65f, 10.0f, 1.4f, 1.3f, 2.4f, 1.2f),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildHeelsHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        // Chrome stiletto tip & ankle strap buckle
                        .texOffs(0, 0).addBox(-0.55f, 11.8f, 1.45f, 1.1f, 0.7f, 1.1f)
                        .addBox(-2.55f, 7.6f, -0.6f, 0.6f, 1.2f, 1.2f),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(0, 0).addBox(-0.55f, 11.8f, 1.45f, 1.1f, 0.7f, 1.1f)
                        .addBox(1.95f, 7.6f, -0.6f, 0.6f, 1.2f, 1.2f),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    // --- Collars: Standard Latex Collar & Reinforced Posture Collar ----------

    private static HumanoidModel<AvatarRenderState> buildCollarBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        // Sleek raised latex neck collar band
                        .texOffs(16, 16)
                        .addBox(-2.8f, -0.5f, -2.5f, 5.6f, 1.9f, 5.0f, new CubeDeformation(0.28f)),
                PartPose.ZERO
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildCollarHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        // Front brushed-steel leash D-ring mount & ring loop
                        .texOffs(0, 0)
                        .addBox(-1.1f, 0.1f, -3.25f, 2.2f, 1.5f, 0.7f),
                PartPose.ZERO
        );
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildReinforcedCollarBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        // Wider, taller ergonomic armored posture collar band
                        .texOffs(16, 16)
                        .addBox(-3.15f, -1.0f, -2.8f, 6.3f, 2.6f, 5.6f, new CubeDeformation(0.32f))
                        // Upper padded rolled chin-support lip
                        .texOffs(16, 16)
                        .addBox(-2.95f, -1.35f, -2.65f, 5.9f, 0.65f, 5.3f, new CubeDeformation(0.24f)),
                PartPose.ZERO
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildReinforcedCollarHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        // Left & right brushed-steel side armor plates
                        .texOffs(0, 0)
                        .addBox(-3.85f, -0.95f, -2.1f, 0.85f, 2.4f, 4.2f, new CubeDeformation(0.05f))
                        .addBox(3.00f, -0.95f, -2.1f, 0.85f, 2.4f, 4.2f, new CubeDeformation(0.05f))
                        // Heavy front shackle mounting block + prominent lower shackle D-ring loop
                        .addBox(-1.45f, -0.45f, -3.55f, 2.9f, 1.85f, 0.65f)
                        .addBox(-1.25f, 1.40f, -3.80f, 2.5f, 0.45f, 0.55f)
                        .addBox(-1.25f, 0.55f, -3.80f, 0.45f, 0.90f, 0.55f)
                        .addBox(0.80f, 0.55f, -3.80f, 0.45f, 0.90f, 0.55f)
                        // Flanking side D-ring attachment lugs
                        .addBox(-4.20f, 0.05f, -0.65f, 0.45f, 1.0f, 1.3f)
                        .addBox(3.75f, 0.05f, -0.65f, 0.45f, 1.0f, 1.3f)
                        // Heavy rear lock clasp & latch tab
                        .addBox(-1.35f, -0.55f, 2.95f, 2.7f, 2.0f, 0.75f),
                PartPose.ZERO
        );
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    // --- Rubber-Steel Exosuit Armor Set (4 Pieces) ---------------------------

    private static HumanoidModel<AvatarRenderState> buildRubberSteelHelmetBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Glossy molded dark rubber exosuit shell
                        .texOffs(0, 0)
                        .addBox(-4.0f, -8.0f, -4.0f, 8.0f, 8.0f, 8.0f, new CubeDeformation(0.55f))
                        // Molded rubber neck seal gasket
                        .texOffs(0, 0)
                        .addBox(-3.6f, -0.6f, -3.6f, 7.2f, 1.1f, 7.2f, new CubeDeformation(0.32f)),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildRubberSteelHelmetHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Beveled brushed-steel crown crest ridge
                        .texOffs(0, 0)
                        .addBox(-1.35f, -9.15f, -4.4f, 2.7f, 1.15f, 8.8f, new CubeDeformation(0.08f))
                        // Heavy beveled brow armor hood plate
                        .addBox(-4.65f, -7.85f, -5.05f, 9.3f, 2.2f, 1.4f, new CubeDeformation(0.06f))
                        // Left & right beveled temple cheek guards
                        .addBox(-5.05f, -5.8f, -4.45f, 1.0f, 4.4f, 6.2f, new CubeDeformation(0.05f))
                        .addBox(4.05f, -5.8f, -4.45f, 1.0f, 4.4f, 6.2f, new CubeDeformation(0.05f))
                        // Articulated chin / jaw armor rim
                        .addBox(-3.9f, -2.35f, -5.05f, 7.8f, 2.1f, 1.25f, new CubeDeformation(0.06f))
                        // Rear occipital brushed-steel armor plate
                        .addBox(-4.2f, -7.4f, 4.15f, 8.4f, 5.4f, 0.9f, new CubeDeformation(0.05f)),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildRubberSteelHelmetVisorModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        PartDefinition head = root.addOrReplaceChild(
                "head",
                CubeListBuilder.create()
                        // Sculpted dark smoked curved half-visor shield
                        .texOffs(0, 0)
                        .addBox(-4.25f, -5.65f, -5.00f, 8.5f, 2.45f, 1.1f, new CubeDeformation(0.04f)),
                PartPose.ZERO
        );
        head.addOrReplaceChild("hat", CubeListBuilder.create(), PartPose.ZERO);
        return bakeHumanoid(mesh, ProceduralLatexTextures.VISOR_TINT_SIZE, ProceduralLatexTextures.VISOR_TINT_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildRubberSteelChestBaseModel(boolean slim) {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation compression = new CubeDeformation(0.44f);
        float armW = slim ? 3.0f : 4.0f;
        float rightX = slim ? -2.0f : -3.0f;
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(16, 16)
                        .addBox(-4.0f, 0.0f, -2.0f, 8.0f, 12.0f, 4.0f, compression),
                PartPose.ZERO
        );
        // Short tactical rubber compression upper-arm sleeves clearing latex_gloves cuffs
        root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(40, 16)
                        .addBox(rightX, -2.0f, -2.0f, armW, 7.2f, 4.0f, compression),
                PartPose.offset(-5.0f, 2.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(40, 16)
                        .mirror()
                        .addBox(-1.0f, -2.0f, -2.0f, armW, 7.2f, 4.0f, compression),
                PartPose.offset(5.0f, 2.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildRubberSteelChestHardwareModel(boolean slim) {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        float armW = slim ? 3.0f : 4.0f;
        float rightX = slim ? -2.0f : -3.0f;
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        // Beveled brushed-steel sternum / clavicle yoke plate
                        .texOffs(0, 0)
                        .addBox(-4.35f, 0.1f, -2.85f, 8.7f, 2.1f, 5.7f, new CubeDeformation(0.06f))
                        // Sculpted left & right pectoral armor plates
                        .addBox(-4.15f, 2.1f, -3.10f, 3.85f, 3.5f, 0.95f, new CubeDeformation(0.05f))
                        .addBox(0.30f, 2.1f, -3.10f, 3.85f, 3.5f, 0.95f, new CubeDeformation(0.05f))
                        // Articulated abdominal lame plates
                        .addBox(-3.35f, 6.0f, -2.90f, 6.7f, 1.75f, 0.75f)
                        .addBox(-2.95f, 8.15f, -2.85f, 5.9f, 1.65f, 0.70f)
                        // Dorsal upper armor plate + contoured spine armor ridge
                        .addBox(-3.9f, 1.8f, 2.25f, 7.8f, 4.2f, 0.85f)
                        .addBox(-1.45f, 5.8f, 2.35f, 2.9f, 4.6f, 0.80f),
                PartPose.ZERO
        );
        // Layered brushed-steel shoulder pauldrons
        root.addOrReplaceChild(
                "right_arm",
                CubeListBuilder.create()
                        .texOffs(0, 0)
                        .addBox(rightX - 0.55f, -2.55f, -2.65f, armW + 1.05f, 3.2f, 5.3f, new CubeDeformation(0.08f))
                        .addBox(rightX - 0.80f, 0.75f, -2.45f, 1.15f, 2.9f, 4.9f, new CubeDeformation(0.05f)),
                PartPose.offset(-5.0f, 2.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_arm",
                CubeListBuilder.create()
                        .texOffs(0, 0)
                        .addBox(-0.50f, -2.55f, -2.65f, armW + 1.05f, 3.2f, 5.3f, new CubeDeformation(0.08f))
                        .addBox(armW - 1.35f, 0.75f, -2.45f, 1.15f, 2.9f, 4.9f, new CubeDeformation(0.05f)),
                PartPose.offset(5.0f, 2.0f, 0.0f)
        );
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildRubberSteelLegsBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation hipWrap = new CubeDeformation(0.40f);
        CubeDeformation trousers = new CubeDeformation(0.38f);
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        .texOffs(16, 16)
                        .addBox(-4.0f, 8.6f, -2.0f, 8.0f, 3.4f, 4.0f, hipWrap),
                PartPose.ZERO
        );
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 16)
                        .addBox(-2.0f, 0.0f, -2.0f, 4.0f, 9.6f, 4.0f, trousers),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(0, 16)
                        .mirror()
                        .addBox(-2.0f, 0.0f, -2.0f, 4.0f, 9.6f, 4.0f, trousers),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildRubberSteelLegsHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "body",
                CubeListBuilder.create()
                        // Heavy brushed-steel tactical hip belt + prominent front buckle clasp
                        .texOffs(0, 0)
                        .addBox(-4.45f, 9.1f, -2.70f, 8.9f, 1.45f, 5.4f, new CubeDeformation(0.05f))
                        .addBox(-1.65f, 8.85f, -3.05f, 3.3f, 1.95f, 0.65f),
                PartPose.ZERO
        );
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        // Outer hip tasset & beveled thigh armor plate + articulated knee guard
                        .texOffs(0, 0)
                        .addBox(-2.75f, 0.6f, -2.25f, 0.90f, 4.8f, 4.5f, new CubeDeformation(0.05f))
                        .addBox(-2.25f, 4.7f, -2.95f, 4.5f, 2.5f, 1.05f, new CubeDeformation(0.06f)),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(0, 0)
                        .addBox(1.85f, 0.6f, -2.25f, 0.90f, 4.8f, 4.5f, new CubeDeformation(0.05f))
                        .addBox(-2.25f, 4.7f, -2.95f, 4.5f, 2.5f, 1.05f, new CubeDeformation(0.06f)),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }

    private static HumanoidModel<AvatarRenderState> buildRubberSteelBootsBaseModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        CubeDeformation shaft = new CubeDeformation(0.56f);
        CubeDeformation lugSole = new CubeDeformation(0.58f);
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        .texOffs(0, 16).addBox(-2.0f, 5.2f, -2.0f, 4.0f, 6.8f, 4.0f, shaft)
                        .texOffs(0, 16).addBox(-2.15f, 10.6f, -2.65f, 4.3f, 1.45f, 5.15f, lugSole),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(0, 16).mirror().addBox(-2.0f, 5.2f, -2.0f, 4.0f, 6.8f, 4.0f, shaft)
                        .texOffs(0, 16).mirror().addBox(-2.15f, 10.6f, -2.65f, 4.3f, 1.45f, 5.15f, lugSole),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, 64, 32);
    }

    private static HumanoidModel<AvatarRenderState> buildRubberSteelBootsHardwareModel() {
        MeshDefinition mesh = createEmptyHumanoidMesh();
        PartDefinition root = mesh.getRoot();
        root.addOrReplaceChild(
                "right_leg",
                CubeListBuilder.create()
                        // Sculpted brushed-steel shin greave + central vertical spine ridge
                        .texOffs(0, 0)
                        .addBox(-2.35f, 5.3f, -3.05f, 4.7f, 4.6f, 0.95f, new CubeDeformation(0.05f))
                        .addBox(-0.70f, 5.1f, -3.35f, 1.4f, 4.9f, 0.50f)
                        // Armored beveled toe-cap & riveted heel armor counter
                        .addBox(-2.35f, 9.75f, -3.40f, 4.7f, 1.95f, 1.65f, new CubeDeformation(0.06f))
                        .addBox(-2.30f, 9.35f, 1.85f, 4.6f, 2.35f, 1.15f, new CubeDeformation(0.05f))
                        // Outer twin locking steel clasps
                        .addBox(-2.95f, 6.5f, -1.1f, 0.65f, 2.2f, 2.2f),
                PartPose.offset(-1.9f, 12.0f, 0.0f)
        );
        root.addOrReplaceChild(
                "left_leg",
                CubeListBuilder.create()
                        .texOffs(0, 0)
                        .addBox(-2.35f, 5.3f, -3.05f, 4.7f, 4.6f, 0.95f, new CubeDeformation(0.05f))
                        .addBox(-0.70f, 5.1f, -3.35f, 1.4f, 4.9f, 0.50f)
                        .addBox(-2.35f, 9.75f, -3.40f, 4.7f, 1.95f, 1.65f, new CubeDeformation(0.06f))
                        .addBox(-2.30f, 9.35f, 1.85f, 4.6f, 2.35f, 1.15f, new CubeDeformation(0.05f))
                        .addBox(2.30f, 6.5f, -1.1f, 0.65f, 2.2f, 2.2f),
                PartPose.offset(1.9f, 12.0f, 0.0f)
        );
        return bakeHumanoid(mesh, ProceduralLatexTextures.HARDWARE_STEEL_SIZE, ProceduralLatexTextures.HARDWARE_STEEL_SIZE);
    }
}
