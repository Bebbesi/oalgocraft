package com.oalgocraft.core.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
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

    @WrapMethod(method = "fromZipFile")
    private static ArchivePackIndex oalgocraft$lookupZipFileCache(
            ZipFile zipFile,
            String rootPrefix,
            File packFile,
            Logger logger,
            Operation<ArchivePackIndex> original
    ) {
        if (zipFile == null || packFile == null || rootPrefix == null) {
            return original.call(zipFile, rootPrefix, packFile, logger);
        }
        PackIndexDiskCache cache = PackIndexDiskCache.defaultInstance();
        if (!cache.isEnabled()) {
            return original.call(zipFile, rootPrefix, packFile, logger);
        }
        PackIndexFingerprint fp = PackIndexFingerprint.forSingleArchive(packFile.toPath(), rootPrefix);
        if (fp != null) {
            PackIndexData cached = cache.get(fp);
            if (cached != null) {
                return oalgocraft$newIndex(zipFile, cached.namespaces(), cached.entriesByNamespace());
            }
        }
        long start = System.nanoTime();
        ArchivePackIndex built = original.call(zipFile, rootPrefix, packFile, logger);
        if (fp != null && built != null) {
            cache.put(fp, PackIndexDiskCache.extractData(built), System.nanoTime() - start);
        }
        return built;
    }

    @WrapMethod(method = "fromJarContents")
    private static ArchivePackIndex oalgocraft$lookupJarContentsCache(
            JarContents contents,
            String rootPrefix,
            Logger logger,
            Operation<ArchivePackIndex> original
    ) {
        if (contents == null || contents instanceof EmptyJarContents || rootPrefix == null) {
            return original.call(contents, rootPrefix, logger);
        }
        PackIndexDiskCache cache = PackIndexDiskCache.defaultInstance();
        if (!cache.isEnabled()) {
            return original.call(contents, rootPrefix, logger);
        }
        PackIndexFingerprint fp = PackIndexFingerprint.forArchives(contents.getContentRoots(), rootPrefix);
        if (fp != null) {
            PackIndexData cached = cache.get(fp);
            if (cached != null) {
                return oalgocraft$newIndex(contents, cached.namespaces(), cached.entriesByNamespace());
            }
        }
        long start = System.nanoTime();
        ArchivePackIndex built = original.call(contents, rootPrefix, logger);
        if (fp != null && built != null) {
            cache.put(fp, PackIndexDiskCache.extractData(built), System.nanoTime() - start);
        }
        return built;
    }
}
