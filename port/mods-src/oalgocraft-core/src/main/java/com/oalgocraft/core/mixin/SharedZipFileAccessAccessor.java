package com.oalgocraft.core.mixin;

import net.minecraft.server.packs.FilePackResources;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;
import org.spongepowered.asm.mixin.gen.Invoker;

import java.io.File;
import java.util.zip.ZipFile;

/**
 * Exposes {@link FilePackResources.SharedZipFileAccess} internals for {@link FilePackResourcesMixin}.
 */
@Mixin(FilePackResources.SharedZipFileAccess.class)
public interface SharedZipFileAccessAccessor {
    @Accessor("file")
    File oalgocraft$getFile();

    @Accessor("zipFile")
    ZipFile oalgocraft$getZipFile();

    @Invoker("getOrCreateZipFile")
    ZipFile oalgocraft$getOrCreateZipFile();
}
