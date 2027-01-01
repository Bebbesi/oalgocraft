package com.latexcraft.client.fbx;

import com.latexcraft.LatexCraft;
import com.latexcraft.ModConfig;
import com.latexcraft.client.fbx.polish.FbxPolishHooks;
import com.latexcraft.config.LatexClientConfig;
import com.latexcraft.leash.LeashClientCache;
import com.mojang.blaze3d.ProjectionType;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.blaze3d.vertex.PoseStack;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.player.AvatarRenderer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.player.PlayerModelType;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import org.jetbrains.annotations.Nullable;
import org.joml.Matrix4f;
import org.joml.Vector3f;

/**
 * {@link RenderLayer} attached to every player {@link AvatarRenderer} that renders LatexCraft's 13
 * skinned 3D FBX wearables live on top of any {@code fbxskins} player avatar (Callie 1:1 exact
 * transfer + automatic {@link FbxRetargeter} proportion retargeting onto any other player's custom
 * avatar).
 *
 * <p>Degrades gracefully with ZERO crashes when {@code fbxskins} is absent, when an individual FBX
 * asset is missing/unbaked, or when rendering vanilla (non-FBX) players, allowing
 * {@code LatexArmorLayer} to draw vanilla overlays instead. Also publishes live world-space
 * {@code NECK} front D-ring (supporting both {@code latex_collar} and {@code reinforced_collar})
 * and {@code HAND} grip anchors into {@link FbxBoneAccessor} for {@code LatexLeashRenderer}.
 */
public final class FbxWearableLayer extends RenderLayer<AvatarRenderState, PlayerModel> {
    private static final FbxWearableSlot[] ORDERED_SLOTS = FbxWearableSlot.renderOrderedInternal();
    private static final AtomicBoolean LOGGED_FIRST_SUBMIT = new AtomicBoolean(false);

    /**
     * Exact calibrated front chrome D-ring bottom-wire offset relative to {@code Role.NECK} in
     * {@code SkinModel} coordinates ({@code -Z} forward, {@code +Y} down; Callie ref scale
     * {@code S=1.366618}, {@code HIPS->HEAD=0.621577}, verified against Wave-4 level planar
     * {@code latex_collar.fbx}, wire-cluster delta {@code 0.18 mm}).
     */
    public static final float DEFAULT_NECK_DRING_OFFSET_X = 0.00000f;
    public static final float DEFAULT_NECK_DRING_OFFSET_Y = -0.02999f;
    public static final float DEFAULT_NECK_DRING_OFFSET_Z = -0.06528f;

    /**
     * Exact calibrated front shackle D-ring bottom-wire offset relative to {@code Role.NECK} in
     * {@code SkinModel} coordinates ({@code -Z} forward, {@code +Y} down; Callie ref scale
     * {@code S=1.366618}, {@code HIPS->HEAD=0.621577}, verified against Wave-4 level planar
     * {@code reinforced_collar.fbx} live baked front-wire cluster, delta {@code 0.28 mm}).
     */
    public static final float DEFAULT_REINFORCED_NECK_DRING_OFFSET_X = 0.00000f;
    public static final float DEFAULT_REINFORCED_NECK_DRING_OFFSET_Y = -0.03646f;
    public static final float DEFAULT_REINFORCED_NECK_DRING_OFFSET_Z = -0.06146f;

    static final float CALLIE_REF_HIPS_TO_HEAD = 0.621577f;

    /**
     * Calibrated front chrome D-ring bottom-wire offsets relative to {@code Role.NECK} in
     * {@code SkinModel} coordinates ({@code -Z} forward, {@code +Y} down; ref
     * {@code HIPS->HEAD = 0.59346}) for {@link FbxAvatarProfile#HUMANOID_SLIM}.
     */
    public static final float HUMANOID_SLIM_NECK_DRING_OFFSET_X = 0.00000f;
    public static final float HUMANOID_SLIM_NECK_DRING_OFFSET_Y = -0.00110f;
    public static final float HUMANOID_SLIM_NECK_DRING_OFFSET_Z = -0.06720f;

    public static final float HUMANOID_SLIM_REINFORCED_NECK_DRING_OFFSET_X = 0.00000f;
    public static final float HUMANOID_SLIM_REINFORCED_NECK_DRING_OFFSET_Y = 0.00573f;
    public static final float HUMANOID_SLIM_REINFORCED_NECK_DRING_OFFSET_Z = -0.07244f;

    static final float HUMANOID_SLIM_REF_HIPS_TO_HEAD = 0.59346f;

    /** Optional Wave-2/Wave-3 polish/tuning hook (installed by {@code FbxPolishHooks}). */
    private static volatile @Nullable TuningHook tuningHook;

    /**
     * Optional refined front D-ring offset relative to the avatar's {@code NECK} pivot in
     * {@code SkinModel} coordinates for {@link FbxWearableSlot#COLLAR}.
     */
    private static volatile @Nullable Vector3f collarDRingOffsetOverride;

    /**
     * Optional refined front shackle D-ring offset relative to the avatar's {@code NECK} pivot in
     * {@code SkinModel} coordinates for {@link FbxWearableSlot#REINFORCED_COLLAR}.
     */
    private static volatile @Nullable Vector3f reinforcedCollarDRingOffsetOverride;

    // Reusable per-render-thread scratch vectors (never retained across frames; dedicated collar vector avoids aliasing)
    private final Vector3f tmpLocal = new Vector3f();
    private final Vector3f tmpCollarModel = new Vector3f();
    private final Vector3f tmpCollarRest = new Vector3f();
    private final Vector3f tmpCamRel = new Vector3f();

    /**
     * Extension hook allowing Wave-2 polish/config modules (e.g. {@code FbxPolishHooks}) to supply
     * per-piece visibility, fine XYZ offsets, scale adjustments, gloss boost, first-person head
     * hiding, and Iris shadow-pass policy without editing this class.
     */
    public interface TuningHook {
        default boolean isEnabled() {
            return true;
        }

        default boolean isSlotVisible(FbxWearableSlot slot) {
            return true;
        }

        default boolean hideHeadWearablesInFirstPerson() {
            return true;
        }

        default boolean skipInIrisShadowPass() {
            return true;
        }

        default float glossSpecularBoost() {
            return 1.0f;
        }

        default float scaleFor(FbxWearableSlot slot) {
            return 1.0f;
        }

        default void offsetFor(FbxWearableSlot slot, Vector3f outOffset) {
            outOffset.set(0.0f, 0.0f, 0.0f);
        }

        default int adjustColor(FbxWearableSlot slot, int argb, float gloss, boolean irisShadowPass) {
            return argb;
        }
    }

    public FbxWearableLayer(RenderLayerParent<AvatarRenderState, PlayerModel> parent) {
        super(parent);
    }

    /** Registers an optional Wave-2 {@link TuningHook} (e.g. from {@code FbxPolishHooks}). */
    public static void setTuningHook(@Nullable TuningHook hook) {
        tuningHook = hook;
    }

    /** Sets an explicit front D-ring local offset relative to the {@code NECK} bone in SkinModel space. */
    public static void setCollarDRingOffsetOverride(@Nullable Vector3f offset) {
        collarDRingOffsetOverride = offset != null ? new Vector3f(offset) : null;
    }

    /**
     * Sets an explicit front shackle D-ring local offset relative to the {@code NECK} bone in
     * SkinModel space for {@link FbxWearableSlot#REINFORCED_COLLAR}.
     */
    public static void setReinforcedCollarDRingOffsetOverride(@Nullable Vector3f offset) {
        reinforcedCollarDRingOffsetOverride = offset != null ? new Vector3f(offset) : null;
    }

    /** Returns the reference {@code HIPS -> HEAD} span for {@code profile}. */
    public static float referenceHipsToHead(@Nullable FbxAvatarProfile profile) {
        return profile == FbxAvatarProfile.HUMANOID_SLIM
                ? HUMANOID_SLIM_REF_HIPS_TO_HEAD
                : CALLIE_REF_HIPS_TO_HEAD;
    }

    /** Writes the default calibrated NECK front D-ring offset for {@code slot} (default profile) into {@code dest}. */
    public static Vector3f getDefaultCollarDRingOffset(@Nullable FbxWearableSlot slot, Vector3f dest) {
        return getDefaultCollarDRingOffset(FbxAvatarProfile.DEFAULT, slot, dest);
    }

    /** Writes the default calibrated NECK front D-ring offset for {@code (profile, slot)} into {@code dest}. */
    public static Vector3f getDefaultCollarDRingOffset(
            @Nullable FbxAvatarProfile profile,
            @Nullable FbxWearableSlot slot,
            Vector3f dest
    ) {
        if (profile == FbxAvatarProfile.HUMANOID_SLIM) {
            if (slot == FbxWearableSlot.REINFORCED_COLLAR) {
                return dest.set(
                        HUMANOID_SLIM_REINFORCED_NECK_DRING_OFFSET_X,
                        HUMANOID_SLIM_REINFORCED_NECK_DRING_OFFSET_Y,
                        HUMANOID_SLIM_REINFORCED_NECK_DRING_OFFSET_Z
                );
            }
            return dest.set(
                    HUMANOID_SLIM_NECK_DRING_OFFSET_X,
                    HUMANOID_SLIM_NECK_DRING_OFFSET_Y,
                    HUMANOID_SLIM_NECK_DRING_OFFSET_Z
            );
        }
        if (slot == FbxWearableSlot.REINFORCED_COLLAR) {
            return dest.set(
                    DEFAULT_REINFORCED_NECK_DRING_OFFSET_X,
                    DEFAULT_REINFORCED_NECK_DRING_OFFSET_Y,
                    DEFAULT_REINFORCED_NECK_DRING_OFFSET_Z
            );
        }
        return dest.set(
                DEFAULT_NECK_DRING_OFFSET_X,
                DEFAULT_NECK_DRING_OFFSET_Y,
                DEFAULT_NECK_DRING_OFFSET_Z
        );
    }

    /**
     * Writes the active NECK front D-ring offset for {@code slot} (override if configured,
     * otherwise calibrated default) into {@code dest}.
     */
    public static Vector3f getCollarDRingOffset(@Nullable FbxWearableSlot slot, Vector3f dest) {
        return getCollarDRingOffset(FbxAvatarProfile.DEFAULT, slot, dest);
    }

    /**
     * Writes the active NECK front D-ring offset for {@code (profile, slot)} (override if
     * configured, otherwise profile-calibrated default) into {@code dest}.
     */
    public static Vector3f getCollarDRingOffset(
            @Nullable FbxAvatarProfile profile,
            @Nullable FbxWearableSlot slot,
            Vector3f dest
    ) {
        Vector3f ov = slot == FbxWearableSlot.REINFORCED_COLLAR
                ? reinforcedCollarDRingOffsetOverride
                : collarDRingOffsetOverride;
        if (ov != null) {
            return dest.set(ov);
        }
        return getDefaultCollarDRingOffset(profile, slot, dest);
    }

    /**
     * Checks whether {@code slot} is currently enabled by the active {@link TuningHook}
     * (used by outfit-driven avatar fluff hiding so toggled-off pieces reveal fluff again).
     */
    static boolean isSlotVisibleForFluff(FbxWearableSlot slot) {
        TuningHook hook = tuningHook;
        if (hook == null) {
            return true;
        }
        return hook.isEnabled() && hook.isSlotVisible(slot);
    }

    /**
     * Mod-bus event hook for {@link EntityRenderersEvent.AddLayers} attaching
     * {@link FbxWearableLayer} to every {@link PlayerModelType} {@link AvatarRenderer}.
     */
    public static void onAddLayers(EntityRenderersEvent.AddLayers event) {
        for (PlayerModelType skinType : event.getSkins()) {
            AvatarRenderer<?> renderer = event.getPlayerRenderer(skinType);
            if (renderer != null) {
                addLayerUnchecked(renderer);
            }
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static void addLayerUnchecked(AvatarRenderer<?> renderer) {
        AvatarRenderer raw = renderer;
        raw.addLayer(new FbxWearableLayer(raw));
    }

    /**
     * Returns {@code true} iff this avatar is currently rendered by {@code fbxskins} and LatexCraft's
     * 3D FBX wearable engine is enabled. Used by {@code LatexArmorLayer} to skip duplicate vanilla
     * armor overlays cleanly.
     */
    public static boolean hasActiveFbxAvatar(@Nullable AvatarRenderState state) {
        if (state == null || !ModConfig.enableFbxWearables()) {
            return false;
        }
        TuningHook hook = tuningHook;
        if (hook != null && !hook.isEnabled()) {
            return false;
        }
        return FbxSkinsBridge.isAvailable() && FbxSkinsBridge.hasActiveFbxSkin(state);
    }

    /**
     * Returns {@code true} iff {@link FbxWearableLayer} handles rendering {@code slot} for this
     * avatar (allowing {@code LatexArmorLayer} to skip drawing duplicate vanilla overlays per slot
     * while still falling back if an FBX asset is missing or {@code fbxskins} is absent).
     */
    public static boolean isSlotRenderedByFbx(@Nullable AvatarRenderState state, @Nullable FbxWearableSlot slot) {
        if (slot == null || !hasActiveFbxAvatar(state)) {
            return false;
        }
        return isSlotRenderedByFbx(true, slot);
    }

    /** Fast overload reusing a pre-evaluated {@link #hasActiveFbxAvatar(AvatarRenderState)} check. */
    public static boolean isSlotRenderedByFbx(boolean hasFbxAvatar, @Nullable FbxWearableSlot slot) {
        if (!hasFbxAvatar || slot == null) {
            return false;
        }
        TuningHook hook = tuningHook;
        if (hook != null && !hook.isSlotVisible(slot)) {
            return false;
        }
        return FbxWearableManager.getInstance().isAssetReady(slot);
    }

    /**
     * Returns {@code true} when {@code LatexArmorLayer} should suppress vanilla boxy armor overlays
     * for {@code slot} on an active {@code fbxskins} avatar — covering ready assets, in-flight
     * async bakes (preventing a 1-frame boxy flash), and slots explicitly hidden via
     * {@link TuningHook#isSlotVisible(FbxWearableSlot)}, while still degrading to vanilla fallback
     * if the FBX resource is genuinely missing.
     */
    public static boolean isSlotSuppressedOnFbxAvatar(boolean hasFbxAvatar, @Nullable FbxWearableSlot slot) {
        if (!hasFbxAvatar || slot == null) {
            return false;
        }
        TuningHook hook = tuningHook;
        if (hook != null && !hook.isSlotVisible(slot)) {
            return true;
        }
        return !FbxWearableManager.getInstance().isAssetMissing(slot);
    }

    /**
     * Scales a Callie-calibrated collar front D-ring offset proportionally to {@code avatarRig}'s
     * {@code HIPS -> HEAD} span (clamped to {@code [0.25, 4.0]}) so fallback leash anchors stay
     * centered on the neck across petite, standard, and tall custom avatars.
     */
    public static Vector3f scaleCollarOffsetForRig(
            @Nullable FbxRetargeter.RigDescriptor avatarRig,
            Vector3f offsetInOut
    ) {
        return scaleCollarOffsetForRig(FbxAvatarProfile.DEFAULT, avatarRig, offsetInOut);
    }

    public static Vector3f scaleCollarOffsetForRig(
            @Nullable FbxAvatarProfile profile,
            @Nullable FbxRetargeter.RigDescriptor avatarRig,
            Vector3f offsetInOut
    ) {
        if (avatarRig == null || offsetInOut == null) {
            return offsetInOut;
        }
        float hipsToHead = avatarRig.segmentLength(FbxRetargeter.BoneRole.HIPS, FbxRetargeter.BoneRole.HEAD);
        if (Float.isFinite(hipsToHead) && hipsToHead > 1.0e-3f) {
            float refSpan = referenceHipsToHead(profile);
            float ratio = Math.max(0.25f, Math.min(4.0f, hipsToHead / refSpan));
            offsetInOut.mul(ratio);
        }
        return offsetInOut;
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
        if (!ModConfig.enableFbxWearables() || !FbxSkinsBridge.isAvailable()) {
            return;
        }
        TuningHook hook = tuningHook;
        if (hook != null && !hook.isEnabled()) {
            return;
        }

        boolean shadowPass = FbxSkinsBridge.isIrisShadowPass();
        if (!shadowPass && (hook == null || hook.skipInIrisShadowPass())) {
            shadowPass = FbxPolishHooks.shouldSkipShadowPass();
        }
        if (shadowPass && (hook == null || hook.skipInIrisShadowPass())) {
            return;
        }

        if (state.isInvisible && state.isInvisibleToPlayer) {
            return;
        }

        // Extract live fbxskins avatar rig + SkinPose.matrices; returns null for non-FBX vanilla players
        FbxSkinsBridge.PlayerFbxPose playerPose = FbxSkinsBridge.extractPlayerPose(state, getParentModel());
        if (playerPose == null) {
            return;
        }

        FbxAvatarProfile detectedProfile = playerPose.detectedProfile() != null
                ? playerPose.detectedProfile()
                : FbxAvatarProfile.DEFAULT;
        FbxAvatarProfile activeProfile = FbxAvatarProfileDetector.resolveEffectiveProfile(
                detectedProfile,
                LatexClientConfig.avatarProfileOverride()
        );
        if (isLocalPlayer(state)) {
            FbxSkinsBridge.recordLocalPlayerProfile(detectedProfile, activeProfile);
        }

        boolean guiPaperdoll = isGuiPaperdoll(state);

        // Read equipped LatexCraft wearables (armor + Curios + offhand fallback)
        FbxWearableRenderData equipped = state.getRenderData(FbxWearableRenderData.KEY);
        if (equipped == null) {
            equipped = FbxWearableRenderData.extractFallbackFromState(state);
        }

        // Track exact collar D-ring position (refined when COLLAR piece renders)
        Vector3f collarDRingModelPos = null;

        if (equipped != null && equipped.hasAnyEquipped()) {
            boolean localFirstPerson = !guiPaperdoll && isLocalPlayerFirstPerson(state, playerPose);
            boolean hideHeadFp = hook == null || hook.hideHeadWearablesInFirstPerson();
            float specBoost = hook != null ? hook.glossSpecularBoost() : 1.0f;
            int overlay = LivingEntityRenderer.getOverlayCoords(state, 0.0f);
            FbxWearableManager manager = FbxWearableManager.getInstance();

            for (FbxWearableSlot slot : ORDERED_SLOTS) {
                if (!equipped.isEquipped(slot)) {
                    continue;
                }
                if (slot.hideInLocalFirstPerson() && localFirstPerson && hideHeadFp) {
                    continue;
                }
                if (hook != null && !hook.isSlotVisible(slot)) {
                    continue;
                }

                FbxWearableAsset asset = manager.getOrRequest(activeProfile, slot);
                if (asset == null) {
                    continue;
                }

                float[] retargeted = FbxSkinsBridge.borrowFrameMatrices(
                        asset.boneCount() * FbxRetargeter.FLOATS_PER_MATRIX
                );
                if (!FbxRetargeter.retarget(
                        asset.rigDescriptor(),
                        playerPose.avatarRig(),
                        playerPose.poseMatrices(),
                        retargeted
                )) {
                    continue;
                }

                // Capture live 3D collar front D-ring directly from the retargeted collar mesh
                // (REINFORCED_COLLAR takes priority if both collar variants are somehow worn at once)
                boolean updatedCollarAnchor = false;
                if (slot.isCollarSlot() && !guiPaperdoll && !shadowPass) {
                    if (slot == FbxWearableSlot.REINFORCED_COLLAR || collarDRingModelPos == null) {
                        Vector3f computed = computeCollarDRingFromAsset(slot, asset, retargeted, playerPose);
                        if (computed != null) {
                            collarDRingModelPos = computed;
                            updatedCollarAnchor = true;
                        }
                    }
                }

                // Optional per-piece fine tuning (offset / scale) from Wave-2/Wave-3 FbxPolishHooks
                boolean pushedTuning = false;
                if (hook != null) {
                    float rawScale = hook.scaleFor(slot);
                    float pieceScale = (Float.isFinite(rawScale) && rawScale > 1.0e-4f) ? rawScale : 1.0f;
                    hook.offsetFor(slot, tmpLocal);
                    if (!Float.isFinite(tmpLocal.x) || !Float.isFinite(tmpLocal.y) || !Float.isFinite(tmpLocal.z)) {
                        tmpLocal.set(0.0f, 0.0f, 0.0f);
                    }
                    boolean hasOffset = Math.abs(tmpLocal.x) > 1.0e-5f
                            || Math.abs(tmpLocal.y) > 1.0e-5f
                            || Math.abs(tmpLocal.z) > 1.0e-5f;
                    boolean hasScale = Math.abs(pieceScale - 1.0f) > 1.0e-5f;
                    if (hasOffset || hasScale) {
                        poseStack.pushPose();
                        pushedTuning = true;
                        if (hasOffset) {
                            poseStack.translate(tmpLocal.x, tmpLocal.y, tmpLocal.z);
                        }
                        if (hasScale) {
                            poseStack.scale(pieceScale, pieceScale, pieceScale);
                        }
                        if (updatedCollarAnchor && collarDRingModelPos != null) {
                            if (hasScale) {
                                collarDRingModelPos.mul(pieceScale);
                            }
                            if (hasOffset) {
                                collarDRingModelPos.add(tmpLocal);
                            }
                        }
                    }
                }

                boolean submitted;
                if (slot == FbxWearableSlot.CATSUIT) {
                    submitted = submitCatsuit(
                            poseStack, collector, asset, retargeted, equipped,
                            hook, specBoost, shadowPass, packedLight, overlay
                    );
                } else {
                    float gloss = equipped.gloss(slot);
                    int tint = equipped.tintArgb(slot);
                    if (hook != null) {
                        tint = hook.adjustColor(slot, tint, gloss, shadowPass);
                    }
                    boolean emissiveActive = slot == FbxWearableSlot.TACTICAL_GAS_MASK
                            && equipped.isTacticalNightVisionActive();
                    FbxSkinsBridge.submitWearable(
                            poseStack, collector, asset, retargeted, null,
                            tint, gloss, specBoost, packedLight, overlay, emissiveActive
                    );
                    submitted = true;
                }

                if (submitted && LOGGED_FIRST_SUBMIT.compareAndSet(false, true)) {
                    LatexCraft.LOGGER.info(
                            "[LatexCraft] FbxWearableLayer.submit first FBX wearable rendered on fbxskins avatar (slot={}, profile={}, parts={}, verts={}, irisShaders={}, guiPaperdoll={})",
                            slot.pieceName(),
                            asset.profile().id(),
                            asset.partCount(),
                            asset.vertexCount(),
                            FbxSkinsBridge.isIrisShaderPackInUse(),
                            guiPaperdoll
                    );
                }

                if (pushedTuning) {
                    poseStack.popPose();
                }
            }
        }

        // Update live world-space NECK D-ring and HAND grip anchors only for active leash participants
        if (!guiPaperdoll && !shadowPass && LeashClientCache.isParticipant(state.id)) {
            boolean reinforcedCollarEquipped = equipped != null
                    && equipped.isEquipped(FbxWearableSlot.REINFORCED_COLLAR);
            publishLiveWorldAnchors(state, poseStack, playerPose, activeProfile, collarDRingModelPos, reinforcedCollarEquipped);
        }
    }

    private static boolean submitCatsuit(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            FbxWearableAsset asset,
            float[] retargeted,
            FbxWearableRenderData equipped,
            @Nullable TuningHook hook,
            float specBoost,
            boolean shadowPass,
            int packedLight,
            int overlay
    ) {
        boolean chest = equipped.isCatsuitChestEquipped();
        boolean legs = equipped.isCatsuitLeggingsEquipped();

        if (chest && legs) {
            int chestTint = equipped.catsuitChestTint();
            int legsTint = equipped.catsuitLeggingsTint();
            float chestGloss = equipped.catsuitChestGloss();
            float legsGloss = equipped.catsuitLeggingsGloss();
            if (hook != null) {
                chestTint = hook.adjustColor(FbxWearableSlot.CATSUIT, chestTint, chestGloss, shadowPass);
                legsTint = hook.adjustColor(FbxWearableSlot.CATSUIT, legsTint, legsGloss, shadowPass);
            }
            if (chestTint == legsTint && Math.abs(chestGloss - legsGloss) < 0.01f) {
                // Single unified draw call for the seamless full catsuit
                FbxSkinsBridge.submitWearable(
                        poseStack, collector, asset, retargeted, null,
                        chestTint, chestGloss, specBoost, packedLight, overlay
                );
            } else {
                // Independent upper/lower dye colors or gloss tiers
                FbxSkinsBridge.submitWearable(
                        poseStack, collector, asset, retargeted, asset.catsuitUpperQuads(),
                        chestTint, chestGloss, specBoost, packedLight, overlay
                );
                FbxSkinsBridge.submitWearable(
                        poseStack, collector, asset, retargeted, asset.catsuitLowerQuads(),
                        legsTint, legsGloss, specBoost, packedLight, overlay
                );
            }
            return true;
        } else if (chest) {
            float gloss = equipped.catsuitChestGloss();
            int tint = equipped.catsuitChestTint();
            if (hook != null) {
                tint = hook.adjustColor(FbxWearableSlot.CATSUIT, tint, gloss, shadowPass);
            }
            FbxSkinsBridge.submitWearable(
                    poseStack, collector, asset, retargeted, asset.catsuitUpperQuads(),
                    tint, gloss, specBoost, packedLight, overlay
            );
            return true;
        } else if (legs) {
            float gloss = equipped.catsuitLeggingsGloss();
            int tint = equipped.catsuitLeggingsTint();
            if (hook != null) {
                tint = hook.adjustColor(FbxWearableSlot.CATSUIT, tint, gloss, shadowPass);
            }
            FbxSkinsBridge.submitWearable(
                    poseStack, collector, asset, retargeted, asset.catsuitLowerQuads(),
                    tint, gloss, specBoost, packedLight, overlay
            );
            return true;
        }
        return false;
    }

    private @Nullable Vector3f computeCollarDRingFromAsset(
            FbxWearableSlot slot,
            FbxWearableAsset collarAsset,
            float[] retargetedMatrices,
            FbxSkinsBridge.PlayerFbxPose playerPose
    ) {
        Vector3f explicitOffset = slot == FbxWearableSlot.REINFORCED_COLLAR
                ? reinforcedCollarDRingOffsetOverride
                : collarDRingOffsetOverride;
        if (explicitOffset != null) {
            return FbxSkinsBridge.computeBonePointModelSpace(
                    playerPose.avatarRig(),
                    playerPose.poseMatrices(),
                    FbxRetargeter.BoneRole.NECK,
                    explicitOffset.x,
                    explicitOffset.y,
                    explicitOffset.z,
                    tmpCollarModel
            );
        }
        if (!collarAsset.copyCollarDRingRestLocal(tmpCollarRest)) {
            return null;
        }
        int neckBone = collarAsset.rigDescriptor().bone(FbxRetargeter.BoneRole.NECK);
        if (neckBone < 0) {
            neckBone = collarAsset.rigDescriptor().bone(FbxRetargeter.BoneRole.HEAD);
        }
        if (neckBone < 0) {
            neckBone = 0;
        }
        if (retargetedMatrices.length >= (neckBone + 1) * FbxRetargeter.FLOATS_PER_MATRIX) {
            FbxRetargeter.transformPoint(
                    retargetedMatrices, neckBone,
                    tmpCollarRest.x, tmpCollarRest.y, tmpCollarRest.z,
                    tmpCollarModel
            );
            if (Float.isFinite(tmpCollarModel.x)
                    && Float.isFinite(tmpCollarModel.y)
                    && Float.isFinite(tmpCollarModel.z)) {
                return tmpCollarModel;
            }
        }
        return null;
    }

    private void publishLiveWorldAnchors(
            AvatarRenderState state,
            PoseStack poseStack,
            FbxSkinsBridge.PlayerFbxPose playerPose,
            FbxAvatarProfile activeProfile,
            @Nullable Vector3f collarDRingModelPos,
            boolean reinforcedCollarEquipped
    ) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.gameRenderer == null || mc.gameRenderer.mainCamera() == null) {
            return;
        }
        Vec3 camPos = mc.gameRenderer.mainCamera().position();
        Matrix4f poseMat = poseStack.last().pose();

        // 1. NECK front D-ring anchor (collar mesh exact hook wire, override offset, or calibrated NECK front)
        Vector3f neckModel = collarDRingModelPos;
        if (neckModel == null) {
            FbxWearableSlot collarSlot = reinforcedCollarEquipped
                    ? FbxWearableSlot.REINFORCED_COLLAR
                    : FbxWearableSlot.COLLAR;
            boolean hasExplicitOverride = (collarSlot == FbxWearableSlot.REINFORCED_COLLAR
                    ? reinforcedCollarDRingOffsetOverride
                    : collarDRingOffsetOverride) != null;
            getCollarDRingOffset(activeProfile, collarSlot, tmpCollarRest);
            if (!hasExplicitOverride) {
                scaleCollarOffsetForRig(activeProfile, playerPose.avatarRig(), tmpCollarRest);
            }
            float ox = tmpCollarRest.x;
            float oy = tmpCollarRest.y;
            float oz = tmpCollarRest.z;
            neckModel = FbxSkinsBridge.computeBonePointModelSpace(
                    playerPose.avatarRig(), playerPose.poseMatrices(),
                    FbxRetargeter.BoneRole.NECK, ox, oy, oz, tmpLocal
            );
            if (neckModel == null) {
                neckModel = FbxSkinsBridge.computeBonePointModelSpace(
                        playerPose.avatarRig(), playerPose.poseMatrices(),
                        FbxRetargeter.BoneRole.HEAD, ox, oy + 0.08f, oz, tmpLocal
                );
            }
        }
        Vec3 collarWorld = neckModel != null ? toWorldSpace(poseMat, camPos, neckModel) : null;

        // 2. Left & Right HAND grip anchors (prefer SkinPose's exact hand grip matrices)
        Vec3 leftHandWorld = null;
        if (playerPose.hasLeftHand() && playerPose.leftHand() != null) {
            playerPose.leftHand().transformPosition(0.0f, 0.0f, 0.0f, tmpLocal);
            leftHandWorld = toWorldSpace(poseMat, camPos, tmpLocal);
        } else {
            Vector3f lh = FbxSkinsBridge.computeBonePointModelSpace(
                    playerPose.avatarRig(), playerPose.poseMatrices(),
                    FbxRetargeter.BoneRole.LEFT_HAND, 0.0f, 0.0f, 0.0f, tmpLocal
            );
            if (lh != null) {
                leftHandWorld = toWorldSpace(poseMat, camPos, lh);
            }
        }

        Vec3 rightHandWorld = null;
        if (playerPose.hasRightHand() && playerPose.rightHand() != null) {
            playerPose.rightHand().transformPosition(0.0f, 0.0f, 0.0f, tmpLocal);
            rightHandWorld = toWorldSpace(poseMat, camPos, tmpLocal);
        } else {
            Vector3f rh = FbxSkinsBridge.computeBonePointModelSpace(
                    playerPose.avatarRig(), playerPose.poseMatrices(),
                    FbxRetargeter.BoneRole.RIGHT_HAND, 0.0f, 0.0f, 0.0f, tmpLocal
            );
            if (rh != null) {
                rightHandWorld = toWorldSpace(poseMat, camPos, rh);
            }
        }

        FbxBoneAccessor.updateAnchors(state.id, collarWorld, leftHandWorld, rightHandWorld);
    }

    private @Nullable Vec3 toWorldSpace(Matrix4f poseMat, Vec3 camPos, Vector3f modelPoint) {
        poseMat.transformPosition(modelPoint, tmpCamRel);
        double wx = camPos.x + tmpCamRel.x;
        double wy = camPos.y + tmpCamRel.y;
        double wz = camPos.z + tmpCamRel.z;
        if (!Double.isFinite(wx) || !Double.isFinite(wy) || !Double.isFinite(wz)) {
            return null;
        }
        return new Vec3(wx, wy, wz);
    }

    private static boolean isGuiPaperdoll(AvatarRenderState state) {
        if (RenderSystem.getProjectionType() == ProjectionType.ORTHOGRAPHIC) {
            return true;
        }
        return state.x == 0.0 && state.y == 0.0 && state.z == 0.0 && state.distanceToCameraSq == 0.0;
    }

    private static boolean isLocalPlayer(AvatarRenderState state) {
        Minecraft mc = Minecraft.getInstance();
        return mc != null && mc.player != null && state.id == mc.player.getId();
    }

    private static boolean isLocalPlayerFirstPerson(AvatarRenderState state, FbxSkinsBridge.PlayerFbxPose pose) {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null || state.id != mc.player.getId()) {
            return false;
        }
        return mc.options.getCameraType().isFirstPerson() || pose.isFirstPersonAnimated();
    }
}
