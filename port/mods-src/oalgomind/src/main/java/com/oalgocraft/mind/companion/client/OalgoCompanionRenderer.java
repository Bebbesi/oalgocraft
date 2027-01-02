package com.oalgocraft.mind.companion.client;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.mind.companion.ai.CompanionGazeTracker;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.ChatFormatting;
import net.minecraft.client.model.geom.ModelLayers;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.client.renderer.entity.ArmorModelSet;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.HumanoidMobRenderer;
import net.minecraft.client.renderer.entity.layers.HumanoidArmorLayer;
import net.minecraft.client.renderer.entity.layers.PlayerItemInHandLayer;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.core.ClientAsset;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.player.PlayerModelType;
import net.minecraft.world.entity.player.PlayerSkin;

/**
 * MC 26.4 renderer for {@link OalgoCompanionEntity}.
 * <p>
 * Uses {@link PlayerModel} (supporting both wide 4px and slim 3px skins seamlessly),
 * {@link HumanoidArmorLayer}, {@link PlayerItemInHandLayer}, crouch/swing/use animations,
 * dynamic skin texture selection by {@code skinId}, optional FBXCraft 3D avatar rendering
 * with GoGoLoco pose/height/lock sync and real-time audio-envelope lip-sync, and a crisp
 * {@code [AI] Name} nameplate with a full-bright speaking/listening/task badge that hugs
 * the avatar head cleanly across standing, sitting, laying, and floating poses.
 */
public final class OalgoCompanionRenderer
        extends HumanoidMobRenderer<OalgoCompanionEntity, AvatarRenderState, PlayerModel> {

    private static final int MAX_SKIN_CACHE_ENTRIES = 32;
    private static final int MAX_COMPONENT_CACHE_ENTRIES = 64;
    private static final Component BADGE_SPEAKING =
            Component.literal("\u266A Speaking").withStyle(ChatFormatting.AQUA);
    private static final Component BADGE_LISTENING =
            Component.literal("\u25CF Listening").withStyle(ChatFormatting.GREEN);
    private static final ConcurrentHashMap<String, Identifier> SKIN_TEXTURE_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, PlayerSkin> WIDE_SKIN_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, PlayerSkin> SLIM_SKIN_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, Component> NAME_TAG_CACHE = new ConcurrentHashMap<>();
    private static final ConcurrentHashMap<String, Component> STATUS_BADGE_CACHE = new ConcurrentHashMap<>();

    private final PlayerModel wideModel;
    private final PlayerModel slimModel;

    static {
        OalgoCompanionEntity.setClientGazeTickHook(OalgoCompanionRenderer::onClientEntityGazeTick);
    }

    static void clearRenderCaches() {
        NAME_TAG_CACHE.clear();
        STATUS_BADGE_CACHE.clear();
    }

    private static String normalizeSkinIdFast(String raw) {
        if (raw == null || raw.isEmpty()) {
            return "antigravity";
        }
        return switch (raw) {
            case "antigravity", "kaira", "engineer", "sentinel", "builder", "scout" -> raw;
            default -> CompanionClientBridge.normalizeSkinId(raw);
        };
    }

    private static Identifier cachedSkinTexture(String normalizedSkinId) {
        Identifier tex = SKIN_TEXTURE_CACHE.get(normalizedSkinId);
        if (tex != null) {
            return tex;
        }
        if (SKIN_TEXTURE_CACHE.size() >= MAX_SKIN_CACHE_ENTRIES) {
            SKIN_TEXTURE_CACHE.clear();
        }
        Identifier created = CompanionClientBridge.skinTexture(normalizedSkinId);
        SKIN_TEXTURE_CACHE.put(normalizedSkinId, created);
        return created;
    }

    private static PlayerSkin cachedPlayerSkin(String normalizedSkinId, boolean slim) {
        ConcurrentHashMap<String, PlayerSkin> cache = slim ? SLIM_SKIN_CACHE : WIDE_SKIN_CACHE;
        PlayerSkin skin = cache.get(normalizedSkinId);
        if (skin != null) {
            return skin;
        }
        if (cache.size() >= MAX_SKIN_CACHE_ENTRIES) {
            cache.clear();
        }
        Identifier tex = cachedSkinTexture(normalizedSkinId);
        PlayerSkin created = new PlayerSkin(
                new ClientAsset.ResourceTexture(tex, tex),
                null,
                null,
                slim ? PlayerModelType.SLIM : PlayerModelType.WIDE,
                true
        );
        cache.put(normalizedSkinId, created);
        return created;
    }

    private static Component cachedNameTag(String displayName) {
        String safe = displayName == null ? "" : displayName;
        Component cached = NAME_TAG_CACHE.get(safe);
        if (cached != null) {
            return cached;
        }
        if (NAME_TAG_CACHE.size() >= MAX_COMPONENT_CACHE_ENTRIES) {
            NAME_TAG_CACHE.clear();
        }
        Component created = Component.literal("[AI] ")
                .withStyle(ChatFormatting.AQUA)
                .append(Component.literal(safe).withStyle(ChatFormatting.WHITE));
        NAME_TAG_CACHE.put(safe, created);
        return created;
    }

    private static Component cachedStatusBadge(String statusText) {
        if (statusText == null || statusText.isEmpty() || "idle".equalsIgnoreCase(statusText)) {
            return null;
        }
        Component cached = STATUS_BADGE_CACHE.get(statusText);
        if (cached != null) {
            return cached;
        }
        if (statusText.isBlank()) {
            return null;
        }
        if (STATUS_BADGE_CACHE.size() >= MAX_COMPONENT_CACHE_ENTRIES) {
            STATUS_BADGE_CACHE.clear();
        }
        String compact = statusText.length() > 28
                ? statusText.substring(0, 25) + "..."
                : statusText;
        Component created = Component.literal(compact).withStyle(ChatFormatting.GRAY);
        STATUS_BADGE_CACHE.put(statusText, created);
        return created;
    }

    private static void onClientEntityGazeTick(OalgoCompanionEntity entity) {
        if (entity == null || !entity.isAlive() || !entity.isClientGazeActive()
                || !FbxCompanionBridge.supportsEntityLookTarget()) {
            return;
        }
        String effectiveModel = FbxCompanionBridge.resolveEffectiveModel(entity.getFbxModel());
        if (effectiveModel.isEmpty()) {
            return;
        }
        FbxCompanionBridge.setEntityLookTarget(
                entity.getUUID(),
                entity.getClientGazeYawDeg(),
                entity.getClientGazePitchDeg()
        );
    }

    public OalgoCompanionRenderer(EntityRendererProvider.Context ctx) {
        this(ctx, new PlayerModel(ctx.bakeLayer(ModelLayers.PLAYER), false),
                new PlayerModel(ctx.bakeLayer(ModelLayers.PLAYER_SLIM), true));
    }

    private OalgoCompanionRenderer(
            EntityRendererProvider.Context ctx,
            PlayerModel wideModel,
            PlayerModel slimModel
    ) {
        super(ctx, wideModel, 0.5f);
        this.wideModel = wideModel;
        this.slimModel = slimModel;

        ArmorModelSet<PlayerModel> armorModels = ArmorModelSet.bake(
                ModelLayers.PLAYER_ARMOR,
                ctx.getModelSet(),
                part -> new PlayerModel(part, false)
        );
        this.addLayer(new HumanoidArmorLayer<>(this, armorModels, ctx.getEquipmentRenderer()));
        this.addLayer(new PlayerItemInHandLayer<>(this));
        if (FbxCompanionBridge.isAvailable()) {
            RenderLayer<AvatarRenderState, PlayerModel> fbxLayer = FbxCompanionBridge.createLayer(this);
            if (fbxLayer != null) {
                this.addLayer(fbxLayer);
            }
        }
    }

    @Override
    public AvatarRenderState createRenderState() {
        return new CompanionRenderState();
    }

    @Override
    public void extractRenderState(OalgoCompanionEntity entity, AvatarRenderState rawState, float partialTick) {
        super.extractRenderState(entity, rawState, partialTick);

        boolean slim = entity.isSlim();
        String skinId = normalizeSkinIdFast(entity.getSkinId());
        rawState.skin = cachedPlayerSkin(skinId, slim);

        // Enable all outer overlay layers so goggles, hard hats, hoods, pauldrons & headsets render
        rawState.showHat = true;
        rawState.showJacket = true;
        rawState.showLeftSleeve = true;
        rawState.showRightSleeve = true;
        rawState.showLeftPants = true;
        rawState.showRightPants = true;
        rawState.showCape = false;
        rawState.id = entity.getId();

        if (entity.isCrouchingFlag()) {
            rawState.isCrouching = true;
            rawState.isDiscrete = true;
        }

        if (rawState instanceof CompanionRenderState state) {
            state.skinId = skinId;
            state.slim = slim;
            state.displayName = entity.getCompanionName();
            state.role = entity.getRole();
            String task = entity.getActiveTask();
            state.statusText = (task != null && !task.isBlank()) ? task : entity.getStatusText();
            state.speaking = entity.isSpeaking();
            state.voiceHearing = entity.isVoiceHearing();
            state.voiceAmplitude = entity.getVoiceAmplitude();
            state.aiMode = entity.getAiMode();

            String effectiveModel = FbxCompanionBridge.resolveEffectiveModel(entity.getFbxModel());
            String fbxPose = entity.getFbxPose();
            String fbxMenuJson = entity.getFbxMenuJson();
            String fbxGoGoLocoJson = entity.getFbxGoGoLocoJson();
            FbxCompanionBridge.GoGoLocoRenderParams gogo =
                    FbxCompanionBridge.parseGoGoLocoJson(fbxGoGoLocoJson);
            String animJson = entity.getAnimationJson();
            FbxCompanionBridge.AnimationRenderParams animParams =
                    FbxCompanionBridge.parseAnimationJson(animJson);
            float ageTicks = entity.tickCount + partialTick;
            float mouth = FbxCompanionBridge.updateEntityMouthOpenness(
                    entity.getUUID(), state.speaking, state.voiceAmplitude, ageTicks);

            state.fbxModel = effectiveModel;
            state.fbxPose = fbxPose;
            state.fbxMenuJson = fbxMenuJson;
            state.fbxGoGoLocoJson = fbxGoGoLocoJson;
            state.fbxHeightOffset = gogo.heightOffset();
            state.fbxPoseLock = gogo.poseLock();
            state.fbxAutoStand = gogo.autoStand();
            state.fbxAnimationJson = animJson != null ? animJson : "";
            state.fbxAnimationParams = animParams;
            state.fbxAnimId = animParams.animId();
            state.fbxAnimSpeed = animParams.speed();
            state.fbxAnimBlendSec = animParams.blendSec();
            state.fbxAnimLoop = animParams.loop();
            state.fbxAnimLayer = animParams.layer();
            state.fbxAnimStartedAtTick = animParams.startedAtTick();
            if (!effectiveModel.isEmpty()) {
                CompanionGazeTracker.GazeResult rawGaze = CompanionGazeTracker.evaluateClientFrame(
                        entity,
                        rawState.bodyRot,
                        partialTick,
                        animParams.animId(),
                        animParams.targetUuid(),
                        animParams.targetYaw(),
                        animParams.targetPitch(),
                        fbxPose
                );
                CompanionGazeTracker.GazeResult smoothGaze =
                        entity.getGazeTracker().smoothTowardAtAge(rawGaze, ageTicks);
                state.fbxLookTargetActive = smoothGaze.active();
                state.fbxLookTargetYaw = smoothGaze.relYawDeg();
                state.fbxLookTargetPitch = smoothGaze.relPitchDeg();
            } else {
                state.fbxLookTargetActive = false;
                state.fbxLookTargetYaw = 0.0f;
                state.fbxLookTargetPitch = 0.0f;
            }
            state.fbxNameplateOffsetY = 0.0f;
            state.mouthOpenness = mouth;
            state.fbxActive = false;

            // Ensure [AI] Name nameplate + Speaking/Listening/Task badge stay cleanly visible above FBX avatars.
            rawState.nameTag = cachedNameTag(state.displayName);
        }
    }

    /**
     * NeoForge 26.4 {@code RegisterRenderStateModifiersEvent} callback running <em>after</em>
     * {@code EntityRenderState.resetRenderData()} so {@code FbxCompanionBridge.attach(...)}'s
     * custom render data survives into {@code submit(...)}.
     *
     * <p>Also forwards synced GoGoLoco state ({@code heightOffset}, {@code poseLock}) to FBXCraft
     * prior to {@code attach(...)} and adjusts {@code rawState.nameTagAttachment} Y cleanly when
     * the companion is standing, sitting, crouching, laying, floating, or vertically offset.
     */
    public static void applyFbxRenderStateModifier(OalgoCompanionEntity entity, AvatarRenderState rawState) {
        if (!(rawState instanceof CompanionRenderState state)) {
            return;
        }
        String effectiveModel = state.fbxModel;
        if (effectiveModel == null || effectiveModel.isBlank()) {
            effectiveModel = FbxCompanionBridge.resolveEffectiveModel(entity.getFbxModel());
            state.fbxModel = effectiveModel;
        }
        if (!effectiveModel.isEmpty() && FbxCompanionBridge.isAvailable()) {
            if (state.fbxGoGoLocoJson == null || state.fbxGoGoLocoJson.isBlank()) {
                String gogoJson = entity.getFbxGoGoLocoJson();
                FbxCompanionBridge.GoGoLocoRenderParams gogo =
                        FbxCompanionBridge.parseGoGoLocoJson(gogoJson);
                state.fbxGoGoLocoJson = gogoJson;
                state.fbxHeightOffset = gogo.heightOffset();
                state.fbxPoseLock = gogo.poseLock();
                state.fbxAutoStand = gogo.autoStand();
            }

            // Trigger once-per-session C2S catalog sync for dedicated servers (O(1) fast-path after first check).
            CompanionClientBridge.ensureFbxCatalogSynced(effectiveModel);

            // Sync outfit/menu state FIRST so a model change's clearEntityState(...) never wipes
            // the freshly applied GoGoLoco, v4 skeletal animation, expression weights, or look-target state.
            UUID entityId = entity.getUUID();
            String liveMenuJson = entity.getFbxMenuJson();
            state.fbxMenuJson = liveMenuJson;
            String liveExprJson = entity.getFbxExpressionWeightsJson();
            boolean v5Available = FbxCompanionBridge.isV5Available();
            FbxCompanionBridge.ExpressionWeightsRenderParams exprParams = v5Available
                    ? FbxCompanionBridge.parseExpressionWeightsJson(liveExprJson)
                    : FbxCompanionBridge.ExpressionWeightsRenderParams.EMPTY;
            FbxCompanionBridge.EffectiveMenuState effectiveMenu =
                    FbxCompanionBridge.resolveEffectiveMenuForRender(liveMenuJson, exprParams, v5Available);
            FbxCompanionBridge.syncEntityMenuState(
                    entityId, effectiveModel, effectiveMenu.menuKey(), effectiveMenu.menuOverrides());

            // Forward synced v5 smooth expression crossfade weights right after menu sync so a
            // model switch's clearEntityState(...) immediately restores active smooth expressions.
            if (v5Available) {
                FbxCompanionBridge.syncEntityExpressionWeightsJson(entityId, liveExprJson);
            }

            // Forward GoGoLoco heightOffset + poseLock before attach() (no-op on older v1 fbxskins builds).
            FbxCompanionBridge.setEntityGoGoLoco(
                    entityId,
                    state.fbxPose,
                    state.fbxHeightOffset,
                    state.fbxPoseLock
            );

            // Forward synced v4 skeletal animation & smooth head/eye look target before attach()
            // (graceful no-op on v1/v2/v3 fbxskins builds).
            String liveAnimJson = entity.getAnimationJson();
            String safeLiveAnimJson = liveAnimJson != null ? liveAnimJson : "";
            FbxCompanionBridge.AnimationRenderParams animParams = state.fbxAnimationParams;
            if (animParams == null || (safeLiveAnimJson != state.fbxAnimationJson
                    && !safeLiveAnimJson.equals(state.fbxAnimationJson))) {
                animParams = FbxCompanionBridge.parseAnimationJson(safeLiveAnimJson);
                state.fbxAnimationJson = safeLiveAnimJson;
                state.fbxAnimationParams = animParams;
                state.fbxAnimId = animParams.animId();
                state.fbxAnimSpeed = animParams.speed();
                state.fbxAnimBlendSec = animParams.blendSec();
                state.fbxAnimLoop = animParams.loop();
                state.fbxAnimLayer = animParams.layer();
                state.fbxAnimStartedAtTick = animParams.startedAtTick();
            }
            FbxCompanionBridge.syncEntityAnimationState(entityId, animParams);

            if (state.fbxLookTargetActive) {
                FbxCompanionBridge.setEntityLookTarget(
                        entityId,
                        state.fbxLookTargetYaw,
                        state.fbxLookTargetPitch
                );
            } else if (animParams.hasLookTarget()) {
                float relYaw = animParams.targetYaw() != null ? animParams.targetYaw() : 0.0f;
                float relPitch = animParams.targetPitch() != null ? animParams.targetPitch() : 0.0f;
                FbxCompanionBridge.setEntityLookTarget(entityId, relYaw, relPitch);
            }

            // Forward synced v5 speaking state + amplitude before attach() (no-op on pre-v5 builds;
            // restores speaking state immediately if a model switch just cleared entity state).
            FbxCompanionBridge.syncEntitySpeakingState(
                    entityId,
                    state.speaking,
                    state.voiceAmplitude,
                    entity.tickCount
            );

            state.fbxActive = FbxCompanionBridge.attach(
                    entity, rawState, effectiveModel, state.mouthOpenness, state.fbxPose, effectiveMenu.menuOverrides());

            if (state.fbxActive) {
                float deltaY = FbxCompanionBridge.computeNameplateOffsetY(state.fbxPose, state.fbxHeightOffset);
                state.fbxNameplateOffsetY = deltaY;
                if (rawState.nameTagAttachment != null && Math.abs(deltaY) > 1e-4f) {
                    rawState.nameTagAttachment = rawState.nameTagAttachment.add(0.0, deltaY, 0.0);
                }
            } else {
                state.fbxNameplateOffsetY = 0.0f;
            }
        } else {
            FbxCompanionBridge.clearEntityStateIfTracked(entity.getUUID());
            state.fbxActive = false;
            state.fbxNameplateOffsetY = 0.0f;
        }
        if (rawState.nameTag == null && state.displayName != null && !state.displayName.isBlank()) {
            rawState.nameTag = cachedNameTag(state.displayName);
        }
    }

    @Override
    public boolean shouldRender(
            OalgoCompanionEntity entity,
            Frustum frustum,
            double camX,
            double camY,
            double camZ,
            float partialTick
    ) {
        if (CompanionPovRenderGuard.shouldHideEntity(entity.getUUID())) {
            return false;
        }
        return super.shouldRender(entity, frustum, camX, camY, camZ, partialTick);
    }

    @Override
    public void submit(
            AvatarRenderState rawState,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraState
    ) {
        boolean slim = (rawState instanceof CompanionRenderState state) && state.slim;
        this.model = slim ? this.slimModel : this.wideModel;
        super.submit(rawState, poseStack, collector, cameraState);
    }

    @Override
    protected boolean shouldShowName(OalgoCompanionEntity entity, double distanceToCameraSq) {
        return distanceToCameraSq < 64.0 * 64.0;
    }

    @Override
    protected void submitNameDisplay(
            AvatarRenderState rawState,
            PoseStack poseStack,
            SubmitNodeCollector collector,
            CameraRenderState cameraState
    ) {
        super.submitNameDisplay(rawState, poseStack, collector, cameraState);
        if (!(rawState instanceof CompanionRenderState state) || rawState.nameTagAttachment == null) {
            return;
        }

        Component badge;
        if (state.speaking) {
            badge = BADGE_SPEAKING;
        } else if (state.voiceHearing) {
            badge = BADGE_LISTENING;
        } else {
            badge = cachedStatusBadge(state.statusText);
        }

        if (badge != null) {
            poseStack.pushPose();
            collector.submitNameTag(
                    poseStack,
                    rawState.nameTagAttachment,
                    -10,
                    badge,
                    !rawState.isDiscrete,
                    LightCoordsUtil.FULL_BRIGHT,
                    cameraState
            );
            poseStack.popPose();
        }
    }

    @Override
    public Identifier getTextureLocation(AvatarRenderState rawState) {
        if (rawState instanceof CompanionRenderState state) {
            return cachedSkinTexture(normalizeSkinIdFast(state.skinId));
        }
        return cachedSkinTexture("antigravity");
    }
}
