package com.oalgocraft.core.mixin;

import com.oalgocraft.core.resources.ArchivePackIndex;
import com.oalgocraft.core.resources.IndexedPackResources;
import com.oalgocraft.core.resources.StripedZipFilePool;
import java.nio.file.Path;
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
import java.util.Arrays;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/**
 * Accelerates {@link FilePackResources#getNamespaces} and {@link FilePackResources#listResources}
 * with a lazy, per-{@link PackType} {@link ArchivePackIndex} cleared on {@code close()}.
 *
 * <p>Avoids repeated full {@link ZipFile#entries()} central-directory scans on every query while
 * preserving exact vanilla semantics. Non-simple paths (including {@code ""}) fall through to
 * vanilla so third-party root-enumeration hooks (e.g. FancyMenu's {@code @WrapOperation}) remain
 * untouched. Held directly (rather than behind a {@code SoftReference}) so aggressive soft-ref
 * eviction ({@code -XX:SoftRefLRUPolicyMSPerMB=10}) does not evict and rebuild the index mid-game.
 */
@Mixin(FilePackResources.class)
public abstract class FilePackResourcesMixin implements IndexedPackResources {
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
    private volatile ArchivePackIndex oalgocraft$clientIndex;

    @Unique
    private volatile ArchivePackIndex oalgocraft$dataIndex;

    @Unique
    private final AtomicBoolean oalgocraft$closed = new AtomicBoolean();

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
        if (entry == null) {
            cir.setReturnValue(null);
            return;
        }
        Path jarPath = ((SharedZipFileAccessAccessor) this.zipFileAccess).oalgocraft$getFile().toPath();
        cir.setReturnValue(StripedZipFilePool.createSupplier(
                jarPath, fullPath, IoSupplier.create(zipFile, entry), this.oalgocraft$closed));
    }

    @Unique
    private ArchivePackIndex oalgocraft$getExistingIndex(PackType type) {
        boolean isClient = type == PackType.CLIENT_RESOURCES;
        ArchivePackIndex cached = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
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
        Path jarPath = ((SharedZipFileAccessAccessor) this.zipFileAccess).oalgocraft$getFile().toPath();
        for (int i = start; i < end; i++) {
            String relPath = entries[i];
            Identifier id = Identifier.tryBuild(namespace, relPath);
            if (id != null) {
                String fullPath = nsPrefix + relPath;
                ZipEntry entry = zipFile.getEntry(fullPath);
                if (entry != null) {
                    resourceOutput.accept(
                            id,
                            StripedZipFilePool.createSupplier(
                                    jarPath, fullPath, IoSupplier.create(zipFile, entry), this.oalgocraft$closed));
                }
            } else if (!ArchivePackIndex.isIgnorableDocumentationPath(relPath)) {
                LOGGER.warn("Invalid path in datapack: {}:{}, ignoring", namespace, relPath);
            }
        }
        ci.cancel();
    }

    @Inject(method = "close", at = @At("HEAD"))
    private void oalgocraft$clearIndexOnClose(CallbackInfo ci) {
        this.oalgocraft$closed.set(true);
        this.oalgocraft$clientIndex = null;
        this.oalgocraft$dataIndex = null;
        StripedZipFilePool.closeArchive(((SharedZipFileAccessAccessor) this.zipFileAccess).oalgocraft$getFile().toPath());
    }

    @Unique
    private ArchivePackIndex oalgocraft$getOrBuildIndex(PackType type) {
        boolean isClient = type == PackType.CLIENT_RESOURCES;
        SharedZipFileAccessAccessor accessor = (SharedZipFileAccessAccessor) this.zipFileAccess;

        // Lock-free fast path: the volatile field safely publishes the immutable ArchivePackIndex
        // and its backing ZipFile; verifying reference equality against zipFileAccess avoids stale
        // reads if SharedZipFileAccess.close() was invoked directly without closing this wrapper.
        ArchivePackIndex cached = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
        if (cached != null) {
            Object src = cached.source();
            if (src instanceof ZipFile && accessor.oalgocraft$getZipFile() == src) {
                return cached;
            }
        }

        synchronized (this) {
            ZipFile zipFile;
            synchronized (this.zipFileAccess) {
                zipFile = accessor.oalgocraft$getOrCreateZipFile();
            }
            if (zipFile == null) {
                this.oalgocraft$setIndex(isClient, null);
                return null;
            }
            cached = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
            if (cached != null && cached.matchesSource(zipFile)) {
                return cached;
            }
            String rootPrefix = ArchivePackIndex.rootPrefix(this.prefix, type);
            ArchivePackIndex built = ArchivePackIndex.fromZipFile(
                    zipFile,
                    rootPrefix,
                    accessor.oalgocraft$getFile(),
                    LOGGER
            );
            this.oalgocraft$setIndex(isClient, built);
            return built;
        }
    }

    @Override
    public ArchivePackIndex oalgo$getOrBuildPackIndex(PackType type) {
        if (type != PackType.CLIENT_RESOURCES && type != PackType.SERVER_DATA) {
            return null;
        }
        return this.oalgocraft$getOrBuildIndex(type);
    }

    @Unique
    private void oalgocraft$setIndex(boolean isClient, ArchivePackIndex index) {
        if (isClient) {
            this.oalgocraft$clientIndex = index;
        } else {
            this.oalgocraft$dataIndex = index;
        }
    }
}
