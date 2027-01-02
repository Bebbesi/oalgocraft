package ca.spottedleaf.starlight.common;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import net.minecraft.server.level.ChunkMap;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.PalettedContainer;
import net.minecraft.world.level.lighting.LevelLightEngine;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.FieldVisitor;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

import java.io.IOException;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static org.junit.jupiter.api.Assertions.*;

class ScalableLuxMixinCompatTest {

    private static final String MIXIN_CONFIG_RESOURCE = "scalablelux.mixins.json";
    private static final String MIXIN_DESC = "Lorg/spongepowered/asm/mixin/Mixin;";
    private static final String OVERWRITE_DESC = "Lorg/spongepowered/asm/mixin/Overwrite;";
    private static final String REDIRECT_DESC = "Lorg/spongepowered/asm/mixin/injection/Redirect;";
    private static final String INJECT_DESC = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    private static final String SHADOW_DESC = "Lorg/spongepowered/asm/mixin/Shadow;";
    private static final String FINAL_DESC = "Lorg/spongepowered/asm/mixin/Final;";
    private static final String MUTABLE_DESC = "Lorg/spongepowered/asm/mixin/Mutable;";
    private static final String WRAP_OPERATION_DESC = "Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;";

    private static String readResourceText(final String resourcePath) throws IOException {
        try (InputStream in = ScalableLuxMixinCompatTest.class.getClassLoader().getResourceAsStream(resourcePath)) {
            assertNotNull(in, resourcePath + " must exist on test classpath");
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private static byte[] readClassBytes(final String internalName) throws IOException {
        try (InputStream in = ScalableLuxMixinCompatTest.class.getClassLoader().getResourceAsStream(internalName + ".class")) {
            assertNotNull(in, internalName + ".class must exist on test classpath");
            return in.readAllBytes();
        }
    }

    private static List<String> registeredMixinInternalNames() throws IOException {
        JsonObject root = JsonParser.parseString(readResourceText(MIXIN_CONFIG_RESOURCE)).getAsJsonObject();
        String basePackage = root.get("package").getAsString().replace('.', '/');
        List<String> names = new ArrayList<>();
        for (String arrayKey : List.of("mixins", "client")) {
            JsonArray arr = root.getAsJsonArray(arrayKey);
            assertNotNull(arr, "scalablelux.mixins.json must contain array: " + arrayKey);
            for (JsonElement elem : arr) {
                names.add(basePackage + "/" + elem.getAsString().replace('.', '/'));
            }
        }
        return names;
    }

    @Test
    void mixinConfigCoversAllSixteenMixinsAndRequiresMixinExtras() throws Exception {
        JsonObject root = JsonParser.parseString(readResourceText(MIXIN_CONFIG_RESOURCE)).getAsJsonObject();
        assertTrue(root.get("required").getAsBoolean(), "Mixin config must be required");
        assertEquals("JAVA_25", root.get("compatibilityLevel").getAsString());
        assertEquals("ca.spottedleaf.starlight.mixin", root.get("package").getAsString());

        JsonObject mixinExtras = root.getAsJsonObject("mixinextras");
        assertNotNull(mixinExtras, "scalablelux.mixins.json must declare mixinextras block");
        assertEquals("0.5.0", mixinExtras.get("minVersion").getAsString());

        JsonObject injectors = root.getAsJsonObject("injectors");
        assertNotNull(injectors);
        assertEquals(1, injectors.get("defaultRequire").getAsInt());

        JsonArray common = root.getAsJsonArray("mixins");
        JsonArray client = root.getAsJsonArray("client");
        assertEquals(13, common.size(), "Expected 13 common mixins");
        assertEquals(3, client.size(), "Expected 3 client mixins");

        List<String> all = registeredMixinInternalNames();
        assertEquals(16, all.size(), "Expected 16 total registered mixins");
        assertEquals(all.size(), new HashSet<>(all).size(), "Mixin entries must have zero duplicates");

        for (String internalName : all) {
            AtomicBoolean hasMixinAnnotation = new AtomicBoolean(false);
            new ClassReader(readClassBytes(internalName)).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public AnnotationVisitor visitAnnotation(String descriptor, boolean visible) {
                    if (MIXIN_DESC.equals(descriptor)) {
                        hasMixinAnnotation.set(true);
                    }
                    return null;
                }
            }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
            assertTrue(hasMixinAnnotation.get(), internalName + " must carry @Mixin");
        }
    }

    @Test
    void allMixinsKeepMemberAndInjectorAnnotationsRuntimeVisibleWithZeroOverwriteOrRedirect() throws Exception {
        List<String> all = registeredMixinInternalNames();
        AtomicInteger visibleMixinMemberAnnotations = new AtomicInteger(0);

        for (String internalName : all) {
            List<String> violations = new ArrayList<>();
            new ClassReader(readClassBytes(internalName)).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public AnnotationVisitor visitAnnotation(String descriptor, boolean visible) {
                    if (MIXIN_DESC.equals(descriptor) && visible) {
                        violations.add("Class @Mixin should remain CLASS-retained (invisible)");
                    }
                    return null;
                }

                @Override
                public FieldVisitor visitField(int access, String name, String descriptor, String signature, Object value) {
                    return new FieldVisitor(Opcodes.ASM9) {
                        @Override
                        public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                            checkMemberAnnotation(internalName + "." + name, desc, visible, violations, visibleMixinMemberAnnotations);
                            return null;
                        }
                    };
                }

                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                            checkMemberAnnotation(internalName + "#" + name + descriptor, desc, visible, violations, visibleMixinMemberAnnotations);
                            return null;
                        }
                    };
                }
            }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);

            assertTrue(violations.isEmpty(), "Annotation violations in " + internalName + ": " + violations);
        }

        assertTrue(visibleMixinMemberAnnotations.get() >= 30,
                "Expected >= 30 runtime-visible member/injector annotations across 16 mixins, found " + visibleMixinMemberAnnotations.get());
    }

    private static void checkMemberAnnotation(
            final String member,
            final String desc,
            final boolean visible,
            final List<String> violations,
            final AtomicInteger visibleCount
    ) {
        if (OVERWRITE_DESC.equals(desc) || REDIRECT_DESC.equals(desc)) {
            violations.add("Forbidden injector " + desc + " on " + member);
        }
        boolean isMixinOrInjector = desc.startsWith("Lorg/spongepowered/asm/mixin/")
                || desc.startsWith("Lcom/llamalad7/mixinextras/injector/");
        if (isMixinOrInjector) {
            if (!visible) {
                violations.add("Non-RVA (invisible) Mixin/MixinExtras annotation " + desc + " on " + member);
            } else {
                visibleCount.incrementAndGet();
            }
        }
    }

    @Test
    void mixinHandlerVisibilityAndShadowFinalMutableHygiene() throws Exception {
        // BlockStateBaseMixin: private scalablelux$initLightAccessState
        Map<String, Integer> blockStateMethods = new HashMap<>();
        Map<String, Set<String>> blockStateMethodAnns = new HashMap<>();
        inspectMemberMetadata("ca/spottedleaf/starlight/mixin/common/blockstate/BlockStateBaseMixin",
                new HashMap<>(), blockStateMethods, blockStateMethodAnns);
        assertFalse(blockStateMethods.containsKey("initLightAccessState"),
                "Unprefixed public initLightAccessState must be replaced by scalablelux$initLightAccessState");
        Integer initAccess = blockStateMethods.get("scalablelux$initLightAccessState");
        assertNotNull(initAccess, "BlockStateBaseMixin must declare scalablelux$initLightAccessState");
        assertTrue((initAccess & Opcodes.ACC_PRIVATE) != 0, "scalablelux$initLightAccessState must be private");
        assertTrue(blockStateMethodAnns.getOrDefault("scalablelux$initLightAccessState", Set.of()).contains(INJECT_DESC));

        // LevelLightEngineMixin: @Mutable @Final @Shadow fields + private scalablelux$construct
        Map<String, Set<String>> lightEngineFieldAnns = new HashMap<>();
        Map<String, Integer> lightEngineMethods = new HashMap<>();
        Map<String, Set<String>> lightEngineMethodAnns = new HashMap<>();
        inspectMemberMetadata("ca/spottedleaf/starlight/mixin/common/lightengine/LevelLightEngineMixin",
                lightEngineFieldAnns, lightEngineMethods, lightEngineMethodAnns);
        for (String field : List.of("blockEngine", "skyEngine")) {
            Set<String> anns = lightEngineFieldAnns.getOrDefault(field, Set.of());
            assertTrue(anns.contains(SHADOW_DESC), "LevelLightEngineMixin." + field + " must have @Shadow");
            assertTrue(anns.contains(FINAL_DESC), "LevelLightEngineMixin." + field + " must have @Final");
            assertTrue(anns.contains(MUTABLE_DESC), "LevelLightEngineMixin." + field + " must have @Mutable");
        }
        assertFalse(lightEngineMethods.containsKey("construct"),
                "Unprefixed public construct must be replaced by scalablelux$construct");
        Integer constructAccess = lightEngineMethods.get("scalablelux$construct");
        assertNotNull(constructAccess, "LevelLightEngineMixin must declare scalablelux$construct");
        assertTrue((constructAccess & Opcodes.ACC_PRIVATE) != 0, "scalablelux$construct must be private");
        assertTrue(lightEngineMethodAnns.getOrDefault("scalablelux$construct", Set.of()).contains(INJECT_DESC));

        // LevelChunkMixin: private scalablelux$onTransitionToFull + preserved skipLightSources
        Map<String, Integer> levelChunkMethods = new HashMap<>();
        Map<String, Set<String>> levelChunkMethodAnns = new HashMap<>();
        inspectMemberMetadata("ca/spottedleaf/starlight/mixin/common/chunk/LevelChunkMixin",
                new HashMap<>(), levelChunkMethods, levelChunkMethodAnns);
        Integer transitionAccess = levelChunkMethods.get("scalablelux$onTransitionToFull");
        assertNotNull(transitionAccess, "LevelChunkMixin must declare scalablelux$onTransitionToFull");
        assertTrue((transitionAccess & Opcodes.ACC_PRIVATE) != 0, "scalablelux$onTransitionToFull must be private");
        assertTrue(levelChunkMethodAnns.getOrDefault("scalablelux$onTransitionToFull", Set.of()).contains(INJECT_DESC));
        assertTrue(levelChunkMethodAnns.getOrDefault("skipLightSources", Set.of()).contains(WRAP_OPERATION_DESC),
                "LevelChunkMixin must preserve skipLightSources with @WrapOperation");
    }

    private static void inspectMemberMetadata(
            final String internalName,
            final Map<String, Set<String>> fieldAnns,
            final Map<String, Integer> methodAccess,
            final Map<String, Set<String>> methodAnns
    ) throws IOException {
        new ClassReader(readClassBytes(internalName)).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public FieldVisitor visitField(int access, String name, String descriptor, String signature, Object value) {
                Set<String> anns = fieldAnns.computeIfAbsent(name, k -> new HashSet<>());
                return new FieldVisitor(Opcodes.ASM9) {
                    @Override
                    public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                        if (visible) {
                            anns.add(desc);
                        }
                        return null;
                    }
                };
            }

            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                methodAccess.put(name, access);
                Set<String> anns = methodAnns.computeIfAbsent(name, k -> new HashSet<>());
                return new MethodVisitor(Opcodes.ASM9) {
                    @Override
                    public AnnotationVisitor visitAnnotation(String desc, boolean visible) {
                        if (visible) {
                            anns.add(desc);
                        }
                        return null;
                    }
                };
            }
        }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
    }

    @Test
    void worldGenRegionMixinGuardsHasChunkAndNullChunkBeforeIsLightCorrect() throws Exception {
        byte[] bytes = readClassBytes("ca/spottedleaf/starlight/mixin/common/world/WorldGenRegionMixin");
        for (String targetMethod : List.of("getBrightness", "getRawBrightness")) {
            List<String> events = new ArrayList<>();
            new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                    if (!targetMethod.equals(name)) {
                        return null;
                    }
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                            if ("hasChunk".equals(mName) && "(II)Z".equals(mDesc)) {
                                events.add("hasChunk");
                            } else if ("getChunk".equals(mName) && "(II)Lnet/minecraft/world/level/chunk/ChunkAccess;".equals(mDesc)) {
                                events.add("getChunk");
                            } else if ("isLightCorrect".equals(mName) && "()Z".equals(mDesc)) {
                                events.add("isLightCorrect");
                            }
                        }

                        @Override
                        public void visitJumpInsn(int opcode, Label label) {
                            if (opcode == Opcodes.IFNULL || opcode == Opcodes.IFNONNULL) {
                                events.add("nullCheck");
                            }
                        }
                    };
                }
            }, 0);

            int hasChunkIdx = events.indexOf("hasChunk");
            int getChunkIdx = events.indexOf("getChunk");
            int lightCorrectIdx = events.indexOf("isLightCorrect");
            assertTrue(hasChunkIdx >= 0, targetMethod + " must invoke hasChunk(II)Z");
            assertTrue(getChunkIdx > hasChunkIdx, targetMethod + " must check hasChunk before calling getChunk: " + events);
            assertTrue(lightCorrectIdx > getChunkIdx, targetMethod + " must check isLightCorrect after getChunk: " + events);
            boolean hasNullCheckBetween = events.subList(getChunkIdx + 1, lightCorrectIdx).contains("nullCheck");
            assertTrue(hasNullCheckBetween, targetMethod + " must null-check chunk before calling isLightCorrect: " + events);
        }
    }

    @Test
    void chunkMixinsPropagateAndDelegateHighestNonEmptySkySection() throws Exception {
        // 1. LevelChunkMixin.scalablelux$onTransitionToFull copies highestNonEmptySkySection
        List<String> transitionCalls = new ArrayList<>();
        new ClassReader(readClassBytes("ca/spottedleaf/starlight/mixin/common/chunk/LevelChunkMixin")).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if (!"scalablelux$onTransitionToFull".equals(name)) {
                    return null;
                }
                return new MethodVisitor(Opcodes.ASM9) {
                    @Override
                    public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                        transitionCalls.add(mName + mDesc);
                    }
                };
            }
        }, 0);
        assertTrue(transitionCalls.contains("scalablelux$getHighestNonEmptySkySection()I"),
                "LevelChunkMixin must read protoChunk highestNonEmptySkySection");
        assertTrue(transitionCalls.contains("scalablelux$setHighestNonEmptySkySection(I)V"),
                "LevelChunkMixin must copy highestNonEmptySkySection to LevelChunk");

        // 2. ImposterProtoChunkMixin delegates highestNonEmptySkySection get/set & usingStarlight to wrapped
        Map<String, Boolean> imposterDelegatesWrapped = new HashMap<>();
        new ClassReader(readClassBytes("ca/spottedleaf/starlight/mixin/common/chunk/ImposterProtoChunkMixin")).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                String sig = name + descriptor;
                if (!Set.of(
                        "scalablelux$getHighestNonEmptySkySection()I",
                        "scalablelux$setHighestNonEmptySkySection(I)V",
                        "scalablelux$usingStarlight()Z"
                ).contains(sig)) {
                    return null;
                }
                return new MethodVisitor(Opcodes.ASM9) {
                    boolean readWrapped;
                    boolean invokedTarget;

                    @Override
                    public void visitFieldInsn(int opcode, String owner, String fName, String fDesc) {
                        if (opcode == Opcodes.GETFIELD && "wrapped".equals(fName)) {
                            readWrapped = true;
                        }
                    }

                    @Override
                    public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                        if (name.equals(mName) && descriptor.equals(mDesc)) {
                            invokedTarget = true;
                        }
                    }

                    @Override
                    public void visitEnd() {
                        imposterDelegatesWrapped.put(sig, readWrapped && invokedTarget);
                    }
                };
            }
        }, 0);
        assertEquals(Boolean.TRUE, imposterDelegatesWrapped.get("scalablelux$getHighestNonEmptySkySection()I"),
                "ImposterProtoChunkMixin must delegate scalablelux$getHighestNonEmptySkySection to wrapped");
        assertEquals(Boolean.TRUE, imposterDelegatesWrapped.get("scalablelux$setHighestNonEmptySkySection(I)V"),
                "ImposterProtoChunkMixin must delegate scalablelux$setHighestNonEmptySkySection to wrapped");
        assertEquals(Boolean.TRUE, imposterDelegatesWrapped.get("scalablelux$usingStarlight()Z"),
                "ImposterProtoChunkMixin must delegate scalablelux$usingStarlight to wrapped");

        // 3. EmptyLevelChunkMixin overrides scalablelux$setHighestNonEmptySkySection(I)V as no-op
        AtomicBoolean emptyOverridesSetter = new AtomicBoolean(false);
        new ClassReader(readClassBytes("ca/spottedleaf/starlight/mixin/common/chunk/EmptyLevelChunkMixin")).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if ("scalablelux$setHighestNonEmptySkySection".equals(name) && "(I)V".equals(descriptor)) {
                    emptyOverridesSetter.set(true);
                }
                return null;
            }
        }, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
        assertTrue(emptyOverridesSetter.get(), "EmptyLevelChunkMixin must override scalablelux$setHighestNonEmptySkySection(I)V");
    }

    @Test
    void clientPacketListenerMixinDisablesMarkDirtyOnInitialLoadAndGuardsLevelAndEmptyChunk() throws Exception {
        byte[] bytes = readClassBytes("ca/spottedleaf/starlight/mixin/client/multiplayer/ClientPacketListenerMixin");
        Set<String> hooksRequiringLevelGuard = Set.of(
                "starlightCallUpdateImmediately",
                "loadLightDataHook",
                "unloadLightDataHook",
                "postChunkLoadHookRedirect",
                "postChunkLoadHook"
        );
        Map<String, Boolean> levelGuarded = new HashMap<>();
        AtomicBoolean checksEmptyLevelChunk = new AtomicBoolean(false);
        AtomicInteger applyLightDataMarkDirtyOpcode = new AtomicInteger(-1);

        new ClassReader(bytes).accept(new ClassVisitor(Opcodes.ASM9) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String descriptor, String signature, String[] exceptions) {
                if (!hooksRequiringLevelGuard.contains(name)) {
                    return null;
                }
                return new MethodVisitor(Opcodes.ASM9) {
                    boolean sawLevelRead;
                    boolean sawNullJumpAfterLevel;
                    int lastOpcode = -1;

                    @Override
                    public void visitInsn(int opcode) {
                        lastOpcode = opcode;
                    }

                    @Override
                    public void visitIntInsn(int opcode, int operand) {
                        lastOpcode = opcode;
                    }

                    @Override
                    public void visitVarInsn(int opcode, int varIndex) {
                        lastOpcode = opcode;
                    }

                    @Override
                    public void visitFieldInsn(int opcode, String owner, String fName, String fDesc) {
                        if (opcode == Opcodes.GETFIELD && "level".equals(fName)) {
                            sawLevelRead = true;
                        }
                        lastOpcode = opcode;
                    }

                    @Override
                    public void visitTypeInsn(int opcode, String type) {
                        if ("postChunkLoadHook".equals(name)
                                && opcode == Opcodes.INSTANCEOF
                                && "net/minecraft/world/level/chunk/EmptyLevelChunk".equals(type)) {
                            checksEmptyLevelChunk.set(true);
                        }
                        lastOpcode = opcode;
                    }

                    @Override
                    public void visitJumpInsn(int opcode, Label label) {
                        if (sawLevelRead && (opcode == Opcodes.IFNULL || opcode == Opcodes.IFNONNULL)) {
                            sawNullJumpAfterLevel = true;
                        }
                        lastOpcode = opcode;
                    }

                    @Override
                    public void visitLdcInsn(Object value) {
                        lastOpcode = Opcodes.LDC;
                    }

                    @Override
                    public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isInterface) {
                        if ("postChunkLoadHook".equals(name)
                                && "applyLightData".equals(mName)
                                && "(IILnet/minecraft/network/protocol/game/ClientboundLightUpdatePacketData;Z)V".equals(mDesc)) {
                            applyLightDataMarkDirtyOpcode.set(lastOpcode);
                        }
                        lastOpcode = opcode;
                    }

                    @Override
                    public void visitEnd() {
                        levelGuarded.put(name, sawNullJumpAfterLevel);
                    }
                };
            }
        }, 0);

        for (String hook : hooksRequiringLevelGuard) {
            assertEquals(Boolean.TRUE, levelGuarded.get(hook),
                    "ClientPacketListenerMixin." + hook + " must guard this.level != null");
        }
        assertTrue(checksEmptyLevelChunk.get(),
                "ClientPacketListenerMixin.postChunkLoadHook must guard against EmptyLevelChunk");
        assertEquals(Opcodes.ICONST_0, applyLightDataMarkDirtyOpcode.get(),
                "ClientPacketListenerMixin.postChunkLoadHook must pass markDirty=false (ICONST_0) to applyLightData");
    }

    @Test
    void neoforgeModsTomlExpandsVersionAndDeclaresSableIncompatible() throws Exception {
        List<String> matchingTomls = new ArrayList<>();
        Enumeration<URL> urls = ScalableLuxMixinCompatTest.class.getClassLoader().getResources("META-INF/neoforge.mods.toml");
        while (urls.hasMoreElements()) {
            try (InputStream in = urls.nextElement().openStream()) {
                String content = new String(in.readAllBytes(), StandardCharsets.UTF_8);
                if (content.contains("modId=\"scalablelux\"")) {
                    matchingTomls.add(content);
                }
            }
        }
        assertEquals(1, matchingTomls.size(),
                "Expected exactly one META-INF/neoforge.mods.toml declaring modId=\"scalablelux\" on test classpath");
        String toml = matchingTomls.get(0);
        assertFalse(toml.contains("${"), "Processed neoforge.mods.toml must not contain unexpanded placeholders");
        assertTrue(toml.contains("modId=\"scalablelux\""), "neoforge.mods.toml must declare modId scalablelux");
        assertFalse(toml.contains("version=\"\""), "Processed neoforge.mods.toml must have non-empty version");

        List<Map<String, String>> dependencies = parseArrayTables(toml, "dependencies.scalablelux");
        assertTrue(dependencies.size() >= 3, "Expected neoforge, minecraft, and sable dependency entries");

        Map<String, String> sableDep = dependencies.stream()
                .filter(dep -> "sable".equals(dep.get("modId")))
                .findFirst()
                .orElse(null);
        assertNotNull(sableDep, "neoforge.mods.toml must declare a [[dependencies.scalablelux]] block for sable");
        assertEquals("incompatible", sableDep.get("type"));
        assertEquals("*", sableDep.get("versionRange"));
        assertEquals("BOTH", sableDep.get("side"));
        String reason = sableDep.get("reason");
        assertNotNull(reason, "Sable incompatibility entry must include a diagnostic reason");
        assertFalse(reason.isBlank(), "Sable incompatibility reason must not be blank");
    }

    private static List<Map<String, String>> parseArrayTables(final String toml, final String tableName) {
        List<Map<String, String>> tables = new ArrayList<>();
        Map<String, String> current = null;
        Pattern kvPattern = Pattern.compile("^([A-Za-z0-9_]+)\\s*=\\s*\"([^\"]*)\"\\s*$");
        for (String rawLine : toml.split("\\R")) {
            String line = rawLine.trim();
            if (line.isEmpty() || line.startsWith("#")) {
                continue;
            }
            if (line.startsWith("[[") && line.endsWith("]]")) {
                String header = line.substring(2, line.length() - 2).trim();
                if (tableName.equals(header)) {
                    current = new LinkedHashMap<>();
                    tables.add(current);
                } else {
                    current = null;
                }
                continue;
            }
            if (current != null) {
                Matcher matcher = kvPattern.matcher(line);
                if (matcher.matches()) {
                    current.put(matcher.group(1), matcher.group(2));
                }
            }
        }
        return tables;
    }

    @Test
    void accessTransformerContainsExactSixRequiredEntriesAndTargetsResolve() throws Exception {
        String cfg = readResourceText("META-INF/accesstransformer.cfg");
        Set<String> actualEntries = new LinkedHashSet<>();
        for (String rawLine : cfg.split("\\R")) {
            String line = rawLine.trim();
            if (!line.isEmpty() && !line.startsWith("#")) {
                actualEntries.add(line);
            }
        }

        Set<String> expectedEntries = Set.of(
                "public net.minecraft.world.level.chunk.LevelChunkSection states",
                "public net.minecraft.world.level.chunk.PalettedContainer get(I)Ljava/lang/Object;",
                "public net.minecraft.server.level.ChunkMap mainThreadExecutor",
                "public net.minecraft.server.level.ChunkMap getVisibleChunkIfPresent(J)Lnet/minecraft/server/level/ChunkHolder;",
                "public-f net.minecraft.world.level.lighting.LevelLightEngine blockEngine",
                "public-f net.minecraft.world.level.lighting.LevelLightEngine skyEngine"
        );
        assertEquals(expectedEntries, actualEntries,
                "accesstransformer.cfg must contain exactly the 6 required MC 26.4 entries");

        Field statesField = LevelChunkSection.class.getDeclaredField("states");
        assertNotNull(statesField);

        Method palettedGet = PalettedContainer.class.getDeclaredMethod("get", int.class);
        assertNotNull(palettedGet);

        Field mainThreadExecutorField = ChunkMap.class.getDeclaredField("mainThreadExecutor");
        assertNotNull(mainThreadExecutorField);

        Method getVisibleChunk = ChunkMap.class.getDeclaredMethod("getVisibleChunkIfPresent", long.class);
        assertNotNull(getVisibleChunk);

        Field blockEngineField = LevelLightEngine.class.getDeclaredField("blockEngine");
        Field skyEngineField = LevelLightEngine.class.getDeclaredField("skyEngine");
        assertNotNull(blockEngineField);
        assertNotNull(skyEngineField);
    }
}
