package com.latexcraft.multiplayer;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.latexcraft.ModConfig;
import com.latexcraft.config.LatexClientConfig;
import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;

/**
 * Dedicated-server side-safety guard scanning BOTH Java source files under
 * {@code src/main/java/com/latexcraft/} (outside {@code client/} subpackages) AND compiled JVM
 * bytecode constant pools under {@code build/classes/java/main/com/latexcraft/}.
 *
 * <p>Guarantees zero accidental imports, method descriptors, or class references to client-only
 * Minecraft, Blaze3D, FBXSkins client, Iris/Oculus, or client-only config hooks from common/server
 * classes.
 */
class DedicatedServerSideSafetyTest {

    private static final Path PROJECT_ROOT = findProjectRoot();
    private static final Path MAIN_JAVA_ROOT = PROJECT_ROOT.resolve(Path.of("src", "main", "java", "com", "latexcraft"));
    private static final Path MAIN_CLASSES_ROOT = PROJECT_ROOT.resolve(Path.of("build", "classes", "java", "main", "com", "latexcraft"));

    private static final List<String> FORBIDDEN_BYTECODE_PREFIXES = List.of(
            "net/minecraft/client/",
            "com/mojang/blaze3d/",
            "dev/fbxskins/client/",
            "net/irisshaders/",
            "net/coderbot/iris/"
    );

    private static final List<Pattern> FORBIDDEN_SOURCE_PATTERNS = List.of(
            Pattern.compile("\\bnet\\.minecraft\\.client\\b"),
            Pattern.compile("\\bMinecraft\\.getInstance\\s*\\("),
            Pattern.compile("\\bcom\\.mojang\\.blaze3d\\b"),
            Pattern.compile("\\bPoseStack\\b"),
            Pattern.compile("\\bdev\\.fbxskins\\.client\\b"),
            Pattern.compile("\\bnet\\.irisshaders\\b"),
            Pattern.compile("\\bnet\\.coderbot\\.iris\\b"),
            Pattern.compile("\\bimport\\s+[^;]*\\.Screen\\s*;")
    );

    private static final List<String> CLIENT_CONFIG_TOKENS = List.of(
            "CLIENT_SPEC",
            "enableFbxWearables",
            "enableGasMaskHudOverlay",
            "enableLatexAmbientSounds",
            "fbxBoneCacheTimeoutMs",
            "com/latexcraft/config/LatexClientConfig"
    );

    /**
     * Common classes explicitly permitted to contain a guarded reference to a client-subpackage
     * entry point (validated individually below).
     */
    private static final Set<String> ALLOWED_CLIENT_BRIDGE_HOLDERS = Set.of(
            "LatexCraft.class",
            "compat/jei/LatexCraftJeiPlugin.class"
    );

    /**
     * Common classes permitted to define or register client config specs (never read by server
     * gameplay logic).
     */
    private static final Set<String> ALLOWED_CLIENT_CONFIG_CLASSES = Set.of(
            "LatexCraft.class",
            "ModConfig.class",
            "ModConfig$Client.class",
            "config/LatexClientConfig.class",
            "config/LatexClientConfig$PieceKey.class",
            "config/LatexClientConfig$PieceTuning.class",
            "config/LatexClientConfig$Values.class"
    );

    @Test
    void commonSourceFilesContainZeroForbiddenClientImportsOrCalls() throws IOException {
        assertTrue(Files.isDirectory(MAIN_JAVA_ROOT), "Missing main Java root: " + MAIN_JAVA_ROOT.toAbsolutePath());

        List<Path> commonJavaFiles;
        try (Stream<Path> walk = Files.walk(MAIN_JAVA_ROOT)) {
            commonJavaFiles = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".java"))
                    .filter(p -> !isClientPackagePath(MAIN_JAVA_ROOT.relativize(p)))
                    .sorted()
                    .toList();
        }

        assertTrue(commonJavaFiles.size() >= 60,
                "Expected full common Java source set (>= 60 files), found: " + commonJavaFiles.size());

        List<String> violations = new ArrayList<>();
        for (Path file : commonJavaFiles) {
            String rel = normalizeRel(MAIN_JAVA_ROOT.relativize(file));
            String strippedCode = stripCommentsAndStrings(Files.readString(file, StandardCharsets.UTF_8));

            for (Pattern forbidden : FORBIDDEN_SOURCE_PATTERNS) {
                if (forbidden.matcher(strippedCode).find()) {
                    violations.add(rel + " matched forbidden client pattern: " + forbidden.pattern());
                }
            }

            // Ensure no common gameplay class invokes client-only config hooks
            boolean isConfigDefOrEntry = rel.equals("ModConfig.java")
                    || rel.equals("config/LatexClientConfig.java")
                    || rel.equals("LatexCraft.java");
            if (!isConfigDefOrEntry) {
                for (String token : List.of(
                        "CLIENT_SPEC",
                        "enableFbxWearables",
                        "enableGasMaskHudOverlay",
                        "enableLatexAmbientSounds",
                        "fbxBoneCacheTimeoutMs",
                        "LatexClientConfig"
                )) {
                    if (strippedCode.contains(token)) {
                        violations.add(rel + " references client-only config hook: " + token);
                    }
                }
            }
        }

        assertEquals(List.of(), violations, "Dedicated-server side-safety source violations:\n" + String.join("\n", violations));
    }

    @Test
    void compiledCommonBytecodeContainsZeroClientClassReferences() throws IOException {
        assertTrue(Files.isDirectory(MAIN_CLASSES_ROOT),
                "Missing compiled main classes root: " + MAIN_CLASSES_ROOT.toAbsolutePath());

        List<Path> commonClassFiles;
        try (Stream<Path> walk = Files.walk(MAIN_CLASSES_ROOT)) {
            commonClassFiles = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".class"))
                    .filter(p -> !isClientPackagePath(MAIN_CLASSES_ROOT.relativize(p)))
                    .sorted()
                    .toList();
        }

        assertTrue(commonClassFiles.size() >= 80,
                "Expected compiled common classes (>= 80), found: " + commonClassFiles.size());

        List<String> clientLeaks = new ArrayList<>();
        List<String> unguardedBridgeLeaks = new ArrayList<>();
        List<String> clientConfigLeaks = new ArrayList<>();

        for (Path classFile : commonClassFiles) {
            String rel = normalizeRel(MAIN_CLASSES_ROOT.relativize(classFile));
            Set<String> cpUtf8 = readConstantPoolUtf8(classFile);

            for (String utf : cpUtf8) {
                for (String prefix : FORBIDDEN_BYTECODE_PREFIXES) {
                    if (utf.contains(prefix)) {
                        clientLeaks.add(rel + " -> " + utf);
                    }
                }

                if ((utf.contains("com/latexcraft/client/") || utf.contains("/client/"))
                        && utf.contains("com/latexcraft/")
                        && !ALLOWED_CLIENT_BRIDGE_HOLDERS.contains(rel)) {
                    unguardedBridgeLeaks.add(rel + " -> " + utf);
                }

                if (!ALLOWED_CLIENT_CONFIG_CLASSES.contains(rel)) {
                    for (String cfgToken : CLIENT_CONFIG_TOKENS) {
                        if (utf.contains(cfgToken)) {
                            clientConfigLeaks.add(rel + " -> " + utf);
                        }
                    }
                }
            }
        }

        assertEquals(List.of(), clientLeaks,
                "Forbidden client bytecode constant-pool refs in common classes:\n" + String.join("\n", clientLeaks));
        assertEquals(List.of(), unguardedBridgeLeaks,
                "Unexpected references to client subpackages from common classes:\n" + String.join("\n", unguardedBridgeLeaks));
        assertEquals(List.of(), clientConfigLeaks,
                "Common/server classes must not reference client-only config hooks:\n" + String.join("\n", clientConfigLeaks));
    }

    @Test
    void modEntryPointGuardsClientSetupWithDistCheckAndSeparateClientConfigFile() throws IOException {
        Path entryFile = MAIN_JAVA_ROOT.resolve("LatexCraft.java");
        String code = stripCommentsAndStrings(Files.readString(entryFile, StandardCharsets.UTF_8));

        assertTrue(code.contains("FMLEnvironment.getDist().isClient()"),
                "LatexCraft entry point must guard client setup behind FMLEnvironment.getDist().isClient()");
        int guardIdx = code.indexOf("FMLEnvironment.getDist().isClient()");
        int clientSetupIdx = code.indexOf("LatexClientSetup.initClient");
        assertTrue(clientSetupIdx > guardIdx,
                "LatexClientSetup.initClient must appear strictly inside the FMLEnvironment.getDist().isClient() guard");

        // Verify LatexClientConfig uses a distinct TOML file so it never collides with ModConfig.CLIENT_SPEC
        assertEquals("latexcraft-fbx-client.toml", LatexClientConfig.CONFIG_FILE_NAME);
        assertFalse(LatexClientConfig.CONFIG_FILE_NAME.equals("latexcraft-client.toml"));

        // Verify ModConfig unloaded server-safe fallbacks never crash on dedicated server / tests
        assertEquals(ModConfig.DEFAULT_TAP_DRIP_INTERVAL_TICKS, ModConfig.tapDripIntervalTicks());
        assertEquals(ModConfig.DEFAULT_VAT_CAPACITY_MB, ModConfig.vatCapacityMb());
        assertEquals(ModConfig.DEFAULT_LEASH_SNAP_DISTANCE, ModConfig.leashSnapDistance(), 1.0e-6);
    }

    @Test
    void commonEventBusSubscribersHaveZeroClientOrOptionalModDependencies() throws IOException {
        List<Path> commonClassFiles;
        try (Stream<Path> walk = Files.walk(MAIN_CLASSES_ROOT)) {
            commonClassFiles = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.toString().endsWith(".class"))
                    .filter(p -> !isClientPackagePath(MAIN_CLASSES_ROOT.relativize(p)))
                    .sorted()
                    .toList();
        }

        List<String> unsafeSubscribers = new ArrayList<>();
        for (Path classFile : commonClassFiles) {
            String rel = normalizeRel(MAIN_CLASSES_ROOT.relativize(classFile));
            Set<String> cpUtf8 = readConstantPoolUtf8(classFile);
            boolean isSubscriber = cpUtf8.contains("Lnet/neoforged/fml/common/EventBusSubscriber;");
            if (!isSubscriber) {
                continue;
            }
            for (String utf : cpUtf8) {
                if (utf.contains("net/minecraft/client/")
                        || utf.contains("com/mojang/blaze3d/")
                        || utf.contains("dev/fbxskins/")
                        || utf.contains("mezz/jei/")
                        || utf.contains("top/theillusivec4/curios/")) {
                    unsafeSubscribers.add(rel + " -> " + utf);
                }
            }
        }

        assertEquals(List.of(), unsafeSubscribers,
                "@EventBusSubscriber classes in common packages must never reference client or optional-mod classes:\n"
                        + String.join("\n", unsafeSubscribers));
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    static Path findProjectRoot() {
        Path cursor = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cursor != null; i++) {
            if (Files.isRegularFile(cursor.resolve("build.gradle"))
                    && Files.isDirectory(cursor.resolve(Path.of("src", "main", "java")))) {
                return cursor;
            }
            cursor = cursor.getParent();
        }
        throw new IllegalStateException(
                "Could not locate LatexCraft project root from working dir: " + Path.of("").toAbsolutePath());
    }

    static boolean isClientPackagePath(Path relativePath) {
        for (Path part : relativePath) {
            if ("client".equals(part.toString())) {
                return true;
            }
        }
        return false;
    }

    static String normalizeRel(Path relativePath) {
        return relativePath.toString().replace('\\', '/');
    }

    /**
     * Pure-Java JVM classfile constant-pool reader extracting all {@code CONSTANT_Utf8} entries
     * directly from {@code 0xCAFEBABE} bytecode without spawning external tools.
     */
    static Set<String> readConstantPoolUtf8(Path classFile) throws IOException {
        Set<String> utf8s = new LinkedHashSet<>();
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(Files.newInputStream(classFile)))) {
            int magic = in.readInt();
            if (magic != 0xCAFEBABE) {
                throw new IOException("Invalid classfile magic in " + classFile + ": 0x" + Integer.toHexString(magic));
            }
            in.readUnsignedShort(); // minor
            in.readUnsignedShort(); // major
            int cpCount = in.readUnsignedShort();

            for (int i = 1; i < cpCount; i++) {
                int tag = in.readUnsignedByte();
                switch (tag) {
                    case 1 -> utf8s.add(in.readUTF()); // CONSTANT_Utf8
                    case 3, 4, 9, 10, 11, 12, 17, 18 -> skipFully(in, 4);
                    case 5, 6 -> { // Long & Double occupy two constant-pool slots
                        skipFully(in, 8);
                        i++;
                    }
                    case 7, 8, 16, 19, 20 -> skipFully(in, 2);
                    case 15 -> skipFully(in, 3); // MethodHandle
                    default -> throw new IOException("Unknown constant-pool tag " + tag + " in " + classFile);
                }
            }
        }
        return utf8s;
    }

    private static void skipFully(DataInputStream in, int bytes) throws IOException {
        int remaining = bytes;
        while (remaining > 0) {
            int skipped = in.skipBytes(remaining);
            if (skipped <= 0) {
                in.readByte();
                remaining--;
            } else {
                remaining -= skipped;
            }
        }
    }

    /**
     * Strips line comments, block/Javadoc comments, and double-quoted string literals so source
     * guards inspect executable Java syntax rather than Javadoc notes mentioning client safety.
     */
    static String stripCommentsAndStrings(String source) {
        StringBuilder out = new StringBuilder(source.length());
        int n = source.length();
        int i = 0;
        while (i < n) {
            char c = source.charAt(i);
            char next = (i + 1 < n) ? source.charAt(i + 1) : '\0';

            if (c == '/' && next == '/') {
                i += 2;
                while (i < n && source.charAt(i) != '\n') {
                    i++;
                }
            } else if (c == '/' && next == '*') {
                i += 2;
                while (i + 1 < n && !(source.charAt(i) == '*' && source.charAt(i + 1) == '/')) {
                    if (source.charAt(i) == '\n') {
                        out.append('\n');
                    }
                    i++;
                }
                i = Math.min(n, i + 2);
            } else if (c == '"') {
                out.append(' ');
                i++;
                while (i < n) {
                    char sc = source.charAt(i);
                    if (sc == '\\') {
                        i += 2;
                        continue;
                    }
                    if (sc == '"') {
                        i++;
                        break;
                    }
                    i++;
                }
            } else if (c == '\'') {
                out.append(' ');
                i++;
                while (i < n) {
                    char sc = source.charAt(i);
                    if (sc == '\\') {
                        i += 2;
                        continue;
                    }
                    if (sc == '\'') {
                        i++;
                        break;
                    }
                    i++;
                }
            } else {
                out.append(c);
                i++;
            }
        }
        return out.toString();
    }
}
