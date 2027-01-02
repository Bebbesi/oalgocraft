package com.latexcraft.compat;

import com.latexcraft.LatexCraft;
import java.io.IOException;
import java.lang.classfile.Attribute;
import java.lang.classfile.Attributes;
import java.lang.classfile.ClassFile;
import java.lang.classfile.ClassModel;
import java.lang.classfile.constantpool.ClassEntry;
import java.lang.classfile.constantpool.ConstantPool;
import java.lang.classfile.constantpool.MemberRefEntry;
import java.lang.classfile.constantpool.NameAndTypeEntry;
import java.lang.classfile.constantpool.PoolEntry;
import java.lang.classfile.constantpool.Utf8Entry;
import java.lang.classfile.attribute.RuntimeInvisibleAnnotationsAttribute;
import java.lang.classfile.attribute.RuntimeVisibleAnnotationsAttribute;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;

/**
 * Shared JDK 25 {@link ClassFile} bytecode &amp; constant-pool inspector used by the LatexCraft
 * optional-mod compatibility isolation test suite.
 */
final class CompatBytecodeInspector {

    static final String PREFIX_FBXSKINS = "dev/fbxskins/";
    static final String PREFIX_CURIOS = "top/theillusivec4/curios/";
    static final String PREFIX_CURIOS_VENDOR = "top/theillusivec4/";
    static final String PREFIX_IF_MAIN = "com/buuz135/industrial/";
    static final String PREFIX_IF_LEGACY = "com/buuz135/industrialforegoing/";
    static final String PREFIX_TITANIUM = "com/hrznstudio/titanium/";
    static final String PREFIX_JEI = "mezz/jei/";
    static final String PREFIX_IRIS = "net/irisshaders/";

    static final List<String> ALL_OPTIONAL_PREFIXES = List.of(
            PREFIX_FBXSKINS,
            PREFIX_CURIOS_VENDOR,
            PREFIX_IF_MAIN,
            PREFIX_IF_LEGACY,
            PREFIX_TITANIUM,
            PREFIX_JEI
    );

    /** Dedicated soft-bridge classes allowed to reference {@code dev.fbxskins.*}. */
    static final Set<String> ALLOWED_FBX_BRIDGE_BASES = Set.of(
            "com/latexcraft/client/fbx/FbxSkinsRuntime",
            "com/latexcraft/client/fbx/mixin/FbxSkinRendererMixin"
    );

    /** Dedicated soft-bridge classes allowed to reference {@code top.theillusivec4.curios.*}. */
    static final Set<String> ALLOWED_CURIOS_BRIDGE_BASES = Set.of(
            "com/latexcraft/compat/curios/CuriosCompatBridge",
            "com/latexcraft/client/fbx/CuriosWearableReader",
            "com/latexcraft/leash/CollarCuriosBridge$CuriosImpl"
    );

    /** Dedicated {@code @JeiPlugin} clusters allowed to reference {@code mezz.jei.*}. */
    static final Set<String> ALLOWED_JEI_PLUGIN_BASES = Set.of(
            // V1 JEI plugin cluster
            "com/latexcraft/compat/jei/LatexCraftJeiPlugin",
            "com/latexcraft/compat/jei/VulcanizerRecipeCategory",
            "com/latexcraft/compat/jei/LatexTapRecipeCategory",
            "com/latexcraft/compat/jei/client/LatexJeiClientBridge",
            // V3 Wave 1 machine JEI plugin clusters (.client.jei — zero @EventBusSubscriber/@Mod)
            "com/latexcraft/v3/machine/foundry/client/jei/FoundryLaminatorJeiPlugin",
            "com/latexcraft/v3/machine/foundry/client/jei/MoltenAlloyingRecipeCategory",
            "com/latexcraft/v3/machine/foundry/client/jei/LaminatingRecipeCategory",
            "com/latexcraft/v3/machine/refinery/client/jei/RefineryJeiPlugin",
            "com/latexcraft/v3/machine/refinery/client/jei/PolymerCentrifugeJeiCategory",
            "com/latexcraft/v3/machine/refinery/client/jei/CuringAutoclaveJeiCategory",
            "com/latexcraft/v3/machine/synthesis/client/jei/SynthesisMachinesJeiPlugin",
            "com/latexcraft/v3/machine/synthesis/client/jei/BioSynthesisRecipeCategory",
            "com/latexcraft/v3/machine/synthesis/client/jei/LatexInfusionRecipeCategory",
            "com/latexcraft/v3/machine/synthesis/client/jei/VacuumCondenserRecipeCategory",
            "com/latexcraft/v3/machine/synthesis/client/jei/SynthesisJeiClientBridge",
            "com/latexcraft/v3/machine/vulcanizer/client/jei/VulcanizerExtruderJeiPlugin",
            "com/latexcraft/v3/machine/vulcanizer/client/jei/IndustrialVulcanizerRecipeCategory",
            "com/latexcraft/v3/machine/vulcanizer/client/jei/PolymerExtruderRecipeCategory"
    );

    /** Mapping from guarded bridge base name to the sole facade class permitted to invoke it. */
    static final Map<String, String> BRIDGE_TO_SOLE_GUARDED_CALLER = Map.of(
            "com/latexcraft/client/fbx/FbxSkinsRuntime", "com/latexcraft/client/fbx/FbxSkinsBridge",
            "com/latexcraft/compat/curios/CuriosCompatBridge", "com/latexcraft/compat/curios/CuriosCompat",
            "com/latexcraft/client/fbx/CuriosWearableReader", "com/latexcraft/client/fbx/FbxWearableRenderData",
            "com/latexcraft/leash/CollarCuriosBridge$CuriosImpl", "com/latexcraft/leash/CollarCuriosBridge"
    );

    private static final Pattern DESCRIPTOR_OBJECT_TYPE = Pattern.compile("L([a-zA-Z0-9_/$]+);");

    private static volatile List<ClassAudit> cachedAudits;

    private CompatBytecodeInspector() {}

    record ClassAudit(
            String internalName,
            Path classFilePath,
            Set<String> referencedInternalClasses,
            Set<String> utf8Entries,
            Set<String> annotationDescriptors,
            boolean callsModListIsLoaded
    ) {
        boolean hasConstantPoolRefWithPrefix(String slashPrefix) {
            for (String cls : referencedInternalClasses) {
                if (cls.startsWith(slashPrefix)) {
                    return true;
                }
            }
            for (String utf8 : utf8Entries) {
                if (utf8.contains(slashPrefix)) {
                    return true;
                }
            }
            return false;
        }

        boolean hasAnnotation(String descriptor) {
            return annotationDescriptors.contains(descriptor);
        }

        List<String> matchingRefs(String slashPrefix) {
            List<String> hits = new ArrayList<>();
            for (String cls : referencedInternalClasses) {
                if (cls.startsWith(slashPrefix)) {
                    hits.add("class:" + cls);
                }
            }
            if (hits.isEmpty()) {
                for (String utf8 : utf8Entries) {
                    if (utf8.contains(slashPrefix)) {
                        hits.add("utf8:" + utf8);
                    }
                }
            }
            Collections.sort(hits);
            return hits;
        }
    }

    static boolean matchesBaseOrInner(String internalName, String baseName) {
        return internalName.equals(baseName) || internalName.startsWith(baseName + "$");
    }

    static boolean matchesAnyBaseOrInner(String internalName, Set<String> bases) {
        for (String base : bases) {
            if (matchesBaseOrInner(internalName, base)) {
                return true;
            }
        }
        return false;
    }

    static Path locateProjectRoot() {
        // 1. Derive from LatexCraft.class code source (.../build/classes/java/main)
        try {
            URI uri = LatexCraft.class.getProtectionDomain().getCodeSource().getLocation().toURI();
            Path cur = Path.of(uri).toAbsolutePath().normalize();
            for (int i = 0; i < 8 && cur != null; i++) {
                if (Files.isRegularFile(cur.resolve("build.gradle"))
                        && Files.isDirectory(cur.resolve("src/main/resources"))) {
                    return cur;
                }
                cur = cur.getParent();
            }
        } catch (Exception ignored) {
        }

        // 2. Fallback: walk upward from user.dir
        Path cur = Path.of("").toAbsolutePath().normalize();
        for (int i = 0; i < 8 && cur != null; i++) {
            if (Files.isRegularFile(cur.resolve("build.gradle"))
                    && Files.isDirectory(cur.resolve("src/main/resources"))) {
                return cur;
            }
            cur = cur.getParent();
        }
        throw new IllegalStateException("Could not locate LatexCraft project root containing build.gradle");
    }

    static Path locateMainClassesDir() {
        Path root = locateProjectRoot();
        Path classesDir = root.resolve("build/classes/java/main");
        if (!Files.isDirectory(classesDir)) {
            throw new IllegalStateException("Compiled classes directory not found: " + classesDir);
        }
        return classesDir;
    }

    static List<ClassAudit> scanAllMainClasses() throws IOException {
        List<ClassAudit> existing = cachedAudits;
        if (existing != null) {
            return existing;
        }

        Path classesDir = locateMainClassesDir();
        ClassFile cf = ClassFile.of();
        List<Path> classFiles;
        try (Stream<Path> walk = Files.walk(classesDir)) {
            classFiles = walk
                    .filter(Files::isRegularFile)
                    .filter(p -> p.getFileName().toString().endsWith(".class"))
                    .sorted(Comparator.comparing(Path::toString))
                    .toList();
        }

        List<ClassAudit> audits = new ArrayList<>(classFiles.size());
        for (Path file : classFiles) {
            ClassModel model = cf.parse(file);
            audits.add(auditClass(model, file));
        }

        List<ClassAudit> immutable = Collections.unmodifiableList(audits);
        cachedAudits = immutable;
        return immutable;
    }

    private static ClassAudit auditClass(ClassModel model, Path file) {
        String selfName = model.thisClass().asInternalName();
        Set<String> refClasses = new LinkedHashSet<>();
        Set<String> utf8s = new LinkedHashSet<>();
        Set<String> annotations = new LinkedHashSet<>();
        boolean callsModListIsLoaded = false;

        ConstantPool cp = model.constantPool();
        for (PoolEntry entry : cp) {
            if (entry instanceof ClassEntry ce) {
                String internal = ce.asInternalName();
                if (!internal.equals(selfName)) {
                    addInternalOrArrayClass(refClasses, internal);
                }
            } else if (entry instanceof Utf8Entry ue) {
                String val = ue.stringValue();
                utf8s.add(val);
                Matcher m = DESCRIPTOR_OBJECT_TYPE.matcher(val);
                while (m.find()) {
                    String internal = m.group(1);
                    if (!internal.equals(selfName)) {
                        refClasses.add(internal);
                    }
                }
            } else if (entry instanceof MemberRefEntry mre) {
                String owner = mre.owner().asInternalName();
                NameAndTypeEntry nat = mre.nameAndType();
                if ("net/neoforged/fml/ModList".equals(owner)
                        && "isLoaded".equals(nat.name().stringValue())) {
                    callsModListIsLoaded = true;
                }
            }
        }

        for (Attribute<?> attr : model.attributes()) {
            if (attr instanceof RuntimeVisibleAnnotationsAttribute rva) {
                rva.annotations().forEach(a -> annotations.add(a.className().stringValue()));
            } else if (attr instanceof RuntimeInvisibleAnnotationsAttribute ria) {
                ria.annotations().forEach(a -> annotations.add(a.className().stringValue()));
            }
        }

        // Also check Attributes.runtimeVisibleAnnotations explicitly for completeness
        model.findAttribute(Attributes.runtimeVisibleAnnotations())
                .ifPresent(rva -> rva.annotations().forEach(a -> annotations.add(a.className().stringValue())));

        return new ClassAudit(
                selfName,
                file,
                Collections.unmodifiableSet(refClasses),
                Collections.unmodifiableSet(utf8s),
                Collections.unmodifiableSet(annotations),
                callsModListIsLoaded
        );
    }

    private static void addInternalOrArrayClass(Set<String> dest, String internal) {
        if (internal.startsWith("[")) {
            Matcher m = DESCRIPTOR_OBJECT_TYPE.matcher(internal);
            while (m.find()) {
                dest.add(m.group(1));
            }
        } else {
            dest.add(internal);
        }
    }

    /**
     * Computes the transitive closure of compiled LatexCraft classes reachable under a specific
     * optional-mod combination.
     *
     * <p>Guarded bridge edges ({@code ModList.get().isLoaded(...)}) are traversed ONLY when the
     * corresponding optional mod is enabled in the matrix scenario, and the {@code @JeiPlugin}
     * entrypoint cluster is seeded ONLY when {@code jeiLoaded} is {@code true}.
     */
    static Set<String> computeReachableClasses(
            List<ClassAudit> audits,
            boolean ifLoaded,
            boolean curiosLoaded,
            boolean fbxLoaded,
            boolean jeiLoaded
    ) {
        Map<String, ClassAudit> byName = new HashMap<>(audits.size() * 2);
        for (ClassAudit a : audits) {
            byName.put(a.internalName(), a);
        }

        Set<String> visited = new LinkedHashSet<>();
        Queue<String> queue = new ArrayDeque<>();

        for (ClassAudit a : audits) {
            String name = a.internalName();
            boolean isFbxBridge = matchesAnyBaseOrInner(name, ALLOWED_FBX_BRIDGE_BASES);
            boolean isCuriosBridge = matchesAnyBaseOrInner(name, ALLOWED_CURIOS_BRIDGE_BASES);
            boolean isJeiCluster = matchesAnyBaseOrInner(name, ALLOWED_JEI_PLUGIN_BASES);

            // Core mod classes (everything outside inactive optional bridges/plugins) are always reachable.
            // Enabled JEI plugin cluster is seeded when JEI is loaded (JEI discovers @JeiPlugin).
            if ((!isFbxBridge && !isCuriosBridge && !isJeiCluster) || (jeiLoaded && isJeiCluster)) {
                if (visited.add(name)) {
                    queue.add(name);
                }
            }
        }

        while (!queue.isEmpty()) {
            String current = queue.poll();
            ClassAudit audit = byName.get(current);
            if (audit == null) {
                continue;
            }
            for (String target : audit.referencedInternalClasses()) {
                if (!byName.containsKey(target)) {
                    continue;
                }
                // Guarded conditional edges: only traverse into bridge when its optional mod is active
                if (!fbxLoaded && matchesAnyBaseOrInner(target, ALLOWED_FBX_BRIDGE_BASES)
                        && isSoleCaller(current, target)) {
                    continue;
                }
                if (!curiosLoaded && matchesAnyBaseOrInner(target, ALLOWED_CURIOS_BRIDGE_BASES)
                        && isSoleCaller(current, target)) {
                    continue;
                }
                if (visited.add(target)) {
                    queue.add(target);
                }
            }
        }

        return visited;
    }

    private static boolean isSoleCaller(String callerInternal, String targetInternal) {
        for (Map.Entry<String, String> entry : BRIDGE_TO_SOLE_GUARDED_CALLER.entrySet()) {
            if (matchesBaseOrInner(targetInternal, entry.getKey())
                    && matchesBaseOrInner(callerInternal, entry.getValue())) {
                return true;
            }
        }
        return false;
    }

    static Map<String, List<String>> findReferencedOptionalPrefixes(
            List<ClassAudit> audits,
            Set<String> reachableInternalNames
    ) {
        Map<String, ClassAudit> byName = new HashMap<>(audits.size() * 2);
        for (ClassAudit a : audits) {
            byName.put(a.internalName(), a);
        }

        Map<String, List<String>> hitsByPrefix = new LinkedHashMap<>();
        for (String prefix : ALL_OPTIONAL_PREFIXES) {
            hitsByPrefix.put(prefix, new ArrayList<>());
        }

        for (String name : reachableInternalNames) {
            ClassAudit audit = byName.get(name);
            if (audit == null) {
                continue;
            }
            for (String prefix : ALL_OPTIONAL_PREFIXES) {
                if (audit.hasConstantPoolRefWithPrefix(prefix)) {
                    hitsByPrefix.get(prefix).add(name);
                }
            }
        }
        return hitsByPrefix;
    }
}
