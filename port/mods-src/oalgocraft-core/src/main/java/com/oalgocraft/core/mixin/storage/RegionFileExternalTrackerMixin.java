package com.oalgocraft.core.mixin.storage;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.llamalad7.mixinextras.sugar.Local;
import com.oalgocraft.core.storage.RegionExternalChunkTracker;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Path;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.chunk.storage.RegionFile;
import net.minecraft.world.level.chunk.storage.RegionFileVersion;
import net.minecraft.world.level.chunk.storage.RegionStorageInfo;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Eliminates redundant {@code Files.deleteIfExists} syscalls (and internal NTFS
 * {@code WindowsException} churn) on non-existent {@code c.<x>.<z>.mcc} external chunk files
 * during inline {@link RegionFile#write} and {@link RegionFile#clear} operations.
 *
 * <p>Backed by a per-region lock-free 1024-bit {@link RegionExternalChunkTracker} seeded once from
 * {@code externalFileDir} when the {@link RegionFile} opens.
 *
 * <p>Kill-switch: {@code -Doalgocraft.io.regionExternalBitset=false}
 */
@Mixin(RegionFile.class)
public abstract class RegionFileExternalTrackerMixin {
    @Shadow
    @Final
    private Path path;

    @Shadow
    @Final
    private Path externalFileDir;

    @Unique
    private RegionExternalChunkTracker oalgo$externalTracker;

    @Inject(
            method = "<init>(Lnet/minecraft/world/level/chunk/storage/RegionStorageInfo;Ljava/nio/file/Path;Ljava/nio/file/Path;Lnet/minecraft/world/level/chunk/storage/RegionFileVersion;Z)V",
            at = @At("TAIL")
    )
    private void oalgo$initExternalTracker(
            RegionStorageInfo info,
            Path path,
            Path externalFileDir,
            RegionFileVersion version,
            boolean sync,
            CallbackInfo ci
    ) {
        if (RegionExternalChunkTracker.isEnabled()) {
            this.oalgo$externalTracker = RegionExternalChunkTracker.open(this.path, this.externalFileDir);
        }
    }

    @Inject(
            method = "write(Lnet/minecraft/world/level/ChunkPos;Ljava/nio/ByteBuffer;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/chunk/storage/RegionFile;writeToExternalFile(Ljava/nio/file/Path;Ljava/nio/ByteBuffer;)Lnet/minecraft/world/level/chunk/storage/RegionFile$CommitOp;"
            )
    )
    private void oalgo$markExternalBeforeWrite(ChunkPos pos, ByteBuffer data, CallbackInfo ci) {
        RegionExternalChunkTracker tracker = this.oalgo$externalTracker;
        if (tracker != null) {
            tracker.markPresent(pos);
        }
    }

    @WrapMethod(method = "lambda$write$0(Lnet/minecraft/world/level/ChunkPos;)V")
    private void oalgo$skipAbsentExternalDeleteOnWrite(
            ChunkPos pos,
            Operation<Void> original
    ) throws IOException {
        RegionExternalChunkTracker tracker = this.oalgo$externalTracker;
        if (tracker == null || !RegionExternalChunkTracker.isEnabled()) {
            original.call(pos);
            return;
        }
        if (!tracker.mayHaveExternal(pos)) {
            return;
        }
        original.call(pos);
        tracker.markAbsent(pos);
    }

    @WrapOperation(
            method = "clear(Lnet/minecraft/world/level/ChunkPos;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/nio/file/Files;deleteIfExists(Ljava/nio/file/Path;)Z"
            )
    )
    private boolean oalgo$skipAbsentExternalDeleteOnClear(
            Path externalPath,
            Operation<Boolean> original,
            @Local(argsOnly = true) ChunkPos pos
    ) throws IOException {
        RegionExternalChunkTracker tracker = this.oalgo$externalTracker;
        if (tracker == null || !RegionExternalChunkTracker.isEnabled()) {
            return original.call(externalPath);
        }
        if (!tracker.mayHaveExternal(pos)) {
            return false;
        }
        boolean deleted = original.call(externalPath);
        tracker.markAbsent(pos);
        return deleted;
    }

    @Inject(
            method = "createExternalChunkInputStream(Lnet/minecraft/world/level/ChunkPos;B)Ljava/io/DataInputStream;",
            at = @At("HEAD")
    )
    private void oalgo$markExternalOnRead(
            ChunkPos pos,
            byte version,
            CallbackInfoReturnable<DataInputStream> cir
    ) {
        RegionExternalChunkTracker tracker = this.oalgo$externalTracker;
        if (tracker != null) {
            tracker.markPresent(pos);
        }
    }

    @Inject(method = "close()V", at = @At("TAIL"))
    private void oalgo$clearExternalTrackerOnClose(CallbackInfo ci) {
        RegionExternalChunkTracker tracker = this.oalgo$externalTracker;
        if (tracker != null) {
            tracker.clearAll();
        }
    }
}
