package com.oalgocraft.client;

import com.oalgocraft.client.util.PotatoMode;
import com.sun.jna.NativeLibrary;
import com.sun.jna.Platform;
import net.neoforged.fml.ModList;
import net.neoforged.fml.loading.FMLPaths;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.io.InputStream;
import java.net.URL;
import java.net.URLConnection;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.List;

/**
 * Makes Iron's Spells: Incantation's speech engine (Vosk) load under NeoForge.
 *
 * <p>Vosk's {@code LibVosk} unpacks its three MinGW runtime DLLs into a temp folder, points {@code jna.library.path}
 * there and calls {@code Native.register(LibVosk.class, "libvosk")}. JNA then looks for {@code libvosk.dll} in that
 * folder (it is not there) and in its own class path, which under NeoForge cannot see a jar nested inside a mod:
 * "Native library (win32-x86-64/libvosk.dll) not found in resource path", and voice casting stays off.
 *
 * <p>Before Incantation starts, this copies the natives out of Vosk's own jar (read through the game class loader,
 * which can see it) into {@code natives/vosk/<platform>/} in the game folder when missing or size-mismatched,
 * preloads the runtime DLLs on Windows, and registers that folder with JNA as a search path for {@code libvosk} only;
 * Vosk's later change of the global {@code jna.library.path} does not affect it. Does nothing when Incantation is not
 * installed; never throws.
 */
final class VoskNatives {
    private static final Logger LOG = LoggerFactory.getLogger("OalgoCraft/VoskNatives");

    private VoskNatives() {
    }

    static List<String> nativeFileNames(boolean isWindows, boolean isMac) {
        if (isWindows) {
            return List.of("libwinpthread-1.dll", "libgcc_s_seh-1.dll", "libstdc++-6.dll", "libvosk.dll");
        }
        return isMac ? List.of("libvosk.dylib") : List.of("libvosk.so");
    }

    static Path nativesDir(Path gameDir, String resourcePrefix) {
        return gameDir.resolve("natives").resolve("vosk").resolve(resourcePrefix);
    }

    static boolean needsExtract(Path target, long expectedSize) {
        if (expectedSize <= 0L || !Files.isRegularFile(target)) {
            return true;
        }
        try {
            return Files.size(target) != expectedSize;
        } catch (IOException ignored) {
            return true;
        }
    }

    static void prepare() {
        try {
            if (PotatoMode.isEnabled()) {
                LOG.info("Potato Mode active; skipping Vosk native DLL extraction and preloading");
                return;
            }
            if (!ModList.get().isLoaded("voicespells")) return;
            Class<?> vosk;
            try {
                vosk = Class.forName("org.vosk.LibVosk", false, VoskNatives.class.getClassLoader());   // no static init
            } catch (ClassNotFoundException e) {
                return;
            }
            List<String> files = nativeFileNames(Platform.isWindows(), Platform.isMac());
            Path dir = nativesDir(FMLPaths.GAMEDIR.get(), Platform.RESOURCE_PREFIX);
            Files.createDirectories(dir);
            for (String name : files) {
                URL resourceUrl = vosk.getResource("/" + Platform.RESOURCE_PREFIX + "/" + name);
                if (resourceUrl == null) {
                    LOG.warn("Vosk native {} is not in its jar for {}; voice casting may stay off", name, Platform.RESOURCE_PREFIX);
                    return;
                }
                Path target = dir.resolve(name);
                URLConnection conn = resourceUrl.openConnection();
                long expectedSize = conn.getContentLengthLong();
                if (needsExtract(target, expectedSize)) {
                    Path tmp = dir.resolve(name + ".tmp." + ProcessHandle.current().pid() + "." + Thread.currentThread().threadId());
                    try {
                        try (InputStream in = conn.getInputStream()) {
                            Files.copy(in, tmp, StandardCopyOption.REPLACE_EXISTING);
                        }
                        try {
                            Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                        } catch (AtomicMoveNotSupportedException ignored) {
                            Files.move(tmp, target, StandardCopyOption.REPLACE_EXISTING);
                        }
                        tmp = null;
                    } finally {
                        if (tmp != null) {
                            try {
                                Files.deleteIfExists(tmp);
                            } catch (IOException ignored) {}
                        }
                    }
                }
            }
            if (Platform.isWindows()) {
                // load the MinGW runtime first so libvosk.dll's imports resolve from already loaded modules
                for (String name : files.subList(0, 3)) System.load(dir.resolve(name).toAbsolutePath().toString());
            }
            NativeLibrary.addSearchPath("libvosk", dir.toAbsolutePath().toString());
            NativeLibrary.addSearchPath("vosk", dir.toAbsolutePath().toString());
            LOG.info("Vosk natives for {} ready in {}", Platform.RESOURCE_PREFIX, dir);
        } catch (Throwable t) {
            LOG.warn("Could not prepare the Vosk natives; Incantation will report its own error", t);
        }
    }
}
