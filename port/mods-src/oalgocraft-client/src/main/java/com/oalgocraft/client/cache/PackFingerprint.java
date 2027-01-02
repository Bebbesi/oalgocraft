package com.oalgocraft.client.cache;

import net.minecraft.client.Minecraft;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.FilePackResources;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PackType;
import net.minecraft.server.packs.PathPackResources;
import net.minecraft.server.packs.VanillaPackResources;
import net.minecraft.server.packs.repository.KnownPack;
import net.minecraft.server.packs.resources.IoSupplier;
import net.minecraft.server.packs.resources.ResourceManager;
import net.neoforged.neoforge.resource.JarContentsPackResources;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.WeakHashMap;
import java.util.function.Supplier;
import java.util.stream.Stream;
import net.minecraft.server.packs.resources.MultiPackResourceManager;

/**
 * Computes strict, deterministic SHA-256 fingerprints for active resource packs.
 *
 * <p>{@link #forSounds(ResourceManager)} is strictly domain-scoped to {@code assets/<ns>/sounds.json}
 * files in exact pack priority order: packs with zero {@code sounds.json} files contribute nothing,
 * so updating unrelated mods, editing {@code lang/} files, or regenerating non-sound dynamic packs
 * never invalidates {@link SoundDefinitionsDiskCache}.
 */
public final class PackFingerprint {
    public static final String CACHE_DIR_NAME = ".oalgocraft-cache";
    private static final HexFormat HEX = HexFormat.of();

    private static final Map<ResourceManager, FingerprintSlot> FULL_CACHE = new WeakHashMap<>();
    private static final Map<ResourceManager, FingerprintSlot> SOUNDS_CACHE = new WeakHashMap<>();

    private static final class FingerprintSlot {
        volatile PackFingerprint value;

        PackFingerprint getOrCompute(Supplier<PackFingerprint> computer) {
            PackFingerprint cached = this.value;
            if (cached != null) {
                return cached;
            }
            synchronized (this) {
                cached = this.value;
                if (cached == null) {
                    cached = computer.get();
                    this.value = cached;
                }
                return cached;
            }
        }
    }

    private final byte[] sha256;
    private final String shortHex;

    private PackFingerprint(byte[] sha256) {
        this.sha256 = sha256;
        this.shortHex = HEX.formatHex(sha256, 0, 8);
    }

    public byte[] sha256() {
        return sha256.clone();
    }

    public String shortHex() {
        return shortHex;
    }

    public static Path resolveCacheDir() {
        Minecraft mc = Minecraft.getInstance();
        Path gameDir = (mc != null && mc.gameDirectory != null)
                ? mc.gameDirectory.toPath()
                : Path.of(".");
        return gameDir.resolve(CACHE_DIR_NAME);
    }

    /**
     * Computes a domain-scoped SHA-256 fingerprint covering ONLY packs and raw bytes of
     * {@code assets/<ns>/sounds.json} in exact active pack priority order.
     *
     * <p>Packs containing zero {@code sounds.json} files are skipped completely, making
     * {@link SoundDefinitionsDiskCache} immune to unrelated mod updates, localization edits,
     * file {@code mtime} churn, and non-sound dynamic resource packs, while immediately
     * invalidating on any 1-byte {@code sounds.json} edit or priority reorder.
     */
    public static PackFingerprint forSounds(ResourceManager resourceManager) {
        if (resourceManager == null) {
            return computeFromDescriptors(List.of("SOUNDS_FP_V1"));
        }
        return getCachedOrCompute(SOUNDS_CACHE, resourceManager, () -> {
            try (Stream<PackResources> packs = resourceManager.listPacks()) {
                return forSounds(packs);
            }
        });
    }

    static PackFingerprint forSounds(Stream<PackResources> packs) {
        List<String> descriptors = new ArrayList<>(256);
        descriptors.add("SOUNDS_FP_V1");
        MessageDigest fileMd = sha256Digest();
        byte[] buf = new byte[8192];
        packs.forEach(pack -> appendSoundsContent(descriptors, pack, fileMd, buf));
        return computeFromDescriptors(descriptors);
    }

    private static void appendSoundsContent(
            List<String> out, PackResources pack, MessageDigest fileMd, byte[] buf) {
        if (pack == null) {
            return;
        }
        Set<String> rawNamespaces = pack.getNamespaces(PackType.CLIENT_RESOURCES);
        if (rawNamespaces == null || rawNamespaces.isEmpty()) {
            return;
        }
        Set<String> namespaces = rawNamespaces.size() == 1 ? rawNamespaces : new TreeSet<>(rawNamespaces);
        for (String namespace : namespaces) {
            if (namespace == null || namespace.isEmpty()) {
                continue;
            }
            Identifier soundsId = Identifier.fromNamespaceAndPath(namespace, "sounds.json");
            IoSupplier<InputStream> supplier = pack.getResource(PackType.CLIENT_RESOURCES, soundsId);
            if (supplier == null) {
                continue;
            }
            try (InputStream in = supplier.get()) {
                if (in == null) {
                    continue;
                }
                fileMd.reset();
                long totalBytes = 0L;
                int read;
                while ((read = in.read(buf)) >= 0) {
                    if (read > 0) {
                        fileMd.update(buf, 0, read);
                        totalBytes += read;
                    }
                }
                out.add("S|" + namespace + "|" + totalBytes + "|" + HEX.formatHex(fileMd.digest()));
            } catch (IOException | RuntimeException e) {
                out.add("S|" + namespace + "|unreadable|" + safePackId(pack));
            }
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

    public static PackFingerprint forResourceManager(ResourceManager resourceManager) {
        if (resourceManager == null) {
            return computeFromDescriptors(List.of());
        }
        // ReloadableResourceManager.createReload builds a fresh MultiPackResourceManager on every reload,
        // so single-flight caching per ResourceManager identity safely reuses one fingerprint across threads.
        if (resourceManager instanceof MultiPackResourceManager) {
            return getCachedOrCompute(FULL_CACHE, resourceManager, () -> computeFullResourceManager(resourceManager));
        }
        return computeFullResourceManager(resourceManager);
    }

    private static PackFingerprint getCachedOrCompute(
            Map<ResourceManager, FingerprintSlot> cache,
            ResourceManager resourceManager,
            Supplier<PackFingerprint> computer) {
        FingerprintSlot slot;
        synchronized (cache) {
            slot = cache.get(resourceManager);
            if (slot == null) {
                slot = new FingerprintSlot();
                cache.put(resourceManager, slot);
            }
        }
        return slot.getOrCompute(computer);
    }

    private static PackFingerprint computeFullResourceManager(ResourceManager resourceManager) {
        List<String> descriptors = new ArrayList<>();

        // 1. Active pack stack in exact priority order
        try (Stream<PackResources> packs = resourceManager.listPacks()) {
            packs.forEach(pack -> {
                StringBuilder sb = new StringBuilder(96);
                sb.append("P|").append(pack.packId());
                Optional<KnownPack> known = pack.knownPackInfo();
                if (known.isPresent()) {
                    KnownPack kp = known.get();
                    sb.append("|K=").append(kp.namespace()).append(':').append(kp.id()).append(':').append(kp.version());
                }
                if (pack instanceof PathPackResources) {
                    sb.append("|pathpack");
                }
                descriptors.add(sb.toString());
                if (!isCoveredByFileMetadata(pack)) {
                    appendContent(descriptors, pack);
                }
            });
        }

        // 2. Sorted namespaces
        List<String> namespaces = new ArrayList<>(resourceManager.getNamespaces());
        Collections.sort(namespaces);
        for (String ns : namespaces) {
            descriptors.add("N|" + ns);
        }

        // 3. On-disk mods/ and resourcepacks/ file metadata (name, size, mtime)
        Minecraft mc = Minecraft.getInstance();
        if (mc != null && mc.gameDirectory != null) {
            Path gameDir = mc.gameDirectory.toPath();
            appendDirectoryEntries(descriptors, "M", gameDir.resolve("mods"));
            appendDirectoryEntries(descriptors, "R", gameDir.resolve("resourcepacks"));
        }

        return computeFromDescriptors(descriptors);
    }

    /**
     * Zips and mod jars change together with the size or time of a file in {@code mods/} or {@code resourcepacks/}, and
     * the vanilla pack changes with the version of the game.
     */
    private static boolean isCoveredByFileMetadata(PackResources pack) {
        return pack instanceof FilePackResources
                || pack instanceof JarContentsPackResources
                || pack instanceof VanillaPackResources;
    }

    /**
     * Adds the hash of every language file and {@code sounds.json} of a pack. Without it the caches keep old texts when
     * only a folder such as {@code kubejs/assets} changes, or a pack that a mod or a script generates in memory.
     */
    static void appendContent(List<String> out, PackResources pack) {
        Map<String, IoSupplier<InputStream>> files = new TreeMap<>();
        for (String namespace : pack.getNamespaces(PackType.CLIENT_RESOURCES)) {
            pack.listResources(PackType.CLIENT_RESOURCES, namespace, "lang", (id, file) -> files.put(id.toString(), file));
            Identifier sounds = Identifier.fromNamespaceAndPath(namespace, "sounds.json");
            IoSupplier<InputStream> file = pack.getResource(PackType.CLIENT_RESOURCES, sounds);
            if (file != null) {
                files.put(sounds.toString(), file);
            }
        }
        MessageDigest md = sha256Digest();
        byte[] buf = new byte[8192];
        for (Map.Entry<String, IoSupplier<InputStream>> entry : files.entrySet()) {
            String name = entry.getKey();
            try (InputStream in = entry.getValue().get()) {
                md.reset();
                int read;
                while ((read = in.read(buf)) >= 0) {
                    if (read > 0) {
                        md.update(buf, 0, read);
                    }
                }
                out.add("C|" + name + "|" + HEX.formatHex(md.digest()));
            } catch (IOException e) {
                out.add("C|" + name + "|unreadable");
            }
        }
    }

    private static void appendDirectoryEntries(List<String> out, String tag, Path dir) {
        if (!Files.isDirectory(dir)) {
            return;
        }
        List<Path> entries = new ArrayList<>();
        try (DirectoryStream<Path> s = Files.newDirectoryStream(dir)) {
            for (Path p : s) {
                entries.add(p);
            }
        } catch (IOException ignored) {
            return;
        }
        entries.sort(Comparator.comparing(p -> p.getFileName().toString()));
        for (Path p : entries) {
            try {
                String name = p.getFileName().toString();
                if (Files.isRegularFile(p)) {
                    long size = Files.size(p);
                    long mtime = Files.getLastModifiedTime(p).toMillis();
                    out.add(tag + "|F|" + name + "|" + size + "|" + mtime);
                } else if (Files.isDirectory(p)) {
                    long mtime = Files.getLastModifiedTime(p).toMillis();
                    out.add(tag + "|D|" + name + "|" + mtime);
                }
            } catch (IOException ignored) {
                // Skip transient unreadable entries
            }
        }
    }

    public static PackFingerprint computeFromDescriptors(List<String> descriptors) {
        MessageDigest md = sha256Digest();
        for (String d : descriptors) {
            byte[] b = d.getBytes(StandardCharsets.UTF_8);
            md.update((byte) (b.length >>> 24));
            md.update((byte) (b.length >>> 16));
            md.update((byte) (b.length >>> 8));
            md.update((byte) b.length);
            md.update(b);
        }
        return new PackFingerprint(md.digest());
    }

    private static MessageDigest sha256Digest() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }
}
