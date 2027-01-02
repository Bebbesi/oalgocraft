package com.oalgocraft.core.resources;

import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.FilePackResources;
import net.minecraft.server.packs.PackType;
import net.neoforged.fml.jarcontents.CompositeJarContents;
import net.neoforged.fml.jarcontents.EmptyJarContents;
import net.neoforged.fml.jarcontents.JarContents;
import net.neoforged.fml.jarcontents.JarFileContents;
import org.slf4j.Logger;

import java.io.File;
import java.lang.ref.WeakReference;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/**
 * Immutable, per-{@link PackType} sorted directory index for archive-backed resource packs
 * ({@link FilePackResources} and {@link net.neoforged.neoforge.resource.JarContentsPackResources}).
 *
 * <p>Vanilla {@link FilePackResources#listResources} and FML's {@link JarFileContents#visitContent}
 * scan the entire ZIP central directory via {@code ZipFile.entries()} on every single
 * {@code (pack, namespace, path)} query, decoding entry names and contending on the {@link ZipFile}
 * monitor even when the queried directory does not exist. With hundreds of mods (~4.45M scanned
 * entries per server {@code listResources} call), sequential tag/registry/data-map loading becomes
 * O(queries * namespaces * total_jar_entries).
 *
 * <p>This index performs one pass per {@code (pack, PackType)} and stores, per valid namespace,
 * the lexicographically sorted relative file paths beneath {@code <rootPrefix><namespace>/}.
 * Because every set {@code { s : s.startsWith(P) }} forms a contiguous slice in lexicographical
 * order, {@link #findPrefixStart} / {@link #findPrefixEnd} resolve queries in O(log N + matches)
 * with zero {@link ZipFile} monitor contention on misses. Callers hold instances through a
 * {@link java.lang.ref.SoftReference} cleared on {@code close()}, so cached paths are released on
 * pack close and remain GC-reclaimable under memory pressure.
 */
public final class ArchivePackIndex {
    private static final String VALID_NAMESPACE_PATTERN = "[a-z0-9_.-]";

    private final WeakReference<Object> sourceRef;
    private final Set<String> namespaces;
    private final Map<String, String[]> entriesByNamespace;

    private ArchivePackIndex(
            Object source,
            Set<String> namespaces,
            Map<String, String[]> entriesByNamespace
    ) {
        this.sourceRef = new WeakReference<>(source);
        this.namespaces = namespaces;
        this.entriesByNamespace = entriesByNamespace;
    }

    /**
     * Returns {@code true} when {@code currentSource} is the exact same non-null backing object
     * (e.g. {@link ZipFile} or {@link JarContents}) from which this index was built.
     */
    public boolean matchesSource(Object currentSource) {
        return currentSource != null && this.sourceRef.get() == currentSource;
    }

    /**
     * Returns the immutable backing source object if still strongly reachable (for safe-publication
     * fast-path checks without acquiring locks).
     */
    public Object source() {
        return this.sourceRef.get();
    }

    /**
     * Returns the unmodifiable set of valid namespaces present for this {@link PackType}.
     */
    public Set<String> namespaces() {
        return this.namespaces;
    }

    /**
     * Returns the sorted relative file paths (without the leading {@code <rootPrefix><namespace>/})
     * for {@code namespace}, or {@code null} if the namespace has no file entries.
     */
    public String[] entriesForNamespace(String namespace) {
        return this.entriesByNamespace.get(namespace);
    }

    /**
     * Returns {@code true} if any namespace in this index contains at least one file entry whose
     * relative path starts with {@code pathPrefix} (e.g. {@code "tags/"}). Executes in
     * O(namespaces * log N) with zero heap allocations and zero ZIP I/O.
     */
    public boolean hasAnyEntryWithPrefix(String pathPrefix) {
        if (pathPrefix == null || pathPrefix.isEmpty() || this.entriesByNamespace.isEmpty()) {
            return false;
        }
        for (String[] entries : this.entriesByNamespace.values()) {
            if (entries == null || entries.length == 0) {
                continue;
            }
            int idx = findPrefixStart(entries, pathPrefix);
            if (idx < entries.length && entries[idx].startsWith(pathPrefix)) {
                return true;
            }
        }
        return false;
    }

    /**
     * Returns the archive root prefix for the given pack prefix and {@link PackType}, e.g.
     * {@code "data/"} or {@code "datapacks/sub/data/"}.
     */
    public static String rootPrefix(String packPrefix, PackType type) {
        String dir = type.getDirectory() + "/";
        return (packPrefix == null || packPrefix.isEmpty()) ? dir : packPrefix + "/" + dir;
    }

    /**
     * Returns {@code true} for upstream documentation README files ({@code README.txt} /
     * {@code README.md}) bundled inside pack {@code assets/} or {@code data/} trees (such as
     * NeoForge's own {@code assets/neoforge/lang/README.txt}). Uppercase filenames can never form
     * valid Minecraft {@link Identifier} paths, so skipping them quietly avoids misleading
     * {@code Invalid path in datapack} boot warnings while still warning on genuine invalid assets.
     */
    public static boolean isIgnorableDocumentationPath(String relPath) {
        if (relPath == null || relPath.isEmpty()) {
            return false;
        }
        int lastSlash = relPath.lastIndexOf('/');
        String fileName = lastSlash >= 0 ? relPath.substring(lastSlash + 1) : relPath;
        return "README.txt".equals(fileName) || "README.md".equals(fileName);
    }

    /**
     * Returns {@code true} if {@code path} is a non-empty, slash-separated relative path with no
     * leading/trailing {@code '/'}, no empty segments ({@code "//"}), no backslashes, and no
     * {@code "."} or {@code ".."} segments. Non-simple paths (including {@code ""}) fall through
     * to vanilla pack logic so edge-case normalization, validation exceptions, and third-party
     * root-enumeration hooks (such as FancyMenu's empty-path {@code @WrapOperation}) stay intact.
     */
    public static boolean isSimpleRelativePath(String path) {
        if (path == null || path.isEmpty()) {
            return false;
        }
        int len = path.length();
        if (path.charAt(0) == '/' || path.charAt(len - 1) == '/') {
            return false;
        }
        int segStart = 0;
        for (int i = 0; i < len; i++) {
            char c = path.charAt(i);
            if (c == '\\') {
                return false;
            }
            if (c == '/') {
                int segLen = i - segStart;
                if (segLen == 0 || isDotSegment(path, segStart, segLen)) {
                    return false;
                }
                segStart = i + 1;
            }
        }
        int lastLen = len - segStart;
        return lastLen > 0 && !isDotSegment(path, segStart, lastLen);
    }

    private static boolean isDotSegment(String s, int start, int len) {
        if (len == 1) {
            return s.charAt(start) == '.';
        }
        if (len == 2) {
            return s.charAt(start) == '.' && s.charAt(start + 1) == '.';
        }
        return false;
    }

    /**
     * Returns the lowest index {@code i} in {@code sortedEntries} such that
     * {@code sortedEntries[i].compareTo(searchPrefix) >= 0}, or {@code sortedEntries.length}.
     */
    public static int findPrefixStart(String[] sortedEntries, String searchPrefix) {
        int pos = Arrays.binarySearch(sortedEntries, searchPrefix);
        return pos >= 0 ? pos : -pos - 1;
    }

    /**
     * Returns the exclusive upper bound index of the contiguous slice starting at {@code start}
     * whose elements begin with {@code searchPrefix}.
     */
    public static int findPrefixEnd(String[] sortedEntries, String searchPrefix, int start) {
        int end = start;
        while (end < sortedEntries.length && sortedEntries[end].startsWith(searchPrefix)) {
            end++;
        }
        return end;
    }

    /**
     * Returns {@code true} only for strictly archive-backed/empty FML {@link JarContents}
     * implementations whose contents cannot change underneath an open pack. Directory-backed
     * packs ({@link net.neoforged.fml.jarcontents.FolderJarContents}, composite packs with any
     * non-regular-file root) and unknown custom implementations return {@code false} so they are
     * never skipped or served stale data.
     */
    public static boolean isIndexableJarContents(JarContents contents) {
        if (contents instanceof JarFileContents || contents instanceof EmptyJarContents) {
            return true;
        }
        if (contents instanceof CompositeJarContents) {
            Collection<Path> roots = contents.getContentRoots();
            if (roots == null || roots.isEmpty()) {
                return false;
            }
            for (Path root : roots) {
                if (root == null || !Files.isRegularFile(root)) {
                    return false;
                }
            }
            return true;
        }
        return false;
    }

    /**
     * Builds an index matching {@link FilePackResources#getNamespaces} and
     * {@link FilePackResources#listResources} semantics for a single {@link ZipFile} and root prefix.
     */
    public static ArchivePackIndex fromZipFile(
            ZipFile zipFile,
            String rootPrefix,
            File packFile,
            Logger logger
    ) {
        int rootLen = rootPrefix.length();
        Set<String> validNamespaces = null;
        Set<String> warnedInvalidNamespaces = null;
        Map<String, List<String>> grouped = null;

        String lastNs = null;
        List<String> lastGroup = null;

        Enumeration<? extends ZipEntry> entries = zipFile.entries();
        while (entries.hasMoreElements()) {
            ZipEntry entry = entries.nextElement();
            String name = entry.getName();
            if (!name.startsWith(rootPrefix)) {
                continue;
            }
            int nsSlash = name.indexOf('/', rootLen);
            int nsEnd = nsSlash == -1 ? name.length() : nsSlash;
            if (nsEnd <= rootLen) {
                continue;
            }
            int nsLen = nsEnd - rootLen;
            String namespace;
            List<String> groupList;
            if (lastNs != null && lastNs.length() == nsLen && name.regionMatches(rootLen, lastNs, 0, nsLen)) {
                namespace = lastNs;
                groupList = lastGroup;
            } else {
                namespace = name.substring(rootLen, nsEnd);
                if (validNamespaces == null || !validNamespaces.contains(namespace)) {
                    if (!Identifier.isValidNamespace(namespace)) {
                        if (logger != null) {
                            if (warnedInvalidNamespaces == null) {
                                warnedInvalidNamespaces = new HashSet<>();
                            }
                            if (warnedInvalidNamespaces.add(namespace)) {
                                logger.warn(
                                        "Non {} character in namespace {} in pack {}, ignoring",
                                        VALID_NAMESPACE_PATTERN,
                                        namespace,
                                        packFile
                                );
                            }
                        }
                        continue;
                    }
                    if (validNamespaces == null) {
                        validNamespaces = new HashSet<>();
                    }
                    validNamespaces.add(namespace);
                }
                lastNs = namespace;
                groupList = grouped != null ? grouped.get(namespace) : null;
                lastGroup = groupList;
            }

            if (!entry.isDirectory() && nsSlash != -1 && nsSlash + 1 < name.length()) {
                if (groupList == null) {
                    if (grouped == null) {
                        grouped = new HashMap<>();
                    }
                    groupList = new ArrayList<>();
                    grouped.put(namespace, groupList);
                    lastGroup = groupList;
                }
                groupList.add(name.substring(nsSlash + 1));
            }
        }

        return finalizeIndex(zipFile, validNamespaces, grouped);
    }

    /**
     * Builds an index matching
     * {@link net.neoforged.neoforge.resource.JarContentsPackResources#getNamespaces} and
     * {@link net.neoforged.neoforge.resource.JarContentsPackResources#listResources} semantics
     * via a single {@link JarContents#visitContent} pass.
     */
    public static ArchivePackIndex fromJarContents(
            JarContents contents,
            String rootPrefix,
            Logger logger
    ) {
        int rootLen = rootPrefix.length();
        Set<String> validNamespaces = new HashSet<>();
        Set<String> warnedInvalidNamespaces = new HashSet<>();
        Map<String, List<String>> grouped = new HashMap<>();

        contents.visitContent(rootPrefix, (relativePath, resource) -> {
            if (!relativePath.startsWith(rootPrefix)) {
                throw new IllegalStateException(
                        "Path received from visitContent doesn't start with prefix '"
                                + rootPrefix + "': " + relativePath
                );
            }
            int nsSlash = relativePath.indexOf('/', rootLen);
            if (nsSlash <= rootLen) {
                return;
            }
            String namespace = relativePath.substring(rootLen, nsSlash);
            if (!Identifier.isValidNamespace(namespace)) {
                if (logger != null && warnedInvalidNamespaces.add(namespace)) {
                    logger.warn(
                            "Non [a-z0-9_.-] character in namespace {} in pack {}, ignoring",
                            namespace,
                            contents
                    );
                }
                return;
            }
            validNamespaces.add(namespace);
            if (nsSlash + 1 < relativePath.length()) {
                grouped.computeIfAbsent(namespace, k -> new ArrayList<>())
                        .add(relativePath.substring(nsSlash + 1));
            }
        });

        return finalizeIndex(contents, validNamespaces.isEmpty() ? null : validNamespaces, grouped.isEmpty() ? null : grouped);
    }

    private static ArchivePackIndex finalizeIndex(
            Object source,
            Set<String> validNamespaces,
            Map<String, List<String>> grouped
    ) {
        if (validNamespaces == null || validNamespaces.isEmpty()) {
            return new ArchivePackIndex(source, Set.of(), Map.of());
        }
        Set<String> immutableNs = Set.copyOf(validNamespaces);
        if (grouped == null || grouped.isEmpty()) {
            return new ArchivePackIndex(source, immutableNs, Map.of());
        }
        Map<String, String[]> sorted = HashMap.newHashMap(grouped.size());
        for (Map.Entry<String, List<String>> entry : grouped.entrySet()) {
            String[] arr = entry.getValue().toArray(String[]::new);
            Arrays.sort(arr);
            sorted.put(entry.getKey(), arr);
        }
        return new ArchivePackIndex(source, immutableNs, sorted);
    }
}
