package com.oalgocraft.core.cache.model;

import com.oalgocraft.core.resources.OalgoWorldgenPackFilter;
import java.io.IOException;
import java.io.InputStream;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import java.util.stream.Stream;
import net.minecraft.SharedConstants;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.VanillaPackResources;
import net.minecraft.server.packs.resources.IoSupplier;
import net.minecraft.server.packs.resources.ResourceManager;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Computes a strict SHA-256 fingerprint for a {@link ResourceManager}'s active pack stack
 * (pack order, pack IDs, JAR/ZIP sizes &amp; mtimes, directory datapack JSON sizes &amp; mtimes,
 * and KubeJS script/data sizes &amp; mtimes).
 *
 * <p>Cached per {@link ResourceManager} identity in a weak map so all ~100+ {@code TagLoader.load}
 * invocations during a single reload share one fingerprint computation.
 */
public final class TagPackFingerprint {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-cache");
    private static final Set<String> LOGGED_ERRORS = ConcurrentHashMap.newKeySet();
    private static final int MAX_LOGGED_ERRORS = 64;
    private static final Map<ResourceManager, FingerprintSlot> CACHE = new WeakHashMap<>();
    private static final char[] HEX_DIGITS = "0123456789abcdef".toCharArray();
    private static final String[] NESTED_PATH_FIELDS = {"zipFileAccess", "content", "contents", "jarContents"};
    private static final MethodType OBJECT_GETTER_TYPE = MethodType.methodType(Object.class, Object.class);
    private static final ClassValue<Function<Object, Path>> NESTED_PATH_EXTRACTOR = new ClassValue<>() {
        @Override
        protected Function<Object, Path> computeValue(Class<?> type) {
            return buildObjectPathExtractor(type);
        }
    };
    private static final ClassValue<Function<Object, Path>> PACK_PATH_EXTRACTOR = new ClassValue<>() {
        @Override
        protected Function<Object, Path> computeValue(Class<?> type) {
            return buildPackPathExtractor(type);
        }
    };

    private TagPackFingerprint() {
    }

    private static final class FingerprintSlot {
        volatile String value;

        String getOrCompute(ResourceManager resourceManager) {
            String cached = this.value;
            if (cached != null) {
                return cached;
            }
            synchronized (this) {
                cached = this.value;
                if (cached == null) {
                    cached = computeResourceManagerFingerprint(resourceManager);
                    this.value = cached;
                }
                return cached;
            }
        }
    }

    public static String forResourceManager(ResourceManager resourceManager) {
        if (resourceManager == null) {
            return computeResourceManagerFingerprint(null);
        }
        FingerprintSlot slot;
        synchronized (CACHE) {
            slot = CACHE.get(resourceManager);
            if (slot == null) {
                slot = new FingerprintSlot();
                CACHE.put(resourceManager, slot);
            }
        }
        return slot.getOrCompute(resourceManager);
    }

    private static String computeResourceManagerFingerprint(ResourceManager resourceManager) {
        MessageDigest md = sha256();
        updateUtf(md, "OALGTAG_FP_V1");
        try {
            updateUtf(md, SharedConstants.getCurrentVersion().id());
        } catch (Throwable ignored) {
            updateUtf(md, "26.4");
        }

        try (Stream<PackResources> packs = resourceManager.listPacks()) {
            packs.forEach(pack -> hashPack(md, pack));
        } catch (Throwable ex) {
            logOnce("listPacks:" + ex.getClass().getName(),
                    "[oalgocraft-cache] TagPackFingerprint listPacks fallback: {}", ex.toString());
            // Fallback: non-cacheable dynamic manager
            updateUtf(md, "FALLBACK:" + System.nanoTime());
        }

        // Include KubeJS scripts/data mtimes so any KubeJS tag change invalidates the cache immediately
        Path gameDir = TagModelCacheConfig.resolveGameDir();
        hashDirectoryTree(md, gameDir.resolve("kubejs").resolve("server_scripts"), ".js");
        hashDirectoryTree(md, gameDir.resolve("kubejs").resolve("data"), ".json");

        return toHex16(md.digest());
    }

    static void hashPack(MessageDigest md, PackResources pack) {
        if (pack == null) {
            updateUtf(md, "PACK:NULL");
            return;
        }
        if (pack instanceof OalgoWorldgenPackFilter.FilteringPackResources filtered) {
            updateUtf(md, "FILTER");
            updateLong(md, filtered.filterFlags());
            hashPack(md, filtered.delegate());
            return;
        }
        updateUtf(md, "PACK");
        updateUtf(md, safePackId(pack));
        updateUtf(md, pack.getClass().getName());

        Path backingPath = tryExtractBackingPath(pack);
        if (backingPath != null) {
            hashPath(md, backingPath);
            return;
        }

        hashVirtualPack(md, pack);
    }

    /**
     * The vanilla pack only changes with the version of the game. The other packs without a file come from a mod or a
     * script, so their tags can change with a config while every file on disk stays the same.
     */
    static void hashVirtualPack(MessageDigest md, PackResources pack) {
        boolean vanilla = pack instanceof VanillaPackResources;
        String packId = safePackId(pack);
        try {
            Set<String> rawNamespaces = pack.getNamespaces(PackType.SERVER_DATA);
            if (rawNamespaces == null) {
                updateUtf(md, "NS:NULL");
                return;
            }
            Set<String> namespaces = new TreeSet<>();
            for (String ns : rawNamespaces) {
                if (ns != null) {
                    namespaces.add(ns);
                }
            }
            updateUtf(md, "NS:" + namespaces.size());
            for (String ns : namespaces) {
                updateUtf(md, ns);
                if (!vanilla) {
                    Map<String, IoSupplier<InputStream>> tags = new TreeMap<>();
                    try {
                        pack.listResources(PackType.SERVER_DATA, ns, "tags", (id, file) -> {
                            if (id != null) {
                                tags.put(id.toString(), file);
                            }
                        });
                    } catch (RuntimeException ex) {
                        logOnce("list:" + packId + ":" + ns + ":" + ex.getClass().getName(),
                                "[oalgocraft-cache] TagPackFingerprint listResources failed for pack '{}' ({}) ns='{}': {}",
                                packId, pack.getClass().getName(), ns, ex.toString());
                        updateUtf(md, "TAGS:ERR:" + ex.getClass().getName());
                        continue;
                    }
                    updateLong(md, tags.size());
                    for (Map.Entry<String, IoSupplier<InputStream>> tag : tags.entrySet()) {
                        updateUtf(md, tag.getKey());
                        IoSupplier<InputStream> supplier = tag.getValue();
                        if (supplier == null) {
                            updateUtf(md, "TAG:NULL");
                            continue;
                        }
                        try (InputStream in = supplier.get()) {
                            if (in == null) {
                                updateUtf(md, "TAG:STREAM_NULL");
                                continue;
                            }
                            byte[] content = in.readAllBytes();
                            updateLong(md, content.length);
                            md.update(content);
                        } catch (IOException | RuntimeException ex) {
                            logOnce("tag:" + packId + ":" + ex.getClass().getName(),
                                    "[oalgocraft-cache] TagPackFingerprint failed reading '{}' in pack '{}' ({}): {}",
                                    tag.getKey(), packId, pack.getClass().getName(), ex.toString());
                            updateUtf(md, "TAG:ERR:" + ex.getClass().getName());
                        }
                    }
                }
            }
        } catch (RuntimeException ex) {
            logOnce("ns:" + packId + ":" + ex.getClass().getName(),
                    "[oalgocraft-cache] TagPackFingerprint failed inspecting pack '{}' ({}): {}",
                    packId, pack.getClass().getName(), ex.toString());
            updateUtf(md, "NS:ERR:" + ex.getClass().getName());
        }
    }

    private static String safePackId(PackResources pack) {
        try {
            String id = pack.packId();
            return id != null ? id : pack.getClass().getName();
        } catch (Throwable ignored) {
            return pack.getClass().getName();
        }
    }

    private static void logOnce(String key, String format, Object... args) {
        if (LOGGED_ERRORS.size() < MAX_LOGGED_ERRORS && LOGGED_ERRORS.add(key)) {
            LOGGER.info(format, args);
        }
    }

    private static Path tryExtractBackingPath(PackResources pack) {
        return PACK_PATH_EXTRACTOR.get(pack.getClass()).apply(pack);
    }

    private static Function<Object, Path> buildPackPathExtractor(Class<?> packClass) {
        MethodHandles.Lookup lookup = MethodHandles.lookup();
        List<MethodHandle> directGetters = new ArrayList<>();
        List<MethodHandle> nestedGetters = new ArrayList<>();
        Class<?> cls = packClass;
        while (cls != null && cls != Object.class) {
            for (Field f : cls.getDeclaredFields()) {
                Class<?> ft = f.getType();
                if (ft == Path.class || ft == java.io.File.class) {
                    try {
                        f.setAccessible(true);
                        directGetters.add(lookup.unreflectGetter(f).asType(OBJECT_GETTER_TYPE));
                    } catch (Throwable ignored) {
                        // Ignore inaccessible fields
                    }
                }
            }
            for (String fieldName : NESTED_PATH_FIELDS) {
                try {
                    Field f = cls.getDeclaredField(fieldName);
                    f.setAccessible(true);
                    nestedGetters.add(lookup.unreflectGetter(f).asType(OBJECT_GETTER_TYPE));
                } catch (Throwable ignored) {
                    // Field not present on this pack type
                }
            }
            cls = cls.getSuperclass();
        }
        if (directGetters.isEmpty() && nestedGetters.isEmpty()) {
            return ignored -> null;
        }
        MethodHandle[] directs = directGetters.toArray(MethodHandle[]::new);
        MethodHandle[] nesteds = nestedGetters.toArray(MethodHandle[]::new);
        return target -> {
            for (MethodHandle mh : directs) {
                try {
                    Path p = toPath(mh.invokeExact(target));
                    if (p != null) return p;
                } catch (Throwable ignored) {
                }
            }
            for (MethodHandle mh : nesteds) {
                try {
                    Object nested = mh.invokeExact(target);
                    if (nested != null) {
                        Path p = NESTED_PATH_EXTRACTOR.get(nested.getClass()).apply(nested);
                        if (p != null) return p;
                    }
                } catch (Throwable ignored) {
                }
            }
            return null;
        };
    }

    private static Function<Object, Path> buildObjectPathExtractor(Class<?> objClass) {
        MethodHandles.Lookup lookup = MethodHandles.lookup();
        MethodHandle primaryPathGetter = null;
        try {
            Method m = objClass.getMethod("getPrimaryPath");
            m.setAccessible(true);
            primaryPathGetter = lookup.unreflect(m).asType(OBJECT_GETTER_TYPE);
        } catch (Throwable ignored) {
            // Try fields
        }
        List<MethodHandle> fieldGetters = new ArrayList<>();
        Class<?> cls = objClass;
        while (cls != null && cls != Object.class) {
            for (Field f : cls.getDeclaredFields()) {
                if (f.getType() == Path.class || f.getType() == java.io.File.class) {
                    try {
                        f.setAccessible(true);
                        fieldGetters.add(lookup.unreflectGetter(f).asType(OBJECT_GETTER_TYPE));
                    } catch (Throwable ignored) {
                    }
                }
            }
            cls = cls.getSuperclass();
        }
        MethodHandle primary = primaryPathGetter;
        MethodHandle[] fields = fieldGetters.toArray(MethodHandle[]::new);
        if (primary == null && fields.length == 0) {
            return ignored -> null;
        }
        return target -> {
            if (primary != null) {
                try {
                    Path p = toPath(primary.invokeExact(target));
                    if (p != null) return p;
                } catch (Throwable ignored) {
                }
            }
            for (MethodHandle mh : fields) {
                try {
                    Path p = toPath(mh.invokeExact(target));
                    if (p != null) return p;
                } catch (Throwable ignored) {
                }
            }
            return null;
        };
    }

    private static Path toPath(Object val) {
        if (val instanceof Path p) {
            return p;
        }
        if (val instanceof java.io.File file) {
            return file.toPath();
        }
        return null;
    }

    private static void hashPath(MessageDigest md, Path path) {
        try {
            if (Files.isRegularFile(path)) {
                updateUtf(md, "FILE");
                updateUtf(md, path.getFileName().toString());
                updateLong(md, Files.size(path));
                updateLong(md, Files.getLastModifiedTime(path).toMillis());
            } else if (Files.isDirectory(path)) {
                updateUtf(md, "DIR");
                updateUtf(md, path.toAbsolutePath().normalize().toString());
                hashDirectoryTree(md, path.resolve("data"), ".json");
            }
        } catch (IOException ex) {
            updateUtf(md, "IOERR:" + path.getFileName());
        }
    }

    public static void hashDirectoryTree(MessageDigest md, Path root, String suffix) {
        if (!Files.isDirectory(root)) {
            return;
        }
        try (Stream<Path> walk = Files.walk(root, 12)) {
            List<Path> files = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(suffix))
                    .sorted(Comparator.comparing(p -> root.relativize(p).toString()))
                    .toList();
            updateLong(md, files.size());
            for (Path f : files) {
                updateUtf(md, root.relativize(f).toString().replace('\\', '/'));
                updateLong(md, Files.size(f));
                updateLong(md, Files.getLastModifiedTime(f).toMillis());
            }
        } catch (IOException ignored) {
            updateUtf(md, "WALKERR");
        }
    }

    /**
     * Pure-Java helper for computing a deterministic fingerprint over an ordered list of files/dirs.
     */
    public static String computeFilesFingerprint(List<Path> paths) {
        MessageDigest md = sha256();
        updateUtf(md, "FILES_FP_V1");
        for (Path p : paths) {
            hashPath(md, p);
        }
        return toHex16(md.digest());
    }

    public static String hashString(String input) {
        MessageDigest md = sha256();
        updateUtf(md, input);
        return toHex16(md.digest());
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    private static void updateUtf(MessageDigest md, String s) {
        byte[] bytes = s.getBytes(StandardCharsets.UTF_8);
        updateLong(md, bytes.length);
        md.update(bytes);
    }

    private static void updateLong(MessageDigest md, long v) {
        md.update((byte) (v >>> 56));
        md.update((byte) (v >>> 48));
        md.update((byte) (v >>> 40));
        md.update((byte) (v >>> 32));
        md.update((byte) (v >>> 24));
        md.update((byte) (v >>> 16));
        md.update((byte) (v >>> 8));
        md.update((byte) v);
    }

    private static String toHex16(byte[] digest) {
        char[] hex = new char[16];
        for (int i = 0; i < 8; i++) {
            int b = digest[i] & 0xFF;
            hex[i * 2] = HEX_DIGITS[b >>> 4];
            hex[i * 2 + 1] = HEX_DIGITS[b & 0x0F];
        }
        return new String(hex);
    }
}
