package com.oalgocraft.core.cache.model;

import com.oalgocraft.core.resources.OalgoWorldgenPackFilter;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.FileVisitOption;
import java.nio.file.FileVisitResult;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.SimpleFileVisitor;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.EnumSet;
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
        byte[] longBuf = new byte[8];
        updateUtf(md, longBuf, "OALGTAG_FP_V1");
        try {
            updateUtf(md, longBuf, SharedConstants.getCurrentVersion().id());
        } catch (Throwable ignored) {
            updateUtf(md, longBuf, "26.4");
        }

        byte[] ioBuf = new byte[8192];
        try (Stream<PackResources> packs = resourceManager.listPacks()) {
            packs.forEach(pack -> hashPackInternal(md, longBuf, ioBuf, pack));
        } catch (Throwable ex) {
            logOnce("listPacks:" + ex.getClass().getName(),
                    "[oalgocraft-cache] TagPackFingerprint listPacks fallback: {}", ex.toString());
            // Fallback: non-cacheable dynamic manager
            updateUtf(md, longBuf, "FALLBACK:" + System.nanoTime());
        }

        // Include KubeJS scripts/data mtimes so any KubeJS tag change invalidates the cache immediately
        Path gameDir = TagModelCacheConfig.resolveGameDir();
        hashDirectoryTree(md, longBuf, gameDir.resolve("kubejs").resolve("server_scripts"), ".js");
        hashDirectoryTree(md, longBuf, gameDir.resolve("kubejs").resolve("data"), ".json");

        return toHex16(md.digest());
    }

    static void hashPack(MessageDigest md, PackResources pack) {
        hashPackInternal(md, new byte[8], new byte[8192], pack);
    }

    private static void hashPackInternal(MessageDigest md, byte[] longBuf, byte[] ioBuf, PackResources pack) {
        if (pack == null) {
            updateUtf(md, longBuf, "PACK:NULL");
            return;
        }
        if (pack instanceof OalgoWorldgenPackFilter.FilteringPackResources filtered) {
            updateUtf(md, longBuf, "FILTER");
            updateLong(md, longBuf, filtered.filterFlags());
            hashPackInternal(md, longBuf, ioBuf, filtered.delegate());
            return;
        }
        updateUtf(md, longBuf, "PACK");
        updateUtf(md, longBuf, safePackId(pack));
        updateUtf(md, longBuf, pack.getClass().getName());

        Path backingPath = tryExtractBackingPath(pack);
        if (backingPath != null) {
            hashPath(md, longBuf, backingPath);
            return;
        }

        hashVirtualPackInternal(md, longBuf, ioBuf, pack);
    }

    /**
     * The vanilla pack only changes with the version of the game. The other packs without a file come from a mod or a
     * script, so their tags can change with a config while every file on disk stays the same.
     */
    static void hashVirtualPack(MessageDigest md, PackResources pack) {
        hashVirtualPackInternal(md, new byte[8], new byte[8192], pack);
    }

    private static void hashVirtualPackInternal(MessageDigest md, byte[] longBuf, byte[] ioBuf, PackResources pack) {
        boolean vanilla = pack instanceof VanillaPackResources;
        String packId = safePackId(pack);
        try {
            Set<String> rawNamespaces = pack.getNamespaces(PackType.SERVER_DATA);
            if (rawNamespaces == null) {
                updateUtf(md, longBuf, "NS:NULL");
                return;
            }
            Set<String> namespaces = new TreeSet<>();
            for (String ns : rawNamespaces) {
                if (ns != null) {
                    namespaces.add(ns);
                }
            }
            updateUtf(md, longBuf, "NS:" + namespaces.size());
            for (String ns : namespaces) {
                updateUtf(md, longBuf, ns);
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
                        updateUtf(md, longBuf, "TAGS:ERR:" + ex.getClass().getName());
                        continue;
                    }
                    updateLong(md, longBuf, tags.size());
                    for (Map.Entry<String, IoSupplier<InputStream>> tag : tags.entrySet()) {
                        updateUtf(md, longBuf, tag.getKey());
                        IoSupplier<InputStream> supplier = tag.getValue();
                        if (supplier == null) {
                            updateUtf(md, longBuf, "TAG:NULL");
                            continue;
                        }
                        try (InputStream in = supplier.get()) {
                            if (in == null) {
                                updateUtf(md, longBuf, "TAG:STREAM_NULL");
                                continue;
                            }
                            hashStreamWithLengthPrefix(md, longBuf, ioBuf, in);
                        } catch (IOException | RuntimeException ex) {
                            logOnce("tag:" + packId + ":" + ex.getClass().getName(),
                                    "[oalgocraft-cache] TagPackFingerprint failed reading '{}' in pack '{}' ({}): {}",
                                    tag.getKey(), packId, pack.getClass().getName(), ex.toString());
                            updateUtf(md, longBuf, "TAG:ERR:" + ex.getClass().getName());
                        }
                    }
                }
            }
        } catch (RuntimeException ex) {
            logOnce("ns:" + packId + ":" + ex.getClass().getName(),
                    "[oalgocraft-cache] TagPackFingerprint failed inspecting pack '{}' ({}): {}",
                    packId, pack.getClass().getName(), ex.toString());
            updateUtf(md, longBuf, "NS:ERR:" + ex.getClass().getName());
        }
    }

    private static void hashStreamWithLengthPrefix(
            MessageDigest md, byte[] longBuf, byte[] ioBuf, InputStream in) throws IOException {
        int filled = 0;
        while (filled < ioBuf.length) {
            int n = in.read(ioBuf, filled, ioBuf.length - filled);
            if (n < 0) {
                updateLong(md, longBuf, filled);
                md.update(ioBuf, 0, filled);
                return;
            }
            filled += n;
        }
        int next = in.read();
        if (next < 0) {
            updateLong(md, longBuf, filled);
            md.update(ioBuf, 0, filled);
            return;
        }
        ByteArrayOutputStream baos = new ByteArrayOutputStream(ioBuf.length * 2);
        baos.write(ioBuf, 0, filled);
        baos.write(next);
        in.transferTo(baos);
        byte[] content = baos.toByteArray();
        updateLong(md, longBuf, content.length);
        md.update(content);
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

    private record FileMeta(String relRaw, String relNormalized, long size, long mtime) {
    }

    private static void hashPath(MessageDigest md, byte[] longBuf, Path path) {
        try {
            BasicFileAttributes attrs = Files.readAttributes(path, BasicFileAttributes.class);
            if (attrs.isRegularFile()) {
                updateUtf(md, longBuf, "FILE");
                updateUtf(md, longBuf, path.getFileName().toString());
                updateLong(md, longBuf, attrs.size());
                updateLong(md, longBuf, attrs.lastModifiedTime().toMillis());
            } else if (attrs.isDirectory()) {
                updateUtf(md, longBuf, "DIR");
                updateUtf(md, longBuf, path.toAbsolutePath().normalize().toString());
                hashDirectoryTree(md, longBuf, path.resolve("data"), ".json");
            }
        } catch (IOException ex) {
            updateUtf(md, longBuf, "IOERR:" + path.getFileName());
        }
    }

    public static void hashDirectoryTree(MessageDigest md, Path root, String suffix) {
        hashDirectoryTree(md, new byte[8], root, suffix);
    }

    private static void hashDirectoryTree(MessageDigest md, byte[] longBuf, Path root, String suffix) {
        if (!Files.isDirectory(root)) {
            return;
        }
        try {
            List<FileMeta> files = new ArrayList<>();
            Files.walkFileTree(root, EnumSet.noneOf(FileVisitOption.class), 12, new SimpleFileVisitor<>() {
                @Override
                public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) {
                    if (attrs.isRegularFile() && file.getFileName().toString().endsWith(suffix)) {
                        String relRaw = root.relativize(file).toString();
                        String relNorm = relRaw.indexOf('\\') >= 0 ? relRaw.replace('\\', '/') : relRaw;
                        files.add(new FileMeta(relRaw, relNorm, attrs.size(), attrs.lastModifiedTime().toMillis()));
                    }
                    return FileVisitResult.CONTINUE;
                }
            });
            files.sort(Comparator.comparing(FileMeta::relRaw));
            updateLong(md, longBuf, files.size());
            for (int i = 0, n = files.size(); i < n; i++) {
                FileMeta f = files.get(i);
                updateUtf(md, longBuf, f.relNormalized());
                updateLong(md, longBuf, f.size());
                updateLong(md, longBuf, f.mtime());
            }
        } catch (IOException ignored) {
            updateUtf(md, longBuf, "WALKERR");
        }
    }

    /**
     * Pure-Java helper for computing a deterministic fingerprint over an ordered list of files/dirs.
     */
    public static String computeFilesFingerprint(List<Path> paths) {
        MessageDigest md = sha256();
        byte[] longBuf = new byte[8];
        updateUtf(md, longBuf, "FILES_FP_V1");
        for (Path p : paths) {
            hashPath(md, longBuf, p);
        }
        return toHex16(md.digest());
    }

    public static String hashString(String input) {
        MessageDigest md = sha256();
        updateUtf(md, new byte[8], input);
        return toHex16(md.digest());
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("SHA-256 unavailable", ex);
        }
    }

    private static void updateUtf(MessageDigest md, byte[] longBuf, String s) {
        byte[] bytes = s.getBytes(StandardCharsets.UTF_8);
        updateLong(md, longBuf, bytes.length);
        md.update(bytes);
    }

    private static void updateLong(MessageDigest md, byte[] buf, long v) {
        buf[0] = (byte) (v >>> 56);
        buf[1] = (byte) (v >>> 48);
        buf[2] = (byte) (v >>> 40);
        buf[3] = (byte) (v >>> 32);
        buf[4] = (byte) (v >>> 24);
        buf[5] = (byte) (v >>> 16);
        buf[6] = (byte) (v >>> 8);
        buf[7] = (byte) v;
        md.update(buf, 0, 8);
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
