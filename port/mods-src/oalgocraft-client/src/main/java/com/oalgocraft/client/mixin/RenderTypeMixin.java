package com.oalgocraft.client.mixin;

import com.oalgocraft.client.render.OitRenderTypeGuard;
import net.minecraft.client.renderer.rendertype.RenderSetup;
import net.minecraft.client.renderer.rendertype.RenderType;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;

@Mixin(RenderType.class)
public abstract class RenderTypeMixin implements OitRenderTypeGuard.OitSupportCache {
    @Shadow
    @Final
    private RenderSetup state;

    @Shadow
    @Final
    protected String name;

    @Unique
    private byte oalgocraft$oitSupport;

    @Override
    public RenderSetup oalgocraft$getState() {
        return this.state;
    }

    @Override
    public String oalgocraft$getName() {
        return this.name;
    }

    @Override
    public byte oalgocraft$getOitSupport() {
        return this.oalgocraft$oitSupport;
    }

    @Override
    public void oalgocraft$setOitSupport(byte state) {
        this.oalgocraft$oitSupport = state;
    }
}
