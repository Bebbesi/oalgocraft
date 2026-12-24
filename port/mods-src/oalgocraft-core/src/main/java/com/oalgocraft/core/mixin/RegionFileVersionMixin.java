package com.oalgocraft.core.mixin;

import com.oalgocraft.core.worldgen.wgaccel.PooledDeflateStream;
import com.oalgocraft.core.worldgen.wgaccel.PooledLz4BlockOutputStream;
import net.minecraft.world.level.chunk.storage.RegionFileVersion;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.io.OutputStream;

@Mixin(RegionFileVersion.class)
public abstract class RegionFileVersionMixin {
    @Inject(method = "wrap(Ljava/io/OutputStream;)Ljava/io/OutputStream;", at = @At("HEAD"), cancellable = true)
    private void oalgo$pooledRegionOutput(OutputStream out, CallbackInfoReturnable<OutputStream> cir) {
        if ((Object) this == RegionFileVersion.VERSION_DEFLATE && PooledDeflateStream.isEnabled()) {
            cir.setReturnValue(PooledDeflateStream.wrap(out));
        } else if ((Object) this == RegionFileVersion.VERSION_LZ4 && PooledLz4BlockOutputStream.isEnabled()) {
            cir.setReturnValue(PooledLz4BlockOutputStream.wrap(out));
        }
    }
}
