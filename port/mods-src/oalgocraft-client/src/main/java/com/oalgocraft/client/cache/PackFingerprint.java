package com.oalgocraft.client.cache;

import net.minecraft.client.Minecraft;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PathPackResources;
import net.minecraft.server.packs.repository.KnownPack;
import net.minecraft.server.packs.resources.ResourceManager;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.List;
import java.util.Optional;
import java.util.stream.Stream;

/**
 * Computes strict, deterministic SHA-256 fingerprints for active resource packs
 * and game mod/resourcepack directories so disk caches invalidate immediately
 * whenever any pack, JAR, or namespace is added, removed, reordered, or modified.
 */
public final class PackFingerprint {
    public static final String CACHE_DIR_NAME = ".oalgocraft-cache";

    private final byte[] sha256;
    private final String shortHex;

    private PackFingerprint(byte[] sha256) {
        this.sha256 = sha256;
        this.shortHex = HexFormat.of().formatHex(sha256, 0, 8);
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

    public static PackFingerprint forResourceManager(ResourceManager resourceManager) {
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

    private static void appendDirectoryEntries(List<String> out, String tag, Path dir) {
        if (!Files.isDirectory(dir)) {
            return;
        }
        List<Path> entries = new ArrayList<>();
        try (Stream<Path> s = Files.list(dir)) {
            s.forEach(entries::add);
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
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            for (String d : descriptors) {
                byte[] b = d.getBytes(StandardCharsets.UTF_8);
                md.update((byte) (b.length >>> 24));
                md.update((byte) (b.length >>> 16));
                md.update((byte) (b.length >>> 8));
                md.update((byte) b.length);
                md.update(b);
            }
            return new PackFingerprint(md.digest());
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }
}
