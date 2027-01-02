package com.oalgocraft.core.mixin;

import com.oalgocraft.core.resources.ArchivePackIndex;
import com.oalgocraft.core.resources.IndexedPackResources;
import com.oalgocraft.core.resources.StripedZipFilePool;
import java.nio.file.Path;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.resources.IoSupplier;
import net.neoforged.fml.jarcontents.JarContents;
import net.neoforged.fml.jarcontents.JarResource;
import net.neoforged.neoforge.resource.JarContentsPackResources;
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

/**
 * Accelerates {@link JarContentsPackResources#getNamespaces} and
 * {@link JarContentsPackResources#listResources} for strictly archive-backed/empty
 * {@link JarContents} instances using a lazy, per-{@link PackType} {@link ArchivePackIndex}
 * cleared on {@code close()}.
 *
 * <p>Folder-backed, composite-folder, and unknown custom {@link JarContents} implementations are
 * never indexed and always execute vanilla {@code JarContentsPackResources} logic.
 */
@Mixin(JarContentsPackResources.class)
public abstract class JarContentsPackResourcesMixin implements IndexedPackResources {
    @Shadow
    @Final
    private static Logger LOGGER;

    @Shadow
    @Final
    private JarContents contents;

    @Shadow
    @Final
    private String prefix;

    @Unique
    private volatile byte oalgocraft$indexableState;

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
                || !ArchivePackIndex.isSimpleRelativePath(location.getPath())
                || !this.oalgocraft$isIndexable()) {
            return;
        }
        boolean isClient = type == PackType.CLIENT_RESOURCES;
        ArchivePackIndex index = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
        if (index == null || !index.matchesSource(this.contents)) {
            return;
        }
        String[] entries = index.entriesForNamespace(location.getNamespace());
        if (entries == null || Arrays.binarySearch(entries, location.getPath()) < 0) {
            cir.setReturnValue(null);
            return;
        }
        String fullPath = ArchivePackIndex.rootPrefix(this.prefix, type) + location.getNamespace() + "/" + location.getPath();
        JarResource resource = this.contents.get(fullPath);
        cir.setReturnValue(resource == null
                ? null
                : StripedZipFilePool.createSupplier(
                        this.contents.getPrimaryPath(), fullPath, resource::open, this.oalgocraft$closed));
    }

    @Inject(method = "getNamespaces", at = @At("HEAD"), cancellable = true)
    private void oalgocraft$getIndexedNamespaces(PackType type, CallbackInfoReturnable<Set<String>> cir) {
        if ((type != PackType.CLIENT_RESOURCES && type != PackType.SERVER_DATA)
                || !this.oalgocraft$isIndexable()) {
            return;
        }
        cir.setReturnValue(this.oalgocraft$getOrBuildIndex(type).namespaces());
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
                || resourceOutput == null
                || !ArchivePackIndex.isSimpleRelativePath(namespace)
                || !ArchivePackIndex.isSimpleRelativePath(path)
                || !this.oalgocraft$isIndexable()) {
            return;
        }
        ArchivePackIndex index = this.oalgocraft$getOrBuildIndex(type);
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
        String nsPrefix = ArchivePackIndex.rootPrefix(this.prefix, type) + namespace + "/";
        Path jarPath = this.contents.getPrimaryPath();
        for (int i = start; i < end; i++) {
            String relPath = entries[i];
            Identifier id = Identifier.tryBuild(namespace, relPath);
            if (id != null) {
                String fullPath = nsPrefix + relPath;
                JarResource resource = this.contents.get(fullPath);
                if (resource != null) {
                    resourceOutput.accept(
                            id,
                            StripedZipFilePool.createSupplier(
                                    jarPath, fullPath, resource::open, this.oalgocraft$closed));
                }
            } else if (!ArchivePackIndex.isIgnorableDocumentationPath(relPath)) {
                LOGGER.warn("Invalid path in datapack: {}:{}, ignoring", namespace, relPath);
            }
        }
        ci.cancel();
    }

    @Inject(
            method = "lambda$listResources$0(Ljava/lang/String;Ljava/lang/String;Lnet/minecraft/server/packs/PackResources$ResourceOutput;Ljava/lang/String;Lnet/neoforged/fml/jarcontents/JarResource;)V",
            at = @At("HEAD"),
            cancellable = true
    )
    private static void oalgocraft$skipDocumentationReadmesInFallback(
            String prefix,
            String namespace,
            PackResources.ResourceOutput output,
            String relativePath,
            JarResource resource,
            CallbackInfo ci
    ) {
        if (ArchivePackIndex.isIgnorableDocumentationPath(relativePath)) {
            ci.cancel();
        }
    }

    @Inject(method = "close", at = @At("HEAD"))
    private void oalgocraft$clearIndexOnClose(CallbackInfo ci) {
        this.oalgocraft$closed.set(true);
        this.oalgocraft$clientIndex = null;
        this.oalgocraft$dataIndex = null;
        StripedZipFilePool.closeArchive(this.contents.getPrimaryPath());
    }

    @Unique
    private boolean oalgocraft$isIndexable() {
        byte state = this.oalgocraft$indexableState;
        if (state != 0) {
            return state > 0;
        }
        boolean prefixOk = this.prefix == null
                || this.prefix.isEmpty()
                || ArchivePackIndex.isSimpleRelativePath(this.prefix);
        boolean ok = prefixOk && ArchivePackIndex.isIndexableJarContents(this.contents);
        this.oalgocraft$indexableState = ok ? (byte) 1 : (byte) -1;
        return ok;
    }

    @Override
    public ArchivePackIndex oalgo$getOrBuildPackIndex(PackType type) {
        if ((type != PackType.CLIENT_RESOURCES && type != PackType.SERVER_DATA)
                || !this.oalgocraft$isIndexable()) {
            return null;
        }
        return this.oalgocraft$getOrBuildIndex(type);
    }

    @Unique
    private ArchivePackIndex oalgocraft$getOrBuildIndex(PackType type) {
        boolean isClient = type == PackType.CLIENT_RESOURCES;
        ArchivePackIndex cached = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
        if (cached != null && cached.matchesSource(this.contents)) {
            return cached;
        }

        synchronized (this) {
            cached = isClient ? this.oalgocraft$clientIndex : this.oalgocraft$dataIndex;
            if (cached != null && cached.matchesSource(this.contents)) {
                return cached;
            }
            String rootPrefix = ArchivePackIndex.rootPrefix(this.prefix, type);
            ArchivePackIndex built = ArchivePackIndex.fromJarContents(this.contents, rootPrefix, LOGGER);
            if (isClient) {
                this.oalgocraft$clientIndex = built;
            } else {
                this.oalgocraft$dataIndex = built;
            }
            return built;
        }
    }
}
