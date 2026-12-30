package com.latexcraft.client.fbx.mixin;

import com.latexcraft.client.fbx.FbxSkinsBridge;
import com.latexcraft.client.fbx.FbxWearableLayer;
import com.mojang.blaze3d.vertex.PoseStack;
import dev.fbxskins.client.SkinRenderer;
import dev.fbxskins.model.SkinPose;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.OrderedSubmitNodeCollector;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.layers.RenderLayer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.feature.submit.SubmitNode;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.neoforged.neoforge.client.submit.RenderPhaseKey;
import org.joml.Matrix3f;
import org.joml.Matrix4f;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Coerce;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Optional client-only mixin into {@code dev.fbxskins.client.SkinRenderer} (loaded ONLY when
 * {@code fbxskins} is present via {@link LatexCraftMixinPlugin}) that:
 * <ol>
 *   <li>Explicitly allowlists {@link FbxWearableLayer} in both
 *       {@code SkinRenderer.shouldRenderLayer(RenderLayer)} and
 *       {@code SkinRenderer.isLayerCompatible(Class)} so {@code fbxskins}'s default
 *       {@code HIDE_INCOMPATIBLE_LAYERS} filter never suppresses LatexCraft's 13 3D FBX outfits.</li>
 *   <li>Dynamically hides avatar elbow and leg/calf fluff (e.g. Callie's {@code Body_ExtraFluff})
 *       based on the currently worn LatexCraft outfit.</li>
 * </ol>
 *
 * <p>Dual-compatible with both earlier {@code fbxskins-1.3.0.jar} and the updated {@code 1.3.0}
 * build carrying trailing pass/flag ints on {@code submitIndexed}, CPU {@code submit}, and
 * {@code submitArm}. Delegates all inspection and caching to {@link FbxSkinsBridge} so zero
 * non-public {@code dev.fbxskins.*} classes are referenced here.
 */
@Mixin(value = SkinRenderer.class, remap = false)
public abstract class FbxSkinRendererMixin {

    @Inject(
            method = "shouldRenderLayer(Lnet/minecraft/client/renderer/entity/layers/RenderLayer;)Z",
            at = @At("HEAD"),
            cancellable = true,
            require = 0
    )
    private static void latexcraft$allowFbxWearableLayer(
            RenderLayer<?, ?> layer,
            CallbackInfoReturnable<Boolean> cir
    ) {
        if (layer instanceof FbxWearableLayer) {
            cir.setReturnValue(true);
        }
    }

    @Inject(
            method = "isLayerCompatible(Ljava/lang/Class;)Z",
            at = @At("HEAD"),
            cancellable = true,
            require = 0
    )
    private static void latexcraft$allowFbxWearableLayerClass(
            Class<?> cls,
            CallbackInfoReturnable<Boolean> cir
    ) {
        if (cls != null && FbxWearableLayer.class.isAssignableFrom(cls)) {
            cir.setReturnValue(true);
        }
    }

    @Inject(
            method = "submit(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILnet/minecraft/client/renderer/entity/state/AvatarRenderState;Lnet/minecraft/client/model/player/PlayerModel;Ldev/fbxskins/client/SkinRenderer$Worn;)V",
            at = @At("HEAD")
    )
    private static void latexcraft$pushAvatarFluffMask(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int packedLight,
            AvatarRenderState state,
            PlayerModel model,
            SkinRenderer.Worn worn,
            CallbackInfo ci
    ) {
        FbxSkinsBridge.pushAvatarFluffMask(state);
    }

    @Inject(
            method = "submit(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILnet/minecraft/client/renderer/entity/state/AvatarRenderState;Lnet/minecraft/client/model/player/PlayerModel;Ldev/fbxskins/client/SkinRenderer$Worn;)V",
            at = @At("RETURN")
    )
    private static void latexcraft$popAvatarFluffMask(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int packedLight,
            AvatarRenderState state,
            PlayerModel model,
            SkinRenderer.Worn worn,
            CallbackInfo ci
    ) {
        FbxSkinsBridge.popAvatarFluffMask();
    }

    // Earlier fbxskins-1.3.0.jar signature (ZZZ)
    @Inject(
            method = "submitIndexed(Lnet/minecraft/client/renderer/OrderedSubmitNodeCollector;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lcom/mojang/blaze3d/vertex/PoseStack;Lorg/joml/Matrix4f;Lorg/joml/Matrix3f;Ldev/fbxskins/client/SkinInstance;ILdev/fbxskins/model/SkinPose;FFIIZZZLdev/fbxskins/client/SkinRenderer$Worn;)V",
            at = @At("HEAD"),
            cancellable = true,
            require = 0
    )
    private static void latexcraft$filterIndexedFluffLegacy(
            OrderedSubmitNodeCollector orderedCollector,
            SubmitNodeCollector collector,
            PoseStack poseStack,
            Matrix4f poseMatrix,
            Matrix3f normalMatrix,
            @Coerce Object skin,
            int partIndex,
            SkinPose pose,
            float blink,
            float mouth,
            int light,
            int overlay,
            boolean shaders,
            boolean triPipes,
            boolean shadowPass,
            SkinRenderer.Worn worn,
            CallbackInfo ci
    ) {
        if (FbxSkinsBridge.interceptFluffPartDraw(
                poseStack, collector, skin, partIndex, pose,
                blink, mouth, light, overlay, shadowPass, 0, true
        )) {
            ci.cancel();
        }
    }

    // Updated fbxskins-1.3.0.jar signature (ZZZII)
    @Inject(
            method = "submitIndexed(Lnet/minecraft/client/renderer/OrderedSubmitNodeCollector;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lcom/mojang/blaze3d/vertex/PoseStack;Lorg/joml/Matrix4f;Lorg/joml/Matrix3f;Ldev/fbxskins/client/SkinInstance;ILdev/fbxskins/model/SkinPose;FFIIZZZIILdev/fbxskins/client/SkinRenderer$Worn;)V",
            at = @At("HEAD"),
            cancellable = true,
            require = 0
    )
    private static void latexcraft$filterIndexedFluffV2(
            OrderedSubmitNodeCollector orderedCollector,
            SubmitNodeCollector collector,
            PoseStack poseStack,
            Matrix4f poseMatrix,
            Matrix3f normalMatrix,
            @Coerce Object skin,
            int partIndex,
            SkinPose pose,
            float blink,
            float mouth,
            int light,
            int overlay,
            boolean shaders,
            boolean triPipes,
            boolean shadowPass,
            int lodLevel,
            int entityId,
            SkinRenderer.Worn worn,
            CallbackInfo ci
    ) {
        if (FbxSkinsBridge.interceptFluffPartDraw(
                poseStack, collector, skin, partIndex, pose,
                blink, mouth, light, overlay, shadowPass, lodLevel, true
        )) {
            ci.cancel();
        }
    }

    // Earlier fbxskins-1.3.0.jar CPU fallback signature ([IIIZ)
    @Inject(
            method = "submit(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Ldev/fbxskins/client/SkinInstance;ILdev/fbxskins/model/SkinPose;FF[IIIZ)V",
            at = @At("HEAD"),
            cancellable = true,
            require = 0
    )
    private static void latexcraft$filterFallbackFluffLegacy(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            @Coerce Object skin,
            int partIndex,
            SkinPose pose,
            float blink,
            float mouth,
            int[] quads,
            int light,
            int overlay,
            boolean shadowPass,
            CallbackInfo ci
    ) {
        if (FbxSkinsBridge.isSubmittingFilteredFluff()) {
            return;
        }
        if (FbxSkinsBridge.interceptFluffPartDraw(
                poseStack, collector, skin, partIndex, pose,
                blink, mouth, light, overlay, shadowPass, 0, true
        )) {
            ci.cancel();
        }
    }

    // Updated fbxskins-1.3.0.jar CPU fallback signature ([IIIZI)
    @Inject(
            method = "submit(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Ldev/fbxskins/client/SkinInstance;ILdev/fbxskins/model/SkinPose;FF[IIIZI)V",
            at = @At("HEAD"),
            cancellable = true,
            require = 0
    )
    private static void latexcraft$filterFallbackFluffV2(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            @Coerce Object skin,
            int partIndex,
            SkinPose pose,
            float blink,
            float mouth,
            int[] quads,
            int light,
            int overlay,
            boolean shadowPass,
            int passFlag,
            CallbackInfo ci
    ) {
        if (FbxSkinsBridge.isSubmittingFilteredFluff()) {
            return;
        }
        if (FbxSkinsBridge.interceptFluffPartDraw(
                poseStack, collector, skin, partIndex, pose,
                blink, mouth, light, overlay, shadowPass, passFlag, true
        )) {
            ci.cancel();
        }
    }

    // 7-arg submitArm (delegates to 8-arg on updated build; owns loop on earlier build)
    @Inject(
            method = "submitArm(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILdev/fbxskins/client/SkinInstance;ZLdev/fbxskins/model/SkinPose;Lorg/joml/Matrix4f;)Z",
            at = @At("HEAD"),
            require = 0
    )
    private static void latexcraft$pushArmFluffMaskLegacy(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int light,
            @Coerce Object skin,
            boolean rightArm,
            SkinPose pose,
            Matrix4f transform,
            CallbackInfoReturnable<Boolean> cir
    ) {
        FbxSkinsBridge.pushLocalArmFluffMask();
    }

    @Inject(
            method = "submitArm(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILdev/fbxskins/client/SkinInstance;ZLdev/fbxskins/model/SkinPose;Lorg/joml/Matrix4f;)Z",
            at = @At("RETURN"),
            require = 0
    )
    private static void latexcraft$popArmFluffMaskLegacy(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int light,
            @Coerce Object skin,
            boolean rightArm,
            SkinPose pose,
            Matrix4f transform,
            CallbackInfoReturnable<Boolean> cir
    ) {
        FbxSkinsBridge.popLocalArmFluffMask();
    }

    @Redirect(
            method = "submitArm(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILdev/fbxskins/client/SkinInstance;ZLdev/fbxskins/model/SkinPose;Lorg/joml/Matrix4f;)Z",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/OrderedSubmitNodeCollector;submitSpecial(Lnet/neoforged/neoforge/client/submit/RenderPhaseKey;Lnet/minecraft/client/renderer/feature/submit/SubmitNode;)V"
            ),
            require = 0
    )
    private static void latexcraft$skipArmFluffSpecialLegacy(
            OrderedSubmitNodeCollector collector,
            RenderPhaseKey<?> key,
            SubmitNode node
    ) {
        if (FbxSkinsBridge.shouldHideArmSubmitNode(node, FbxSkinsBridge.currentFluffMask())) {
            return;
        }
        collector.submitSpecial((RenderPhaseKey) key, node);
    }

    @Redirect(
            method = "submitArm(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILdev/fbxskins/client/SkinInstance;ZLdev/fbxskins/model/SkinPose;Lorg/joml/Matrix4f;)Z",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/SubmitNodeCollector;submitCustomGeometry(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/rendertype/RenderType;Lnet/minecraft/client/renderer/SubmitNodeCollector$CustomGeometryRenderer;)V"
            ),
            require = 0
    )
    private static void latexcraft$skipArmFluffOutlineLegacy(
            SubmitNodeCollector collector,
            PoseStack poseStack,
            RenderType renderType,
            SubmitNodeCollector.CustomGeometryRenderer renderer
    ) {
        if (FbxSkinsBridge.consumeSkipArmOutline()) {
            return;
        }
        collector.submitCustomGeometry(poseStack, renderType, renderer);
    }

    // 8-arg submitArm (updated build)
    @Inject(
            method = "submitArm(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILdev/fbxskins/client/SkinInstance;ZLdev/fbxskins/model/SkinPose;Lorg/joml/Matrix4f;I)Z",
            at = @At("HEAD"),
            require = 0
    )
    private static void latexcraft$pushArmFluffMaskV2(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int light,
            @Coerce Object skin,
            boolean rightArm,
            SkinPose pose,
            Matrix4f transform,
            int passFlag,
            CallbackInfoReturnable<Boolean> cir
    ) {
        FbxSkinsBridge.pushLocalArmFluffMask();
    }

    @Inject(
            method = "submitArm(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILdev/fbxskins/client/SkinInstance;ZLdev/fbxskins/model/SkinPose;Lorg/joml/Matrix4f;I)Z",
            at = @At("RETURN"),
            require = 0
    )
    private static void latexcraft$popArmFluffMaskV2(
            PoseStack poseStack,
            SubmitNodeCollector collector,
            int light,
            @Coerce Object skin,
            boolean rightArm,
            SkinPose pose,
            Matrix4f transform,
            int passFlag,
            CallbackInfoReturnable<Boolean> cir
    ) {
        FbxSkinsBridge.popLocalArmFluffMask();
    }

    @Redirect(
            method = "submitArm(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILdev/fbxskins/client/SkinInstance;ZLdev/fbxskins/model/SkinPose;Lorg/joml/Matrix4f;I)Z",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/OrderedSubmitNodeCollector;submitSpecial(Lnet/neoforged/neoforge/client/submit/RenderPhaseKey;Lnet/minecraft/client/renderer/feature/submit/SubmitNode;)V"
            ),
            require = 0
    )
    private static void latexcraft$skipArmFluffSpecialV2(
            OrderedSubmitNodeCollector collector,
            RenderPhaseKey<?> key,
            SubmitNode node
    ) {
        if (FbxSkinsBridge.shouldHideArmSubmitNode(node, FbxSkinsBridge.currentFluffMask())) {
            return;
        }
        collector.submitSpecial((RenderPhaseKey) key, node);
    }

    @Redirect(
            method = "submitArm(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;ILdev/fbxskins/client/SkinInstance;ZLdev/fbxskins/model/SkinPose;Lorg/joml/Matrix4f;I)Z",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/renderer/SubmitNodeCollector;submitCustomGeometry(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/rendertype/RenderType;Lnet/minecraft/client/renderer/SubmitNodeCollector$CustomGeometryRenderer;)V"
            ),
            require = 0
    )
    private static void latexcraft$skipArmFluffOutlineV2(
            SubmitNodeCollector collector,
            PoseStack poseStack,
            RenderType renderType,
            SubmitNodeCollector.CustomGeometryRenderer renderer
    ) {
        if (FbxSkinsBridge.consumeSkipArmOutline()) {
            return;
        }
        collector.submitCustomGeometry(poseStack, renderType, renderer);
    }
}
