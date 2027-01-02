package com.latexcraft.v2.client.fx;

import com.google.common.reflect.TypeToken;
import com.latexcraft.ModIds;
import com.latexcraft.client.fbx.FbxSkinsBridge;
import com.latexcraft.client.fbx.polish.FbxPolishHooks;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v3.client.goo.FbxGooHaloLayer;
import com.latexcraft.v3.client.goo.FbxGooReflectionBridge;
import com.latexcraft.v3.client.goo.GooCoatingClientEvents;
import com.latexcraft.v3.client.goo.GooCoatingProfile;
import com.latexcraft.v3.client.goo.GooCoatingSyncCache;
import com.latexcraft.v3.client.goo.GooCoatingTextures;
import com.latexcraft.v3.client.goo.GooCoatingVariant;
import com.latexcraft.v3.client.goo.GooDripRibbonRenderer;
import com.latexcraft.v3.client.goo.VanillaGooShellModels;
import com.mojang.blaze3d.ProjectionType;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.blaze3d.vertex.PoseStack;
import java.util.Map;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.player.AvatarRenderer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.core.Holder;
import net.minecraft.resources.Identifier;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.util.context.ContextKey;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.PlayerModelType;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.renderstate.RegisterRenderStateModifiersEvent;

/**
 * MC 26.4 {@link RenderLayer} attached to player {@link AvatarRenderer}s and living mob
 * {@link LivingEntityRenderer}s via {@link #onAddLayers(EntityRenderersEvent.AddLayers)}.
 *
 * <p>Provides dual rock-solid visibility across BOTH non-FBX (vanilla {@link HumanoidModel} /
 * armored players / living mobs) and {@code fbxskins} 3D avatars (via companion
 * {@link FbxGooHaloLayer}):
 * <ul>
 *   <li><strong>Non-FBX players &amp; humanoids:</strong> Crisp glossy translucent goo shell
 *       wrapping head/body/arms/legs AND dynamically expanding over worn helmet/chestplate/
 *       leggings/boots, paired with animated downward-scrolling drip UV ({@code breezeWind}),
 *       wet specular / pulsing emissive streaks ({@code energySwirl} +
 *       {@code entityTranslucentEmissive}), and 3D limb-anchored dripping goo ribbons.</li>
 *   <li><strong>FBXCraft ({@code fbxskins}) avatars:</strong> Automatically defers to
 *       {@link FbxGooHaloLayer} (never draws a boxy vanilla shell over Callie/Zae/custom FBX
 *       models) while sharing the exact multiplayer-synced {@link #V3_PROFILE_KEY} state.</li>
 * </ul>
 */
public final class GooCoatingRenderLayer<
        S extends LivingEntityRenderState,
        M extends EntityModel<? super S>>
        extends RenderLayer<S, M> {

    public static final ContextKey<CoatingFxState> RENDER_DATA_KEY =
            new ContextKey<>(ModIdsV2.id("goo_coating_fx"));

    public static final ContextKey<GooCoatingProfile> V3_PROFILE_KEY =
            new ContextKey<>(ModIdsV2.id("goo_coating_v3_profile"));

    /** Slight shell inflation for non-humanoid living mobs (avoids z-fighting cleanly). */
    private static final float MOB_SHELL_SCALE_XZ = 1.032f;
    private static final float MOB_SHELL_SCALE_Y = 1.018f;

    /** Subtle extra inflation for outer specular / emissive shimmer pass on non-humanoid mobs. */
    private static final float MOB_SHEEN_SCALE_XZ = 1.044f;
    private static final float MOB_SHEEN_SCALE_Y = 1.026f;

    private final boolean slimArms;
    private final float[] vanillaRibbonAnchors = new float[GooDripRibbonRenderer.MAX_ANCHORS * 3];

    public GooCoatingRenderLayer(RenderLayerParent<S, M> parent) {
        this(parent, false);
    }

    public GooCoatingRenderLayer(RenderLayerParent<S, M> parent, boolean slimArms) {
        super(parent);
        this.slimArms = slimArms;
    }

    /**
     * Mod-bus hook for {@link RegisterRenderStateModifiersEvent}: snapshots active local AND
     * multiplayer-synced goo coating profiles onto every {@link LivingEntityRenderState}.
     */
    public static void onRegisterRenderStateModifiers(RegisterRenderStateModifiersEvent event) {
        event.registerEntityModifier(
                new TypeToken<LivingEntityRenderer<LivingEntity, LivingEntityRenderState, ?>>() {},
                GooCoatingRenderLayer::extractCoatingState
        );
    }

    /**
     * Mod-bus hook for {@link EntityRenderersEvent.AddLayers}: attaches BOTH
     * {@link GooCoatingRenderLayer} (vanilla players/mobs) AND {@link FbxGooHaloLayer}
     * ({@code fbxskins} players &amp; {@code FbxEntityApi} humanoids) to all renderers.
     */
    public static void onAddLayers(EntityRenderersEvent.AddLayers event) {
        GooCoatingClientEvents.ensureGameBusRegistered();
        for (PlayerModelType skinType : event.getSkins()) {
            boolean slim = skinType == PlayerModelType.SLIM;
            AvatarRenderer<?> playerRenderer = event.getPlayerRenderer(skinType);
            if (playerRenderer != null) {
                attachUnchecked(playerRenderer, slim);
            }
            AvatarRenderer<?> mannequinRenderer = event.getMannequinRenderer(skinType);
            if (mannequinRenderer != null) {
                attachUnchecked(mannequinRenderer, slim);
            }
        }
        for (EntityType<?> entityType : event.getEntityTypes()) {
            EntityRenderer<?, ?> renderer = event.getRenderer(entityType);
            if (renderer instanceof LivingEntityRenderer<?, ?, ?> livingRenderer) {
                attachUnchecked(livingRenderer, false);
            }
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static void attachUnchecked(LivingEntityRenderer<?, ?, ?> renderer, boolean slim) {
        LivingEntityRenderer raw = renderer;
        raw.addLayer(new GooCoatingRenderLayer(raw, slim));
        raw.addLayer(new FbxGooHaloLayer(raw));
    }

    private static void extractCoatingState(LivingEntity entity, LivingEntityRenderState state) {
        if (entity == null || state == null) {
            return;
        }
        boolean hasSynced = !GooCoatingSyncCache.isEmpty() && GooCoatingSyncCache.hasActive(entity.getId());
        if (!hasSynced && entity.getActiveEffectsMap().isEmpty()) {
            return;
        }

        float timeSeconds = state.ageInTicks / (float) LatexV2Contracts.TICKS_PER_SECOND;

        // 1. Inspect local active MobEffects (instant 1-tick precision for local player in SP/MP)
        boolean black = false;
        int blackTicks = LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        int blackAmp = 0;
        boolean white = false;
        int whiteTicks = LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        int whiteAmp = 0;
        boolean molten = false;
        int moltenTicks = LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        int moltenAmp = 0;
        boolean biolum = false;
        int biolumTicks = LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        int biolumAmp = 0;
        boolean screen = false;
        int screenTicks = LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS;
        boolean caged = false;
        boolean glowing = false;

        Map<Holder<MobEffect>, MobEffectInstance> activeEffects = entity.getActiveEffectsMap();
        if (!activeEffects.isEmpty()) {
            for (Map.Entry<Holder<MobEffect>, MobEffectInstance> entry : activeEffects.entrySet()) {
                Holder<MobEffect> holder = entry.getKey();
                MobEffectInstance inst = entry.getValue();
                if (holder == null || inst == null) {
                    continue;
                }
                if (holder.equals(ModEffectsV2.GOO_COATED_BLACK)) {
                    black = true;
                    blackTicks = inst.getDuration();
                    blackAmp = inst.getAmplifier();
                } else if (holder.equals(ModEffectsV2.GOO_COATED_WHITE)) {
                    white = true;
                    whiteTicks = inst.getDuration();
                    whiteAmp = inst.getAmplifier();
                } else if (holder.equals(ModEffectsV2.RUBBERSCREEN)) {
                    screen = true;
                    screenTicks = inst.getDuration();
                } else if (holder.equals(ModEffectsV2.RUBBER_CAGED)) {
                    caged = true;
                } else if (holder.equals(MobEffects.GLOWING)) {
                    glowing = true;
                } else {
                    Identifier key = holder.unwrapKey().map(k -> k.identifier()).orElse(null);
                    if (key != null && ModIds.MOD_ID.equals(key.getNamespace())) {
                        GooCoatingVariant extra = GooCoatingVariant.classifyRegistryPath(key.getPath());
                        if (extra == GooCoatingVariant.MOLTEN_LATEX) {
                            molten = true;
                            moltenTicks = inst.getDuration();
                            moltenAmp = inst.getAmplifier();
                        } else if (extra == GooCoatingVariant.BIOLUMINESCENT) {
                            biolum = true;
                            biolumTicks = inst.getDuration();
                            biolumAmp = inst.getAmplifier();
                        }
                    }
                }
            }
        }

        // 2. Merge multiplayer-synced entry (covers remote players/mobs where activeEffects is empty,
        //    plus fluid-immersion molten/bioluminescent coatings synced from the server!)
        GooCoatingSyncCache.Entry syncedEntry = hasSynced ? GooCoatingSyncCache.get(entity.getId()) : null;
        boolean syncedHasImmersion = syncedEntry != null
                && (syncedEntry.flags() & (GooCoatingProfile.FLAG_MOLTEN_IMMERSION | GooCoatingProfile.FLAG_BIOLUM_IMMERSION)) != 0;

        GooCoatingProfile v3Profile;
        if (syncedEntry != null && (activeEffects.isEmpty() || syncedHasImmersion)) {
            v3Profile = syncedEntry.toProfile(timeSeconds);
        } else {
            v3Profile = GooCoatingProfile.resolve(
                    black, blackTicks, blackAmp,
                    white, whiteTicks, whiteAmp,
                    molten, moltenTicks, moltenAmp,
                    biolum, biolumTicks, biolumAmp,
                    screen, screenTicks,
                    caged,
                    entity.isOnFire(),
                    glowing,
                    timeSeconds
            );
            if (!v3Profile.isVisible() && syncedEntry != null) {
                v3Profile = syncedEntry.toProfile(timeSeconds);
            }
        }

        if (v3Profile != null && v3Profile.isVisible()) {
            state.setRenderData(V3_PROFILE_KEY, v3Profile);
        }

        // Preserve legacy v2 CoatingFxState snapshot for any downstream HUD/compat consumers
        if (black || white || screen || caged) {
            CoatingFxState fx = CoatingFxState.resolve(
                    black, blackTicks,
                    white, whiteTicks,
                    screen, screenTicks,
                    caged,
                    timeSeconds
            );
            if (fx.hasAnyVisual()) {
                state.setRenderData(RENDER_DATA_KEY, fx);
            }
        }
    }

    @Override
    public void submit(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int packedLight,
            S state,
            float yRot,
            float xRot
    ) {
        if (state.isInvisible && state.isInvisibleToPlayer) {
            return;
        }
        if (FbxSkinsBridge.isIrisShadowPass()
                || FbxGooReflectionBridge.isIrisShadowPass()
                || FbxPolishHooks.shouldSkipShadowPass()) {
            return;
        }
        // Never draw a boxy vanilla shell on an active FBXCraft avatar (FbxGooHaloLayer renders the real FBX mesh!)
        if (FbxGooReflectionBridge.hasActiveFbxBody(state)) {
            return;
        }

        GooCoatingProfile profile = state.getRenderData(V3_PROFILE_KEY);
        if (profile == null || !profile.isVisible()) {
            return;
        }

        int overlay = LivingEntityRenderer.getOverlayCoords(state, 0.0f);
        float timeSeconds = state.ageInTicks / (float) LatexV2Contracts.TICKS_PER_SECOND;
        float vScroll = GooCoatingProfile.computeVerticalScroll(timeSeconds, profile.scrollSpeed());
        float uScroll = (float) Math.sin(timeSeconds * 0.55) * 0.04f;

        if (state instanceof HumanoidRenderState humanoidState && getParentModel() instanceof HumanoidModel<?> parentHumanoid) {
            submitVanillaHumanoidGoo(
                    poseStack,
                    collector,
                    humanoidState,
                    parentHumanoid,
                    profile,
                    timeSeconds,
                    uScroll,
                    vScroll,
                    packedLight,
                    overlay
            );
        } else {
            submitGenericMobGoo(
                    poseStack,
                    collector,
                    state,
                    profile,
                    timeSeconds,
                    uScroll,
                    vScroll,
                    packedLight,
                    overlay
            );
        }
    }

    private void submitVanillaHumanoidGoo(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            HumanoidRenderState state,
            HumanoidModel<?> parentHumanoid,
            GooCoatingProfile profile,
            float timeSeconds,
            float uScroll,
            float vScroll,
            int packedLight,
            int overlay
    ) {
        boolean hideHeadFp = state instanceof AvatarRenderState avatarState
                && !isGuiPaperdoll(avatarState)
                && isLocalFirstPerson(avatarState);

        boolean headArmored = state.headEquipment != null && !state.headEquipment.isEmpty();
        boolean chestArmored = state.chestEquipment != null && !state.chestEquipment.isEmpty();
        boolean legsArmored = state.legsEquipment != null && !state.legsEquipment.isEmpty();
        boolean bootsArmored = state.feetEquipment != null && !state.feetEquipment.isEmpty();

        Identifier baseTex = GooCoatingTextures.baseFor(profile.variant());
        Identifier emTex = GooCoatingTextures.emissiveFor(profile.variant());

        if (!hideHeadFp) {
            submitHumanoidRegion(
                    poseStack, collector,
                    VanillaGooShellModels.headShell(headArmored),
                    state, profile, baseTex, emTex, timeSeconds, uScroll, vScroll, packedLight, overlay
            );
        }

        submitHumanoidRegion(
                poseStack, collector,
                VanillaGooShellModels.torsoAndArmsShell(slimArms, chestArmored),
                state, profile, baseTex, emTex, timeSeconds, uScroll, vScroll, packedLight, overlay
        );

        submitHumanoidRegion(
                poseStack, collector,
                VanillaGooShellModels.legsShell(legsArmored),
                state, profile, baseTex, emTex, timeSeconds, uScroll, vScroll, packedLight, overlay
        );

        submitHumanoidRegion(
                poseStack, collector,
                VanillaGooShellModels.bootsShell(bootsArmored),
                state, profile, baseTex, emTex, timeSeconds, uScroll, vScroll, packedLight, overlay
        );

        // 3D hanging dripping goo ribbons anchored to live posed torso/limbs/head!
        if (profile.hasRibbons()) {
            int count = populateVanillaRibbonAnchors(parentHumanoid, hideHeadFp, profile.ribbonCount(), vanillaRibbonAnchors);
            GooDripRibbonRenderer.submitRibbons(
                    poseStack,
                    collector,
                    vanillaRibbonAnchors,
                    count,
                    1.0f,
                    profile,
                    timeSeconds,
                    packedLight,
                    overlay,
                    false,
                    null,
                    null
            );
        }
    }

    private static void submitHumanoidRegion(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            HumanoidModel<HumanoidRenderState> shellModel,
            HumanoidRenderState state,
            GooCoatingProfile profile,
            Identifier baseTex,
            Identifier emTex,
            float timeSeconds,
            float uScroll,
            float vScroll,
            int packedLight,
            int overlay
    ) {
        // 1. Directional-lit glossy translucent goo coat (works with LabPBR _n/_s under Bliss shaders!)
        if (profile.hasShell()) {
            collector.order(10).submitModel(
                    shellModel,
                    state,
                    poseStack,
                    RenderTypes.entityTranslucent(baseTex, false),
                    packedLight,
                    overlay,
                    profile.shellColorArgb(),
                    null,
                    0
            );

            // 2. Animated downward-scrolling alpha-blended viscous drip curtain (breezeWind = TRANSLUCENT + UV scroll)
            collector.order(11).submitModel(
                    shellModel,
                    state,
                    poseStack,
                    RenderTypes.breezeWind(baseTex, uScroll, -vScroll),
                    packedLight,
                    overlay,
                    profile.dripFilmColorArgb(),
                    null,
                    0
            );

            // 3. Scrolling glossy wet specular highlight streaks (additive energySwirl, smooth continuous scroll)
            if ((profile.specularColorArgb() >>> 24) > 0) {
                float specV = GooCoatingProfile.computeVerticalScroll(timeSeconds, profile.scrollSpeed() * 1.35f);
                collector.order(12).submitModel(
                        shellModel,
                        state,
                        poseStack,
                        RenderTypes.energySwirl(GooCoatingTextures.SPECULAR, -uScroll * 1.5f, -specV),
                        packedLight,
                        overlay,
                        profile.specularColorArgb(),
                        null,
                        0
                );
            }
        }

        // 4. Full-bright pulsing emissive veins for Molten Crimson-Black, Bioluminescent Cyan-Violet, or Rubberscreen
        if (profile.hasEmissivePass()) {
            float emScroll = GooCoatingProfile.computeVerticalScroll(timeSeconds, profile.scrollSpeed() * 1.35f);
            collector.order(13).submitModel(
                    shellModel,
                    state,
                    poseStack,
                    RenderTypes.entityTranslucentEmissive(emTex),
                    LightCoordsUtil.FULL_BRIGHT,
                    overlay,
                    profile.emissiveColorArgb(),
                    null,
                    0
            );
            collector.order(14).submitModel(
                    shellModel,
                    state,
                    poseStack,
                    RenderTypes.energySwirl(emTex, uScroll * 1.4f, -emScroll),
                    LightCoordsUtil.FULL_BRIGHT,
                    overlay,
                    profile.emissiveColorArgb(),
                    null,
                    0
            );
        }
    }

    private void submitGenericMobGoo(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            S state,
            GooCoatingProfile profile,
            float timeSeconds,
            float uScroll,
            float vScroll,
            int packedLight,
            int overlay
    ) {
        M parentModel = getParentModel();
        Identifier baseTex = GooCoatingTextures.baseFor(profile.variant());
        Identifier emTex = GooCoatingTextures.emissiveFor(profile.variant());

        if (profile.hasShell()) {
            poseStack.pushPose();
            try {
                poseStack.scale(MOB_SHELL_SCALE_XZ, MOB_SHELL_SCALE_Y, MOB_SHELL_SCALE_XZ);
                collector.order(10).submitModel(
                        parentModel,
                        state,
                        poseStack,
                        RenderTypes.entityTranslucent(baseTex, false),
                        packedLight,
                        overlay,
                        profile.shellColorArgb(),
                        null,
                        0
                );
                collector.order(11).submitModel(
                        parentModel,
                        state,
                        poseStack,
                        RenderTypes.breezeWind(baseTex, uScroll, -vScroll),
                        packedLight,
                        overlay,
                        profile.dripFilmColorArgb(),
                        null,
                        0
                );
            } finally {
                poseStack.popPose();
            }
        }

        if (profile.hasEmissivePass() || (profile.specularColorArgb() >>> 24) > 0) {
            poseStack.pushPose();
            try {
                poseStack.scale(MOB_SHEEN_SCALE_XZ, MOB_SHEEN_SCALE_Y, MOB_SHEEN_SCALE_XZ);
                if (profile.hasEmissivePass()) {
                    collector.order(12).submitModel(
                            parentModel,
                            state,
                            poseStack,
                            RenderTypes.entityTranslucentEmissive(emTex),
                            LightCoordsUtil.FULL_BRIGHT,
                            overlay,
                            profile.emissiveColorArgb(),
                            null,
                            0
                    );
                } else {
                    float specScroll = GooCoatingProfile.computeVerticalScroll(timeSeconds, profile.scrollSpeed() * 1.25f);
                    collector.order(12).submitModel(
                            parentModel,
                            state,
                            poseStack,
                            RenderTypes.energySwirl(GooCoatingTextures.SPECULAR, uScroll, -specScroll),
                            packedLight,
                            overlay,
                            profile.specularColorArgb(),
                            null,
                            0
                    );
                }
            } finally {
                poseStack.popPose();
            }
        }
    }

    /** Computes live model-space anchor points on a vanilla {@link HumanoidModel} for 3D dripping ribbons. */
    private static int populateVanillaRibbonAnchors(
            HumanoidModel<?> model,
            boolean hideHead,
            int maxCount,
            float[] outXyz
    ) {
        int limit = Math.min(maxCount, outXyz.length / 3);
        int out = 0;

        // Torso front/back, left/right arms, hips, left/right thighs, head chin (all in blocks, +Y down)
        out = appendAnchor(outXyz, out, limit, model.body.x / 16.0f, model.body.y / 16.0f + 0.34f, model.body.z / 16.0f - 0.16f);
        out = appendAnchor(outXyz, out, limit, model.body.x / 16.0f, model.body.y / 16.0f + 0.42f, model.body.z / 16.0f + 0.16f);
        out = appendAnchor(outXyz, out, limit, model.leftArm.x / 16.0f + 0.08f, model.leftArm.y / 16.0f + 0.38f, model.leftArm.z / 16.0f);
        out = appendAnchor(outXyz, out, limit, model.rightArm.x / 16.0f - 0.08f, model.rightArm.y / 16.0f + 0.38f, model.rightArm.z / 16.0f);
        out = appendAnchor(outXyz, out, limit, model.leftLeg.x / 16.0f + 0.06f, model.leftLeg.y / 16.0f + 0.24f, model.leftLeg.z / 16.0f - 0.10f);
        out = appendAnchor(outXyz, out, limit, model.rightLeg.x / 16.0f - 0.06f, model.rightLeg.y / 16.0f + 0.24f, model.rightLeg.z / 16.0f - 0.10f);
        if (!hideHead) {
            out = appendAnchor(outXyz, out, limit, model.head.x / 16.0f + 0.14f, model.head.y / 16.0f - 0.04f, model.head.z / 16.0f - 0.22f);
            out = appendAnchor(outXyz, out, limit, model.head.x / 16.0f - 0.14f, model.head.y / 16.0f - 0.04f, model.head.z / 16.0f + 0.22f);
        }
        return out;
    }

    private static int appendAnchor(float[] dst, int cursor, int limit, float x, float y, float z) {
        if (cursor >= limit) {
            return cursor;
        }
        dst[cursor * 3] = x;
        dst[cursor * 3 + 1] = y;
        dst[cursor * 3 + 2] = z;
        return cursor + 1;
    }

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
}
