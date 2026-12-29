package com.oalgocraft.client.mixin;

import com.tom.cpl.render.RenderTypes;
import com.tom.cpl.render.VBuffers;
import com.tom.cpl.render.VertexBuffer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Guards {@link VBuffers#getBuffer} against a {@code null} render type, render types map, or key.
 *
 * <p>When a CPM player has Supplementaries' {@code SlimedLayer} active during an Iris shadow pass,
 * {@code RenderTypes.get(...)} returns {@code null} for the unmapped overlay mode and CPM's
 * {@code VBuffers.getBuffer(NativeRenderType)} dereferences {@code type.nativeType} without a null
 * check, crashing the client with an NPE. Returning {@link VertexBuffer#NULL} matches CPM's own
 * handling for {@link VBuffers.NativeRenderType#DISABLE}.
 */
@Pseudo
@Mixin(targets = "com.tom.cpl.render.VBuffers", remap = false)
public abstract class CpmVBuffersMixin {
    @Inject(
            method = "getBuffer(Lcom/tom/cpl/render/VBuffers$NativeRenderType;)Lcom/tom/cpl/render/VertexBuffer;",
            at = @At("HEAD"),
            cancellable = true,
            require = 0)
    private void oalgocraft$guardNullRenderType(
            VBuffers.NativeRenderType type, CallbackInfoReturnable<VertexBuffer> cir) {
        if (type == null) {
            cir.setReturnValue(VertexBuffer.NULL);
        }
    }

    @Inject(
            method = "getBuffer(Lcom/tom/cpl/render/RenderTypes;Ljava/lang/Enum;)Lcom/tom/cpl/render/VertexBuffer;",
            at = @At("HEAD"),
            cancellable = true,
            require = 0)
    private <E extends Enum<E>> void oalgocraft$guardNullRenderTypes(
            RenderTypes<E> types, E key, CallbackInfoReturnable<VertexBuffer> cir) {
        if (types == null || key == null) {
            cir.setReturnValue(VertexBuffer.NULL);
        }
    }
}
