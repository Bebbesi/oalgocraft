package com.oalgocraft.client.cache;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.zip.CRC32;
import java.util.zip.CheckedInputStream;
import java.util.zip.CheckedOutputStream;

/**
 * Pure-Java persistent binary disk cache for parsed {@code sounds.json} definitions.
 * Keyed by {@link PackFingerprint} in {@code <gameDir>/.oalgocraft-cache/sounds_<fp>.bin}.
 *
 * <p>Safety invariants:
 * <ul>
 *   <li>Kill-switch: {@code -Doalgocraft.cache.sounds=false}</li>
 *   <li>Atomic temp-file write + move</li>
 *   <li>Full 32-byte SHA-256 fingerprint + CRC32 checksum verification</li>
 *   <li>Automatic silent delete + fallback on any corrupt/stale/truncated file</li>
 * </ul>
 */
public final class SoundDefinitionsDiskCache {
    private static final Logger LOGGER = LoggerFactory.getLogger("oalgocraft-cache");
    private static final int MAGIC = 0x4F415344; // "OASD"
    private static final int FORMAT_VERSION = 1;
    private static final int MAX_EVENTS = 500_000;
    private static final int MAX_SOUNDS_PER_EVENT = 4_096;

    private SoundDefinitionsDiskCache() {}

    public static boolean isEnabled() {
        return !"false".equalsIgnoreCase(System.getProperty("oalgocraft.cache.sounds", "true"));
    }

    public static Path cacheFile(Path cacheDir, PackFingerprint fp) {
        return cacheDir.resolve("sounds_" + fp.shortHex() + ".bin");
    }

    public record CachedSound(
            String location,
            float volume,
            float pitch,
            int weight,
            byte typeOrdinal,
            boolean stream,
            boolean preload,
            int attenuationDistance
    ) {}

    public record CachedRegistration(
            String eventLocation,
            boolean replace,
            String subtitleKey,
            List<CachedSound> sounds
    ) {}

    public static List<CachedRegistration> load(Path cacheDir, PackFingerprint fp) {
        Path file = cacheFile(cacheDir, fp);
        if (!Files.isRegularFile(file)) {
            return null;
        }
        long t0 = System.nanoTime();
        try {
            CRC32 crc = new CRC32();
            try (DataInputStream in = new DataInputStream(
                    new CheckedInputStream(new BufferedInputStream(Files.newInputStream(file), 65536), crc))) {
                int magic = in.readInt();
                int version = in.readInt();
                if (magic != MAGIC || version != FORMAT_VERSION) {
                    LanguageDiskCache.deleteQuietly(file);
                    return null;
                }
                byte[] storedFp = new byte[32];
                in.readFully(storedFp);
                if (!Arrays.equals(storedFp, fp.sha256())) {
                    LanguageDiskCache.deleteQuietly(file);
                    return null;
                }
                int count = in.readInt();
                if (count < 0 || count > MAX_EVENTS) {
                    LanguageDiskCache.deleteQuietly(file);
                    return null;
                }
                List<CachedRegistration> list = new ArrayList<>(count);
                byte[][] scratchRef = { new byte[256] };
                for (int i = 0; i < count; i++) {
                    String eventLoc = LanguageDiskCache.readString(in, scratchRef);
                    boolean replace = in.readBoolean();
                    boolean hasSub = in.readBoolean();
                    String subtitle = hasSub ? LanguageDiskCache.readString(in, scratchRef) : null;
                    int sc = in.readInt();
                    if (sc < 0 || sc > MAX_SOUNDS_PER_EVENT) {
                        throw new EOFException("Invalid sound count: " + sc);
                    }
                    List<CachedSound> sounds = new ArrayList<>(sc);
                    for (int j = 0; j < sc; j++) {
                        String loc = LanguageDiskCache.readString(in, scratchRef);
                        float vol = in.readFloat();
                        float pit = in.readFloat();
                        int weight = in.readInt();
                        byte typeOrd = in.readByte();
                        boolean stream = in.readBoolean();
                        boolean preload = in.readBoolean();
                        int atten = in.readInt();
                        sounds.add(new CachedSound(loc, vol, pit, weight, typeOrd, stream, preload, atten));
                    }
                    list.add(new CachedRegistration(eventLoc, replace, subtitle, sounds));
                }
                int expectedCrc = (int) crc.getValue();
                int storedCrc = in.readInt();
                if (storedCrc != expectedCrc || in.read() != -1) {
                    LanguageDiskCache.deleteQuietly(file);
                    return null;
                }
                long ms = (System.nanoTime() - t0) / 1_000_000L;
                LOGGER.info("[oalgocraft-cache] SoundDefinitionsDiskCache: HIT events={} in {}ms", list.size(), ms);
                return list;
            }
        } catch (IOException | RuntimeException e) {
            LanguageDiskCache.deleteQuietly(file);
            return null;
        }
    }

    public static void save(Path cacheDir, PackFingerprint fp, List<CachedRegistration> entries) {
        if (entries == null || entries.isEmpty()) {
            return;
        }
        long t0 = System.nanoTime();
        Path target = cacheFile(cacheDir, fp);
        Path tmp = null;
        try {
            Files.createDirectories(cacheDir);
            tmp = cacheDir.resolve(target.getFileName().toString() + ".tmp." + ProcessHandle.current().pid() + "." + Thread.currentThread().threadId());
            CRC32 crc = new CRC32();
            try (BufferedOutputStream bos = new BufferedOutputStream(Files.newOutputStream(tmp), 65536)) {
                CheckedOutputStream cos = new CheckedOutputStream(bos, crc);
                DataOutputStream out = new DataOutputStream(cos);
                out.writeInt(MAGIC);
                out.writeInt(FORMAT_VERSION);
                out.write(fp.sha256());
                out.writeInt(entries.size());
                for (CachedRegistration r : entries) {
                    LanguageDiskCache.writeString(out, r.eventLocation());
                    out.writeBoolean(r.replace());
                    if (r.subtitleKey() != null) {
                        out.writeBoolean(true);
                        LanguageDiskCache.writeString(out, r.subtitleKey());
                    } else {
                        out.writeBoolean(false);
                    }
                    List<CachedSound> sounds = r.sounds();
                    out.writeInt(sounds.size());
                    for (CachedSound s : sounds) {
                        LanguageDiskCache.writeString(out, s.location());
                        out.writeFloat(s.volume());
                        out.writeFloat(s.pitch());
                        out.writeInt(s.weight());
                        out.writeByte(s.typeOrdinal());
                        out.writeBoolean(s.stream());
                        out.writeBoolean(s.preload());
                        out.writeInt(s.attenuationDistance());
                    }
                }
                out.flush();
                int checksum = (int) crc.getValue();
                bos.write((checksum >>> 24) & 0xFF);
                bos.write((checksum >>> 16) & 0xFF);
                bos.write((checksum >>> 8) & 0xFF);
                bos.write(checksum & 0xFF);
                bos.flush();
            }
            LanguageDiskCache.moveAtomically(tmp, target);
            tmp = null;
            LanguageDiskCache.pruneStale(cacheDir, "sounds_", target.getFileName().toString());
            long ms = (System.nanoTime() - t0) / 1_000_000L;
            LOGGER.info("[oalgocraft-cache] SoundDefinitionsDiskCache: MISS -> cached events={} in {}ms", entries.size(), ms);
        } catch (IOException | RuntimeException e) {
            if (tmp != null) {
                LanguageDiskCache.deleteQuietly(tmp);
            }
        }
    }
}
