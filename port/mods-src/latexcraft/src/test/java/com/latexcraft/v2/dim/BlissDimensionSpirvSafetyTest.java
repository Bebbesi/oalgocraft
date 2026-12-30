package com.latexcraft.v2.dim;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.OptionalDouble;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;

/**
 * Read-only GLSL / Vulkan SPIR-V safety audit suite for {@code shaders/world0_Latex_Dimension/}.
 *
 * <p>Uses a lightweight GLSL lexer, recursive-descent expression/statement parser, preprocessor
 * constant loader, call-graph reachability tracker, and interval-arithmetic abstract interpreter
 * with branch/ternary/early-exit refinement to verify across EVERY {@code .vsh}/{@code .fsh}/
 * {@code .glsl}/{@code .csh} file under {@code shaders/world0_Latex_Dimension/}:
 * <ol>
 *   <li>ZERO unguarded {@code pow(x, y)} where {@code x} could be negative (catching the exact
 *       Vulkan SPIR-V {@code Pow(x < 0, y)} NaN/UB defect fixed in v1.0.57) or where {@code x}
 *       could be {@code 0} with {@code y <= 0}.</li>
 *   <li>ZERO unguarded {@code sqrt(x)} with potentially negative {@code x}, ZERO unguarded
 *       {@code inversesqrt(x)} with {@code x <= 0} (zero/negative divisor -> {@code +Inf}/{@code NaN}),
 *       and ZERO unguarded {@code log(x)}/{@code log2(x)} with {@code x <= 0}.</li>
 *   <li>Valid direct and transitive {@code #include} resolution with zero missing targets, zero
 *       path traversal escapes, zero include cycles, balanced preprocessor/delimiter pairs, strict
 *       UTF-8 validity, and zero UTF-8/UTF-16 BOMs.</li>
 * </ol>
 */
class BlissDimensionSpirvSafetyTest {

    private static final Set<String> SHADER_EXTENSIONS = Set.of(".vsh", ".fsh", ".glsl", ".csh");

    private static final Pattern INCLUDE_PATTERN =
            Pattern.compile("^\\s*#\\s*include\\s+\"([^\"]+)\"");
    private static final Pattern DEFINE_FLAG_PATTERN =
            Pattern.compile("^\\s*#\\s*define\\s+([A-Za-z_][A-Za-z0-9_]*)(?:\\s+(.*))?$");
    private static final Pattern PREPROC_IF =
            Pattern.compile("^\\s*#\\s*(if|ifdef|ifndef)\\b");
    private static final Pattern PREPROC_ENDIF =
            Pattern.compile("^\\s*#\\s*endif\\b");

    private static final Set<String> UNORM_SAMPLERS = Set.of(
            "noisetex", "shadowcolor0", "shadowcolor1", "shadowtex0", "shadowtex1", "shadow",
            "specular", "normals", "texture", "tex", "gtexture",
            "depthtex0", "depthtex1", "depthtex2", "dhDepthTex", "dhDepthTex1",
            "colortex8"
    );

    private static final Set<String> NON_NEG_SAMPLERS = Set.of(
            "colortex0", "colortex1", "colortex2", "colortex3", "colortex4", "colortex5",
            "colortex6", "colortex7", "colortex9", "colortex10", "colortex11", "colortex12",
            "colortex13", "colortex14", "colortex15", "depth"
    );

    private static final Set<String> UNIT_HASH_FUNCTIONS = Set.of(
            "hash11", "hash12", "hash13", "hash21", "hash22",
            "R2_dither", "R2_samples", "blueNoise", "simpleRand22",
            "bayer2", "bayer4", "bayer8", "bayer16", "bayer32", "bayer64",
            "interleaved_gradientNoise"
    );

    private static final Set<String> GLSL_QUALIFIERS = Set.of(
            "const", "uniform", "in", "out", "inout", "varying", "attribute",
            "flat", "smooth", "noperspective", "centroid", "invariant", "patch", "sample",
            "highp", "mediump", "lowp", "precision",
            "readonly", "writeonly", "coherent", "restrict", "volatile", "buffer", "shared"
    );

    private static final Set<String> GLSL_TYPE_PREFIXES = Set.of(
            "void", "bool", "int", "uint", "float", "double",
            "vec2", "vec3", "vec4", "ivec2", "ivec3", "ivec4",
            "uvec2", "uvec3", "uvec4", "bvec2", "bvec3", "bvec4",
            "dvec2", "dvec3", "dvec4",
            "mat2", "mat3", "mat4", "mat2x2", "mat2x3", "mat2x4",
            "mat3x2", "mat3x3", "mat3x4", "mat4x2", "mat4x3", "mat4x4",
            "sampler1D", "sampler2D", "sampler3D", "samplerCube",
            "sampler2DShadow", "sampler2DArray", "samplerBuffer",
            "isampler2D", "usampler2D", "image2D", "uimage2D", "iimage2D",
            "atomic_uint"
    );

    private static final Set<String> VECTOR_CONSTRUCTORS = Set.of(
            "vec2", "vec3", "vec4", "ivec2", "ivec3", "ivec4",
            "uvec2", "uvec3", "uvec4", "dvec2", "dvec3", "dvec4"
    );

    // =========================================================================
    // Live Shader Pack Audits (shaders/world0_Latex_Dimension/)
    // =========================================================================

    @Test
    void allDimensionShaderFilesHaveZeroBomStrictUtf8AndBalancedStructure() throws IOException {
        Path shadersDir = findShadersDir();
        Path dimDir = shadersDir.resolve("world0_Latex_Dimension");
        assertTrue(Files.isDirectory(dimDir), "Missing shaders/world0_Latex_Dimension directory");

        List<Path> shaderFiles = listDimensionShaderFiles(dimDir);
        assertTrue(
                shaderFiles.size() >= 90,
                "Expected >= 90 shader files in world0_Latex_Dimension, found " + shaderFiles.size()
        );

        List<String> violations = new ArrayList<>();
        for (Path file : shaderFiles) {
            String rel = dimDir.relativize(file).toString().replace('\\', '/');
            byte[] raw = Files.readAllBytes(file);
            if (hasUtf8Bom(raw)) {
                violations.add(rel + ": contains UTF-8 BOM (0xEF 0xBB 0xBF)");
            }
            if (hasUtf16Bom(raw)) {
                violations.add(rel + ": contains UTF-16 BOM");
            }
            String text;
            try {
                text = decodeStrictUtf8(raw);
            } catch (CharacterCodingException e) {
                violations.add(rel + ": invalid UTF-8 byte sequence (" + e.getMessage() + ")");
                continue;
            }

            String stripped = stripCommentsPreservingLines(text);
            int ifDepth = 0;
            String[] lines = stripped.split("\n", -1);
            for (int i = 0; i < lines.length; i++) {
                String trimmed = lines[i].trim();
                if (PREPROC_IF.matcher(trimmed).find()) {
                    ifDepth++;
                } else if (PREPROC_ENDIF.matcher(trimmed).find()) {
                    ifDepth--;
                    if (ifDepth < 0) {
                        violations.add(rel + ":" + (i + 1) + ": unmatched #endif (depth < 0)");
                    }
                }
            }
            if (ifDepth != 0) {
                violations.add(rel + ": unbalanced #if/#endif (final depth=" + ifDepth + ")");
            }

            checkBalancedPair(rel, stripped, '{', '}', violations);
            checkBalancedPair(rel, stripped, '(', ')', violations);
            checkBalancedPair(rel, stripped, '[', ']', violations);
        }

        assertTrue(
                violations.isEmpty(),
                "Encoding/structural violations in world0_Latex_Dimension:\n  - " + String.join("\n  - ", violations)
        );
    }

    @Test
    void allShaderIncludesResolveDirectlyAndTransitivelyWithZeroCyclesAndZeroBoms() throws IOException {
        Path shadersDir = findShadersDir();
        Path dimDir = shadersDir.resolve("world0_Latex_Dimension");
        List<Path> shaderFiles = listDimensionShaderFiles(dimDir);

        IncludeGraphResult graph = auditIncludeGraph(shadersDir, shaderFiles);
        assertTrue(
                graph.directIncludeCount >= 150,
                "Expected >= 150 direct #include directives across world0_Latex_Dimension, got "
                        + graph.directIncludeCount
        );
        assertTrue(
                graph.visitedFiles.size() >= shaderFiles.size(),
                "Transitive include graph unexpectedly small: " + graph.visitedFiles.size()
        );
        assertTrue(
                graph.violations.isEmpty(),
                "Shader #include violations in world0_Latex_Dimension:\n  - "
                        + String.join("\n  - ", graph.violations)
        );
    }

    @Test
    void allDimensionShadersHaveZeroUnguardedPowNegativeBaseOrNonPositiveExponentUb() throws IOException {
        Path shadersDir = findShadersDir();
        Path dimDir = shadersDir.resolve("world0_Latex_Dimension");
        List<Path> shaderFiles = listDimensionShaderFiles(dimDir);

        List<String> violations = new ArrayList<>();
        int totalPowChecked = 0;

        for (Path file : shaderFiles) {
            String rel = dimDir.relativize(file).toString().replace('\\', '/');
            AnalysisReport report = analyzeShaderFile(shadersDir, file, rel);
            totalPowChecked += report.powCallCount;
            for (Finding f : report.findings) {
                if ("pow".equals(f.funcName)) {
                    violations.add(f.format());
                }
            }
        }

        assertTrue(
                totalPowChecked >= 15,
                "Sanity check failed: expected >= 15 pow() calls audited across world0_Latex_Dimension, saw "
                        + totalPowChecked
        );
        assertTrue(
                violations.isEmpty(),
                "Vulkan SPIR-V pow() safety violations detected:\n  - " + String.join("\n  - ", violations)
        );
    }

    @Test
    void allDimensionShadersHaveZeroUnguardedSqrtNegativeInversesqrtZeroOrLogNonPositive() throws IOException {
        Path shadersDir = findShadersDir();
        Path dimDir = shadersDir.resolve("world0_Latex_Dimension");
        List<Path> shaderFiles = listDimensionShaderFiles(dimDir);

        List<String> violations = new ArrayList<>();
        int totalSqrtChecked = 0;
        int totalInvSqrtChecked = 0;
        int totalLogChecked = 0;

        for (Path file : shaderFiles) {
            String rel = dimDir.relativize(file).toString().replace('\\', '/');
            AnalysisReport report = analyzeShaderFile(shadersDir, file, rel);
            totalSqrtChecked += report.sqrtCallCount;
            totalInvSqrtChecked += report.inversesqrtCallCount;
            totalLogChecked += report.logCallCount;
            for (Finding f : report.findings) {
                if ("sqrt".equals(f.funcName)
                        || "inversesqrt".equals(f.funcName)
                        || "log".equals(f.funcName)
                        || "log2".equals(f.funcName)) {
                    violations.add(f.format());
                }
            }
        }

        assertTrue(
                totalSqrtChecked >= 20,
                "Expected >= 20 sqrt() calls audited, saw " + totalSqrtChecked
        );
        assertTrue(
                totalInvSqrtChecked >= 7,
                "Expected >= 7 inversesqrt() calls audited, saw " + totalInvSqrtChecked
        );
        assertTrue(
                totalLogChecked >= 8,
                "Expected >= 8 log/log2() calls audited, saw " + totalLogChecked
        );
        assertTrue(
                violations.isEmpty(),
                "Vulkan SPIR-V sqrt/inversesqrt/log safety violations detected:\n  - "
                        + String.join("\n  - ", violations)
        );
    }

    // =========================================================================
    // Analyzer Self-Verification Tests (Zero False Negatives & Zero False Positives)
    // =========================================================================

    @Test
    void analyzerCatchesSyntheticVulkanSpirvNaNAndDomainViolations() throws IOException {
        // 1. Negative literal base in pow()
        assertFindsViolation("pow", "void main() { float a = pow(-0.25, 2.0); }");

        // 2. Classic v1.0.57 Vulkan SPIR-V NaN bug: unguarded subtraction in pow() base
        assertFindsViolation("pow", "in float x; void main() { float a = pow(x - 0.5, 2.2); }");
        assertFindsViolation("pow", "uniform sampler2D noisetex; in vec2 uv; void main() { float n = texture2D(noisetex, uv).r; float a = pow(n - 0.25, 3.0); }");

        // 3. Unguarded cross-dot product or trig function as pow() base (range [-1, 1])
        assertFindsViolation("pow", "in vec3 n; in vec3 l; void main() { float s = pow(dot(n, l), 8.0); }");
        assertFindsViolation("pow", "uniform float t; void main() { float s = pow(sin(t), 3.0); }");

        // 4. Zero-allowing base with non-positive exponent (Vulkan SPIR-V Pow(0, <=0) UB)
        assertFindsViolation("pow", "in float x; void main() { float a = pow(max(x, 0.0), -1.0); }");
        assertFindsViolation("pow", "in float x; void main() { float a = pow(max(x, 0.0), 0.0); }");

        // 5. Unguarded pow() even inside an uncalled helper when base subtracts positive constant
        assertFindsViolation("pow", "float deadHelper(float x) { return pow(x - 0.5, 2.0); } void main() {}");

        // 6. Unguarded sqrt(negative / subtraction / cross-dot)
        assertFindsViolation("sqrt", "void main() { float r = sqrt(-1.0); }");
        assertFindsViolation("sqrt", "in float a; in float b; void main() { float r = sqrt(a - b); }");
        assertFindsViolation("sqrt", "in vec3 n; in vec3 v; void main() { float r = sqrt(dot(n, v)); }");

        // 7. Unguarded inversesqrt(0 / negative / self-dot without eps / max(..., 0.0) / abs(x))
        assertFindsViolation("inversesqrt", "void main() { float r = inversesqrt(0.0); }");
        assertFindsViolation("inversesqrt", "void main() { float r = inversesqrt(-0.5); }");
        assertFindsViolation("inversesqrt", "in vec3 v; void main() { vec3 u = v * inversesqrt(dot(v, v)); }");
        assertFindsViolation("inversesqrt", "in float x; void main() { float r = inversesqrt(max(x, 0.0)); }");
        assertFindsViolation("inversesqrt", "in float c; void main() { float r = inversesqrt(abs(c)); }");

        // 8. Unguarded log(<= 0) and log2(<= 0)
        assertFindsViolation("log", "void main() { float r = log(0.0); }");
        assertFindsViolation("log", "in float x; void main() { float r = log(max(x, 0.0)); }");
        assertFindsViolation("log2", "in float x; void main() { float r = log2(x); }");

        // 8b. 2-hop interprocedural propagation of unguarded dot(n, l) into pow()
        assertFindsViolation(
                "pow",
                "in vec3 n; in vec3 l; "
                        + "float leafPow(float x) { return pow(x, 2.0); } "
                        + "float midPass(float v) { return leafPow(v); } "
                        + "void main() { float r = midPass(dot(n, l)); }"
        );

        // 9. UTF-8 BOM detector
        assertTrue(hasUtf8Bom(new byte[]{(byte) 0xEF, (byte) 0xBB, (byte) 0xBF, '/', '/'}));
        assertFalse(hasUtf8Bom("// clean utf-8\n".getBytes(StandardCharsets.UTF_8)));

        // 10. Broken #include & cycle detection in an isolated temporary shader tree
        Path tmpRoot = Files.createTempDirectory("bliss-spirv-include-test");
        try {
            Path sub = tmpRoot.resolve("world0_Latex_Dimension");
            Files.createDirectories(sub);
            Path missingInc = sub.resolve("broken.fsh");
            Files.writeString(missingInc, "#version 430\n#include \"/lib/missing_file.glsl\"\nvoid main(){}\n", StandardCharsets.UTF_8);
            IncludeGraphResult brokenRes = auditIncludeGraph(tmpRoot, List.of(missingInc));
            assertFalse(brokenRes.violations.isEmpty(), "Expected missing #include to be flagged");

            Path cycA = sub.resolve("cyc_a.glsl");
            Path cycB = sub.resolve("cyc_b.glsl");
            Files.writeString(cycA, "#include \"cyc_b.glsl\"\n", StandardCharsets.UTF_8);
            Files.writeString(cycB, "#include \"cyc_a.glsl\"\n", StandardCharsets.UTF_8);
            IncludeGraphResult cycRes = auditIncludeGraph(tmpRoot, List.of(cycA, cycB));
            assertTrue(
                    cycRes.violations.stream().anyMatch(v -> v.contains("cycle")),
                    "Expected circular #include cycle to be flagged, got: " + cycRes.violations
            );
        } finally {
            deleteRecursively(tmpRoot);
        }
    }

    @Test
    void analyzerAcceptsProperlyGuardedGlslPatternsWithoutFalsePositives() {
        String safeGlsl = """
                #version 430 compatibility
                #define FALLOFF 2.0
                uniform float far;
                uniform sampler2D noisetex;
                in vec3 normal;
                in vec3 viewDir;
                in vec2 uv;
                in float rawVal;

                float phaseHelper(float clampedDot) {
                    float curve = 1.0 - clampedDot;
                    return exp2(sqrt(curve) * -25.0);
                }

                float midPhaseRelay(float clampedDot) {
                    return phaseHelper(clampedDot);
                }

                float computeCavernGlow(float altitude) {
                    return smoothstep(56.0, 18.0, altitude);
                }

                bool coneTest(float b, float a, float c) {
                    float det = b * b - 4.0 * a * c;
                    if (det < 0.0) return false;
                    float root = sqrt(det);
                    return root >= 0.0;
                }

                void main() {
                    float p1 = pow(max(rawVal - 0.5, 0.0), 2.2);
                    float p2 = pow(max(rawVal, 1e-6), -1.0);
                    float p3 = pow(clamp(dot(normal, viewDir), 0.0, 1.0), 4.0);
                    float p4 = pow(abs(sin(rawVal)), 3.0);
                    float p5 = pow(smoothstep(0.0, 1.0, rawVal), FALLOFF);

                    float d = length(viewDir);
                    float u = max(1.0 - d / far, 0.0);
                    float p6 = pow(1.0 - pow(1.0 - u, 2.0), 2.5);

                    float s1 = sqrt(max(1.0 - dot(normal.xy, normal.xy), 0.0));
                    float d2 = dot(viewDir, viewDir);
                    float s2 = sqrt(d2);

                    float disc = rawVal * rawVal - 1.0;
                    bool hit = disc > 0.0;
                    float s3 = hit ? (rawVal - sqrt(disc)) : 1e6;

                    vec3 unit1 = d2 > 1e-10 ? viewDir * inversesqrt(d2) : vec3(0.0, 1.0, 0.0);
                    vec3 unit2 = viewDir * inversesqrt(max(dot(viewDir, viewDir), 1e-8));
                    vec3 unit3 = viewDir * inversesqrt(dot(viewDir, viewDir) + 1e-6);
                    if (d2 > 1e-6) {
                        vec3 unit4 = viewDir * inversesqrt(d2);
                    }

                    float l1 = log(max(rawVal, 1e-6));
                    float l2 = log2(clamp(rawVal, 1e-5, 100.0) + 1.0);
                    float ph = midPhaseRelay(clamp(dot(normal, viewDir), 0.0, 1.0));
                    float cavernPow = pow(computeCavernGlow(rawVal), 1.5);
                    bool hitCone = coneTest(1.0, 2.0, rawVal);
                }
                """;

        AnalysisReport report = analyzeSnippet("safe_synthetic.fsh", safeGlsl, Map.of(), Set.of());
        assertEquals(8, report.powCallCount, "Expected 8 pow() calls in synthetic safe shader");
        assertEquals(5, report.sqrtCallCount, "Expected 5 sqrt() calls in synthetic safe shader");
        assertEquals(4, report.inversesqrtCallCount, "Expected 4 inversesqrt() calls in synthetic safe shader");
        assertEquals(2, report.logCallCount, "Expected 2 log/log2() calls in synthetic safe shader");
        assertTrue(
                report.findings.isEmpty(),
                "False positives on properly guarded GLSL:\n  - "
                        + report.findings.stream().map(Finding::format).reduce((a, b) -> a + "\n  - " + b).orElse("")
        );
    }

    private static void assertFindsViolation(String expectedFunc, String snippet) {
        AnalysisReport report = analyzeSnippet("synthetic_bad.fsh", snippet, Map.of(), Set.of());
        boolean matched = report.findings.stream().anyMatch(f -> expectedFunc.equals(f.funcName));
        assertTrue(
                matched,
                "Expected analyzer to flag " + expectedFunc + "() violation in snippet:\n" + snippet
                        + "\nActual findings: " + report.findings
        );
    }

    // =========================================================================
    // File Discovery, Encoding & Include Graph Helpers
    // =========================================================================

    private static Path findShadersDir() {
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 6 && cur != null; i++) {
            Path candidate = cur.resolve("shaders");
            if (Files.isRegularFile(candidate.resolve("block.properties"))) {
                return candidate;
            }
            cur = cur.getParent();
        }
        fail("Could not locate repo shaders/ directory from " + Path.of("").toAbsolutePath());
        return Path.of("shaders");
    }

    private static List<Path> listDimensionShaderFiles(Path dimDir) throws IOException {
        try (Stream<Path> walk = Files.walk(dimDir)) {
            return walk.filter(Files::isRegularFile)
                    .filter(p -> SHADER_EXTENSIONS.contains(extensionOf(p)))
                    .sorted(Comparator.comparing(p -> dimDir.relativize(p).toString().replace('\\', '/')))
                    .toList();
        }
    }

    private static String extensionOf(Path p) {
        String name = p.getFileName().toString();
        int dot = name.lastIndexOf('.');
        return dot >= 0 ? name.substring(dot).toLowerCase() : "";
    }

    private static boolean hasUtf8Bom(byte[] bytes) {
        return bytes.length >= 3
                && (bytes[0] & 0xFF) == 0xEF
                && (bytes[1] & 0xFF) == 0xBB
                && (bytes[2] & 0xFF) == 0xBF;
    }

    private static boolean hasUtf16Bom(byte[] bytes) {
        return bytes.length >= 2
                && (((bytes[0] & 0xFF) == 0xFE && (bytes[1] & 0xFF) == 0xFF)
                || ((bytes[0] & 0xFF) == 0xFF && (bytes[1] & 0xFF) == 0xFE));
    }

    private static String decodeStrictUtf8(byte[] bytes) throws CharacterCodingException {
        return StandardCharsets.UTF_8.newDecoder()
                .onMalformedInput(CodingErrorAction.REPORT)
                .onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(bytes))
                .toString();
    }

    private static void checkBalancedPair(String rel, String stripped, char open, char close, List<String> violations) {
        int depth = 0;
        int line = 1;
        for (int i = 0; i < stripped.length(); i++) {
            char c = stripped.charAt(i);
            if (c == '\n') {
                line++;
            } else if (c == open) {
                depth++;
            } else if (c == close) {
                depth--;
                if (depth < 0) {
                    violations.add(rel + ":" + line + ": unmatched '" + close + "'");
                    return;
                }
            }
        }
        if (depth != 0) {
            violations.add(rel + ": unbalanced '" + open + "'/'" + close + "' (remaining depth=" + depth + ")");
        }
    }

    private static Path resolveInclude(Path shadersDir, Path currentFile, String includePath) {
        if (includePath.startsWith("/")) {
            return shadersDir.resolve(includePath.substring(1)).normalize();
        }
        return currentFile.getParent().resolve(includePath).normalize();
    }

    private record IncludeGraphResult(int directIncludeCount, Set<Path> visitedFiles, List<String> violations) {}

    private static IncludeGraphResult auditIncludeGraph(Path shadersDir, List<Path> roots) throws IOException {
        Path normRoot = shadersDir.toAbsolutePath().normalize();
        Set<Path> visited = new LinkedHashSet<>();
        List<String> violations = new ArrayList<>();
        int[] directCount = {0};

        for (Path root : roots) {
            walkIncludes(normRoot, root.toAbsolutePath().normalize(), true, new ArrayDeque<>(), visited, violations, directCount);
        }
        return new IncludeGraphResult(directCount[0], visited, violations);
    }

    private static void walkIncludes(
            Path shadersRoot,
            Path currentFile,
            boolean isDirectRoot,
            Deque<Path> stack,
            Set<Path> visited,
            List<String> violations,
            int[] directCount
    ) throws IOException {
        if (stack.contains(currentFile)) {
            violations.add("Circular #include cycle detected involving " + shadersRoot.relativize(currentFile));
            return;
        }
        if (visited.contains(currentFile)) {
            return;
        }
        visited.add(currentFile);

        byte[] raw = Files.readAllBytes(currentFile);
        String rel = currentFile.startsWith(shadersRoot)
                ? shadersRoot.relativize(currentFile).toString().replace('\\', '/')
                : currentFile.getFileName().toString();
        if ((isDirectRoot || rel.startsWith("world0_Latex_Dimension/")) && hasUtf8Bom(raw)) {
            violations.add(rel + ": included dimension shader contains UTF-8 BOM");
        }

        String text = new String(raw, StandardCharsets.UTF_8);
        String stripped = stripCommentsPreservingLines(text);
        stack.push(currentFile);
        String[] lines = stripped.split("\n", -1);
        for (int i = 0; i < lines.length; i++) {
            Matcher m = INCLUDE_PATTERN.matcher(lines[i]);
            if (!m.find()) {
                continue;
            }
            if (isDirectRoot) {
                directCount[0]++;
            }
            String inc = m.group(1);
            Path target = resolveInclude(shadersRoot, currentFile, inc).toAbsolutePath().normalize();
            if (!target.startsWith(shadersRoot)) {
                violations.add(rel + ":" + (i + 1) + ": #include escapes shaders/ root: \"" + inc + "\"");
                continue;
            }
            if (!Files.isRegularFile(target)) {
                violations.add(rel + ":" + (i + 1) + ": missing #include target \"" + inc + "\"");
                continue;
            }
            walkIncludes(shadersRoot, target, false, stack, visited, violations, directCount);
        }
        stack.pop();
    }

    private static void deleteRecursively(Path dir) throws IOException {
        if (!Files.exists(dir)) {
            return;
        }
        try (Stream<Path> s = Files.walk(dir)) {
            for (Path p : s.sorted(Comparator.reverseOrder()).toList()) {
                Files.deleteIfExists(p);
            }
        }
    }

    // =========================================================================
    // Preprocessor Constants Collector (Direct + Transitive #include Headers)
    // =========================================================================

    private static void collectPreprocessorDefines(
            Path shadersRoot,
            Path currentFile,
            Set<Path> visited,
            Map<String, Double> numericDefines,
            Set<String> definedFlags
    ) throws IOException {
        Path norm = currentFile.toAbsolutePath().normalize();
        if (!visited.add(norm) || !Files.isRegularFile(norm)) {
            return;
        }
        String text = Files.readString(norm, StandardCharsets.UTF_8);
        String stripped = stripCommentsPreservingLines(text);
        for (String line : stripped.split("\n", -1)) {
            Matcher inc = INCLUDE_PATTERN.matcher(line);
            if (inc.find()) {
                Path target = resolveInclude(shadersRoot, norm, inc.group(1));
                if (target.toAbsolutePath().normalize().startsWith(shadersRoot.toAbsolutePath().normalize())
                        && Files.isRegularFile(target)) {
                    collectPreprocessorDefines(shadersRoot, target, visited, numericDefines, definedFlags);
                }
                continue;
            }
            parseDefineLine(line, numericDefines, definedFlags);
        }
    }

    private static void parseDefineLine(String line, Map<String, Double> numericDefines, Set<String> definedFlags) {
        Matcher m = DEFINE_FLAG_PATTERN.matcher(line);
        if (!m.find()) {
            return;
        }
        String name = m.group(1);
        definedFlags.add(name);
        String rest = m.group(2);
        if (rest == null) {
            return;
        }
        String val = rest.trim();
        if (val.isEmpty()) {
            return;
        }
        // Strip outer parentheses around simple numeric macros like (#define FOO (1.5))
        while (val.startsWith("(") && val.endsWith(")")) {
            val = val.substring(1, val.length() - 1).trim();
        }
        OptionalDouble parsed = tryParseGlslNumber(val);
        if (parsed.isPresent()) {
            numericDefines.put(name, parsed.getAsDouble());
        }
    }

    private static OptionalDouble tryParseGlslNumber(String s) {
        if (s.isEmpty()) {
            return OptionalDouble.empty();
        }
        String cleaned = s;
        if (cleaned.endsWith("f") || cleaned.endsWith("F") || cleaned.endsWith("u") || cleaned.endsWith("U")) {
            cleaned = cleaned.substring(0, cleaned.length() - 1);
        }
        if (cleaned.isEmpty()) {
            return OptionalDouble.empty();
        }
        try {
            if (cleaned.startsWith("0x") || cleaned.startsWith("0X")) {
                return OptionalDouble.of(Long.parseLong(cleaned.substring(2), 16));
            }
            double v = Double.parseDouble(cleaned);
            return Double.isFinite(v) ? OptionalDouble.of(v) : OptionalDouble.empty();
        } catch (NumberFormatException ignored) {
            return OptionalDouble.empty();
        }
    }

    // =========================================================================
    // Comment Stripping & GLSL Lexer
    // =========================================================================

    private static String stripCommentsPreservingLines(String text) {
        StringBuilder out = new StringBuilder(text.length());
        int i = 0;
        int n = text.length();
        boolean inLine = false;
        boolean inBlock = false;
        while (i < n) {
            char c = text.charAt(i);
            if (inLine) {
                if (c == '\n') {
                    inLine = false;
                    out.append('\n');
                } else if (c != '\r') {
                    out.append(' ');
                }
                i++;
            } else if (inBlock) {
                if (c == '*' && i + 1 < n && text.charAt(i + 1) == '/') {
                    inBlock = false;
                    out.append("  ");
                    i += 2;
                } else if (c == '\n') {
                    out.append('\n');
                    i++;
                } else {
                    if (c != '\r') {
                        out.append(' ');
                    }
                    i++;
                }
            } else {
                if (c == '/' && i + 1 < n && text.charAt(i + 1) == '/') {
                    inLine = true;
                    out.append("  ");
                    i += 2;
                } else if (c == '/' && i + 1 < n && text.charAt(i + 1) == '*') {
                    inBlock = true;
                    out.append("  ");
                    i += 2;
                } else if (c != '\r') {
                    out.append(c);
                    i++;
                } else {
                    i++;
                }
            }
        }
        return out.toString();
    }

    private enum TokKind {
        IDENT, NUMBER, PUNCT, PREPROC_IF, PREPROC_ELSE, PREPROC_ENDIF, EOF
    }

    private record Token(TokKind kind, String text, int line) {}

    private static List<Token> tokenizeGlsl(
            String stripped,
            Map<String, Double> numericDefines,
            Set<String> definedFlags
    ) {
        List<Token> tokens = new ArrayList<>();
        String[] lines = stripped.split("\n", -1);
        boolean inContinuation = false;

        for (int lineIdx = 0; lineIdx < lines.length; lineIdx++) {
            int lineNo = lineIdx + 1;
            String line = lines[lineIdx];
            String trimmed = line.trim();

            if (inContinuation) {
                inContinuation = trimmed.endsWith("\\");
                continue;
            }
            if (trimmed.startsWith("#")) {
                inContinuation = trimmed.endsWith("\\");
                parseDefineLine(trimmed, numericDefines, definedFlags);
                if (PREPROC_IF.matcher(trimmed).find()) {
                    tokens.add(new Token(TokKind.PREPROC_IF, trimmed, lineNo));
                } else if (trimmed.matches("^#\\s*(else|elif)\\b.*")) {
                    tokens.add(new Token(TokKind.PREPROC_ELSE, trimmed, lineNo));
                } else if (PREPROC_ENDIF.matcher(trimmed).find()) {
                    tokens.add(new Token(TokKind.PREPROC_ENDIF, trimmed, lineNo));
                }
                continue;
            }

            int i = 0;
            int n = line.length();
            while (i < n) {
                char c = line.charAt(i);
                if (Character.isWhitespace(c)) {
                    i++;
                    continue;
                }
                if (Character.isLetter(c) || c == '_') {
                    int start = i;
                    while (i < n && (Character.isLetterOrDigit(line.charAt(i)) || line.charAt(i) == '_')) {
                        i++;
                    }
                    tokens.add(new Token(TokKind.IDENT, line.substring(start, i), lineNo));
                    continue;
                }
                if (Character.isDigit(c) || (c == '.' && i + 1 < n && Character.isDigit(line.charAt(i + 1)))) {
                    int start = i;
                    if (c == '0' && i + 1 < n && (line.charAt(i + 1) == 'x' || line.charAt(i + 1) == 'X')) {
                        i += 2;
                        while (i < n && isHexDigit(line.charAt(i))) {
                            i++;
                        }
                    } else {
                        while (i < n && Character.isDigit(line.charAt(i))) {
                            i++;
                        }
                        if (i < n && line.charAt(i) == '.') {
                            i++;
                            while (i < n && Character.isDigit(line.charAt(i))) {
                                i++;
                            }
                        }
                        if (i < n && (line.charAt(i) == 'e' || line.charAt(i) == 'E')) {
                            int expPos = i + 1;
                            if (expPos < n && (line.charAt(expPos) == '+' || line.charAt(expPos) == '-')) {
                                expPos++;
                            }
                            if (expPos < n && Character.isDigit(line.charAt(expPos))) {
                                i = expPos;
                                while (i < n && Character.isDigit(line.charAt(i))) {
                                    i++;
                                }
                            }
                        }
                    }
                    if (i < n && (line.charAt(i) == 'f' || line.charAt(i) == 'F'
                            || line.charAt(i) == 'u' || line.charAt(i) == 'U')) {
                        i++;
                    }
                    tokens.add(new Token(TokKind.NUMBER, line.substring(start, i), lineNo));
                    continue;
                }
                // Multi-character operators
                if (i + 2 < n) {
                    String three = line.substring(i, i + 3);
                    if (three.equals("<<=") || three.equals(">>=")) {
                        tokens.add(new Token(TokKind.PUNCT, three, lineNo));
                        i += 3;
                        continue;
                    }
                }
                if (i + 1 < n) {
                    String two = line.substring(i, i + 2);
                    if (two.equals("<=") || two.equals(">=") || two.equals("==") || two.equals("!=")
                            || two.equals("&&") || two.equals("||") || two.equals("++") || two.equals("--")
                            || two.equals("+=") || two.equals("-=") || two.equals("*=") || two.equals("/=")
                            || two.equals("%=") || two.equals("&=") || two.equals("|=") || two.equals("^=")
                            || two.equals("<<") || two.equals(">>")) {
                        tokens.add(new Token(TokKind.PUNCT, two, lineNo));
                        i += 2;
                        continue;
                    }
                }
                tokens.add(new Token(TokKind.PUNCT, String.valueOf(c), lineNo));
                i++;
            }
        }
        tokens.add(new Token(TokKind.EOF, "", lines.length));
        return tokens;
    }

    private static boolean isHexDigit(char c) {
        return (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
    }

    // =========================================================================
    // GLSL AST Nodes
    // =========================================================================

    private sealed interface Expr permits NumLit, BoolLit, VarRef, FieldRef, IndexRef, UnaryExpr, BinaryExpr,
            TernaryExpr, CallExpr, AssignExpr {
        int line();
        String canonical();
    }

    private record NumLit(double value, String raw, int line) implements Expr {
        @Override public String canonical() { return raw; }
    }

    private record BoolLit(boolean value, int line) implements Expr {
        @Override public String canonical() { return Boolean.toString(value); }
    }

    private record VarRef(String name, int line) implements Expr {
        @Override public String canonical() { return name; }
    }

    private record FieldRef(Expr base, String field, int line) implements Expr {
        @Override public String canonical() { return base.canonical() + "." + field; }
    }

    private record IndexRef(Expr base, Expr index, int line) implements Expr {
        @Override public String canonical() { return base.canonical() + "[" + index.canonical() + "]"; }
    }

    private record UnaryExpr(String op, Expr operand, int line) implements Expr {
        @Override public String canonical() { return "(" + op + operand.canonical() + ")"; }
    }

    private record BinaryExpr(String op, Expr left, Expr right, int line) implements Expr {
        @Override public String canonical() { return "(" + left.canonical() + " " + op + " " + right.canonical() + ")"; }
    }

    private record TernaryExpr(Expr cond, Expr thenExpr, Expr elseExpr, int line) implements Expr {
        @Override public String canonical() {
            return "(" + cond.canonical() + " ? " + thenExpr.canonical() + " : " + elseExpr.canonical() + ")";
        }
    }

    private record CallExpr(String name, List<Expr> args, int line) implements Expr {
        @Override public String canonical() {
            StringBuilder sb = new StringBuilder(name).append('(');
            for (int i = 0; i < args.size(); i++) {
                if (i > 0) sb.append(", ");
                sb.append(args.get(i).canonical());
            }
            return sb.append(')').toString();
        }
    }

    private record AssignExpr(Expr target, String op, Expr value, int line) implements Expr {
        @Override public String canonical() { return target.canonical() + " " + op + " " + value.canonical(); }
    }

    private sealed interface Stmt permits BlockStmt, DeclStmt, ExprStmt, IfStmt, LoopStmt, ReturnStmt,
            JumpStmt, PreprocBranchStmt {}

    private record BlockStmt(List<Stmt> stmts) implements Stmt {}
    private record DeclItem(String name, Expr init) {}
    private record DeclStmt(String type, List<DeclItem> items, int line) implements Stmt {}
    private record ExprStmt(Expr expr) implements Stmt {}
    private record IfStmt(Expr cond, Stmt thenBranch, Stmt elseBranch) implements Stmt {}
    private record LoopStmt(Stmt init, Expr cond, Expr update, Stmt body) implements Stmt {}
    private record ReturnStmt(Expr value) implements Stmt {}
    private record JumpStmt(String keyword) implements Stmt {}
    private record PreprocBranchStmt(String directive, List<Stmt> thenStmts, List<Stmt> elseStmts) implements Stmt {}

    private record Param(String type, String name) {}
    private record FuncDef(String returnType, String name, List<Param> params, BlockStmt body, int line) {}

    // =========================================================================
    // Recursive-Descent GLSL Parser
    // =========================================================================

    private static final class GlslParser {
        private final List<Token> tokens;
        private final Set<String> userTypes = new HashSet<>();
        private int pos = 0;

        GlslParser(List<Token> tokens) {
            this.tokens = tokens;
        }

        List<FuncDef> parseTopLevel(Map<String, Expr> globalInitializers) {
            List<FuncDef> functions = new ArrayList<>();
            while (!isEof()) {
                if (peek().kind == TokKind.PREPROC_IF
                        || peek().kind == TokKind.PREPROC_ELSE
                        || peek().kind == TokKind.PREPROC_ENDIF) {
                    advance();
                    continue;
                }
                if (matchPunct(";")) {
                    continue;
                }
                if (peekIdent("struct")) {
                    skipStructDef();
                    continue;
                }
                if (peekIdent("layout")) {
                    skipLayoutQualifier();
                }
                while (peek().kind == TokKind.IDENT && GLSL_QUALIFIERS.contains(peek().text)) {
                    advance();
                }
                if (peek().kind == TokKind.IDENT && isTypeToken(peek().text)) {
                    String type = advance().text;
                    // Optional array suffix on type (e.g. float[4])
                    skipOptionalArrayBrackets();
                    if (peek().kind == TokKind.IDENT) {
                        int nameLine = peek().line;
                        String name = advance().text;
                        if (matchPunct("(")) {
                            List<Param> params = parseParamList();
                            if (peekPunct("{")) {
                                BlockStmt body = parseBlock();
                                functions.add(new FuncDef(type, name, params, body, nameLine));
                            } else {
                                // Forward prototype declaration
                                skipToSemicolon();
                            }
                            continue;
                        }
                        // Global variable / uniform / const declaration
                        skipOptionalArrayBrackets();
                        if (matchPunct("=")) {
                            Expr init = parseExpr();
                            globalInitializers.put(name, init);
                        }
                        while (matchPunct(",")) {
                            if (peek().kind == TokKind.IDENT) {
                                String extra = advance().text;
                                skipOptionalArrayBrackets();
                                if (matchPunct("=")) {
                                    globalInitializers.put(extra, parseExpr());
                                }
                            } else {
                                break;
                            }
                        }
                        matchPunct(";");
                        continue;
                    }
                }
                advance();
            }
            return functions;
        }

        private void skipStructDef() {
            advance(); // 'struct'
            if (peek().kind == TokKind.IDENT) {
                userTypes.add(advance().text);
            }
            if (matchPunct("{")) {
                int depth = 1;
                while (!isEof() && depth > 0) {
                    if (matchPunct("{")) depth++;
                    else if (matchPunct("}")) depth--;
                    else advance();
                }
            }
            skipToSemicolon();
        }

        private void skipLayoutQualifier() {
            advance(); // 'layout'
            if (matchPunct("(")) {
                int depth = 1;
                while (!isEof() && depth > 0) {
                    if (matchPunct("(")) depth++;
                    else if (matchPunct(")")) depth--;
                    else advance();
                }
            }
        }

        private List<Param> parseParamList() {
            List<Param> params = new ArrayList<>();
            if (matchPunct(")")) {
                return params;
            }
            while (!isEof() && !peekPunct(")")) {
                skipPreprocTokens();
                while (peek().kind == TokKind.IDENT && GLSL_QUALIFIERS.contains(peek().text)) {
                    advance();
                }
                if (peekIdent("void") && pos + 1 < tokens.size() && ")".equals(tokens.get(pos + 1).text)) {
                    advance();
                    break;
                }
                String type = peek().kind == TokKind.IDENT ? advance().text : "float";
                skipOptionalArrayBrackets();
                String name = "";
                if (peek().kind == TokKind.IDENT) {
                    name = advance().text;
                    skipOptionalArrayBrackets();
                }
                if (!name.isEmpty()) {
                    params.add(new Param(type, name));
                }
                if (!matchPunct(",")) {
                    break;
                }
            }
            matchPunct(")");
            return params;
        }

        private BlockStmt parseBlock() {
            matchPunct("{");
            List<Stmt> stmts = parseStmtListUntil("}", false);
            matchPunct("}");
            return new BlockStmt(stmts);
        }

        private List<Stmt> parseStmtListUntil(String stopPunct, boolean stopOnPreprocBranch) {
            List<Stmt> list = new ArrayList<>();
            while (!isEof()) {
                if (stopPunct != null && peekPunct(stopPunct)) {
                    break;
                }
                if (stopOnPreprocBranch && (peek().kind == TokKind.PREPROC_ELSE || peek().kind == TokKind.PREPROC_ENDIF)) {
                    break;
                }
                if (peek().kind == TokKind.PREPROC_IF) {
                    list.add(parsePreprocBranch());
                    continue;
                }
                if (peek().kind == TokKind.PREPROC_ELSE || peek().kind == TokKind.PREPROC_ENDIF) {
                    advance();
                    continue;
                }
                Stmt s = parseStmt();
                if (s != null) {
                    list.add(s);
                }
            }
            return list;
        }

        private PreprocBranchStmt parsePreprocBranch() {
            String directive = advance().text;
            List<Stmt> thenStmts = parseStmtListUntil("}", true);
            List<Stmt> elseStmts = new ArrayList<>();
            while (peek().kind == TokKind.PREPROC_ELSE) {
                advance();
                elseStmts.addAll(parseStmtListUntil("}", true));
            }
            if (peek().kind == TokKind.PREPROC_ENDIF) {
                advance();
            }
            return new PreprocBranchStmt(directive, thenStmts, elseStmts);
        }

        private Stmt parseStmt() {
            skipPreprocTokens();
            if (isEof()) {
                return null;
            }
            if (matchPunct(";")) {
                return null;
            }
            if (peekPunct("{")) {
                return parseBlock();
            }
            if (peekIdent("if")) {
                return parseIf();
            }
            if (peekIdent("for")) {
                return parseFor();
            }
            if (peekIdent("while")) {
                advance();
                Expr cond = parseParenExpr();
                Stmt body = parseStmt();
                return new LoopStmt(null, cond, null, body);
            }
            if (peekIdent("do")) {
                advance();
                Stmt body = parseStmt();
                if (peekIdent("while")) {
                    advance();
                    Expr cond = parseParenExpr();
                    matchPunct(";");
                    return new LoopStmt(null, cond, null, body);
                }
                return body;
            }
            if (peekIdent("switch")) {
                advance();
                Expr cond = parseParenExpr();
                Stmt body = parseBlock();
                return new LoopStmt(null, cond, null, body);
            }
            if (peekIdent("case")) {
                advance();
                parseExpr();
                matchPunct(":");
                return null;
            }
            if (peekIdent("default")) {
                advance();
                matchPunct(":");
                return null;
            }
            if (peekIdent("return")) {
                advance();
                Expr val = peekPunct(";") ? null : parseExpr();
                matchPunct(";");
                return new ReturnStmt(val);
            }
            if (peekIdent("break") || peekIdent("continue") || peekIdent("discard")) {
                String kw = advance().text;
                matchPunct(";");
                return new JumpStmt(kw);
            }
            if (looksLikeLocalDecl()) {
                return parseLocalDecl(true);
            }
            int before = pos;
            Expr e = parseExpr();
            matchPunct(";");
            if (pos == before) {
                advance(); // Always guarantee forward progress on unrecognized syntax
                return null;
            }
            return e != null ? new ExprStmt(e) : null;
        }

        private Stmt parseIf() {
            advance(); // 'if'
            Expr cond = parseParenExpr();
            Stmt thenBranch = parseStmt();
            Stmt elseBranch = null;
            skipPreprocTokens();
            if (peekIdent("else")) {
                advance();
                elseBranch = parseStmt();
            }
            return new IfStmt(cond, thenBranch, elseBranch);
        }

        private Stmt parseFor() {
            advance(); // 'for'
            matchPunct("(");
            Stmt init = null;
            if (!peekPunct(";")) {
                if (looksLikeLocalDecl()) {
                    init = parseLocalDecl(false);
                } else {
                    init = new ExprStmt(parseExpr());
                }
            }
            matchPunct(";");
            Expr cond = peekPunct(";") ? null : parseExpr();
            matchPunct(";");
            Expr update = peekPunct(")") ? null : parseExpr();
            matchPunct(")");
            Stmt body = parseStmt();
            return new LoopStmt(init, cond, update, body);
        }

        private Expr parseParenExpr() {
            matchPunct("(");
            Expr e = parseExpr();
            matchPunct(")");
            return e;
        }

        private boolean looksLikeLocalDecl() {
            int k = pos;
            while (k < tokens.size() && tokens.get(k).kind == TokKind.IDENT
                    && GLSL_QUALIFIERS.contains(tokens.get(k).text)) {
                k++;
            }
            if (k >= tokens.size() || tokens.get(k).kind != TokKind.IDENT || !isTypeToken(tokens.get(k).text)) {
                return false;
            }
            k++;
            // Skip optional array suffix on type (e.g. vec2[8])
            if (k < tokens.size() && "[".equals(tokens.get(k).text)) {
                int depth = 1;
                k++;
                while (k < tokens.size() && depth > 0) {
                    if ("[".equals(tokens.get(k).text)) depth++;
                    else if ("]".equals(tokens.get(k).text)) depth--;
                    k++;
                }
            }
            // Must be followed by an identifier name (not '(' which would be a type constructor expression!)
            return k < tokens.size() && tokens.get(k).kind == TokKind.IDENT;
        }

        private DeclStmt parseLocalDecl(boolean consumeSemicolon) {
            int line = peek().line;
            while (peek().kind == TokKind.IDENT && GLSL_QUALIFIERS.contains(peek().text)) {
                advance();
            }
            String type = advance().text;
            skipOptionalArrayBrackets();
            List<DeclItem> items = new ArrayList<>();
            while (!isEof()) {
                if (peek().kind != TokKind.IDENT) {
                    break;
                }
                String name = advance().text;
                skipOptionalArrayBrackets();
                Expr init = null;
                if (matchPunct("=")) {
                    init = parseAssignment();
                }
                items.add(new DeclItem(name, init));
                if (!matchPunct(",")) {
                    break;
                }
            }
            if (consumeSemicolon) {
                matchPunct(";");
            }
            return new DeclStmt(type, items, line);
        }

        private void skipOptionalArrayBrackets() {
            while (peekPunct("[")) {
                advance();
                int depth = 1;
                while (!isEof() && depth > 0) {
                    if (matchPunct("[")) depth++;
                    else if (matchPunct("]")) depth--;
                    else advance();
                }
            }
        }

        private void skipToSemicolon() {
            while (!isEof() && !peekPunct(";")) {
                advance();
            }
            matchPunct(";");
        }

        private Expr parseExpr() {
            Expr left = parseAssignment();
            while (matchPunct(",")) {
                Expr right = parseAssignment();
                left = new BinaryExpr(",", left, right, left != null ? left.line() : peek().line);
            }
            return left;
        }

        private Expr parseAssignment() {
            Expr left = parseTernary();
            if (peek().kind == TokKind.PUNCT && isAssignOp(peek().text)) {
                Token op = advance();
                Expr right = parseAssignment();
                return new AssignExpr(left, op.text, right, op.line);
            }
            return left;
        }

        private Expr parseTernary() {
            Expr cond = parseLogicalOr();
            if (matchPunct("?")) {
                int line = cond != null ? cond.line() : peek().line;
                Expr thenExpr = parseExpr();
                matchPunct(":");
                Expr elseExpr = parseTernary();
                return new TernaryExpr(cond, thenExpr, elseExpr, line);
            }
            return cond;
        }

        private Expr parseLogicalOr() {
            Expr left = parseLogicalAnd();
            while (peekPunct("||")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseLogicalAnd(), op.line);
            }
            return left;
        }

        private Expr parseLogicalAnd() {
            Expr left = parseBitOr();
            while (peekPunct("&&")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseBitOr(), op.line);
            }
            return left;
        }

        private Expr parseBitOr() {
            Expr left = parseBitXor();
            while (peekPunct("|")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseBitXor(), op.line);
            }
            return left;
        }

        private Expr parseBitXor() {
            Expr left = parseBitAnd();
            while (peekPunct("^")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseBitAnd(), op.line);
            }
            return left;
        }

        private Expr parseBitAnd() {
            Expr left = parseEquality();
            while (peekPunct("&")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseEquality(), op.line);
            }
            return left;
        }

        private Expr parseEquality() {
            Expr left = parseRelational();
            while (peekPunct("==") || peekPunct("!=")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseRelational(), op.line);
            }
            return left;
        }

        private Expr parseRelational() {
            Expr left = parseShift();
            while (peekPunct("<") || peekPunct("<=") || peekPunct(">") || peekPunct(">=")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseShift(), op.line);
            }
            return left;
        }

        private Expr parseShift() {
            Expr left = parseAdditive();
            while (peekPunct("<<") || peekPunct(">>")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseAdditive(), op.line);
            }
            return left;
        }

        private Expr parseAdditive() {
            Expr left = parseMultiplicative();
            while (peekPunct("+") || peekPunct("-")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseMultiplicative(), op.line);
            }
            return left;
        }

        private Expr parseMultiplicative() {
            Expr left = parseUnary();
            while (peekPunct("*") || peekPunct("/") || peekPunct("%")) {
                Token op = advance();
                left = new BinaryExpr(op.text, left, parseUnary(), op.line);
            }
            return left;
        }

        private Expr parseUnary() {
            skipPreprocTokens();
            if (peekPunct("+") || peekPunct("-") || peekPunct("!") || peekPunct("~")
                    || peekPunct("++") || peekPunct("--")) {
                Token op = advance();
                return new UnaryExpr(op.text, parseUnary(), op.line);
            }
            return parsePostfix();
        }

        private Expr parsePostfix() {
            Expr expr = parsePrimary();
            while (!isEof()) {
                if (matchPunct(".")) {
                    if (peek().kind == TokKind.IDENT) {
                        Token f = advance();
                        expr = new FieldRef(expr, f.text, f.line);
                    }
                } else if (matchPunct("[")) {
                    int line = peek().line;
                    Expr idx = peekPunct("]") ? null : parseExpr();
                    matchPunct("]");
                    // Handle GLSL array constructor like ivec2[](...) or vec2[8](...)
                    if (expr instanceof VarRef vr && peekPunct("(")) {
                        List<Expr> args = parseCallArgs();
                        expr = new CallExpr(vr.name, args, vr.line);
                    } else {
                        expr = new IndexRef(expr, idx, line);
                    }
                } else if (peekPunct("++") || peekPunct("--")) {
                    Token op = advance();
                    expr = new UnaryExpr(op.text + "_post", expr, op.line);
                } else {
                    break;
                }
            }
            return expr;
        }

        private Expr parsePrimary() {
            skipPreprocTokens();
            Token t = peek();
            if (t.kind == TokKind.NUMBER) {
                advance();
                double v = tryParseGlslNumber(t.text).orElse(Double.NaN);
                return new NumLit(v, t.text, t.line);
            }
            if (t.kind == TokKind.IDENT) {
                advance();
                if ("true".equals(t.text)) {
                    return new BoolLit(true, t.line);
                }
                if ("false".equals(t.text)) {
                    return new BoolLit(false, t.line);
                }
                if (peekPunct("(")) {
                    List<Expr> args = parseCallArgs();
                    return new CallExpr(t.text, args, t.line);
                }
                return new VarRef(t.text, t.line);
            }
            if (matchPunct("(")) {
                Expr inner = parseExpr();
                matchPunct(")");
                return inner;
            }
            return new VarRef("__unknown__", t.line);
        }

        private List<Expr> parseCallArgs() {
            matchPunct("(");
            List<Expr> args = new ArrayList<>();
            skipPreprocTokens();
            if (matchPunct(")")) {
                return args;
            }
            while (!isEof() && !peekPunct(")")) {
                args.add(parseAssignment());
                skipPreprocTokens();
                if (!matchPunct(",")) {
                    break;
                }
            }
            matchPunct(")");
            return args;
        }

        private void skipPreprocTokens() {
            while (!isEof() && (peek().kind == TokKind.PREPROC_IF
                    || peek().kind == TokKind.PREPROC_ELSE
                    || peek().kind == TokKind.PREPROC_ENDIF)) {
                advance();
            }
        }

        private boolean isTypeToken(String s) {
            return GLSL_TYPE_PREFIXES.contains(s) || userTypes.contains(s);
        }

        private static boolean isAssignOp(String op) {
            return switch (op) {
                case "=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=" -> true;
                default -> false;
            };
        }

        private Token peek() {
            return pos < tokens.size() ? tokens.get(pos) : tokens.get(tokens.size() - 1);
        }

        private Token advance() {
            return pos < tokens.size() ? tokens.get(pos++) : tokens.get(tokens.size() - 1);
        }

        private boolean isEof() {
            return peek().kind == TokKind.EOF;
        }

        private boolean peekPunct(String p) {
            return peek().kind == TokKind.PUNCT && p.equals(peek().text);
        }

        private boolean peekIdent(String id) {
            return peek().kind == TokKind.IDENT && id.equals(peek().text);
        }

        private boolean matchPunct(String p) {
            if (peekPunct(p)) {
                advance();
                return true;
            }
            return false;
        }
    }

    // =========================================================================
    // Sound Interval Domain (Abstract Interpretation over Real Ranges)
    // =========================================================================

    private record Interval(double min, double max, boolean minStrict) {
        static final Interval UNKNOWN = new Interval(Double.NEGATIVE_INFINITY, Double.POSITIVE_INFINITY, false);
        static final Interval NON_NEG = new Interval(0.0, Double.POSITIVE_INFINITY, false);
        static final Interval POS = new Interval(0.0, Double.POSITIVE_INFINITY, true);
        static final Interval UNIT = new Interval(0.0, 1.0, false);
        static final Interval SIGNED_UNIT = new Interval(-1.0, 1.0, false);

        static Interval exact(double v) {
            if (!Double.isFinite(v)) {
                return UNKNOWN;
            }
            return new Interval(v, v, false);
        }

        static Interval range(double lo, double hi) {
            if (Double.isNaN(lo) || Double.isNaN(hi) || lo > hi) {
                return UNKNOWN;
            }
            return new Interval(lo, hi, false);
        }

        static Interval atLeast(double lo, boolean strict) {
            return new Interval(lo, Double.POSITIVE_INFINITY, strict);
        }

        static Interval atMost(double hi) {
            return new Interval(Double.NEGATIVE_INFINITY, hi, false);
        }

        boolean isNonNegative() {
            return min > 0.0 || (min == 0.0 && !Double.isNaN(min));
        }

        boolean isStrictlyPositive() {
            return min > 0.0 || (min == 0.0 && minStrict);
        }

        boolean isDefinitelyNegative() {
            return max < 0.0;
        }

        boolean isDefinitelyNonPositive() {
            return max <= 0.0;
        }

        boolean isUnit() {
            return min >= 0.0 && max <= 1.0;
        }

        static Interval join(Interval a, Interval b) {
            if (a == null) return b == null ? UNKNOWN : b;
            if (b == null) return a;
            double lo;
            boolean strict;
            if (a.min < b.min) {
                lo = a.min;
                strict = a.minStrict;
            } else if (b.min < a.min) {
                lo = b.min;
                strict = b.minStrict;
            } else {
                lo = a.min;
                strict = a.minStrict && b.minStrict;
            }
            return new Interval(lo, Math.max(a.max, b.max), strict);
        }

        static Interval meet(Interval a, Interval b) {
            if (a == null) return b == null ? UNKNOWN : b;
            if (b == null) return a;
            double lo;
            boolean strict;
            if (a.min > b.min) {
                lo = a.min;
                strict = a.minStrict;
            } else if (b.min > a.min) {
                lo = b.min;
                strict = b.minStrict;
            } else {
                lo = a.min;
                strict = a.minStrict || b.minStrict;
            }
            double hi = Math.min(a.max, b.max);
            if (lo > hi) {
                // Keep refined lower bound if unreachable intersection occurs
                return new Interval(lo, Math.max(lo, hi), strict);
            }
            return new Interval(lo, hi, strict);
        }

        static Interval add(Interval a, Interval b) {
            double lo = safeAdd(a.min, b.min, Double.NEGATIVE_INFINITY);
            double hi = safeAdd(a.max, b.max, Double.POSITIVE_INFINITY);
            boolean strict = (a.minStrict && b.min > Double.NEGATIVE_INFINITY)
                    || (b.minStrict && a.min > Double.NEGATIVE_INFINITY);
            return new Interval(lo, hi, strict);
        }

        static Interval sub(Interval a, Interval b) {
            return add(a, neg(b));
        }

        static Interval neg(Interval a) {
            return new Interval(-a.max, -a.min, false);
        }

        static Interval mul(Interval a, Interval b) {
            if (a.isStrictlyPositive() && b.isStrictlyPositive()) {
                double lo = safeMul(a.min, b.min);
                double hi = safeMul(a.max, b.max);
                boolean strict = a.minStrict || b.minStrict || lo > 0.0;
                return new Interval(lo, hi, strict && lo == 0.0);
            }
            double p1 = safeMul(a.min, b.min);
            double p2 = safeMul(a.min, b.max);
            double p3 = safeMul(a.max, b.min);
            double p4 = safeMul(a.max, b.max);
            double lo = Math.min(Math.min(p1, p2), Math.min(p3, p4));
            double hi = Math.max(Math.max(p1, p2), Math.max(p3, p4));
            return new Interval(lo, hi, false);
        }

        static Interval div(Interval a, Interval b) {
            if (b.isStrictlyPositive()) {
                if (a.isNonNegative()) {
                    double lo = (b.max == Double.POSITIVE_INFINITY) ? 0.0 : safeDiv(a.min, b.max);
                    double hi = (b.min == 0.0) ? Double.POSITIVE_INFINITY : safeDiv(a.max, b.min);
                    boolean strict = a.isStrictlyPositive() && b.max < Double.POSITIVE_INFINITY && lo == 0.0;
                    return new Interval(lo, hi, strict);
                }
                double lo = (b.min == 0.0) ? Double.NEGATIVE_INFINITY : safeDiv(a.min, b.min);
                double hi = (a.max >= 0.0)
                        ? ((b.min == 0.0) ? Double.POSITIVE_INFINITY : safeDiv(a.max, b.min))
                        : ((b.max == Double.POSITIVE_INFINITY) ? 0.0 : safeDiv(a.max, b.max));
                return new Interval(lo, hi, false);
            }
            return UNKNOWN;
        }

        static Interval maxOp(Interval a, Interval b) {
            double lo;
            boolean strict;
            if (a.min > b.min) {
                lo = a.min;
                strict = a.minStrict;
            } else if (b.min > a.min) {
                lo = b.min;
                strict = b.minStrict;
            } else {
                lo = a.min;
                strict = a.minStrict || b.minStrict;
            }
            return new Interval(lo, Math.max(a.max, b.max), strict);
        }

        static Interval minOp(Interval a, Interval b) {
            double lo;
            boolean strict;
            if (a.min < b.min) {
                lo = a.min;
                strict = a.minStrict;
            } else if (b.min < a.min) {
                lo = b.min;
                strict = b.minStrict;
            } else {
                lo = a.min;
                strict = a.minStrict && b.minStrict;
            }
            return new Interval(lo, Math.min(a.max, b.max), strict);
        }

        static Interval absOp(Interval a) {
            if (a.isNonNegative()) {
                return a;
            }
            if (a.max <= 0.0) {
                return neg(a);
            }
            return new Interval(0.0, Math.max(Math.abs(a.min), Math.abs(a.max)), false);
        }

        private static double safeAdd(double x, double y, double fallback) {
            if ((x == Double.POSITIVE_INFINITY && y == Double.NEGATIVE_INFINITY)
                    || (x == Double.NEGATIVE_INFINITY && y == Double.POSITIVE_INFINITY)) {
                return fallback;
            }
            double s = x + y;
            return Double.isNaN(s) ? fallback : s;
        }

        private static double safeMul(double x, double y) {
            if (x == 0.0 || y == 0.0) {
                return 0.0;
            }
            double p = x * y;
            return Double.isNaN(p) ? 0.0 : p;
        }

        private static double safeDiv(double x, double y) {
            if (x == 0.0) {
                return 0.0;
            }
            if (y == Double.POSITIVE_INFINITY) {
                return 0.0;
            }
            double q = x / y;
            return Double.isNaN(q) ? Double.POSITIVE_INFINITY : q;
        }

        @Override
        public String toString() {
            String loStr = min == Double.NEGATIVE_INFINITY ? "-inf" : String.format("%.6g", min);
            String hiStr = max == Double.POSITIVE_INFINITY ? "+inf" : String.format("%.6g", max);
            return (minStrict ? "(" : "[") + loStr + ", " + hiStr + "]";
        }
    }

    // =========================================================================
    // Analysis Engine (Reachability + Interprocedural Intervals + Branch Guards)
    // =========================================================================

    private record Finding(String file, int line, String funcName, String callText, String reason) {
        String format() {
            return file + ":" + line + " " + funcName + "() -> " + reason + " in `" + callText + "`";
        }
    }

    private record AnalysisReport(
            int powCallCount,
            int sqrtCallCount,
            int inversesqrtCallCount,
            int logCallCount,
            List<Finding> findings
    ) {}

    private static final class Env {
        final Map<String, Interval> vars;
        final Map<String, Expr> boolPredicates;

        Env() {
            this.vars = new HashMap<>();
            this.boolPredicates = new HashMap<>();
        }

        Env(Env other) {
            this.vars = new HashMap<>(other.vars);
            this.boolPredicates = new HashMap<>(other.boolPredicates);
        }

        void set(String key, Interval val) {
            vars.put(key, val);
        }

        void setWithSwizzle(Expr target, Interval val) {
            if (target instanceof VarRef vr) {
                vars.put(vr.name, val);
                for (char c : new char[]{'x', 'y', 'z', 'w'}) {
                    vars.put(vr.name + "." + c, val);
                }
            } else if (target instanceof FieldRef fr && fr.base instanceof VarRef vr) {
                String sw = normalizeSwizzle(fr.field);
                for (int i = 0; i < sw.length(); i++) {
                    vars.put(vr.name + "." + sw.charAt(i), val);
                }
                if (sw.length() >= 2) {
                    Interval existing = vars.get(vr.name);
                    vars.put(vr.name, existing == null ? val : Interval.join(existing, val));
                }
            } else if (target instanceof IndexRef ir && ir.base instanceof VarRef vr) {
                vars.put(vr.name, val);
            }
        }

        Interval get(String key) {
            return vars.get(key);
        }

        static Env join(Env a, Env b) {
            Env out = new Env();
            Set<String> allKeys = new HashSet<>(a.vars.keySet());
            allKeys.addAll(b.vars.keySet());
            for (String k : allKeys) {
                Interval ia = a.vars.get(k);
                Interval ib = b.vars.get(k);
                if (ia != null && ib != null) {
                    out.vars.put(k, Interval.join(ia, ib));
                } else if (ia != null) {
                    out.vars.put(k, ia);
                } else if (ib != null) {
                    out.vars.put(k, ib);
                }
            }
            for (Map.Entry<String, Expr> e : a.boolPredicates.entrySet()) {
                if (e.getValue().equals(b.boolPredicates.get(e.getKey()))) {
                    out.boolPredicates.put(e.getKey(), e.getValue());
                }
            }
            return out;
        }
    }

    private static String normalizeSwizzle(String field) {
        StringBuilder sb = new StringBuilder(field.length());
        for (int i = 0; i < field.length(); i++) {
            char c = field.charAt(i);
            sb.append(switch (c) {
                case 'r', 's' -> 'x';
                case 'g', 't' -> 'y';
                case 'b', 'p' -> 'z';
                case 'a', 'q' -> 'w';
                default -> c;
            });
        }
        return sb.toString();
    }

    private static AnalysisReport analyzeShaderFile(Path shadersRoot, Path file, String displayName) throws IOException {
        Map<String, Double> numericDefines = new HashMap<>();
        Set<String> definedFlags = new HashSet<>();
        collectPreprocessorDefines(shadersRoot, file, new HashSet<>(), numericDefines, definedFlags);

        String text = Files.readString(file, StandardCharsets.UTF_8);
        return analyzeSnippet(displayName, text, numericDefines, definedFlags);
    }

    private static AnalysisReport analyzeSnippet(
            String displayName,
            String source,
            Map<String, Double> initialDefines,
            Set<String> initialFlags
    ) {
        Map<String, Double> numericDefines = new HashMap<>(initialDefines);
        Set<String> definedFlags = new HashSet<>(initialFlags);
        String stripped = stripCommentsPreservingLines(source);
        List<Token> tokens = tokenizeGlsl(stripped, numericDefines, definedFlags);

        Map<String, Expr> globalInits = new LinkedHashMap<>();
        GlslParser parser = new GlslParser(tokens);
        List<FuncDef> functions = parser.parseTopLevel(globalInits);

        Map<String, FuncDef> funcByName = new LinkedHashMap<>();
        for (FuncDef fn : functions) {
            funcByName.put(fn.name, fn);
        }

        // Build global base environment (built-in Iris/GLSL uniforms + #define constants + global initializers)
        Env baseEnv = buildBaseEnv(numericDefines);
        AnalyzerContext ctx = new AnalyzerContext(displayName, funcByName, definedFlags, baseEnv);
        for (Map.Entry<String, Expr> e : globalInits.entrySet()) {
            Interval v = ctx.evalExpr(e.getValue(), baseEnv, false, false);
            baseEnv.set(e.getKey(), v);
        }

        // Determine reachable functions in BFS call-graph order from entry points:
        // - For shader stage files with main(): traverse call graph starting at main()
        // - For .glsl library files (no main()): treat every defined function as a live entry point
        boolean isLibrary = !funcByName.containsKey("main");
        Set<String> reachable = new LinkedHashSet<>();
        List<String> callOrder = new ArrayList<>();
        if (isLibrary) {
            reachable.addAll(funcByName.keySet());
            callOrder.addAll(funcByName.keySet());
        } else {
            Deque<String> work = new ArrayDeque<>();
            work.add("main");
            while (!work.isEmpty()) {
                String cur = work.poll();
                if (!reachable.add(cur)) {
                    continue;
                }
                callOrder.add(cur);
                FuncDef def = funcByName.get(cur);
                if (def != null) {
                    Set<String> callees = new HashSet<>();
                    collectCalledNames(def.body, callees);
                    for (String callee : callees) {
                        if (funcByName.containsKey(callee) && !reachable.contains(callee)) {
                            work.add(callee);
                        }
                    }
                }
            }
        }

        // Monotonic interprocedural fixed-point propagation from bottom (only propagate out of
        // a callee once at least one reachable caller has seeded its parameter intervals!)
        for (int pass = 0; pass < 4; pass++) {
            for (String fnName : callOrder) {
                if (!isLibrary && !"main".equals(fnName) && !ctx.hasCallSiteIntervals(fnName)) {
                    continue;
                }
                FuncDef fn = funcByName.get(fnName);
                if (fn != null) {
                    ctx.analyzeFunction(fn, true, false);
                }
            }
        }

        // Final verification pass:
        // - Reachable functions: full sound SPIR-V domain checks
        // - Unreachable/dead functions: still reject obvious negative literals / v1.0.57 `x - const` pow bugs
        for (FuncDef fn : functions) {
            ctx.analyzeFunction(fn, reachable.contains(fn.name), true);
        }

        return new AnalysisReport(
                ctx.powCalls,
                ctx.sqrtCalls,
                ctx.inversesqrtCalls,
                ctx.logCalls,
                Collections.unmodifiableList(ctx.findings)
        );
    }

    private static Env buildBaseEnv(Map<String, Double> numericDefines) {
        Env env = new Env();
        // Built-in Iris / OptiFine / GLSL standard non-negative uniforms
        for (String posUniform : List.of("far", "near", "dhFarPlane", "dhNearPlane",
                "dhRenderDistance", "shadowMapResolution", "shadowDistance", "viewWidth", "viewHeight")) {
            env.set(posUniform, Interval.POS);
        }
        for (String unitUniform : List.of("rainStrength", "wetness", "blindness", "darknessFactor",
                "darknessLightFactor", "nightVision", "nightVisionFactor", "caveDetection", "color", "gl_Color")) {
            env.set(unitUniform, Interval.UNIT);
            for (char c : new char[]{'x', 'y', 'z', 'w'}) {
                env.set(unitUniform + "." + c, Interval.UNIT);
            }
        }
        for (String nonNegUniform : List.of("frameTime", "frameTimeCounter", "frameCounter",
                "worldTime", "worldDay", "gl_FragCoord", "gl_FragData")) {
            env.set(nonNegUniform, Interval.NON_NEG);
            for (char c : new char[]{'x', 'y', 'z', 'w'}) {
                env.set(nonNegUniform + "." + c, Interval.NON_NEG);
            }
        }
        Interval eyeBright = Interval.range(0.0, 240.0);
        for (String eb : List.of("eyeBrightnessSmooth", "eyeBrightness")) {
            env.set(eb, eyeBright);
            env.set(eb + ".x", eyeBright);
            env.set(eb + ".y", eyeBright);
        }
        for (Map.Entry<String, Double> e : numericDefines.entrySet()) {
            env.set(e.getKey(), Interval.exact(e.getValue()));
        }
        return env;
    }

    private static void collectCalledNames(Stmt stmt, Set<String> out) {
        if (stmt == null) return;
        switch (stmt) {
            case BlockStmt b -> b.stmts.forEach(s -> collectCalledNames(s, out));
            case DeclStmt d -> d.items.forEach(it -> collectCalledNamesExpr(it.init, out));
            case ExprStmt e -> collectCalledNamesExpr(e.expr, out);
            case IfStmt i -> {
                collectCalledNamesExpr(i.cond, out);
                collectCalledNames(i.thenBranch, out);
                collectCalledNames(i.elseBranch, out);
            }
            case LoopStmt l -> {
                collectCalledNames(l.init, out);
                collectCalledNamesExpr(l.cond, out);
                collectCalledNamesExpr(l.update, out);
                collectCalledNames(l.body, out);
            }
            case ReturnStmt r -> collectCalledNamesExpr(r.value, out);
            case JumpStmt ignored -> {}
            case PreprocBranchStmt p -> {
                p.thenStmts.forEach(s -> collectCalledNames(s, out));
                p.elseStmts.forEach(s -> collectCalledNames(s, out));
            }
        }
    }

    private static void collectCalledNamesExpr(Expr expr, Set<String> out) {
        if (expr == null) return;
        switch (expr) {
            case CallExpr c -> {
                out.add(c.name);
                c.args.forEach(a -> collectCalledNamesExpr(a, out));
            }
            case FieldRef f -> collectCalledNamesExpr(f.base, out);
            case IndexRef ix -> {
                collectCalledNamesExpr(ix.base, out);
                collectCalledNamesExpr(ix.index, out);
            }
            case UnaryExpr u -> collectCalledNamesExpr(u.operand, out);
            case BinaryExpr b -> {
                collectCalledNamesExpr(b.left, out);
                collectCalledNamesExpr(b.right, out);
            }
            case TernaryExpr t -> {
                collectCalledNamesExpr(t.cond, out);
                collectCalledNamesExpr(t.thenExpr, out);
                collectCalledNamesExpr(t.elseExpr, out);
            }
            case AssignExpr a -> {
                collectCalledNamesExpr(a.target, out);
                collectCalledNamesExpr(a.value, out);
            }
            case NumLit ignored -> {}
            case BoolLit ignored -> {}
            case VarRef ignored -> {}
        }
    }

    private static final class AnalyzerContext {
        private final String displayName;
        private final Map<String, FuncDef> funcByName;
        private final Set<String> definedFlags;
        private final Env baseEnv;
        private final Map<String, Interval[]> paramIntervals = new HashMap<>();
        private final Map<String, Interval> returnIntervals = new HashMap<>();
        private final List<Finding> findings = new ArrayList<>();
        private String currentFuncName = "";
        private int powCalls = 0;
        private int sqrtCalls = 0;
        private int inversesqrtCalls = 0;
        private int logCalls = 0;

        AnalyzerContext(String displayName, Map<String, FuncDef> funcByName, Set<String> definedFlags, Env baseEnv) {
            this.displayName = displayName;
            this.funcByName = funcByName;
            this.definedFlags = definedFlags;
            this.baseEnv = baseEnv;
        }

        boolean hasCallSiteIntervals(String fnName) {
            return paramIntervals.containsKey(fnName);
        }

        void analyzeFunction(FuncDef fn, boolean isReachable, boolean emitFindings) {
            String prevFunc = this.currentFuncName;
            this.currentFuncName = fn.name;
            Env env = new Env(baseEnv);
            Interval[] callSiteRanges = paramIntervals.get(fn.name);
            for (int i = 0; i < fn.params.size(); i++) {
                Param p = fn.params.get(i);
                Interval bound = (callSiteRanges != null && i < callSiteRanges.length && callSiteRanges[i] != null)
                        ? callSiteRanges[i]
                        : Interval.UNKNOWN;
                env.set(p.name, bound);
                for (char c : new char[]{'x', 'y', 'z', 'w'}) {
                    env.set(p.name + "." + c, bound);
                }
            }
            evalStmt(fn.body, env, isReachable, emitFindings);
            this.currentFuncName = prevFunc;
        }

        private Env evalStmt(Stmt stmt, Env env, boolean isReachable, boolean emitFindings) {
            if (stmt == null) {
                return env;
            }
            return switch (stmt) {
                case BlockStmt b -> {
                    Env cur = env;
                    for (Stmt s : b.stmts) {
                        cur = evalStmt(s, cur, isReachable, emitFindings);
                    }
                    yield cur;
                }
                case DeclStmt d -> {
                    for (DeclItem item : d.items) {
                        if (item.init != null) {
                            Interval val = evalExpr(item.init, env, isReachable, emitFindings);
                            env.set(item.name, val);
                            for (char c : new char[]{'x', 'y', 'z', 'w'}) {
                                env.set(item.name + "." + c, val);
                            }
                            if ("bool".equals(d.type)) {
                                env.boolPredicates.put(item.name, item.init);
                            }
                        } else {
                            env.set(item.name, Interval.UNKNOWN);
                        }
                    }
                    yield env;
                }
                case ExprStmt e -> {
                    evalExpr(e.expr, env, isReachable, emitFindings);
                    yield env;
                }
                case IfStmt i -> {
                    evalExpr(i.cond, env, isReachable, emitFindings);
                    Env thenEnv = refineEnv(env, i.cond, true);
                    Env elseEnv = refineEnv(env, i.cond, false);
                    Env afterThen = evalStmt(i.thenBranch, thenEnv, isReachable, emitFindings);
                    if (i.elseBranch == null) {
                        // Early-exit refinement: if (det < 0.0) return; -> subsequent code knows det >= 0.0!
                        if (alwaysExits(i.thenBranch)) {
                            yield elseEnv;
                        }
                        yield Env.join(afterThen, elseEnv);
                    }
                    Env afterElse = evalStmt(i.elseBranch, elseEnv, isReachable, emitFindings);
                    if (alwaysExits(i.thenBranch) && !alwaysExits(i.elseBranch)) {
                        yield afterElse;
                    }
                    if (!alwaysExits(i.thenBranch) && alwaysExits(i.elseBranch)) {
                        yield afterThen;
                    }
                    yield Env.join(afterThen, afterElse);
                }
                case LoopStmt l -> {
                    Env loopEnv = new Env(env);
                    if (l.init != null) {
                        loopEnv = evalStmt(l.init, loopEnv, isReachable, emitFindings);
                    }
                    // For `for (int i = 0; i < N; i++)`, widen loop variable from exact 0 to [0, +inf)
                    if (l.init instanceof DeclStmt ds && ds.items.size() == 1 && l.update != null) {
                        String lv = ds.items.get(0).name;
                        Interval initVal = loopEnv.get(lv);
                        if (initVal != null && initVal.isNonNegative() && isIncrement(l.update, lv)) {
                            loopEnv.set(lv, Interval.atLeast(initVal.min, initVal.minStrict));
                        }
                    }
                    if (l.cond != null) {
                        evalExpr(l.cond, loopEnv, isReachable, emitFindings);
                    }
                    Env bodyEnv = l.cond != null ? refineEnv(loopEnv, l.cond, true) : loopEnv;
                    evalStmt(l.body, bodyEnv, isReachable, emitFindings);
                    if (l.update != null) {
                        evalExpr(l.update, loopEnv, isReachable, emitFindings);
                    }
                    yield Env.join(env, bodyEnv);
                }
                case ReturnStmt r -> {
                    if (r.value != null) {
                        Interval rv = evalExpr(r.value, env, isReachable, emitFindings);
                        if (isReachable && !currentFuncName.isEmpty()) {
                            returnIntervals.merge(currentFuncName, rv, Interval::join);
                        }
                    }
                    yield env;
                }
                case JumpStmt ignored -> env;
                case PreprocBranchStmt p -> {
                    // Always verify BOTH branches so no SPIR-V bug can hide behind optional #ifdef flags.
                    Env thenEnv = new Env(env);
                    for (Stmt s : p.thenStmts) {
                        thenEnv = evalStmt(s, thenEnv, isReachable, emitFindings);
                    }
                    Env elseEnv = new Env(env);
                    for (Stmt s : p.elseStmts) {
                        elseEnv = evalStmt(s, elseEnv, isReachable, emitFindings);
                    }
                    if (p.elseStmts.isEmpty() && isKnownActiveIfdef(p.directive)) {
                        yield thenEnv;
                    }
                    yield Env.join(thenEnv, elseEnv);
                }
            };
        }

        private boolean isKnownActiveIfdef(String directive) {
            Matcher m = Pattern.compile("^#\\s*ifdef\\s+([A-Za-z_][A-Za-z0-9_]*)\\s*$").matcher(directive.trim());
            return m.matches() && definedFlags.contains(m.group(1));
        }

        private static boolean isIncrement(Expr update, String varName) {
            if (update instanceof UnaryExpr u && (u.op.startsWith("++")) && u.operand instanceof VarRef vr) {
                return varName.equals(vr.name);
            }
            if (update instanceof AssignExpr a && "+=".equals(a.op) && a.target instanceof VarRef vr) {
                return varName.equals(vr.name);
            }
            return false;
        }

        private static boolean alwaysExits(Stmt s) {
            if (s == null) return false;
            if (s instanceof ReturnStmt || s instanceof JumpStmt) return true;
            if (s instanceof BlockStmt b && !b.stmts.isEmpty()) {
                return alwaysExits(b.stmts.get(b.stmts.size() - 1));
            }
            if (s instanceof IfStmt i && i.elseBranch != null) {
                return alwaysExits(i.thenBranch) && alwaysExits(i.elseBranch);
            }
            return false;
        }

        private Interval evalExpr(Expr expr, Env env, boolean isReachable, boolean emitFindings) {
            if (expr == null) {
                return Interval.UNKNOWN;
            }
            return switch (expr) {
                case NumLit n -> Interval.exact(n.value);
                case BoolLit ignored -> Interval.UNIT;
                case VarRef vr -> {
                    Interval v = env.get(vr.name);
                    yield v != null ? v : Interval.UNKNOWN;
                }
                case FieldRef fr -> {
                    if (fr.base instanceof VarRef vr) {
                        String sw = normalizeSwizzle(fr.field);
                        if (sw.length() == 1) {
                            Interval comp = env.get(vr.name + "." + sw);
                            if (comp != null) yield comp;
                        } else if (sw.length() > 1) {
                            Interval joined = null;
                            boolean allFound = true;
                            for (int i = 0; i < sw.length(); i++) {
                                Interval comp = env.get(vr.name + "." + sw.charAt(i));
                                if (comp == null) {
                                    allFound = false;
                                    break;
                                }
                                joined = Interval.join(joined, comp);
                            }
                            if (allFound && joined != null) yield joined;
                        }
                    }
                    yield evalExpr(fr.base, env, isReachable, emitFindings);
                }
                case IndexRef ix -> {
                    evalExpr(ix.index, env, isReachable, emitFindings);
                    yield evalExpr(ix.base, env, isReachable, emitFindings);
                }
                case UnaryExpr u -> {
                    Interval v = evalExpr(u.operand, env, isReachable, emitFindings);
                    yield switch (u.op) {
                        case "-" -> Interval.neg(v);
                        case "+" -> v;
                        case "!" -> Interval.UNIT;
                        default -> v;
                    };
                }
                case BinaryExpr b -> evalBinary(b, env, isReachable, emitFindings);
                case TernaryExpr t -> {
                    evalExpr(t.cond, env, isReachable, emitFindings);
                    Env thenEnv = refineEnv(env, t.cond, true);
                    Env elseEnv = refineEnv(env, t.cond, false);
                    Interval tv = evalExpr(t.thenExpr, thenEnv, isReachable, emitFindings);
                    Interval ev = evalExpr(t.elseExpr, elseEnv, isReachable, emitFindings);
                    yield Interval.join(tv, ev);
                }
                case AssignExpr a -> {
                    Interval rhs = evalExpr(a.value, env, isReachable, emitFindings);
                    Interval updated = switch (a.op) {
                        case "=" -> rhs;
                        case "+=" -> Interval.add(evalExpr(a.target, env, isReachable, false), rhs);
                        case "-=" -> Interval.sub(evalExpr(a.target, env, isReachable, false), rhs);
                        case "*=" -> Interval.mul(evalExpr(a.target, env, isReachable, false), rhs);
                        case "/=" -> Interval.div(evalExpr(a.target, env, isReachable, false), rhs);
                        default -> Interval.UNKNOWN;
                    };
                    env.setWithSwizzle(a.target, updated);
                    yield updated;
                }
                case CallExpr c -> evalCall(c, env, isReachable, emitFindings);
            };
        }

        private Interval evalBinary(BinaryExpr b, Env env, boolean isReachable, boolean emitFindings) {
            if ("&&".equals(b.op)) {
                evalExpr(b.left, env, isReachable, emitFindings);
                evalExpr(b.right, refineEnv(env, b.left, true), isReachable, emitFindings);
                return Interval.UNIT;
            }
            if ("||".equals(b.op)) {
                evalExpr(b.left, env, isReachable, emitFindings);
                evalExpr(b.right, refineEnv(env, b.left, false), isReachable, emitFindings);
                return Interval.UNIT;
            }
            Interval lv = evalExpr(b.left, env, isReachable, emitFindings);
            Interval rv = evalExpr(b.right, env, isReachable, emitFindings);
            return switch (b.op) {
                case "+" -> Interval.add(lv, rv);
                case "-" -> Interval.sub(lv, rv);
                case "*" -> {
                    if (b.left.canonical().equals(b.right.canonical())) {
                        // x * x is mathematically >= 0 (and > 0 if x > 0 or x < 0)
                        if (lv.isStrictlyPositive() || lv.isDefinitelyNegative()) {
                            yield Interval.POS;
                        }
                        yield Interval.NON_NEG;
                    }
                    yield Interval.mul(lv, rv);
                }
                case "/" -> Interval.div(lv, rv);
                case "%" -> Interval.NON_NEG;
                case "," -> rv;
                case "<", "<=", ">", ">=", "==", "!=" -> Interval.UNIT;
                default -> Interval.UNKNOWN;
            };
        }

        private Interval evalCall(CallExpr c, Env env, boolean isReachable, boolean emitFindings) {
            List<Interval> argVals = new ArrayList<>(c.args.size());
            for (Expr arg : c.args) {
                argVals.add(evalExpr(arg, env, isReachable, emitFindings));
            }

            // Record interprocedural argument intervals for user-defined functions when called from reachable code
            if (isReachable && funcByName.containsKey(c.name)) {
                FuncDef target = funcByName.get(c.name);
                Interval[] slots = paramIntervals.computeIfAbsent(c.name, k -> new Interval[target.params.size()]);
                for (int i = 0; i < Math.min(slots.length, argVals.size()); i++) {
                    slots[i] = slots[i] == null ? argVals.get(i) : Interval.join(slots[i], argVals.get(i));
                }
            }

            switch (c.name) {
                case "pow" -> {
                    if (emitFindings) {
                        powCalls++;
                    }
                    Interval base = argVals.size() >= 1 ? argVals.get(0) : Interval.UNKNOWN;
                    Interval exp = argVals.size() >= 2 ? argVals.get(1) : Interval.UNKNOWN;
                    if (emitFindings) {
                        checkPowSafety(c, base, exp, isReachable);
                    }
                    if (base.isUnit() && exp.isNonNegative()) {
                        return Interval.UNIT;
                    }
                    if (base.isStrictlyPositive()) {
                        return Interval.POS;
                    }
                    if (base.isNonNegative() && exp.isStrictlyPositive()) {
                        return Interval.NON_NEG;
                    }
                    return Interval.UNKNOWN;
                }
                case "sqrt" -> {
                    if (emitFindings) {
                        sqrtCalls++;
                    }
                    Interval arg = argVals.isEmpty() ? Interval.UNKNOWN : argVals.get(0);
                    if (emitFindings) {
                        checkSqrtSafety(c, arg, isReachable);
                    }
                    if (arg.isStrictlyPositive()) {
                        double lo = Math.sqrt(arg.min);
                        double hi = Double.isFinite(arg.max) ? Math.sqrt(arg.max) : Double.POSITIVE_INFINITY;
                        return new Interval(lo, hi, arg.minStrict && lo == 0.0);
                    }
                    if (arg.isNonNegative()) {
                        double hi = Double.isFinite(arg.max) ? Math.sqrt(arg.max) : Double.POSITIVE_INFINITY;
                        return new Interval(0.0, hi, false);
                    }
                    return Interval.UNKNOWN;
                }
                case "inversesqrt" -> {
                    if (emitFindings) {
                        inversesqrtCalls++;
                    }
                    Interval arg = argVals.isEmpty() ? Interval.UNKNOWN : argVals.get(0);
                    if (emitFindings) {
                        checkInverseSqrtSafety(c, arg, isReachable);
                    }
                    return arg.isStrictlyPositive() ? Interval.POS : Interval.UNKNOWN;
                }
                case "log", "log2" -> {
                    if (emitFindings) {
                        logCalls++;
                    }
                    Interval arg = argVals.isEmpty() ? Interval.UNKNOWN : argVals.get(0);
                    if (emitFindings) {
                        checkLogSafety(c, arg, isReachable);
                    }
                    return Interval.UNKNOWN;
                }
                case "max" -> {
                    if (argVals.size() >= 2) return Interval.maxOp(argVals.get(0), argVals.get(1));
                    return argVals.isEmpty() ? Interval.UNKNOWN : argVals.get(0);
                }
                case "min" -> {
                    if (argVals.size() >= 2) return Interval.minOp(argVals.get(0), argVals.get(1));
                    return argVals.isEmpty() ? Interval.UNKNOWN : argVals.get(0);
                }
                case "clamp" -> {
                    if (argVals.size() >= 3) {
                        return Interval.minOp(Interval.maxOp(argVals.get(0), argVals.get(1)), argVals.get(2));
                    }
                    return Interval.UNKNOWN;
                }
                case "saturate", "smoothstep", "step", "fract" -> {
                    return Interval.UNIT;
                }
                case "abs" -> {
                    return argVals.isEmpty() ? Interval.NON_NEG : Interval.absOp(argVals.get(0));
                }
                case "exp", "exp2" -> {
                    if (!argVals.isEmpty() && Double.isFinite(argVals.get(0).min) && Double.isFinite(argVals.get(0).max)) {
                        double lo = "exp".equals(c.name)
                                ? Math.exp(argVals.get(0).min)
                                : Math.pow(2.0, argVals.get(0).min);
                        double hi = "exp".equals(c.name)
                                ? Math.exp(argVals.get(0).max)
                                : Math.pow(2.0, argVals.get(0).max);
                        if (Double.isFinite(lo) && Double.isFinite(hi) && lo > 0.0) {
                            return new Interval(lo, hi, false);
                        }
                    }
                    return Interval.POS;
                }
                case "length", "distance" -> {
                    return Interval.NON_NEG;
                }
                case "dot" -> {
                    if (c.args.size() >= 2) {
                        if (c.args.get(0).canonical().equals(c.args.get(1).canonical())) {
                            return Interval.NON_NEG; // Self-dot dot(v, v) >= 0 (but CAN be 0!)
                        }
                        if (argVals.get(0).isNonNegative() && argVals.get(1).isNonNegative()) {
                            return Interval.NON_NEG;
                        }
                    }
                    return Interval.UNKNOWN;
                }
                case "mix" -> {
                    if (argVals.size() >= 3 && argVals.get(2).isUnit()) {
                        return Interval.join(argVals.get(0), argVals.get(1));
                    }
                    return Interval.UNKNOWN;
                }
                case "sin", "cos", "tanh", "sign", "fsign" -> {
                    return Interval.SIGNED_UNIT;
                }
                case "float", "double", "int" -> {
                    return argVals.isEmpty() ? Interval.UNKNOWN : argVals.get(0);
                }
                case "uint" -> {
                    return Interval.NON_NEG;
                }
                case "floor", "ceil", "round" -> {
                    if (argVals.isEmpty()) return Interval.UNKNOWN;
                    Interval a = argVals.get(0);
                    return a.isNonNegative() ? Interval.NON_NEG : Interval.UNKNOWN;
                }
                case "texture2D", "texture", "texelFetch", "textureLod", "textureGrad" -> {
                    if (!c.args.isEmpty() && c.args.get(0) instanceof VarRef vr) {
                        if (UNORM_SAMPLERS.contains(vr.name)) {
                            return Interval.UNIT;
                        }
                        if (NON_NEG_SAMPLERS.contains(vr.name)) {
                            return Interval.NON_NEG;
                        }
                    }
                    return Interval.NON_NEG;
                }
                case "shadow2D" -> {
                    return Interval.UNIT;
                }
                case "luma" -> {
                    if (!argVals.isEmpty() && argVals.get(0).isNonNegative()) {
                        return Interval.NON_NEG;
                    }
                    return Interval.UNKNOWN;
                }
                case "toLinear" -> {
                    if (!argVals.isEmpty()) {
                        if (argVals.get(0).isUnit()) return Interval.UNIT;
                        if (argVals.get(0).isNonNegative()) return Interval.NON_NEG;
                    }
                    return Interval.NON_NEG;
                }
                case "ld", "linearizeDepthFast" -> {
                    return Interval.NON_NEG;
                }
                default -> {
                    if (VECTOR_CONSTRUCTORS.contains(c.name) && !argVals.isEmpty()) {
                        Interval joined = null;
                        for (Interval av : argVals) {
                            joined = Interval.join(joined, av);
                        }
                        return joined != null ? joined : Interval.UNKNOWN;
                    }
                    if (UNIT_HASH_FUNCTIONS.contains(c.name)) {
                        return Interval.UNIT;
                    }
                    if (funcByName.containsKey(c.name) && returnIntervals.containsKey(c.name)) {
                        return returnIntervals.get(c.name);
                    }
                    return Interval.UNKNOWN;
                }
            }
        }

        private void checkPowSafety(CallExpr c, Interval base, Interval exp, boolean isReachable) {
            if (base.isDefinitelyNegative()) {
                findings.add(new Finding(
                        displayName, c.line, "pow", c.canonical(),
                        "base is definitely negative " + base + " (Vulkan SPIR-V Pow UB -> NaN)"
                ));
                return;
            }
            if (!isReachable) {
                // Even in unreachable helper code, flag unguarded `x - positive_const` in pow() base
                if (!c.args.isEmpty() && hasUnguardedPositiveConstantSubtraction(c.args.get(0))) {
                    findings.add(new Finding(
                            displayName, c.line, "pow", c.canonical(),
                            "unguarded subtraction of positive constant in pow() base (range " + base + ")"
                    ));
                }
                return;
            }
            if (!base.isNonNegative()) {
                findings.add(new Finding(
                        displayName, c.line, "pow", c.canonical(),
                        "pow() base is not statically proven >= 0.0 (inferred range " + base + ")"
                ));
                return;
            }
            if (!exp.isStrictlyPositive() && !base.isStrictlyPositive()) {
                findings.add(new Finding(
                        displayName, c.line, "pow", c.canonical(),
                        "pow() allows base == 0.0 with exponent " + exp + " <= 0.0 (Vulkan SPIR-V UB)"
                ));
            }
        }

        private void checkSqrtSafety(CallExpr c, Interval arg, boolean isReachable) {
            if (arg.isDefinitelyNegative()) {
                findings.add(new Finding(
                        displayName, c.line, "sqrt", c.canonical(),
                        "sqrt() argument is definitely negative " + arg + " (NaN)"
                ));
                return;
            }
            if (isReachable && !arg.isNonNegative()) {
                findings.add(new Finding(
                        displayName, c.line, "sqrt", c.canonical(),
                        "sqrt() argument is not statically proven >= 0.0 (inferred range " + arg + ")"
                ));
            }
        }

        private void checkInverseSqrtSafety(CallExpr c, Interval arg, boolean isReachable) {
            if (arg.isDefinitelyNonPositive()) {
                findings.add(new Finding(
                        displayName, c.line, "inversesqrt", c.canonical(),
                        "inversesqrt() argument is <= 0.0 " + arg + " (+Inf/NaN)"
                ));
                return;
            }
            if (isReachable && !arg.isStrictlyPositive()) {
                findings.add(new Finding(
                        displayName, c.line, "inversesqrt", c.canonical(),
                        "inversesqrt() argument is not statically proven > 0.0 (inferred range " + arg + "; 0.0 yields +Inf/NaN)"
                ));
            }
        }

        private void checkLogSafety(CallExpr c, Interval arg, boolean isReachable) {
            if (arg.isDefinitelyNonPositive()) {
                findings.add(new Finding(
                        displayName, c.line, c.name, c.canonical(),
                        c.name + "() argument is <= 0.0 " + arg + " (Vulkan SPIR-V UB)"
                ));
                return;
            }
            if (isReachable && !arg.isStrictlyPositive()) {
                findings.add(new Finding(
                        displayName, c.line, c.name, c.canonical(),
                        c.name + "() argument is not statically proven > 0.0 (inferred range " + arg + ")"
                ));
            }
        }

        private static boolean hasUnguardedPositiveConstantSubtraction(Expr expr) {
            if (expr instanceof CallExpr c) {
                if ("max".equals(c.name) || "clamp".equals(c.name) || "abs".equals(c.name)
                        || "saturate".equals(c.name) || "smoothstep".equals(c.name)) {
                    return false;
                }
            }
            if (expr instanceof BinaryExpr b && "-".equals(b.op) && b.right instanceof NumLit n && n.value > 0.0) {
                return true;
            }
            if (expr instanceof UnaryExpr u && "-".equals(u.op)) {
                return true;
            }
            return false;
        }

        private Env refineEnv(Env base, Expr cond, boolean truth) {
            Env out = new Env(base);
            applyRefinement(out, cond, truth, 0);
            return out;
        }

        private void applyRefinement(Env env, Expr cond, boolean truth, int depth) {
            if (cond == null || depth > 8) {
                return;
            }
            if (cond instanceof UnaryExpr u && "!".equals(u.op)) {
                applyRefinement(env, u.operand, !truth, depth + 1);
                return;
            }
            if (cond instanceof VarRef vr) {
                Expr pred = env.boolPredicates.get(vr.name);
                if (pred != null) {
                    applyRefinement(env, pred, truth, depth + 1);
                }
                return;
            }
            if (cond instanceof BinaryExpr b) {
                if ("&&".equals(b.op) && truth) {
                    applyRefinement(env, b.left, true, depth + 1);
                    applyRefinement(env, b.right, true, depth + 1);
                    return;
                }
                if ("||".equals(b.op) && !truth) {
                    applyRefinement(env, b.left, false, depth + 1);
                    applyRefinement(env, b.right, false, depth + 1);
                    return;
                }
                String op = truth ? (isRelational(b.op) ? b.op : null) : negateRelational(b.op);
                if (op == null) {
                    return;
                }
                Interval lv = evalExpr(b.left, env, false, false);
                Interval rv = evalExpr(b.right, env, false, false);
                if (b.left instanceof VarRef vr) {
                    refineVar(env, vr.name, op, rv);
                } else if (b.right instanceof VarRef vr) {
                    refineVar(env, vr.name, flipRelational(op), lv);
                }
            }
        }

        private static boolean isRelational(String op) {
            return switch (op) {
                case ">", ">=", "<", "<=", "==", "!=" -> true;
                default -> false;
            };
        }

        private static void refineVar(Env env, String name, String op, Interval rhs) {
            if (op == null) {
                return;
            }
            Interval cur = env.get(name);
            Interval constraint = switch (op) {
                case ">" -> rhs.min > Double.NEGATIVE_INFINITY ? Interval.atLeast(rhs.min, true) : null;
                case ">=" -> rhs.min > Double.NEGATIVE_INFINITY ? Interval.atLeast(rhs.min, rhs.minStrict) : null;
                case "<" -> rhs.max < Double.POSITIVE_INFINITY ? Interval.atMost(rhs.max) : null;
                case "<=" -> rhs.max < Double.POSITIVE_INFINITY ? Interval.atMost(rhs.max) : null;
                case "==" -> rhs;
                default -> null;
            };
            if (constraint != null) {
                Interval refined = cur == null ? constraint : Interval.meet(cur, constraint);
                env.set(name, refined);
            }
        }

        private static String negateRelational(String op) {
            return switch (op) {
                case ">" -> "<=";
                case ">=" -> "<";
                case "<" -> ">=";
                case "<=" -> ">";
                case "==" -> "!=";
                case "!=" -> "==";
                default -> null;
            };
        }

        private static String flipRelational(String op) {
            return switch (op) {
                case ">" -> "<";
                case ">=" -> "<=";
                case "<" -> ">";
                case "<=" -> ">=";
                case "==" -> "==";
                case "!=" -> "!=";
                default -> null;
            };
        }
    }
}
