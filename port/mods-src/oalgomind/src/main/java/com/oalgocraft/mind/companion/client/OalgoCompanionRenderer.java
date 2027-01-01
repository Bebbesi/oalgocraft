package com.oalgocraft.mind.companion.client;

import com.mojang.blaze3d.vertex.PoseStack;
import com.oalgocraft.mind.companion.entity.OalgoCompanionEntity;
import java.util.Map;
import net.minecraft.ChatFormatting;
import net.minecraft.client.model.geom.ModelLayers;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.util.LightCoordsUtil;
import net.minecraft.client.renderer.SubmitNodeCollector;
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

            // Forward GoGoLoco heightOffset + poseLock before attach() (no-op on older v1 fbxskins builds).
            FbxCompanionBridge.setEntityGoGoLoco(
                    entity.getUUID(),
                    state.fbxPose,
                    state.fbxHeightOffset,
                    state.fbxPoseLock
            );

            Map<String, Float> menuOverrides = entity.getFbxMenuOverrides();
            FbxCompanionBridge.syncEntityMenuState(
                    entity.getUUID(), effectiveModel, state.fbxMenuJson, menuOverrides);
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

    @Override
    public Identifier getTextureLocation(AvatarRenderState rawState) {
        if (rawState instanceof CompanionRenderState state) {
            return CompanionClientBridge.skinTexture(state.skinId);
        }
        return CompanionClientBridge.skinTexture("antigravity");
    }
}
