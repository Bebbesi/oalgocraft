#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x RAM/index/reload-leak patcher (s70-ram-3, MC 26.4 / Java 25).

Targets (pass --mods <dir> or individual JAR paths; AlmostReliable-Suite audited clean -> untouched):
  1. KubeJS-Suite-26.4.jar
     - KubeJSReloadPerf26: add public static void oalgo$clearIndex() clearing all 7 strong static
       collections (inputIndex, outputIndex, alwaysInputs, alwaysOutputs, largeInputs, largeOutputs,
       dirtyRecipes) plus lastEvent/lastSize/indexFailed. (Leaves forEachReplace untouched so 100%
       commutative with #1308 patch_opt_jei_kubejs_au_26_4.py.)
     - RecipesKubeEvent: call KubeJSReloadPerf26.oalgo$clearIndex() at end of finishEvent() and in a
       try/finally around post(RegistryOps, Map) so ~75k+ KubeRecipe objects (plus JsonObjects and
       Ingredients) are released immediately after startup/reload instead of staying pinned forever.
  2. JEI-Suite-26.4.jar
     - LuceneSearchStorage: tighten LRUQueryCache from 128 entries / min(4 MiB, maxMem/160) down to
       32 entries / min(512 KiB, maxMem/640) per index; add public synchronized void oalgo$close()
       releasing queryCache, DirectoryReader, IndexSearcher, ByteBuffersDirectory, pending, valueIds,
       values, and freeValueIds.
     - LimitedStringStorage & RemovalFallbackSearchStorage: add public void oalgo$close() clearing
       backing maps and cascading oalgo$close() down to LuceneSearchStorage.
     - OalgoEmptySearchStorage + OalgoSearchLifecycle (compiled with javac --release 25):
       * Shared stateless empty ISearchStorage/builder for SearchMode.DISABLED indexes (avoids
         allocating 4 unused Lucene ByteBuffersDirectory + LRUQueryCache + IndexWriter/Reader/Searcher
         instances under default jei-client.ini).
       * WeakReference<ElementSearch> registry closing all tracked ElementSearch Lucene indexes on
         JeiStarter.stop() and closing replaced PrefixedSearchables immediately on rebuild.
     - ElementSearch: route PrefixInfo.createStorageBuilder() through
       OalgoSearchLifecycle.createStorageBuilderOrEmpty(PrefixInfo) (zero-alloc for DISABLED modes),
       close replaced PrefixedSearchables after prefixedSearchables.put(...), register in <init>,
       and add public void oalgo$closeAll().
     - JustEnoughBreeding ClientRecipeCache: add public static void oalgo$clear() resetting
       CLIENT_RECIPE_MAP = RecipeMap.EMPTY (drops entire server RecipeMap on logout/JEI stop).
     - JustEnoughBreeding ClientUtils: add public static void oalgo$clear() clearing ENTITY_CACHE
       and CREATION_TIMES (drops fake LivingEntity -> ClientLevel refs immediately on JEI stop).
     - JeiStarter.stop(): invoke OalgoSearchLifecycle.onJeiStopped() right after
       Internal.onRuntimeStopped() (closes Lucene indexes + clears JEB ClientRecipeCache, JEB
       ClientUtils, and JEP VillagerCache).
  3. FTB-Suite-26.4.jar
     - WrappedQuestCache.clear(): also clear wrappedQuestsCache (previously kept every WrappedQuest
       alive after clear() until next JEI rebuild).
     - WrappedLootCrateCache.refresh(): also clear wrappedLootCratesCache (preserves crateStacks so
       preRebuild can still remove old crate stacks from JEI).
     - FaceIcon.getFace(GameProfile, boolean): cap CACHE insertion at 512 entries to prevent unbounded
       UUID -> FaceIcon retention on large multiplayer servers.
     - ClientQuestFile: add public static void oalgo$clearOnLogout() calling clearCachedData() (to
       preserve persistedData), then nulling questScreen and resetting selfTeamData = TeamData.NONE.
     - FTBQuestsClientEventHandler.onPlayerLogout(): invoke ClientQuestFile.oalgo$clearOnLogout().

Hard invariants:
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES).
  - CheckClassAdapter + Analyzer(BasicVerifier) + duplicate (name, desc) member check on all outputs.
  - Preserve ZIP_STORED for META-INF/jarjar/*.jar and directories; strip META-INF/*.SF/.RSA/.DSA/.EC.
  - Supports --check <jar-or-dir>..., --apply <jar-or-dir>..., --mods <dir>, --asm-dir <dir>.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_jars,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

MARKER_NAME = "oalgo$s70Ram3Patched"
MARKER_BYTES = MARKER_NAME.encode("ascii")

KJS_JAR = "KubeJS-Suite-26.4.jar"
JEI_JAR = "JEI-Suite-26.4.jar"
FTB_JAR = "FTB-Suite-26.4.jar"
ALL_TARGETS = (KJS_JAR, JEI_JAR, FTB_JAR)

MARKED_CLASSES: dict[str, str] = {
    KJS_JAR: "dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26.class",
    JEI_JAR: "mezz/jei/common/search/LuceneSearchStorage.class",
    FTB_JAR: "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedQuestCache.class",
}

OALGO_EMPTY_STORAGE_JAVA = r"""
package mezz.jei.common.search;

import java.util.Collection;
import java.util.function.Consumer;
import mezz.jei.api.search.ISearchStorage;
import mezz.jei.api.search.ISearchStorageBuilder;

public final class OalgoEmptySearchStorage<T> implements ISearchStorage<T>, ISearchStorageBuilder<T> {
    @SuppressWarnings("rawtypes")
    public static final OalgoEmptySearchStorage INSTANCE = new OalgoEmptySearchStorage();

    private OalgoEmptySearchStorage() {}

    @Override
    public void getSearchResults(String token, Consumer<Collection<T>> consumer) {}

    @Override
    public void getAllElements(Consumer<Collection<T>> consumer) {}

    @Override
    public void put(String key, T value) {}

    @Override
    public boolean supportsDeletion() {
        return true;
    }

    @Override
    public boolean removeAll(Collection<T> values) {
        return true;
    }

    @Override
    public ISearchStorage<T> build() {
        return this;
    }

    @Override
    public String statistics() {
        return "OalgoEmptySearchStorage (disabled)";
    }
}
"""

OALGO_SEARCH_LIFECYCLE_JAVA = r"""
package mezz.jei.common.search;

import com.christofmeg.justenoughbreeding.client.ClientRecipeCache;
import com.christofmeg.justenoughbreeding.client.ClientUtils;
import com.mrbysco.justenoughprofessions.VillagerCache;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.List;
import mezz.jei.api.search.ISearchStorageBuilder;
import mezz.jei.common.config.SearchMode;
import mezz.jei.gui.search.ElementSearch;

public final class OalgoSearchLifecycle {
    private static final List<WeakReference<ElementSearch>> TRACKED = new ArrayList<>();

    private OalgoSearchLifecycle() {}

    @SuppressWarnings("unchecked")
    public static ISearchStorageBuilder createStorageBuilderOrEmpty(PrefixInfo prefixInfo) {
        if (prefixInfo != null && prefixInfo.getMode() == SearchMode.DISABLED) {
            return OalgoEmptySearchStorage.INSTANCE;
        }
        return prefixInfo.createStorageBuilder();
    }

    public static void track(ElementSearch search) {
        if (search == null) {
            return;
        }
        synchronized (TRACKED) {
            for (int i = TRACKED.size() - 1; i >= 0; i--) {
                ElementSearch existing = TRACKED.get(i).get();
                if (existing == null) {
                    TRACKED.remove(i);
                } else if (existing == search) {
                    return;
                }
            }
            TRACKED.add(new WeakReference<>(search));
        }
    }

    public static void closePrefixed(Object obj) {
        if (obj instanceof PrefixedSearchable<?, ?> ps) {
            closeStorage(ps.getSearchStorage());
        } else {
            closeStorage(obj);
        }
    }

    public static void closeStorage(Object storage) {
        if (storage == null || storage == OalgoEmptySearchStorage.INSTANCE) {
            return;
        }
        try {
            if (storage instanceof LimitedStringStorage<?> lss) {
                lss.oalgo$close();
            } else if (storage instanceof RemovalFallbackSearchStorage<?> rfss) {
                rfss.oalgo$close();
            } else if (storage instanceof LuceneSearchStorage<?> luc) {
                luc.oalgo$close();
            }
        } catch (Throwable ignored) {
        }
    }

    public static void closeAllTracked() {
        List<ElementSearch> snapshot;
        synchronized (TRACKED) {
            snapshot = new ArrayList<>(TRACKED.size());
            for (int i = TRACKED.size() - 1; i >= 0; i--) {
                ElementSearch es = TRACKED.get(i).get();
                if (es != null) {
                    snapshot.add(es);
                }
            }
            TRACKED.clear();
        }
        for (int i = 0; i < snapshot.size(); i++) {
            try {
                snapshot.get(i).oalgo$closeAll();
            } catch (Throwable ignored) {
            }
        }
    }

    public static void onJeiStopped() {
        closeAllTracked();
        try {
            ClientRecipeCache.oalgo$clear();
        } catch (Throwable ignored) {
        }
        try {
            ClientUtils.oalgo$clear();
        } catch (Throwable ignored) {
        }
        try {
            VillagerCache.clearCache();
        } catch (Throwable ignored) {
        }
    }
}
"""

PATCHER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public final class PatchS70Ram3 {
    static final String MARKER = "oalgo$s70Ram3Patched";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if (mode.equals("verify")) {
            verifyFile(Path.of(args[1]));
            return;
        }
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        switch (mode) {
            case "kjs" -> patchKubeJs(inDir, outDir);
            case "jei" -> patchJei(inDir, outDir);
            case "ftb" -> patchFtb(inDir, outDir);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
    }

    static ClassNode readClass(Path p) throws Exception {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        return cn;
    }

    static void checkNoDuplicateMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            if (!fields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + fn.name + fn.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + mn.name + mn.desc);
            }
        }
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Boolean.TRUE
            ));
        }
    }

    static void verifyBytes(byte[] bytes) {
        ClassReader crCheck = new ClassReader(bytes);
        ClassNode cnCheck = new ClassNode(Opcodes.ASM9);
        crCheck.accept(new CheckClassAdapter(cnCheck, false), 0);
        checkNoDuplicateMembers(cnCheck);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cnCheck.methods) {
            try {
                analyzer.analyze(cnCheck.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + cnCheck.name + "." + mn.name + mn.desc + ": " + ex.getMessage(), ex
                );
            }
        }
    }

    static void verifyFile(Path p) throws Exception {
        verifyBytes(Files.readAllBytes(p));
    }

    static void writeAndVerify(ClassNode cn, Path outFile) throws Exception {
        checkNoDuplicateMembers(cn);
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES!
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, out);
    }

    static void putStaticNull(InsnList ins, String owner, String name, String desc) {
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, name, desc));
    }

    // -------------------------------------------------------------------------
    // 1. KubeJS-Suite-26.4.jar
    // -------------------------------------------------------------------------
    static void patchKubeJs(Path inDir, Path outDir) throws Exception {
        String kpName = "dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26";
        ClassNode kp = readClass(inDir.resolve(kpName + ".class"));
        if (!hasMethod(kp, "oalgo$clearIndex", "()V")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearIndex", "()V", null, null);
            InsnList ins = m.instructions;
            putStaticNull(ins, kpName, "lastEvent", "Ljava/lang/ref/WeakReference;");
            ins.add(new InsnNode(Opcodes.ICONST_0));
            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, kpName, "lastSize", "I"));
            ins.add(new InsnNode(Opcodes.ICONST_0));
            ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, kpName, "indexFailed", "Z"));
            putStaticNull(ins, kpName, "inputIndex", "Ljava/util/IdentityHashMap;");
            putStaticNull(ins, kpName, "outputIndex", "Ljava/util/IdentityHashMap;");
            putStaticNull(ins, kpName, "alwaysInputs", "Ljava/util/ArrayList;");
            putStaticNull(ins, kpName, "alwaysOutputs", "Ljava/util/ArrayList;");
            putStaticNull(ins, kpName, "largeInputs", "Ljava/util/ArrayList;");
            putStaticNull(ins, kpName, "largeOutputs", "Ljava/util/ArrayList;");
            putStaticNull(ins, kpName, "dirtyRecipes", "Ljava/util/IdentityHashMap;");
            ins.add(new InsnNode(Opcodes.RETURN));
            kp.methods.add(m);
        }
        addMarker(kp);
        writeAndVerify(kp, outDir.resolve(kpName + ".class"));

        String rkeName = "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent";
        ClassNode rke = readClass(inDir.resolve(rkeName + ".class"));

        // 1b. Wrap post(RegistryOps, Map) in try/finally calling oalgo$clearIndex().
        MethodNode post = findMethod(
            rke,
            "post",
            "(Lnet/minecraft/resources/RegistryOps;Ljava/util/Map;)V"
        );
        boolean postPatched = false;
        for (AbstractInsnNode n = post.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(kpName) && mi.name.equals("oalgo$clearIndex")) {
                postPatched = true;
                break;
            }
        }
        if (!postPatched) {
            post.instructions.clear();
            post.tryCatchBlocks.clear();
            post.localVariables = null;
            post.visibleLocalVariableAnnotations = null;
            post.invisibleLocalVariableAnnotations = null;

            LabelNode lStart = new LabelNode();
            LabelNode lEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            InsnList ins = post.instructions;
            ins.add(lStart);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, rkeName, "discoverRecipes",
                "(Lnet/minecraft/resources/RegistryOps;Ljava/util/Map;)V", false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, rkeName, "postEvent", "()V", false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, rkeName, "applyChanges", "(Ljava/util/Map;)V", false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, rkeName, "finishEvent", "()V", false));
            ins.add(lEnd);
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, kpName, "oalgo$clearIndex", "()V", false));
            ins.add(new InsnNode(Opcodes.RETURN));
            ins.add(lCatch);
            ins.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, kpName, "oalgo$clearIndex", "()V", false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
            ins.add(new InsnNode(Opcodes.ATHROW));
            post.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
        }

        // 1c. Also clear at end of finishEvent() in case callers invoke finishEvent() directly.
        MethodNode finish = findMethod(rke, "finishEvent", "()V");
        boolean finishPatched = false;
        for (AbstractInsnNode n = finish.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(kpName) && mi.name.equals("oalgo$clearIndex")) {
                finishPatched = true;
                break;
            }
        }
        if (!finishPatched) {
            int retCount = 0;
            for (AbstractInsnNode n = finish.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    finish.instructions.insertBefore(n,
                        new MethodInsnNode(Opcodes.INVOKESTATIC, kpName, "oalgo$clearIndex", "()V", false));
                    retCount++;
                }
            }
            if (retCount == 0) {
                throw new IllegalStateException("No RETURN found in RecipesKubeEvent.finishEvent");
            }
        }
        addMarker(rke);
        writeAndVerify(rke, outDir.resolve(rkeName + ".class"));
    }

    // -------------------------------------------------------------------------
    // 2. JEI-Suite-26.4.jar
    // -------------------------------------------------------------------------
    static void patchJei(Path inDir, Path outDir) throws Exception {
        String life = "mezz/jei/common/search/OalgoSearchLifecycle";
        String lucName = "mezz/jei/common/search/LuceneSearchStorage";

        // 2a. LuceneSearchStorage: tighten query cache + add oalgo$close().
        ClassNode luc = readClass(inDir.resolve(lucName + ".class"));
        for (FieldNode fn : luc.fields) {
            if (fn.name.equals("MAX_CACHED_QUERIES") && fn.desc.equals("I")) {
                fn.value = Integer.valueOf(32);
            }
        }
        boolean maxCachedUpdated = false;
        MethodNode lucInit = findMethod(luc, "<init>", "()V");
        for (AbstractInsnNode n = lucInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 128) {
                AbstractInsnNode nxt = n.getNext();
                if (nxt instanceof FieldInsnNode fi && fi.name.equals("MAX_QUERY_CACHE_BYTES")) {
                    ii.setOpcode(Opcodes.BIPUSH);
                    ii.operand = 32;
                    maxCachedUpdated = true;
                }
            }
        }
        if (!maxCachedUpdated) {
            throw new IllegalStateException("Expected sipush 128 before MAX_QUERY_CACHE_BYTES in LuceneSearchStorage.<init>");
        }
        int cacheLongsUpdated = 0;
        MethodNode lucClinit = findMethod(luc, "<clinit>", "()V");
        for (AbstractInsnNode n = lucClinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Long l) {
                if (l.longValue() == 4194304L) {
                    ldc.cst = Long.valueOf(524288L);
                    cacheLongsUpdated++;
                } else if (l.longValue() == 160L) {
                    ldc.cst = Long.valueOf(640L);
                    cacheLongsUpdated++;
                }
            }
        }
        if (cacheLongsUpdated != 2) {
            throw new IllegalStateException("Expected 2 MAX_QUERY_CACHE_BYTES constants in LuceneSearchStorage.<clinit>, got " + cacheLongsUpdated);
        }
        if (!hasMethod(luc, "oalgo$close", "()V")) {
            MethodNode closeM = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNCHRONIZED, "oalgo$close", "()V", null, null);
            InsnList ins = closeM.instructions;

            // DirectoryReader r = this.reader; this.reader = null; this.searcher = null; this.readerDirty = false;
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "reader",
                "Lmezz/jei/modshade/org/apache/lucene/index/DirectoryReader;"));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new InsnNode(Opcodes.ACONST_NULL));
            ins.add(new FieldInsnNode(Opcodes.PUTFIELD, lucName, "reader",
                "Lmezz/jei/modshade/org/apache/lucene/index/DirectoryReader;"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new InsnNode(Opcodes.ACONST_NULL));
            ins.add(new FieldInsnNode(Opcodes.PUTFIELD, lucName, "searcher",
                "Lmezz/jei/modshade/org/apache/lucene/search/IndexSearcher;"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new InsnNode(Opcodes.ICONST_0));
            ins.add(new FieldInsnNode(Opcodes.PUTFIELD, lucName, "readerDirty", "Z"));

            // if (r != null) { try { r.close(); } catch (Throwable ignored) {} }
            LabelNode lAfterReader = new LabelNode();
            LabelNode lTryRStart = new LabelNode();
            LabelNode lTryREnd = new LabelNode();
            LabelNode lCatchR = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, lAfterReader));
            ins.add(lTryRStart);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "mezz/jei/modshade/org/apache/lucene/index/DirectoryReader", "close", "()V", false));
            ins.add(lTryREnd);
            ins.add(new JumpInsnNode(Opcodes.GOTO, lAfterReader));
            ins.add(lCatchR);
            ins.add(new FrameNode(Opcodes.F_FULL, 2,
                new Object[]{lucName, "mezz/jei/modshade/org/apache/lucene/index/DirectoryReader"},
                1, new Object[]{"java/lang/Throwable"}));
            ins.add(new InsnNode(Opcodes.POP));
            ins.add(lAfterReader);
            ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            closeM.tryCatchBlocks.add(new TryCatchBlockNode(lTryRStart, lTryREnd, lCatchR, "java/lang/Throwable"));

            // try { this.queryCache.clear(); } catch (Throwable ignored) {}
            LabelNode lTryQStart = new LabelNode();
            LabelNode lTryQEnd = new LabelNode();
            LabelNode lCatchQ = new LabelNode();
            LabelNode lAfterQ = new LabelNode();
            ins.add(lTryQStart);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "queryCache",
                "Lmezz/jei/modshade/org/apache/lucene/search/LRUQueryCache;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "mezz/jei/modshade/org/apache/lucene/search/LRUQueryCache", "clear", "()V", false));
            ins.add(lTryQEnd);
            ins.add(new JumpInsnNode(Opcodes.GOTO, lAfterQ));
            ins.add(lCatchQ);
            ins.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
            ins.add(new InsnNode(Opcodes.POP));
            ins.add(lAfterQ);
            ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            closeM.tryCatchBlocks.add(new TryCatchBlockNode(lTryQStart, lTryQEnd, lCatchQ, "java/lang/Throwable"));

            // try { this.directory.close(); } catch (Throwable ignored) {}
            LabelNode lTryDStart = new LabelNode();
            LabelNode lTryDEnd = new LabelNode();
            LabelNode lCatchD = new LabelNode();
            LabelNode lAfterD = new LabelNode();
            ins.add(lTryDStart);
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "directory",
                "Lmezz/jei/modshade/org/apache/lucene/store/Directory;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "mezz/jei/modshade/org/apache/lucene/store/Directory", "close", "()V", false));
            ins.add(lTryDEnd);
            ins.add(new JumpInsnNode(Opcodes.GOTO, lAfterD));
            ins.add(lCatchD);
            ins.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
            ins.add(new InsnNode(Opcodes.POP));
            ins.add(lAfterD);
            ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            closeM.tryCatchBlocks.add(new TryCatchBlockNode(lTryDStart, lTryDEnd, lCatchD, "java/lang/Throwable"));

            // Clear pending, valueIds, values, freeValueIds + trim pending.
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "pending", "Ljava/util/ArrayList;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "clear", "()V", false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "pending", "Ljava/util/ArrayList;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "trimToSize", "()V", false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "valueIds", "Ljava/util/Map;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "values", "Ljava/util/List;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
            LabelNode lAfterTrimV = new LabelNode();
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "values", "Ljava/util/List;"));
            ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/ArrayList"));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, lAfterTrimV));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "values", "Ljava/util/List;"));
            ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "trimToSize", "()V", false));
            ins.add(lAfterTrimV);
            ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lucName, "freeValueIds", "Ljava/util/ArrayDeque;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "clear", "()V", false));
            ins.add(new InsnNode(Opcodes.RETURN));
            luc.methods.add(closeM);
        }
        addMarker(luc);
        writeAndVerify(luc, outDir.resolve(lucName + ".class"));

        // 2b. LimitedStringStorage: add oalgo$close()
        String lssName = "mezz/jei/common/search/LimitedStringStorage";
        ClassNode lss = readClass(inDir.resolve(lssName + ".class"));
        if (!hasMethod(lss, "oalgo$close", "()V")) {
            MethodNode cm = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$close", "()V", null, null);
            InsnList ins = cm.instructions;
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lssName, "valuesByKey", "Ljava/util/Map;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, lssName, "backingStorage", "Lmezz/jei/api/search/ISearchStorage;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, life, "closeStorage", "(Ljava/lang/Object;)V", false));
            ins.add(new InsnNode(Opcodes.RETURN));
            lss.methods.add(cm);
        }
        addMarker(lss);
        writeAndVerify(lss, outDir.resolve(lssName + ".class"));

        // 2c. RemovalFallbackSearchStorage: add oalgo$close()
        String rfssName = "mezz/jei/common/search/RemovalFallbackSearchStorage";
        ClassNode rfss = readClass(inDir.resolve(rfssName + ".class"));
        if (!hasMethod(rfss, "oalgo$close", "()V")) {
            MethodNode cm = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$close", "()V", null, null);
            InsnList ins = cm.instructions;
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, rfssName, "entries", "Ljava/util/Map;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, rfssName, "delegate", "Lmezz/jei/api/search/ISearchStorage;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, life, "closeStorage", "(Ljava/lang/Object;)V", false));
            ins.add(new InsnNode(Opcodes.RETURN));
            rfss.methods.add(cm);
        }
        addMarker(rfss);
        writeAndVerify(rfss, outDir.resolve(rfssName + ".class"));

        // 2d. ElementSearch: track in <init>, route createStorageBuilder() -> createStorageBuilderOrEmpty,
        // close old PrefixedSearchable on put(), add oalgo$closeAll().
        String esName = "mezz/jei/gui/search/ElementSearch";
        ClassNode es = readClass(inDir.resolve(esName + ".class"));
        int builderRedirects = 0;
        int putCloses = 0;
        for (MethodNode mn : es.methods) {
            if (mn.name.equals("<init>")) {
                boolean tracked = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(life) && mi.name.equals("track")) {
                        tracked = true;
                        break;
                    }
                }
                if (!tracked) {
                    for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                        if (n.getOpcode() == Opcodes.RETURN) {
                            InsnList hook = new InsnList();
                            hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, life, "track",
                                "(Lmezz/jei/gui/search/ElementSearch;)V", false));
                            mn.instructions.insertBefore(n, hook);
                        }
                    }
                }
            }
            if (mn.name.equals("createSearchable") || mn.name.equals("oalgo$rebuildIndexesParallel")) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals("mezz/jei/common/search/PrefixInfo")
                        && mi.name.equals("createStorageBuilder")
                        && mi.desc.equals("()Lmezz/jei/api/search/ISearchStorageBuilder;")) {
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.owner = life;
                        mi.name = "createStorageBuilderOrEmpty";
                        mi.desc = "(Lmezz/jei/common/search/PrefixInfo;)Lmezz/jei/api/search/ISearchStorageBuilder;";
                        mi.itf = false;
                        builderRedirects++;
                    }
                }
            }
            if (mn.name.equals("rebuildSearchIndex") || mn.name.equals("oalgo$rebuildIndexesParallel")) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                        && mi.owner.equals("java/util/Map")
                        && mi.name.equals("put")
                        && mi.desc.equals("(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;")) {
                        AbstractInsnNode nxt = n.getNext();
                        if (nxt != null && nxt.getOpcode() == Opcodes.POP) {
                            mn.instructions.set(nxt, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, life, "closePrefixed", "(Ljava/lang/Object;)V", false));
                            putCloses++;
                        }
                    }
                }
            }
        }
        if (builderRedirects < 2) {
            throw new IllegalStateException("Expected >=2 createStorageBuilder redirects in ElementSearch, got " + builderRedirects);
        }
        if (putCloses < 2) {
            throw new IllegalStateException("Expected >=2 prefixedSearchables.put close hooks in ElementSearch, got " + putCloses);
        }
        if (!hasMethod(es, "oalgo$closeAll", "()V")) {
            MethodNode ca = new MethodNode(Opcodes.ACC_PUBLIC, "oalgo$closeAll", "()V", null, null);
            InsnList ins = ca.instructions;
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, esName, "prefixedSearchables", "Ljava/util/Map;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            ins.add(lLoop);
            ins.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            ins.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, life, "closePrefixed", "(Ljava/lang/Object;)V", false));
            ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            ins.add(lDone);
            ins.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, esName, "prefixedSearchables", "Ljava/util/Map;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETFIELD, esName, "allElements", "Ljava/util/Map;"));
            ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new TypeInsnNode(Opcodes.NEW, "mezz/jei/common/search/CombinedSearchables"));
            ins.add(new InsnNode(Opcodes.DUP));
            ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "mezz/jei/common/search/CombinedSearchables", "<init>", "()V", false));
            ins.add(new FieldInsnNode(Opcodes.PUTFIELD, esName, "combinedSearchables", "Lmezz/jei/common/search/CombinedSearchables;"));
            ins.add(new InsnNode(Opcodes.RETURN));
            es.methods.add(ca);
        }
        addMarker(es);
        writeAndVerify(es, outDir.resolve(esName + ".class"));

        // 2e. JEB ClientRecipeCache: add oalgo$clear()
        String crcName = "com/christofmeg/justenoughbreeding/client/ClientRecipeCache";
        ClassNode crc = readClass(inDir.resolve(crcName + ".class"));
        if (!hasMethod(crc, "oalgo$clear", "()V")) {
            MethodNode cm = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clear", "()V", null, null);
            cm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/crafting/RecipeMap",
                "EMPTY", "Lnet/minecraft/world/item/crafting/RecipeMap;"));
            cm.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, crcName,
                "CLIENT_RECIPE_MAP", "Lnet/minecraft/world/item/crafting/RecipeMap;"));
            cm.instructions.add(new InsnNode(Opcodes.RETURN));
            crc.methods.add(cm);
        }
        addMarker(crc);
        writeAndVerify(crc, outDir.resolve(crcName + ".class"));

        // 2f. JEB ClientUtils: add oalgo$clear()
        String cuName = "com/christofmeg/justenoughbreeding/client/ClientUtils";
        ClassNode cu = readClass(inDir.resolve(cuName + ".class"));
        if (!hasMethod(cu, "oalgo$clear", "()V")) {
            MethodNode cm = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clear", "()V", null, null);
            cm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cuName, "ENTITY_CACHE", "Ljava/util/Map;"));
            cm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            cm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, cuName, "CREATION_TIMES", "Ljava/util/Map;"));
            cm.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            cm.instructions.add(new InsnNode(Opcodes.RETURN));
            cu.methods.add(cm);
        }
        addMarker(cu);
        writeAndVerify(cu, outDir.resolve(cuName + ".class"));

        // 2g. JeiStarter.stop(): invoke OalgoSearchLifecycle.onJeiStopped() right after Internal.onRuntimeStopped().
        String jsName = "mezz/jei/library/startup/JeiStarter";
        ClassNode js = readClass(inDir.resolve(jsName + ".class"));
        MethodNode stop = findMethod(js, "stop", "()V");
        boolean stopHooked = false;
        for (AbstractInsnNode n = stop.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(life) && mi.name.equals("onJeiStopped")) {
                stopHooked = true;
                break;
            }
        }
        if (!stopHooked) {
            boolean inserted = false;
            for (AbstractInsnNode n = stop.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("mezz/jei/common/Internal")
                    && mi.name.equals("onRuntimeStopped")
                    && mi.desc.equals("()V")) {
                    stop.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, life, "onJeiStopped", "()V", false));
                    inserted = true;
                    break;
                }
            }
            if (!inserted) {
                throw new IllegalStateException("Missing Internal.onRuntimeStopped() call in JeiStarter.stop()");
            }
        }
        addMarker(js);
        writeAndVerify(js, outDir.resolve(jsName + ".class"));
    }

    // -------------------------------------------------------------------------
    // 3. FTB-Suite-26.4.jar
    // -------------------------------------------------------------------------
    static void patchFtb(Path inDir, Path outDir) throws Exception {
        // 3a. WrappedQuestCache.clear(): also clear wrappedQuestsCache.
        String wqcName = "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedQuestCache";
        ClassNode wqc = readClass(inDir.resolve(wqcName + ".class"));
        MethodNode wqcClear = findMethod(wqc, "clear", "()V");
        boolean wqcDone = false;
        for (AbstractInsnNode n = wqcClear.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("wrappedQuestsCache")) {
                wqcDone = true;
                break;
            }
        }
        if (!wqcDone) {
            for (AbstractInsnNode n = wqcClear.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    InsnList hook = new InsnList();
                    hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hook.add(new FieldInsnNode(Opcodes.GETFIELD, wqcName, "wrappedQuestsCache", "Ljava/util/List;"));
                    hook.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                    wqcClear.instructions.insertBefore(n, hook);
                }
            }
        }
        addMarker(wqc);
        writeAndVerify(wqc, outDir.resolve(wqcName + ".class"));

        // 3b. WrappedLootCrateCache.refresh(): also clear wrappedLootCratesCache (keep crateStacks!).
        String wlcName = "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedLootCrateCache";
        ClassNode wlc = readClass(inDir.resolve(wlcName + ".class"));
        MethodNode wlcRefresh = findMethod(wlc, "refresh", "()V");
        boolean wlcDone = false;
        for (AbstractInsnNode n = wlcRefresh.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("wrappedLootCratesCache")) {
                wlcDone = true;
                break;
            }
        }
        if (!wlcDone) {
            for (AbstractInsnNode n = wlcRefresh.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    InsnList hook = new InsnList();
                    hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hook.add(new FieldInsnNode(Opcodes.GETFIELD, wlcName, "wrappedLootCratesCache", "Ljava/util/List;"));
                    hook.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));
                    wlcRefresh.instructions.insertBefore(n, hook);
                }
            }
        }
        addMarker(wlc);
        writeAndVerify(wlc, outDir.resolve(wlcName + ".class"));

        // 3c. FaceIcon.getFace(GameProfile, boolean): cap CACHE at 512 entries.
        String fiName = "dev/ftb/mods/ftblibrary/icon/FaceIcon";
        ClassNode fi = readClass(inDir.resolve(fiName + ".class"));
        MethodNode getFace = findMethod(fi, "getFace",
            "(Lcom/mojang/authlib/GameProfile;Z)Ldev/ftb/mods/ftblibrary/icon/FaceIcon;");
        boolean capDone = false;
        for (AbstractInsnNode n = getFace.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap") && mi.name.equals("size")) {
                capDone = true;
                break;
            }
        }
        if (!capDone) {
            boolean inserted = false;
            for (AbstractInsnNode n = getFace.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                    && fin.owner.equals(fiName) && fin.name.equals("CACHE")) {
                    // Skip the first GETSTATIC (used for get); guard the second GETSTATIC (used for put).
                    AbstractInsnNode probe = fin.getNext();
                    boolean isPutSite = false;
                    for (int k = 0; k < 6 && probe != null; k++, probe = probe.getNext()) {
                        if (probe instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap") && mi.name.equals("put")) {
                            isPutSite = true;
                            break;
                        }
                    }
                    if (isPutSite) {
                        // Reuse existing label after CACHE.put() POP so we never emit a duplicate FrameNode.
                        AbstractInsnNode afterPut = probe.getNext();
                        if (afterPut == null || afterPut.getOpcode() != Opcodes.POP) {
                            throw new IllegalStateException("Unexpected instruction after FaceIcon CACHE.put");
                        }
                        LabelNode lSkip = null;
                        for (AbstractInsnNode scan = afterPut.getNext(); scan != null; scan = scan.getNext()) {
                            if (scan instanceof LabelNode ln) {
                                lSkip = ln;
                                break;
                            }
                            if (scan.getOpcode() >= 0) {
                                break;
                            }
                        }
                        boolean addedLabel = false;
                        if (lSkip == null) {
                            lSkip = new LabelNode();
                            addedLabel = true;
                        }
                        InsnList guard = new InsnList();
                        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, fiName, "CACHE", "Ljava/util/HashMap;"));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "size", "()I", false));
                        guard.add(new IntInsnNode(Opcodes.SIPUSH, 512));
                        guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSkip));
                        getFace.instructions.insertBefore(fin, guard);
                        if (addedLabel) {
                            getFace.instructions.insert(afterPut, lSkip);
                            getFace.instructions.insert(lSkip, new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                        }
                        inserted = true;
                        break;
                    }
                }
            }
            if (!inserted) {
                throw new IllegalStateException("Could not locate FaceIcon CACHE.put site");
            }
        }
        addMarker(fi);
        writeAndVerify(fi, outDir.resolve(fiName + ".class"));

        // 3d. ClientQuestFile: add oalgo$clearOnLogout() saving persistedData via clearCachedData(),
        // then clearing questScreen and resetting selfTeamData = TeamData.NONE (keeps INSTANCE non-null).
        String cqfName = "dev/ftb/mods/ftbquests/client/ClientQuestFile";
        ClassNode cqf = readClass(inDir.resolve(cqfName + ".class"));
        if (!hasMethod(cqf, "oalgo$clearOnLogout", "()V")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$clearOnLogout", "()V", null, null);
            InsnList ins = m.instructions;
            LabelNode lDone = new LabelNode();
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, cqfName, "INSTANCE", "L" + cqfName + ";"));
            ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cqfName, "clearCachedData", "()V", false));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new InsnNode(Opcodes.ACONST_NULL));
            ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cqfName, "questScreen",
                "Ldev/ftb/mods/ftbquests/client/gui/quests/QuestScreen;"));
            ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/ftb/mods/ftbquests/quest/TeamData",
                "NONE", "Ldev/ftb/mods/ftbquests/quest/TeamData;"));
            ins.add(new FieldInsnNode(Opcodes.PUTFIELD, cqfName, "selfTeamData",
                "Ldev/ftb/mods/ftbquests/quest/TeamData;"));
            ins.add(lDone);
            ins.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{cqfName}, 0, null));
            ins.add(new InsnNode(Opcodes.RETURN));
            cqf.methods.add(m);
        }
        addMarker(cqf);
        writeAndVerify(cqf, outDir.resolve(cqfName + ".class"));

        // 3e. FTBQuestsClientEventHandler.onPlayerLogout(): call ClientQuestFile.oalgo$clearOnLogout().
        String ehName = "dev/ftb/mods/ftbquests/client/FTBQuestsClientEventHandler";
        ClassNode eh = readClass(inDir.resolve(ehName + ".class"));
        MethodNode logout = findMethod(eh, "onPlayerLogout", "()V");
        boolean logoutHooked = false;
        for (AbstractInsnNode n = logout.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cqfName) && mi.name.equals("oalgo$clearOnLogout")) {
                logoutHooked = true;
                break;
            }
        }
        if (!logoutHooked) {
            for (AbstractInsnNode n = logout.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.RETURN) {
                    logout.instructions.insertBefore(n,
                        new MethodInsnNode(Opcodes.INVOKESTATIC, cqfName, "oalgo$clearOnLogout", "()V", false));
                }
            }
        }
        addMarker(eh);
        writeAndVerify(eh, outDir.resolve(ehName + ".class"));
    }
}
"""


def _is_jar_patched(jar_path: Path) -> bool:
    name = jar_path.name
    marked = MARKED_CLASSES.get(name)
    if not marked:
        return True
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if marked not in names:
            return False
        if MARKER_BYTES not in zf.read(marked):
            return False
        if name == JEI_JAR:
            for extra in (
                "mezz/jei/common/search/OalgoEmptySearchStorage.class",
                "mezz/jei/common/search/OalgoSearchLifecycle.class",
                "mezz/jei/gui/search/ElementSearch.class",
                "mezz/jei/library/startup/JeiStarter.class",
                "com/christofmeg/justenoughbreeding/client/ClientRecipeCache.class",
                "com/christofmeg/justenoughbreeding/client/ClientUtils.class",
            ):
                if extra not in names:
                    return False
                if extra.startswith("mezz/jei/common/search/Oalgo"):
                    continue
                if MARKER_BYTES not in zf.read(extra):
                    return False
        elif name == KJS_JAR:
            rke = "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent.class"
            if rke not in names or MARKER_BYTES not in zf.read(rke):
                return False
        elif name == FTB_JAR:
            for extra in (
                "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedLootCrateCache.class",
                "dev/ftb/mods/ftblibrary/icon/FaceIcon.class",
                "dev/ftb/mods/ftbquests/client/ClientQuestFile.class",
                "dev/ftb/mods/ftbquests/client/FTBQuestsClientEventHandler.class",
            ):
                if extra not in names or MARKER_BYTES not in zf.read(extra):
                    return False
    return True


def _strip_manifest_digests(manifest_bytes: bytes) -> bytes:
    text = manifest_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    if not sections:
        return manifest_bytes
    kept = [sections[0].rstrip("\n")]
    return ("\r\n".join(kept) + "\r\n\r\n").encode("utf-8")


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".s70ram3.tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in written:
                    continue
                written.add(info.filename)
                data = replacements[info.filename] if info.filename in replacements else zin.read(info.filename)
                if info.filename == "META-INF/MANIFEST.MF":
                    data = _strip_manifest_digests(data)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                if info.filename.endswith("/") or (
                    info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                ):
                    out_info.compress_type = zipfile.ZIP_STORED
                else:
                    out_info.compress_type = info.compress_type if info.compress_type in (
                        zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED
                    ) else zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
            for rel, data in sorted(replacements.items()):
                if rel in written:
                    continue
                out_info = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _run_checked(cmd: list[str], label: str) -> None:
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        out = (r.stdout + r.stderr).decode("utf-8", errors="replace")
        raise RuntimeError(f"{label} failed (rc={r.returncode}):\n{out}")


def _extract_entries(jar_path: Path, rel_paths: list[str], dest: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in rel_paths:
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(zf.read(rel))


def _patch_one_jar(jar_path: Path, asm_cp: str, java_exe: str, javac_exe: str, work: Path) -> dict[str, bytes]:
    name = jar_path.name
    in_dir = work / f"in_{name}"
    out_dir = work / f"out_{name}"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    patcher_cp = work / "patcher_classes"
    patcher_cp.mkdir(parents=True, exist_ok=True)
    patcher_src = work / "PatchS70Ram3.java"
    if not (patcher_cp / "PatchS70Ram3.class").exists():
        patcher_src.write_text(PATCHER_JAVA, encoding="utf-8")
        _run_checked([javac_exe, "--release", "25", "-cp", asm_cp, "-d", str(patcher_cp), str(patcher_src)], "javac PatchS70Ram3")

    run_cp = os.pathsep.join([str(patcher_cp), asm_cp])
    if name == KJS_JAR:
        targets = [
            "dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26.class",
            "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent.class",
        ]
        _extract_entries(jar_path, targets, in_dir)
        _run_checked([java_exe, "-cp", run_cp, "PatchS70Ram3", "kjs", str(in_dir), str(out_dir)], "PatchS70Ram3 kjs")
    elif name == JEI_JAR:
        targets = [
            "mezz/jei/common/search/LuceneSearchStorage.class",
            "mezz/jei/common/search/LimitedStringStorage.class",
            "mezz/jei/common/search/RemovalFallbackSearchStorage.class",
            "mezz/jei/gui/search/ElementSearch.class",
            "mezz/jei/library/startup/JeiStarter.class",
            "com/christofmeg/justenoughbreeding/client/ClientRecipeCache.class",
            "com/christofmeg/justenoughbreeding/client/ClientUtils.class",
        ]
        _extract_entries(jar_path, targets, in_dir)
        _run_checked([java_exe, "-cp", run_cp, "PatchS70Ram3", "jei", str(in_dir), str(out_dir)], "PatchS70Ram3 jei")

        # Stage 1: compile OalgoEmptySearchStorage against original JEI-Suite jar.
        empty_src = work / "OalgoEmptySearchStorage.java"
        empty_src.write_text(OALGO_EMPTY_STORAGE_JAVA, encoding="utf-8")
        _run_checked(
            [javac_exe, "--release", "25", "-Xlint:none", "-cp", str(jar_path), "-d", str(out_dir), str(empty_src)],
            "javac OalgoEmptySearchStorage",
        )
        # Stage 2: compile OalgoSearchLifecycle against out_dir (new oalgo$* methods) + JEI-Suite jar.
        life_src = work / "OalgoSearchLifecycle.java"
        life_src.write_text(OALGO_SEARCH_LIFECYCLE_JAVA, encoding="utf-8")
        life_cp = os.pathsep.join([str(out_dir), str(jar_path)])
        _run_checked(
            [javac_exe, "--release", "25", "-Xlint:none", "-cp", life_cp, "-d", str(out_dir), str(life_src)],
            "javac OalgoSearchLifecycle",
        )
        # Verify generated helper classes with CheckClassAdapter + BasicVerifier + dup-member scan.
        for rel in (
            "mezz/jei/common/search/OalgoEmptySearchStorage.class",
            "mezz/jei/common/search/OalgoSearchLifecycle.class",
        ):
            _run_checked([java_exe, "-cp", run_cp, "PatchS70Ram3", "verify", str(out_dir / rel)], f"verify {rel}")
    elif name == FTB_JAR:
        targets = [
            "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedQuestCache.class",
            "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedLootCrateCache.class",
            "dev/ftb/mods/ftblibrary/icon/FaceIcon.class",
            "dev/ftb/mods/ftbquests/client/ClientQuestFile.class",
            "dev/ftb/mods/ftbquests/client/FTBQuestsClientEventHandler.class",
        ]
        _extract_entries(jar_path, targets, in_dir)
        _run_checked([java_exe, "-cp", run_cp, "PatchS70Ram3", "ftb", str(in_dir), str(out_dir)], "PatchS70Ram3 ftb")
    else:
        return {}

    replacements: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        replacements[rel] = p.read_bytes()
    return replacements


def _resolve_targets(raw_args: list[str], mods_dir: str | None) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    sources = list(raw_args)
    if mods_dir:
        sources.append(mods_dir)
    if not sources:
        raise ValueError("Specify --mods <dir> or at least one JAR/directory path.")
    for src in sources:
        p = Path(src)
        if p.is_dir():
            for t in ALL_TARGETS:
                cand = p / t
                if cand.is_file() and cand.resolve() not in seen:
                    found.append(cand)
                    seen.add(cand.resolve())
        elif p.is_file() and p.name in ALL_TARGETS and p.resolve() not in seen:
            found.append(p)
            seen.add(p.resolve())
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="s70-ram-3 RAM/index/reload-leak patcher for KubeJS/JEI/FTB suites")
    parser.add_argument("--check", nargs="*", metavar="JAR_OR_DIR", help="Check mode (exit 0 iff already patched)")
    parser.add_argument("--apply", nargs="*", metavar="JAR_OR_DIR", help="Apply mode (idempotent in-place patch)")
    parser.add_argument("--mods", metavar="DIR", help="Optional mods directory containing target suite JARs")
    parser.add_argument("--asm-dir", metavar="DIR", help="Optional directory containing OW2 ASM 9.x jars")
    args = parser.parse_args()

    if (args.check is None) == (args.apply is None):
        parser.error("Specify exactly one of --check or --apply")

    is_check = args.check is not None
    raw_targets = args.check if is_check else args.apply
    targets = _resolve_targets(raw_targets, args.mods)
    if not targets:
        print("ERROR: no matching target JARs found.", file=sys.stderr)
        return 1

    if is_check:
        missing = 0
        for jar in targets:
            ok = _is_jar_patched(jar)
            print(f"CHECK {jar.name}: {'PATCHED' if ok else 'MISSING'}")
            if not ok:
                missing += 1
        return 0 if missing == 0 else 1

    javac_exe, java_exe = find_java_tools()
    asm_jars = find_asm_jars(Path(args.asm_dir) if args.asm_dir else None)
    asm_cp = os.pathsep.join(str(j) for j in asm_jars)

    with tempfile.TemporaryDirectory(prefix="s70_ram3_") as td:
        work = Path(td)
        for jar in targets:
            if _is_jar_patched(jar):
                print(f"APPLY {jar.name}: ALREADY_PATCHED")
                continue
            replacements = _patch_one_jar(jar, asm_cp, str(java_exe), str(javac_exe), work)
            _rewrite_jar(jar, replacements)
            print(f"APPLY {jar.name}: PATCHED ({len(replacements)} classes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
