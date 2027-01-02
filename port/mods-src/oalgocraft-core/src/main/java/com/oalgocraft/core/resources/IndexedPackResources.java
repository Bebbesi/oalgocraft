package com.oalgocraft.core.resources;

import net.minecraft.server.packs.PackType;

/**
 * Implemented by archive-backed {@code PackResources} mixins ({@code FilePackResourcesMixin},
 * {@code JarContentsPackResourcesMixin}) so first-party caches such as {@code TagPackFingerprint}
 * can query whether an archive pack contains entries beneath a prefix (e.g. {@code "tags/"}) in
 * O(namespaces * log N) without re-opening or scanning ZIP files.
 */
public interface IndexedPackResources {
    /**
     * Returns the {@link ArchivePackIndex} for {@code type} if this pack is archive-backed and
     * indexable, or {@code null} if non-archive-backed / unavailable.
     */
    ArchivePackIndex oalgo$getOrBuildPackIndex(PackType type);
}
