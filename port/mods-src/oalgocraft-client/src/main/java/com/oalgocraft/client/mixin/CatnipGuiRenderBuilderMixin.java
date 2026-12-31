package com.oalgocraft.client.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.oalgocraft.client.render.gui.CatnipGuiBuilderBridge;
import net.createmod.catnip.api.client.gui.ILightingSettings;
import net.createmod.catnip.api.client.gui.element.GuiGameElement;
import net.minecraft.world.level.material.FluidState;
import org.joml.Vector2f;
import org.jspecify.annotations.Nullable;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Exposes {@code GuiGameElement.GuiRenderBuilder}'s 3D transform state and separately records
 * {@code rotate(...)} vs {@code rotateBlock(...)} and {@code tintResult(...)} so callers that chain
 * both (e.g. {@code CreateMainMenuScreen}, {@code AnimatedBulkFermenter}, {@code AnimatedGrindstone})
 * no longer clobber one rotation with the other.
 */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.client.gui.element.GuiGameElement$GuiRenderBuilder", remap = false)
public abstract class CatnipGuiRenderBuilderMixin implements CatnipGuiBuilderBridge.RenderBuilderAccess {
    @Shadow
    protected float xLocal;

    @Shadow
    protected float yLocal;

    @Shadow
    protected float zLocal;

    @Shadow
    protected double scale;

    @Shadow
    protected int color;

    @Shadow
    protected Vector2f rotationOffset;

    @Shadow
    protected ILightingSettings customLighting;

    @Unique
    private boolean oalgo$hasOuterRot;

    @Unique
    private float oalgo$outerXRot;

    @Unique
    private float oalgo$outerYRot;

    @Unique
    private float oalgo$outerZRot;

    @Unique
    private boolean oalgo$hasBlockRot;

    @Unique
    private float oalgo$blockXRot;

    @Unique
    private float oalgo$blockYRot;

    @Unique
    private float oalgo$blockZRot;

    @Unique
    private boolean oalgo$inRotateBlock;

    @Unique
    private boolean oalgo$hasTintResult;

    @Unique
    private int oalgo$tintResult;

    @Unique
    private @Nullable FluidState oalgo$explicitFluidState;

    @Inject(
            method = "rotate(DDD)Lnet/createmod/catnip/api/client/gui/element/GuiGameElement$GuiRenderBuilder;",
            at = @At("HEAD"),
            remap = false)
    private void oalgo$captureOuterRotate(
            double x, double y, double z, CallbackInfoReturnable<GuiGameElement.GuiRenderBuilder> cir) {
        if (!this.oalgo$inRotateBlock) {
            this.oalgo$hasOuterRot = true;
            this.oalgo$outerXRot = (float) x;
            this.oalgo$outerYRot = (float) y;
            this.oalgo$outerZRot = (float) z;
        }
    }

    @WrapMethod(
            method = "rotateBlock(DDD)Lnet/createmod/catnip/api/client/gui/element/GuiGameElement$GuiRenderBuilder;",
            remap = false)
    private GuiGameElement.GuiRenderBuilder oalgo$captureBlockRotate(
            double x, double y, double z, Operation<GuiGameElement.GuiRenderBuilder> original) {
        this.oalgo$hasBlockRot = true;
        this.oalgo$blockXRot = (float) x;
        this.oalgo$blockYRot = (float) y;
        this.oalgo$blockZRot = (float) z;
        this.oalgo$inRotateBlock = true;
        try {
            return original.call(x, y, z);
        } finally {
            this.oalgo$inRotateBlock = false;
        }
    }

    @Inject(
            method = "tintResult(I)Lnet/createmod/catnip/api/client/gui/element/GuiGameElement$GuiRenderBuilder;",
            at = @At("HEAD"),
            remap = false)
    private void oalgo$captureTintResult(int tintColor, CallbackInfoReturnable<GuiGameElement.GuiRenderBuilder> cir) {
        this.oalgo$hasTintResult = true;
        this.oalgo$tintResult = tintColor;
    }

    @Override
    public float oalgo$getXLocal() {
        return this.xLocal;
    }

    @Override
    public float oalgo$getYLocal() {
        return this.yLocal;
    }

    @Override
    public float oalgo$getZLocal() {
        return this.zLocal;
    }

    @Override
    public double oalgo$getScale() {
        return this.scale;
    }

    @Override
    public int oalgo$getColor() {
        return this.color;
    }

    @Override
    public @Nullable Vector2f oalgo$getRotationOffset() {
        return this.rotationOffset;
    }

    @Override
    public @Nullable Object oalgo$getCustomLighting() {
        return this.customLighting;
    }

    @Override
    public boolean oalgo$hasOuterRot() {
        return this.oalgo$hasOuterRot;
    }

    @Override
    public float oalgo$getOuterXRot() {
        return this.oalgo$outerXRot;
    }

    @Override
    public float oalgo$getOuterYRot() {
        return this.oalgo$outerYRot;
    }

    @Override
    public float oalgo$getOuterZRot() {
        return this.oalgo$outerZRot;
    }

    @Override
    public boolean oalgo$hasBlockRot() {
        return this.oalgo$hasBlockRot;
    }

    @Override
    public float oalgo$getBlockXRot() {
        return this.oalgo$blockXRot;
    }

    @Override
    public float oalgo$getBlockYRot() {
        return this.oalgo$blockYRot;
    }

    @Override
    public float oalgo$getBlockZRot() {
        return this.oalgo$blockZRot;
    }

    @Override
    public int oalgo$getTintResult() {
        return this.oalgo$hasTintResult ? this.oalgo$tintResult : 0xFFFFFFFF;
    }

    @Override
    public @Nullable FluidState oalgo$getExplicitFluidState() {
        return this.oalgo$explicitFluidState;
    }

    @Override
    public void oalgo$setExplicitFluidState(@Nullable FluidState fluidState) {
        this.oalgo$explicitFluidState = fluidState;
    }
}
