package com.latexcraft.v2.cross.client;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.cross.CrossPose;
import com.latexcraft.v2.cross.CrossPoseMath;
import com.latexcraft.v2.cross.CrossSeatEntity;
import com.latexcraft.v2.cross.ModCrossV2;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import java.util.ArrayDeque;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.client.entity.ClientAvatarEntity;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.renderer.entity.EntityRendererProvider;
import net.minecraft.client.renderer.entity.NoopRenderer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.core.Direction;
import net.minecraft.util.context.ContextKey;
import net.minecraft.world.entity.Avatar;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.RenderLivingEvent;
import net.neoforged.neoforge.client.registries.DependentDeferredRegister;
import net.neoforged.neoforge.client.renderstate.AvatarRenderStateModifier;
import net.neoforged.neoforge.client.renderstate.RegisterRenderStateModifiersEvent;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredHolder;
import org.jetbrains.annotations.Nullable;

/**
 * Client-only renderer &amp; visual pose hook for {@link CrossSeatEntity} on MC 26.4 / NeoForge 26.4.
 *
 * <p>Registers:
 * <ol>
 *   <li>{@link NoopRenderer} for {@link ModCrossV2#CROSS_SEAT} via
 *       {@link DependentDeferredRegister.EntityRenderers}.</li>
 *   <li>An {@link AvatarRenderStateModifier} that attaches {@link CrossPoseRenderData} (both
 *       {@link CrossPoseMath.PoseTransform} and {@link CrossPoseMath.LimbPose}) to players riding a
 *       {@link CrossSeatEntity}, preserves {@code isPassenger = true} (required so {@code fbxskins}
 *       disables its standing-idle override and reads our posed {@code PlayerModel} limbs verbatim,
 *       while {@code CrossPosePlayerModelMixin} cleanly replaces vanilla sitting angles at
 *       {@code priority = 900}), applies crouching for {@link CrossPose#KNEEL_RESTRAINT}, zeroes
 *       walk/swing jitter, and aligns {@code bodyRot} outward from the cross.</li>
 *   <li>Safe {@link RenderLivingEvent.Pre} / {@link RenderLivingEvent.Post} pose-tilt hooks guarded
 *       by a {@link ThreadLocal} state/matrix stack and {@code try/catch} so nested non-cross renders
 *       or another mod cancelling player rendering can never leak or pop the wrong {@link PoseStack}.</li>
 * </ol>
 */
public final class CrossPoseClientHandler {
    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final ContextKey<CrossPoseRenderData> RENDER_DATA_KEY =
            new ContextKey<>(ModIdsV2.id("cross_pose_render_data"));

    public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
            DependentDeferredRegister.createEntityRenderers(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<CrossSeatEntity>> CROSS_SEAT_RENDERER =
            ENTITY_RENDERERS.registerRenderer(ModCrossV2.CROSS_SEAT, NoopRenderer::new);

    private record PushedPose(LivingEntityRenderState state, PoseStack poseStack) {}

    private static final ThreadLocal<ArrayDeque<PushedPose>> PUSH_STACK =
            ThreadLocal.withInitial(ArrayDeque::new);

    /** Per-frame snapshot of a player's active St. Andrew's Cross pose. */
    public record CrossPoseRenderData(
            CrossPose pose,
            Direction facing,
            CrossPoseMath.PoseTransform transform,
            CrossPoseMath.LimbPose limbPose
    ) {}

    private CrossPoseClientHandler() {}

    /**
     * Idempotent client initialization hook invoked on {@code Dist.CLIENT}.
     */
    public static void initClient(IEventBus modEventBus) {
        if (modEventBus == null || !INITIALIZED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_RENDERERS.register(modEventBus);
        modEventBus.addListener(CrossPoseClientHandler::onRegisterRenderStateModifiers);
        NeoForge.EVENT_BUS.addListener(EventPriority.LOWEST, CrossPoseClientHandler::onRenderLivingPre);
        NeoForge.EVENT_BUS.addListener(EventPriority.HIGHEST, CrossPoseClientHandler::onRenderLivingPost);
    }

    /**
     * Applies an active St. Andrew's Cross limb pose from {@code state} onto any
     * {@link HumanoidModel} (both {@code PlayerModel} via {@code CrossPosePlayerModelMixin} and
     * standalone wearable overlay models inside {@code LatexArmorLayer}) with zero allocations.
     *
     * @return {@code true} if a cross pose was active and applied, {@code false} otherwise
     */
    public static boolean applyHumanoidCrossPose(
            @Nullable HumanoidModel<?> model,
            @Nullable AvatarRenderState state
    ) {
        if (model == null || state == null) {
            return false;
        }
        try {
            @Nullable CrossPoseRenderData data = state.getRenderData(RENDER_DATA_KEY);
            if (data == null || data.limbPose() == null) {
                return false;
            }
            CrossPoseMath.LimbPose pose = data.limbPose();

            // Clear residual vanilla sitting/crouching/walking offsets before applying the cross pose.
            model.head.resetPose();
            model.body.resetPose();
            model.leftArm.resetPose();
            model.rightArm.resetPose();
            model.leftLeg.resetPose();
            model.rightLeg.resetPose();

            float dropY = pose.verticalModelDropPx();
            if (dropY != 0.0F) {
                model.head.y += dropY;
                model.body.y += dropY;
                model.leftArm.y += dropY;
                model.rightArm.y += dropY;
                model.leftLeg.y += dropY;
                model.rightLeg.y += dropY;
            }

            // Head: preset pitch/yaw/roll plus subtle clamped player camera look so avatars stay alive.
            float lookPitch = CrossPoseMath.clampLookPitchRad(state.xRot);
            float lookYaw = CrossPoseMath.clampLookYawRad(state.yRot);
            model.head.xRot = pose.headXRot() + lookPitch;
            model.head.yRot = pose.headYRot() + lookYaw;
            model.head.zRot = pose.headZRot();

            // Torso
            model.body.xRot = pose.bodyXRot();
            model.body.yRot = pose.bodyYRot();
            model.body.zRot = pose.bodyZRot();

            // Arms (+zRot raises rightArm outward/up, -zRot raises leftArm outward/up)
            model.leftArm.xRot = pose.leftArmXRot();
            model.leftArm.yRot = pose.leftArmYRot();
            model.leftArm.zRot = pose.leftArmZRot();

            model.rightArm.xRot = pose.rightArmXRot();
            model.rightArm.yRot = pose.rightArmYRot();
            model.rightArm.zRot = pose.rightArmZRot();

            // Legs (+zRot spreads rightLeg outward, -zRot spreads leftLeg outward)
            model.leftLeg.xRot = pose.leftLegXRot();
            model.leftLeg.yRot = pose.leftLegYRot();
            model.leftLeg.zRot = pose.leftLegZRot();

            model.rightLeg.xRot = pose.rightLegXRot();
            model.rightLeg.yRot = pose.rightLegYRot();
            model.rightLeg.zRot = pose.rightLegZRot();

            // Keep hat synced at local PartPose.ZERO so it inherits head transforms 1:1.
            model.hat.resetPose();
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    private static void onRegisterRenderStateModifiers(RegisterRenderStateModifiersEvent event) {
        event.registerAvatarEntityModifier(new AvatarRenderStateModifier() {
            @Override
            public <T extends Avatar & ClientAvatarEntity> void accept(T avatar, AvatarRenderState state) {
                try {
                    if (avatar == null || state == null) {
                        return;
                    }
                    if (!(avatar.getVehicle() instanceof CrossSeatEntity seat)) {
                        return;
                    }
                    CrossPose pose = seat.getCrossPose();
                    Direction facing = seat.getCrossFacing();
                    CrossPoseMath.PoseTransform transform = CrossPoseMath.computePoseTransform(pose, facing);
                    CrossPoseMath.LimbPose limbPose = CrossPoseMath.computeLimbPose(pose);

                    state.setRenderData(RENDER_DATA_KEY, new CrossPoseRenderData(pose, facing, transform, limbPose));
                    // Keep isPassenger = true so fbxskins treats upright=false and forwards PlayerModel
                    // limb rotations from CrossPosePlayerModelMixin verbatim (CrossSeatEntity is not a
                    // LivingEntity, so fbxskins Worn.onMount stays false with zero horse-knee bend).
                    // Vanilla boat-sitting angles are completely replaced by CrossPosePlayerModelMixin.
                    state.isPassenger = true;
                    state.isCrouching = transform.crouchingVisual();
                    state.bodyRot = transform.bodyYawDeg();
                    state.walkAnimationSpeed = 0.0F;
                    state.swingAnimation = 0.0F;
                } catch (Throwable ignored) {
                    // Zero-crash guarantee if another mod alters AvatarRenderState.
                }
            }
        });
    }

    private static void onRenderLivingPre(RenderLivingEvent.Pre<?, ?, ?> event) {
        PoseStack poseStack = null;
        boolean pushed = false;
        try {
            if (event == null || event.isCanceled()) {
                return;
            }
            LivingEntityRenderState state = event.getRenderState();
            @Nullable CrossPoseRenderData data = state != null ? state.getRenderData(RENDER_DATA_KEY) : null;
            if (data == null) {
                return;
            }
            poseStack = event.getPoseStack();
            if (poseStack == null) {
                return;
            }

            CrossPoseMath.PoseTransform transform = data.transform();
            poseStack.pushPose();
            pushPoseEntry(state, poseStack);
            pushed = true;

            // Pivot gently around torso height (~0.95 blocks) so feet/head tilt cleanly with the cross.
            final float pivotY = 0.95F;
            poseStack.translate(0.0F, pivotY, 0.0F);
            poseStack.rotateDegrees(Axis.YP, -transform.bodyYawDeg());
            if (transform.bodyTiltPitchDeg() != 0.0F) {
                poseStack.rotateDegrees(Axis.XP, transform.bodyTiltPitchDeg());
            }
            if (transform.bodyTiltRollDeg() != 0.0F) {
                poseStack.rotateDegrees(Axis.ZP, transform.bodyTiltRollDeg());
            }
            poseStack.rotateDegrees(Axis.YP, transform.bodyYawDeg());
            poseStack.translate(0.0F, -pivotY, 0.0F);
        } catch (Throwable ignored) {
            // Unwind safely if any transform step fails.
            if (pushed && poseStack != null) {
                popMatchingPose(event.getRenderState(), poseStack);
            }
        }
    }

    private static void onRenderLivingPost(RenderLivingEvent.Post<?, ?, ?> event) {
        if (event == null) {
            return;
        }
        popMatchingPose(event.getRenderState(), event.getPoseStack());
    }

    /** Records a pushed cross-pose frame on the current thread's stack. */
    static void pushPoseEntry(LivingEntityRenderState state, PoseStack poseStack) {
        PUSH_STACK.get().push(new PushedPose(state, poseStack));
    }

    /** Pops the top cross-pose frame ONLY when both state and PoseStack match identically. */
    static boolean popMatchingPose(@Nullable LivingEntityRenderState state, @Nullable PoseStack poseStack) {
        ArrayDeque<PushedPose> stack = PUSH_STACK.get();
        if (stack.isEmpty()) {
            return false;
        }
        PushedPose top = stack.peek();
        if (top.state() != state || top.poseStack() != poseStack) {
            return false;
        }
        stack.pop();
        try {
            if (poseStack != null) {
                poseStack.popPose();
            }
            return true;
        } catch (Throwable ignored) {
            return false;
        }
    }

    static int activePoseDepth() {
        return PUSH_STACK.get().size();
    }
}
