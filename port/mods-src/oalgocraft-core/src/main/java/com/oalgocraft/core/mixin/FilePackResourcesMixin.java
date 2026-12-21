package com.oalgocraft.core.mixin;

import com.oalgocraft.core.resources.ArchivePackIndex;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.FilePackResources;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.resources.IoSupplier;
import org.slf4j.Logger;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.io.InputStream;
import java.lang.ref.SoftReference;
import java.util.Arrays;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/**
 * Accelerates {@link FilePackResources#getNamespaces} and {@link FilePackResources#listResources}
 * with a lazy, per-{@link PackType}, {@link SoftReference}-backed {@link ArchivePackIndex}.
 *
 * <p>Avoids repeated full {@link ZipFile#entries()} central-directory scans on every query while
 * preserving exact vanilla semantics. Non-simple paths (including {@code ""}) fall through to
 * vanilla so third-party root-enumeration hooks (e.g. FancyMenu's {@code @WrapOperation}) remain
 * untouched.
 */
@Mixin(FilePackResources.class)
public abstract class FilePackResourcesMixin {
    @Shadow
    @Final
    private static Logger LOGGER;

    @Shadow
    @Final
    private FilePackResources.SharedZipFileAccess zipFileAccess;

    @Shadow
    @Final
    private String prefix;

    @Unique
    private volatile SoftReference<ArchivePackIndex> oalgocraft$clientIndex;

    @Unique
    private volatile SoftReference<ArchivePackIndex> oalgocraft$dataIndex;

    @Inject(
            method = "getResource(Lnet/minecraft/server/packs/PackType;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/server/packs/resources/IoSupplier;",
            at = @At("HEAD"),
            cancellable = true
    )
    private void oalgocraft$getIndexedResource(
            PackType type,
            Identifier location,
            CallbackInfoReturnable<IoSupplier<InputStream>> cir
    ) {
        if ((type != PackType.CLIENT_RESOURCES && type != PackType.SERVER_DATA)
                || location == null
                || !ArchivePackIndex.isSimpleRelativePath(location.getPath())) {
            return;
        }
        ArchivePackIndex index = this.oalgocraft$getExistingIndex(type);
        if (index == null) {
            return;
        }
        String[] entries = index.entriesForNamespace(location.getNamespace());
        if (entries == null || Arrays.binarySearch(entries, location.getPath()) < 0) {
            cir.setReturnValue(null);
            return;
        }
        Object source = index.source();
        if (!(source instanceof ZipFile zipFile)) {
            return;
        }
        String fullPath = ArchivePackIndex.rootPrefix(this.prefix, type) + location.getNamespace() + "/" + location.getPath();
        ZipEntry entry = zipFile.getEntry(fullPath);
        cir.setReturnValue(entry == null ? null : IoSupplier.create(zipFile, entry));
    }

    @Unique
    private ArchivePackIndex oalgocraft$getExistingIndex(PackType type) {
        boolean isClient = type == PackType.CLIENT_RESOURCES;
        SoftReference<ArchivePackIndex> ref = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
        if (ref == null) {
            return null;
        }
        ArchivePackIndex cached = ref.get();
        if (cached == null) {
            return null;
        }
        Object src = cached.source();
        SharedZipFileAccessAccessor accessor = (SharedZipFileAccessAccessor) this.zipFileAccess;
        return (src instanceof ZipFile && accessor.oalgocraft$getZipFile() == src) ? cached : null;
    }

    @Inject(method = "getNamespaces", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$getIndexedNamespaces(PackType type, CallbackInfoReturnable<Set<String>> cir) {
        if (type != PackType.CLIENT_RESOURCES && type != PackType.SERVER_DATA) {
            return;
        }
        ArchivePackIndex index = this.oalgocraft$getOrBuildIndex(type);
        cir.setReturnValue(index == null ? Set.of() : index.namespaces());
    }

    @Inject(method = "listResources", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$listIndexedResources(
            PackType type,
            String namespace,
            String path,
            PackResources.ResourceOutput resourceOutput,
            CallbackInfo ci
    ) {
        if ((type != PackType.CLIENT_RESOURCES && type != PackType.SERVER_DATA)
                || namespace == null
                || namespace.isEmpty()
                || resourceOutput == null
                || !ArchivePackIndex.isSimpleRelativePath(path)
                || !ArchivePackIndex.isSimpleRelativePath(namespace)) {
            return;
        }
        ArchivePackIndex index = this.oalgocraft$getOrBuildIndex(type);
        if (index == null) {
            ci.cancel();
            return;
        }
        String[] entries = index.entriesForNamespace(namespace);
        if (entries == null) {
            ci.cancel();
            return;
        }
        String searchPrefix = path + "/";
        int start = ArchivePackIndex.findPrefixStart(entries, searchPrefix);
        int end = ArchivePackIndex.findPrefixEnd(entries, searchPrefix, start);
        if (start == end) {
            ci.cancel();
            return;
        }
        Object source = index.source();
        if (!(source instanceof ZipFile zipFile)) {
            return;
        }
        String nsPrefix = ArchivePackIndex.rootPrefix(this.prefix, type) + namespace + "/";
        for (int i = start; i < end; i++) {
            String relPath = entries[i];
            Identifier id = Identifier.tryBuild(namespace, relPath);
            if (id != null) {
                ZipEntry entry = zipFile.getEntry(nsPrefix + relPath);
                if (entry != null) {
                    resourceOutput.accept(id, IoSupplier.create(zipFile, entry));
                }
            } else if (!ArchivePackIndex.isIgnorableDocumentationPath(relPath)) {
                LOGGER.warn("Invalid path in datapack: {}:{}, ignoring", namespace, relPath);
            }
        }
        ci.cancel();
    }

    @Inject(method = "close", at = @At("HEAD"))
    private void oalgocraft$clearIndexOnClose(CallbackInfo ci) {
        this.oalgocraft$clientIndex = null;
        this.oalgocraft$dataIndex = null;
    }

    @Unique
    private ArchivePackIndex oalgocraft$getOrBuildIndex(PackType type) {
        boolean isClient = type == PackType.CLIENT_RESOURCES;
        SharedZipFileAccessAccessor accessor = (SharedZipFileAccessAccessor) this.zipFileAccess;

        // Lock-free fast path: the volatile SoftReference safely publishes the ArchivePackIndex
        // and its backing ZipFile; verifying reference equality against zipFileAccess avoids stale
        // reads if SharedZipFileAccess.close() was invoked directly without closing this wrapper.
        SoftReference<ArchivePackIndex> ref = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
        if (ref != null) {
            ArchivePackIndex cached = ref.get();
            if (cached != null) {
                Object src = cached.source();
                if (src instanceof ZipFile && accessor.oalgocraft$getZipFile() == src) {
                    return cached;
                }
            }
        }

        synchronized (this) {
            ZipFile zipFile;
            synchronized (this.zipFileAccess) {
                zipFile = accessor.oalgocraft$getOrCreateZipFile();
            }
            if (zipFile == null) {
                this.oalgocraft$setIndexRef(isClient, null);
                return null;
            }
            ref = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
            if (ref != null) {
                ArchivePackIndex cached = ref.get();
                if (cached != null && cached.matchesSource(zipFile)) {
                    return cached;
                }
            }
            String rootPrefix = ArchivePackIndex.rootPrefix(this.prefix, type);
            ArchivePackIndex built = ArchivePackIndex.fromZipFile(
                    zipFile,
                    rootPrefix,
                    accessor.oalgocraft$getFile(),
                    LOGGER
            );
            this.oalgocraft$setIndexRef(isClient, new SoftReference<>(built));
            return built;
        }
    }

    @Unique
    private void oalgocraft$setIndexRef(boolean isClient, SoftReference<ArchivePackIndex> ref) {
        if (isClient) {
            this.oalgocraft$clientIndex = ref;
        } else {
            this.oalgocraft$dataIndex = ref;
        }
    }
}
