package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.core.safety.AtomicFileMoveRetry;
import java.io.IOException;
import java.nio.file.CopyOption;
import java.nio.file.Path;
import net.neoforged.neoforge.common.IOUtilities;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Wraps {@code Files.move} inside NeoForge's {@link IOUtilities#atomicWrite} with
 * {@link AtomicFileMoveRetry} so transient Windows NTFS sharing locks (e.g. concurrent
 * SimpleBackups pre-copy or antivirus scans during {@code SavedDataStorage} writes like
 * {@code baguettelib/player_activity.dat}) recover cleanly instead of failing the save.
 */
@Mixin(value = IOUtilities.class, remap = false)
public abstract class IOUtilitiesAtomicMoveRetryMixin {
    @WrapOperation(
            method = "atomicWrite(Ljava/nio/file/Path;Lnet/neoforged/neoforge/common/IOUtilities$WriteCallback;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Ljava/nio/file/Files;move(Ljava/nio/file/Path;Ljava/nio/file/Path;[Ljava/nio/file/CopyOption;)Ljava/nio/file/Path;"
            ),
            remap = false
    )
    private static Path oalgocraft$retryTransientAtomicMove(
            Path source,
            Path target,
            CopyOption[] options,
            Operation<Path> original
    ) throws IOException {
        return AtomicFileMoveRetry.moveWithRetry(
                source,
                target,
                options,
                (src, dst, opts) -> original.call(src, dst, opts));
    }
}
