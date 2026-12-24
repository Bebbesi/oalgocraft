package com.oalgocraft.core.mixin;

import com.oalgocraft.core.cache.packindex.PackIndexData;
import com.oalgocraft.core.cache.packindex.PackIndexDiskCache;
import com.oalgocraft.core.cache.packindex.PackIndexFingerprint;
import com.oalgocraft.core.resources.ArchivePackIndex;
import java.io.File;
import java.util.Map;
import java.util.Set;
import java.util.zip.ZipFile;
import net.neoforged.fml.jarcontents.EmptyJarContents;
import net.neoforged.fml.jarcontents.JarContents;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Adds a persistent, fingerprint-validated disk cache ({@link PackIndexDiskCache}) around
 * {@link ArchivePackIndex#fromZipFile} and {@link ArchivePackIndex#fromJarContents} so warm
 * client/server boots skip walking ~250,000+ ZIP entries across ~130 mod JARs.
 */
@Mixin(value = ArchivePackIndex.class, remap = false)
public abstract class PackIndexCacheMixin {
    @Invoker("<init>")
    static ArchivePackIndex oalgocraft$newIndex(
            Object source,
            Set<String> namespaces,
            Map<String, String[]> entriesByNamespace
    ) {
        throw new AssertionError();
    }

    @Inject(method = "fromZipFile", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$lookupZipFileCache(
            ZipFile zipFile,
            String rootPrefix,
            File packFile,
            Logger logger,
            CallbackInfoReturnable<ArchivePackIndex> cir
    ) {
        if (zipFile == null || packFile == null || rootPrefix == null) {
            return;
        }
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(packFile.toPath(), rootPrefix);
        PackIndexData cached = PackIndexDiskCache.beginLookup(fp);
        if (cached != null) {
            cir.setReturnValue(oalgocraft$newIndex(zipFile, cached.namespaces(), cached.entriesByNamespace()));
        }
    }

    @Inject(method = "fromZipFile", at = @At("TAIL"))
    private static void oalgocraft$storeZipFileCache(
            ZipFile zipFile,
            String rootPrefix,
            File packFile,
            Logger logger,
            CallbackInfoReturnable<ArchivePackIndex> cir
    ) {
        PackIndexDiskCache.finishBuild(cir.getReturnValue());
    }

    @Inject(method = "fromJarContents", at = @At("HEAD"), cancellable = true)
    private static void oalgocraft$lookupJarContentsCache(
            JarContents contents,
            String rootPrefix,
            Logger logger,
            CallbackInfoReturnable<ArchivePackIndex> cir
    ) {
        if (contents == null || contents instanceof EmptyJarContents || rootPrefix == null) {
            return;
        }
        PackIndexFingerprint fp = PackIndexFingerprint.forArchives(contents.getContentRoots(), rootPrefix);
        PackIndexData cached = PackIndexDiskCache.beginLookup(fp);
        if (cached != null) {
            cir.setReturnValue(oalgocraft$newIndex(contents, cached.namespaces(), cached.entriesByNamespace()));
        }
    }

    @Inject(method = "fromJarContents", at = @At("TAIL"))
    private static void oalgocraft$storeJarContentsCache(
            JarContents contents,
            String rootPrefix,
            Logger logger,
            CallbackInfoReturnable<ArchivePackIndex> cir
    ) {
        PackIndexDiskCache.finishBuild(cir.getReturnValue());
    }
}
