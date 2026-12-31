package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.gui.CatnipGuiBuilderBridge;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.Shadow;

/** Exposes {@code AbstractRenderElement}'s declared coordinates and alpha to {@link com.oalgocraft.client.render.gui.OalgoGuiBlockSubmitHelper}. */
@Pseudo
@Mixin(targets = "net.createmod.catnip.api.client.gui.element.AbstractRenderElement", remap = false)
public abstract class CatnipAbstractRenderElementMixin implements CatnipGuiBuilderBridge.ElementAccess {
    @Shadow
    protected float x;

    @Shadow
    protected float y;

    @Shadow
    protected float z;

    @Shadow
    protected float alpha;

    @Override
    public float oalgo$getX() {
        return this.x;
    }

    @Override
    public float oalgo$getY() {
        return this.y;
    }

    @Override
    public float oalgo$getZ() {
        return this.z;
    }

    @Override
    public float oalgo$getAlpha() {
        return this.alpha;
    }
}
