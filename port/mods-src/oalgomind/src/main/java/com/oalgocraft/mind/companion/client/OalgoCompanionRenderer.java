package com.oalgocraft.mind.companion.client;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.Map;
import java.util.UUID;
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
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.player.PlayerModelType;
import net.minecraft.world.entity.player.PlayerSkin;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;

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

    private final PlayerModel wideModel;
    private final PlayerModel slimModel;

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
        String skinId = CompanionClientBridge.normalizeSkinId(entity.getSkinId());
        Identifier tex = CompanionClientBridge.skinTexture(skinId);
        rawState.skin = new PlayerSkin(
                new ClientAsset.ResourceTexture(tex, tex),
                null,
                null,
                slim ? PlayerModelType.SLIM : PlayerModelType.WIDE,
                true
        );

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
                FbxCompanionBridge.LookTargetAngles rawLook = resolveRawLookTarget(
                        entity, rawState, partialTick, animParams, fbxPose, task);
                FbxCompanionBridge.LookTargetAngles smoothLook =
                        FbxCompanionBridge.updateEntitySmoothLookTarget(
                                entity.getUUID(),
                                rawLook.active(),
                                rawLook.relYawDeg(),
                                rawLook.relPitchDeg(),
                                ageTicks
                        );
                state.fbxLookTargetActive = smoothLook.active();
                state.fbxLookTargetYaw = smoothLook.relYawDeg();
                state.fbxLookTargetPitch = smoothLook.relPitchDeg();
            } else {
                state.fbxLookTargetActive = false;
                state.fbxLookTargetYaw = 0.0f;
                state.fbxLookTargetPitch = 0.0f;
            }
            state.fbxNameplateOffsetY = 0.0f;
            state.mouthOpenness = mouth;
            state.fbxActive = false;

            // Ensure [AI] Name nameplate + Speaking/Listening/Task badge stay cleanly visible above FBX avatars.
            rawState.nameTag = Component.literal("[AI] ")
                    .withStyle(ChatFormatting.AQUA)
                    .append(Component.literal(state.displayName).withStyle(ChatFormatting.WHITE));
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
            // the freshly applied GoGoLoco, v4 skeletal animation, or look-target state for this frame.
            Map<String, Float> menuOverrides = entity.getFbxMenuOverrides();
            FbxCompanionBridge.syncEntityMenuState(
                    entity.getUUID(), effectiveModel, state.fbxMenuJson, menuOverrides);

            // Forward GoGoLoco heightOffset + poseLock before attach() (no-op on older v1 fbxskins builds).
            FbxCompanionBridge.setEntityGoGoLoco(
                    entity.getUUID(),
                    state.fbxPose,
                    state.fbxHeightOffset,
                    state.fbxPoseLock
            );

            // Forward synced v4 skeletal animation & smooth head/eye look target before attach()
            // (graceful no-op on v1/v2/v3 fbxskins builds).
            String liveAnimJson = entity.getAnimationJson();
            String safeLiveAnimJson = liveAnimJson != null ? liveAnimJson : "";
            FbxCompanionBridge.AnimationRenderParams animParams = state.fbxAnimationParams;
            if (animParams == null || !safeLiveAnimJson.equals(state.fbxAnimationJson)) {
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
            FbxCompanionBridge.syncEntityAnimationState(entity.getUUID(), animParams);

            if (state.fbxLookTargetActive) {
                FbxCompanionBridge.setEntityLookTarget(
                        entity.getUUID(),
                        state.fbxLookTargetYaw,
                        state.fbxLookTargetPitch
                );
            } else if (animParams.hasLookTarget()) {
                float relYaw = animParams.targetYaw() != null ? animParams.targetYaw() : 0.0f;
                float relPitch = animParams.targetPitch() != null ? animParams.targetPitch() : 0.0f;
                FbxCompanionBridge.setEntityLookTarget(entity.getUUID(), relYaw, relPitch);
            }

            // Forward synced v5 speaking state + amplitude before attach() (no-op on pre-v5 builds;
            // restores speaking state immediately if a model switch just cleared entity state).
            FbxCompanionBridge.syncEntitySpeakingState(
                    entity.getUUID(),
                    state.speaking,
                    state.voiceAmplitude,
                    entity.tickCount
            );

            state.fbxActive = FbxCompanionBridge.attach(
                    entity, rawState, effectiveModel, state.mouthOpenness, state.fbxPose, menuOverrides);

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
            rawState.nameTag = Component.literal("[AI] ")
                    .withStyle(ChatFormatting.AQUA)
                    .append(Component.literal(state.displayName).withStyle(ChatFormatting.WHITE));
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

        Component badge = null;
        if (state.speaking) {
            badge = Component.literal("\u266A Speaking").withStyle(ChatFormatting.AQUA);
        } else if (state.voiceHearing) {
            badge = Component.literal("\u25CF Listening").withStyle(ChatFormatting.GREEN);
        } else if (state.statusText != null && !state.statusText.isBlank()
                && !"idle".equalsIgnoreCase(state.statusText)) {
            String compact = state.statusText.length() > 28
                    ? state.statusText.substring(0, 25) + "..."
                    : state.statusText;
            badge = Component.literal(compact).withStyle(ChatFormatting.GRAY);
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

    private static FbxCompanionBridge.LookTargetAngles resolveRawLookTarget(
            OalgoCompanionEntity entity,
            AvatarRenderState rawState,
            float partialTick,
            FbxCompanionBridge.AnimationRenderParams animParams,
            String fbxPose,
            String activeTask
    ) {
        Level level = entity.level();
        Vec3 compPos = entity.getPosition(partialTick);
        double compEyeY = compPos.y + entity.getEyeHeight();
        float bodyYaw = rawState.bodyRot;

        // Priority 1: Live interpolated tracking of synced targetUuid (e.g. hug/caress Kaira666)
        if (level != null && !animParams.targetUuid().isEmpty()) {
            UUID targetUuid = parseUuidSafe(animParams.targetUuid());
            if (targetUuid != null) {
                Player targetPlayer = level.getPlayerByUUID(targetUuid);
                if (targetPlayer != null && targetPlayer.isAlive() && !targetPlayer.isSpectator()) {
                    Vec3 targetPos = targetPlayer.getPosition(partialTick);
                    double targetAimY = targetPos.y + targetPlayer.getEyeHeight() * 0.94;
                    FbxCompanionBridge.LookTargetAngles live = FbxCompanionBridge.computeRelativeLookAngles(
                            compPos.x, compEyeY, compPos.z, bodyYaw,
                            targetPos.x, targetAimY, targetPos.z,
                            FbxCompanionBridge.EXPLICIT_TARGET_LOOK_RANGE
                    );
                    if (live.active()) {
                        return live;
                    }
                }
            }
        }

        // Priority 2: Explicit relative targetYaw / targetPitch synced in animationJson
        if (animParams.hasLookTarget()) {
            float relYaw = animParams.targetYaw() != null ? animParams.targetYaw() : 0.0f;
            float relPitch = animParams.targetPitch() != null ? animParams.targetPitch() : 0.0f;
            return new FbxCompanionBridge.LookTargetAngles(relYaw, relPitch, true);
        }

        // Priority 3: Natural live eye/head tracking of owner (Kaira666) or nearest player
        if (level != null && FbxCompanionBridge.shouldAutoTrackOwnerLook(
                animParams.animId(),
                fbxPose,
                entity.isSleeping(),
                entity.isUsingItem(),
                rawState.swingAnimation > 0.0f,
                activeTask
        )) {
            Player focusPlayer = null;
            UUID ownerUuid = entity.getOwnerUuid();
            if (ownerUuid != null) {
                focusPlayer = level.getPlayerByUUID(ownerUuid);
            }
            if (focusPlayer == null) {
                focusPlayer = level.getNearestPlayer(entity, FbxCompanionBridge.DEFAULT_OWNER_LOOK_RANGE);
            }
            if (focusPlayer != null && focusPlayer.isAlive() && !focusPlayer.isSpectator()) {
                Vec3 targetPos = focusPlayer.getPosition(partialTick);
                double targetAimY = targetPos.y + focusPlayer.getEyeHeight() * 0.94;
                return FbxCompanionBridge.computeRelativeLookAngles(
                        compPos.x, compEyeY, compPos.z, bodyYaw,
                        targetPos.x, targetAimY, targetPos.z,
                        FbxCompanionBridge.DEFAULT_OWNER_LOOK_RANGE
                );
            }
        }

        return FbxCompanionBridge.LookTargetAngles.INACTIVE;
    }

    private static UUID parseUuidSafe(String raw) {
        if (raw == null || raw.isBlank()) {
            return null;
        }
        try {
            return UUID.fromString(raw.trim());
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    @Override
    public Identifier getTextureLocation(AvatarRenderState rawState) {
        if (rawState instanceof CompanionRenderState state) {
            return CompanionClientBridge.skinTexture(state.skinId);
        }
        return CompanionClientBridge.skinTexture("antigravity");
    }
}
