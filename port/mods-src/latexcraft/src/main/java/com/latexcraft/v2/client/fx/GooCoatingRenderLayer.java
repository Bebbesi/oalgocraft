package com.latexcraft.v2.client.fx;

import com.google.common.reflect.TypeToken;
import com.latexcraft.client.fbx.FbxSkinsBridge;
import com.latexcraft.client.render.ProceduralLatexTextures;
import com.latexcraft.v2.LatexV2Contracts;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.model.EntityModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.RenderLayerParent;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.player.AvatarRenderer;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.util.context.ContextKey;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.PlayerModelType;
import net.neoforged.neoforge.client.event.EntityRenderersEvent;
import net.neoforged.neoforge.client.renderstate.RegisterRenderStateModifiersEvent;

/**
 * MC 26.4 {@link RenderLayer} attached to player {@link AvatarRenderer}s and living mob
 * {@link LivingEntityRenderer}s via {@link #onAddLayers(EntityRenderersEvent.AddLayers)}.
 *
 * <p>Renders:
 * <ul>
 *   <li>A sleek glossy black latex shell overlay when {@code goo_coated_black} is active</li>
 *   <li>A glossy pearl-white latex shell overlay when {@code goo_coated_white} is active</li>
 *   <li>A subtle animated iridescent sheen when {@code rubberscreen} is active</li>
 * </ul>
 *
 * <p>Uses NeoForge 26.4 {@link RegisterRenderStateModifiersEvent} to snapshot coating effects onto
 * {@link LivingEntityRenderState} during extraction (zero allocation for uncoated entities) and
 * submits through {@link SubmitNodeCollector} with {@link ProceduralLatexTextures} — zero direct
 * GL state mutations and zero shader leaks.
 */
public final class GooCoatingRenderLayer<
        S extends LivingEntityRenderState,
        M extends EntityModel<? super S>>
        extends RenderLayer<S, M> {

    public static final ContextKey<CoatingFxState> RENDER_DATA_KEY =
            new ContextKey<>(ModIdsV2.id("goo_coating_fx"));

    /** Slight shell inflation so the glossy latex film wraps cleanly outside skin/fur without z-fighting. */
    private static final float SHELL_SCALE_XZ = 1.028f;
    private static final float SHELL_SCALE_Y = 1.016f;

    /** Subtle extra inflation for the outer iridescent rubberscreen shimmer pass. */
    private static final float SHEEN_SCALE_XZ = 1.040f;
    private static final float SHEEN_SCALE_Y = 1.024f;

    public GooCoatingRenderLayer(RenderLayerParent<S, M> parent) {
        super(parent);
    }

    /**
     * Mod-bus hook for {@link RegisterRenderStateModifiersEvent}: snapshots active v2 coating
     * effects onto every {@link LivingEntityRenderState} (covering both players and mobs).
     */
    public static void onRegisterRenderStateModifiers(RegisterRenderStateModifiersEvent event) {
        event.registerEntityModifier(
                new TypeToken<LivingEntityRenderer<LivingEntity, LivingEntityRenderState, ?>>() {},
                GooCoatingRenderLayer::extractCoatingState
        );
    }

    /**
     * Mod-bus hook for {@link EntityRenderersEvent.AddLayers}: attaches
     * {@link GooCoatingRenderLayer} to all player/mannequin {@link AvatarRenderer}s and every
     * registered {@link LivingEntityRenderer}.
     */
    public static void onAddLayers(EntityRenderersEvent.AddLayers event) {
        for (PlayerModelType skinType : event.getSkins()) {
            AvatarRenderer<?> playerRenderer = event.getPlayerRenderer(skinType);
            if (playerRenderer != null) {
                attachUnchecked(playerRenderer);
            }
            AvatarRenderer<?> mannequinRenderer = event.getMannequinRenderer(skinType);
            if (mannequinRenderer != null) {
                attachUnchecked(mannequinRenderer);
            }
        }
        for (EntityType<?> entityType : event.getEntityTypes()) {
            EntityRenderer<?, ?> renderer = event.getRenderer(entityType);
            if (renderer instanceof LivingEntityRenderer<?, ?, ?> livingRenderer) {
                attachUnchecked(livingRenderer);
            }
        }
    }

    @SuppressWarnings({"unchecked", "rawtypes"})
    private static void attachUnchecked(LivingEntityRenderer<?, ?, ?> renderer) {
        LivingEntityRenderer raw = renderer;
        raw.addLayer(new GooCoatingRenderLayer(raw));
    }

    private static void extractCoatingState(LivingEntity entity, LivingEntityRenderState state) {
        if (entity == null || state == null) {
            return;
        }
        boolean black = ModEffectsV2.hasBlackGooCoating(entity);
        boolean white = ModEffectsV2.hasWhiteGooCoating(entity);
        boolean screen = ModEffectsV2.hasRubberscreen(entity);
        boolean caged = ModEffectsV2.isRubberCaged(entity);
        if (!black && !white && !screen && !caged) {
            return;
        }

        MobEffectInstance blackInst = black ? entity.getEffect(ModEffectsV2.GOO_COATED_BLACK) : null;
        MobEffectInstance whiteInst = white ? entity.getEffect(ModEffectsV2.GOO_COATED_WHITE) : null;
        MobEffectInstance screenInst = screen ? entity.getEffect(ModEffectsV2.RUBBERSCREEN) : null;

        int blackTicks = blackInst != null ? blackInst.getDuration() : LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        int whiteTicks = whiteInst != null ? whiteInst.getDuration() : LatexV2Contracts.GOO_COATED_DURATION_TICKS;
        int screenTicks = screenInst != null ? screenInst.getDuration() : LatexV2Contracts.RUBBERSCREEN_DURATION_TICKS;
        float timeSeconds = state.ageInTicks / (float) LatexV2Contracts.TICKS_PER_SECOND;

        CoatingFxState fx = CoatingFxState.resolve(
                black, blackTicks,
                white, whiteTicks,
                screen, screenTicks,
                caged,
                timeSeconds);
        if (fx.hasAnyVisual()) {
            state.setRenderData(RENDER_DATA_KEY, fx);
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
        if (FbxSkinsBridge.isIrisShadowPass()) {
            return;
        }

        CoatingFxState fx = state.getRenderData(RENDER_DATA_KEY);
        if (fx == null || (!fx.hasShellOverlay() && !fx.hasIridescentSheen())) {
            return;
        }

        ProceduralLatexTextures.ensureRegistered();

        M parentModel = getParentModel();
        int overlay = LivingEntityRenderer.getOverlayCoords(state, 0.0f);

        // 1. Sleek glossy black or pearl-white latex shell + crisp specular highlight streak pass
        if (fx.hasShellOverlay()) {
            poseStack.pushPose();
            try {
                poseStack.scale(SHELL_SCALE_XZ, SHELL_SCALE_Y, SHELL_SCALE_XZ);

                collector.order(10).submitModel(
                        parentModel,
                        state,
                        poseStack,
                        RenderTypes.entityTranslucent(ProceduralLatexTextures.ARMOR_BASE),
                        packedLight,
                        overlay,
                        fx.shellColorArgb(),
                        null,
                        0
                );

                if ((fx.specularColorArgb() >>> 24) > 0) {
                    collector.order(11).submitModel(
                            parentModel,
                            state,
                            poseStack,
                            RenderTypes.entityTranslucent(ProceduralLatexTextures.ARMOR_SPECULAR),
                            packedLight,
                            overlay,
                            fx.specularColorArgb(),
                            null,
                            0
                    );
                }
            } finally {
                poseStack.popPose();
            }
        }

        // 2. Subtle animated iridescent rubberscreen shimmer pass
        if (fx.hasIridescentSheen()) {
            float timeSeconds = state.ageInTicks / (float) LatexV2Contracts.TICKS_PER_SECOND;
            float uScroll = (timeSeconds * 0.14f) % 1.0f;
            float vScroll = (timeSeconds * 0.09f) % 1.0f;
            int iridescentArgb = CoatingFxState.computeIridescentArgb(timeSeconds, fx.sheenAlpha());

            poseStack.pushPose();
            try {
                poseStack.scale(SHEEN_SCALE_XZ, SHEEN_SCALE_Y, SHEEN_SCALE_XZ);

                collector.order(12).submitModel(
                        parentModel,
                        state,
                        poseStack,
                        RenderTypes.energySwirl(ProceduralLatexTextures.ARMOR_SPECULAR, uScroll, vScroll),
                        packedLight,
                        overlay,
                        iridescentArgb,
                        null,
                        0
                );
            } finally {
                poseStack.popPose();
            }
        }
    }
}
