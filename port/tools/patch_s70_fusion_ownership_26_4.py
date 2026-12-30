#!/usr/bin/env python3
"""Reproducible, idempotent OW2 ASM 9.x patcher for multi-mod fused-suite ownership,
version-lookup, and duplicate-root edge cases (MC 26.4 / Java 25).

Fixes five verified fusion-exposed defects discovered during the exhaustive 14-suite audit:

  1. Re-Avaritia (Re-Avaritia-neoforge-26.4-1.4.4-release.jar / fused TechPower-Suite-26.4.jar):
     - committee/nova/mods/avaritia/init/registry/ModTooltips.getAddedByTooltip(String)
     Problem:
       Calls ModList.get().getModFileById(modId).getMods().getFirst().getDisplayName().
       Inside fused TechPower-Suite-26.4.jar (where mods[0] is nuclearcraftneohaul),
       Re:Avaritia singularities and all non-first fused children display
       "Added by: Nuclearcraft Neohaul" instead of their own displayName.
     Fix:
       Resolve the exact matching IModInfo in fileInfo.getMods() by modId.equals(info.getModId())
       via private static synthetic oalgo$resolveModDisplayName(String) (null-safe fallback to
       first mod displayName / modId).

  2. ExtendedCrafting (Cucumber-Suite-26.4.jar) & MysticalAgriculture (Mystical-Suite-26.4.jar):
     - com/blakebr0/extendedcrafting/lib/ModTooltips.getAddedByTooltip(String)
     - com/blakebr0/mysticalagriculture/lib/ModTooltips.getAddedByTooltip(String)
     Problem:
       Identical ModList.get().getModFileById(modId).getMods().get(0)/getFirst().getDisplayName()
       bug (plus missing null check on getModFileById), misattributing every non-first child
       across all fused suites to that suite's mods[0] displayName.
     Fix:
       Same exact-modId lookup via oalgo$resolveModDisplayName(String) with null-safe fallback.

  3. Open Parties and Claims (open-parties-and-claims-neoforge-26.4-0.34.1.jar / fused QoL-Bundle-26.4.jar):
     - xaero/pac/common/platform/services/PlatformMixinHelperNeoForge
     Problem:
       getModVersion(ModFileInfo) returns info.getMods().get(0).getVersion(), reading the wrong
       mod's version whenever MixinPlugin.isModRequirementMet queries a non-first mod in a fused JAR.
     Fix:
       Record the requested modId in a private static final ThreadLocal<String> (oalgo$lastModId)
       inside getLoadingModInfo(String), and resolve the matching IModInfo in getModVersion(ModFileInfo)
       via oalgo$resolveModVersion(ModFileInfo, String) (fallback to mods.get(0).getVersion()),
       preserving 100% binary compatibility with all public and bridge signatures.

  4. Vic's Point Blank (pointblank-neoforge-26.4-2.2.0.jar / fused Firearms-Suite-26.4.jar):
     - com/vicmatskiv/pointblank/platform/neoforge/NeoforgeLoaderImpl.getModInfo(String)
     - com/vicmatskiv/pointblank/platform/neoforge/NeoforgePlatform.getModInfo(String)
     Problem:
       Calls ModFileInfo.versionString(), which in FancyModLoader returns
       this.getMods().get(0).getVersion().toString(), yielding the wrong version when querying
       non-first mods in fused suites (e.g., playeranimator inside BetterCombat-Suite).
     Fix:
       Replace the ModFileInfo.versionString() call with oalgo$resolveModVersionString(ModFileInfo, String)
       matching modId across mfi.getMods() (fallback to mfi.versionString()).

  5. DistantHorizonsSeedGen (DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar / fused DistantHorizons-Suite-26.4.jar):
     - mobius/seedrenderer/neoforge/NeoForgePlatform.modRoots()
     Problem:
       Iterates ModList.get().getSortedMods() (646 mods) and appends each mod's owning JAR content
       roots to an ArrayList without deduplication. ClientWorldgen.attempt() then mounts a separate
       PathPackResources per entry, mounting fused suites N times (e.g., Create-Suite 91x,
       QoL-Bundle 34x, Macaws-Suite 14x, TechPower-Suite 8x).
     Fix:
       Rename original modRoots() untouched to private synthetic oalgo$modRootsImpl() and wrap
       modRoots() with new ArrayList<>(new LinkedHashSet<>(this.oalgo$modRootsImpl())),
       preserving deterministic mod-sorted insertion order while mounting each JAR root once.

Invariants enforced:
  - Strict ClassReader(bytes) + ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY
    (manual explicit F_FULL frames; zero automatic frame recomputation or expansion)
  - Explicit F_FULL StackMapFrame verification via CheckClassAdapter + BasicVerifier
    + duplicate (name, desc) member + class major <= 69 checks
  - Strips META-INF/*.{SF,RSA,DSA,EC} signatures and preserves ZIP_STORED for directories,
    META-INF/jarjar/*.jar, and pre-existing ZIP_STORED entries
  - Atomic JAR replacement + ZIP integrity verification (testzip() is None, zero duplicate entries)
  - Works transparently on both pre-fusion standalone JARs and post-fusion suite JARs or mods dirs
  - Idempotent --apply and read-only --check (exit 0 = applied, 1 = pending, 2 = error)

Usage:
  py -3.14 port/tools/patch_s70_fusion_ownership_26_4.py --check <jar-or-dir> [<jar-or-dir> ...]
  py -3.14 port/tools/patch_s70_fusion_ownership_26_4.py --apply <jar-or-dir> [<jar-or-dir> ...]
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

AVARITIA_TOOLTIPS = "committee/nova/mods/avaritia/init/registry/ModTooltips.class"
EXTCRAFT_TOOLTIPS = "com/blakebr0/extendedcrafting/lib/ModTooltips.class"
MYSTICAL_TOOLTIPS = "com/blakebr0/mysticalagriculture/lib/ModTooltips.class"
OPAC_HELPER = "xaero/pac/common/platform/services/PlatformMixinHelperNeoForge.class"
PB_LOADER = "com/vicmatskiv/pointblank/platform/neoforge/NeoforgeLoaderImpl.class"
PB_PLATFORM = "com/vicmatskiv/pointblank/platform/neoforge/NeoforgePlatform.class"
SEEDGEN_PLATFORM = "mobius/seedrenderer/neoforge/NeoForgePlatform.class"

ALL_TARGET_CLASSES: tuple[str, ...] = (
    AVARITIA_TOOLTIPS,
    EXTCRAFT_TOOLTIPS,
    MYSTICAL_TOOLTIPS,
    OPAC_HELPER,
    PB_LOADER,
    PB_PLATFORM,
    SEEDGEN_PLATFORM,
)

DIR_SCAN_PREFIXES: tuple[str, ...] = (
    "Re-Avaritia-",
    "TechPower-Suite-",
    "Cucumber-Suite-",
    "Mystical-Suite-",
    "open-parties-and-claims-",
    "QoL-Bundle-",
    "pointblank-",
    "Firearms-Suite-",
    "DistantHorizonsSeedGen-",
    "DistantHorizons-Suite-",
)

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class S70FusionOwnershipPatcher implements Opcodes {
    private static final String OBJ = "java/lang/Object";
    private static final String STR = "java/lang/String";
    private static final String LIST = "java/util/List";
    private static final String COLL = "java/util/Collection";
    private static final String ARRAYLIST = "java/util/ArrayList";
    private static final String LINKEDHASHSET = "java/util/LinkedHashSet";
    private static final String THREADLOCAL = "java/lang/ThreadLocal";

    private static final String MODLIST = "net/neoforged/fml/ModList";
    private static final String IMODFILEINFO = "net/neoforged/neoforgespi/language/IModFileInfo";
    private static final String IMODINFO = "net/neoforged/neoforgespi/language/IModInfo";
    private static final String MODFILEINFO = "net/neoforged/fml/loading/moddiscovery/ModFileInfo";
    private static final String ARTIFACT_VER = "org/apache/maven/artifact/versioning/ArtifactVersion";
    private static final String COMPONENT = "net/minecraft/network/chat/Component";
    private static final String MUTABLE_COMPONENT = "net/minecraft/network/chat/MutableComponent";

    private static final String AVARITIA_CLS =
        "committee/nova/mods/avaritia/init/registry/ModTooltips";
    private static final String AVARITIA_TOOLTIP =
        "committee/nova/mods/avaritia/api/utils/lang/Tooltip";
    private static final String AVARITIA_BUILDER =
        "committee/nova/mods/avaritia/api/utils/lang/Localizable$LocalizableBuilder";

    private static final String EXTCRAFT_CLS =
        "com/blakebr0/extendedcrafting/lib/ModTooltips";
    private static final String MYSTICAL_CLS =
        "com/blakebr0/mysticalagriculture/lib/ModTooltips";
    private static final String CUCUMBER_TOOLTIP =
        "com/blakebr0/cucumber/util/Tooltip";

    private static final String OPAC_CLS =
        "xaero/pac/common/platform/services/PlatformMixinHelperNeoForge";
    private static final String OPAC_TL_FIELD = "oalgo$lastModId";
    private static final String OPAC_HELPER_METHOD = "oalgo$resolveModVersion";
    private static final String OPAC_HELPER_DESC =
        "(L" + MODFILEINFO + ";L" + STR + ";)L" + ARTIFACT_VER + ";";

    private static final String PB_LOADER_CLS =
        "com/vicmatskiv/pointblank/platform/neoforge/NeoforgeLoaderImpl";
    private static final String PB_PLATFORM_CLS =
        "com/vicmatskiv/pointblank/platform/neoforge/NeoforgePlatform";
    private static final String PB_MODINFO_DESC =
        "(L" + STR + ";)Lcom/vicmatskiv/pointblank/util/ModInfo;";
    private static final String PB_HELPER_METHOD = "oalgo$resolveModVersionString";
    private static final String PB_HELPER_DESC =
        "(L" + MODFILEINFO + ";L" + STR + ";)L" + STR + ";";

    private static final String SEEDGEN_CLS =
        "mobius/seedrenderer/neoforge/NeoForgePlatform";
    private static final String SEEDGEN_IMPL = "oalgo$modRootsImpl";

    private static final String DISPLAY_HELPER_METHOD = "oalgo$resolveModDisplayName";
    private static final String DISPLAY_HELPER_DESC = "(L" + STR + ";)L" + STR + ";";
    private static final String ADDED_BY_DESC = "(L" + STR + ";)L" + COMPONENT + ";";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: S70FusionOwnershipPatcher <check|apply> <extractDir> <relClass>...");
            System.exit(2);
        }
        boolean apply;
        if ("apply".equals(args[0])) {
            apply = true;
        } else if ("check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }
        Path dir = Path.of(args[1]);
        int pending = 0;

        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path classPath = dir.resolve(rel);
            if (!Files.isRegularFile(classPath)) {
                throw new IllegalStateException("Missing extracted target class: " + rel);
            }
            switch (rel) {
                case AVARITIA_CLS + ".class" ->
                    pending += patchModTooltips(classPath, AVARITIA_CLS, true, apply);
                case EXTCRAFT_CLS + ".class" ->
                    pending += patchModTooltips(classPath, EXTCRAFT_CLS, false, apply);
                case MYSTICAL_CLS + ".class" ->
                    pending += patchModTooltips(classPath, MYSTICAL_CLS, false, apply);
                case OPAC_CLS + ".class" ->
                    pending += patchOpacHelper(classPath, apply);
                case PB_LOADER_CLS + ".class" ->
                    pending += patchPointBlank(classPath, PB_LOADER_CLS, apply);
                case PB_PLATFORM_CLS + ".class" ->
                    pending += patchPointBlank(classPath, PB_PLATFORM_CLS, apply);
                case SEEDGEN_CLS + ".class" ->
                    pending += patchSeedGenModRoots(classPath, apply);
                default ->
                    throw new IllegalArgumentException("Unsupported target class: " + rel);
            }
        }

        if (!apply) {
            System.out.println("CHECK_PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLIED=" + pending);
    }

    private static ClassReader readClass(Path path, ClassNode outNode) throws Exception {
        byte[] raw = Files.readAllBytes(path);
        ClassReader cr = new ClassReader(raw);
        cr.accept(outNode, 0);
        return cr;
    }

    private static void verifyAndWrite(Path path, ClassReader cr, ClassNode cn) throws Exception {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!fields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + key);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!methods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + key);
            }
        }
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + (cn.version & 0xFFFF));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(vcn.name, m);
            } catch (Exception ex) {
                StringWriter sw = new StringWriter();
                ex.printStackTrace(new PrintWriter(sw));
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + m.name + m.desc + ":\n" + sw,
                    ex);
            }
        }
        Files.write(path, out);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    private static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return f;
            }
        }
        return null;
    }

    private static boolean callsMethod(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Targets 1 & 2: ModTooltips.getAddedByTooltip(String)
    // -------------------------------------------------------------------------
    private static int patchModTooltips(Path path, String expectedOwner, boolean isAvaritia, boolean apply)
            throws Exception {
        ClassNode cn = new ClassNode();
        ClassReader cr = readClass(path, cn);
        if (!expectedOwner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name " + cn.name + " != " + expectedOwner);
        }

        MethodNode target = findMethod(cn, "getAddedByTooltip", ADDED_BY_DESC);
        if (target == null) {
            throw new IllegalStateException("Missing getAddedByTooltip in " + expectedOwner);
        }

        String tooltipClass = isAvaritia ? AVARITIA_TOOLTIP : CUCUMBER_TOOLTIP;
        String tooltipFieldDesc = "L" + tooltipClass + ";";
        if (findField(cn, "ADDED_BY", tooltipFieldDesc) == null) {
            throw new IllegalStateException("Missing ADDED_BY field in " + expectedOwner);
        }

        boolean hasHelper = findMethod(cn, DISPLAY_HELPER_METHOD, DISPLAY_HELPER_DESC) != null;
        boolean targetCallsHelper = callsMethod(
            target, INVOKESTATIC, expectedOwner, DISPLAY_HELPER_METHOD, DISPLAY_HELPER_DESC);
        boolean stillUsesFirst =
            callsMethod(target, INVOKEINTERFACE, LIST, "getFirst", "()L" + OBJ + ";")
            || callsMethod(target, INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";");

        if (hasHelper && targetCallsHelper && !stillUsesFirst) {
            System.out.println("ALREADY_PATCHED " + expectedOwner);
            return 0;
        }
        if (hasHelper || targetCallsHelper) {
            throw new IllegalStateException("Partial patch state in " + expectedOwner);
        }
        if (!stillUsesFirst
                || !callsMethod(target, INVOKEVIRTUAL, MODLIST, "getModFileById",
                    "(L" + STR + ";)L" + IMODFILEINFO + ";")) {
            throw new IllegalStateException("Unexpected getAddedByTooltip bytecode in " + expectedOwner);
        }

        if (!apply) {
            System.out.println("PENDING " + expectedOwner);
            return 1;
        }

        cn.methods.add(buildResolveDisplayNameHelper());

        InsnList body = new InsnList();
        body.add(new VarInsnNode(ALOAD, 0));
        body.add(new MethodInsnNode(INVOKESTATIC, expectedOwner, DISPLAY_HELPER_METHOD, DISPLAY_HELPER_DESC, false));
        body.add(new VarInsnNode(ASTORE, 1));
        body.add(new FieldInsnNode(GETSTATIC, expectedOwner, "ADDED_BY", tooltipFieldDesc));
        body.add(new InsnNode(ICONST_1));
        body.add(new TypeInsnNode(ANEWARRAY, OBJ));
        body.add(new InsnNode(DUP));
        body.add(new InsnNode(ICONST_0));
        body.add(new VarInsnNode(ALOAD, 1));
        body.add(new InsnNode(AASTORE));
        if (isAvaritia) {
            body.add(new MethodInsnNode(
                INVOKEVIRTUAL, AVARITIA_TOOLTIP, "args",
                "([L" + OBJ + ";)L" + AVARITIA_BUILDER + ";", false));
            body.add(new MethodInsnNode(
                INVOKEVIRTUAL, AVARITIA_BUILDER, "build",
                "()L" + MUTABLE_COMPONENT + ";", false));
        } else {
            body.add(new MethodInsnNode(
                INVOKEVIRTUAL, CUCUMBER_TOOLTIP, "args",
                "([L" + OBJ + ";)L" + CUCUMBER_TOOLTIP + ";", false));
            body.add(new MethodInsnNode(
                INVOKEVIRTUAL, CUCUMBER_TOOLTIP, "toComponent",
                "()L" + MUTABLE_COMPONENT + ";", false));
        }
        body.add(new InsnNode(ARETURN));

        target.instructions = body;
        target.tryCatchBlocks.clear();
        if (target.localVariables != null) {
            target.localVariables.clear();
        }

        verifyAndWrite(path, cr, cn);
        System.out.println("PATCHED " + expectedOwner);
        return 1;
    }

    private static MethodNode buildResolveDisplayNameHelper() {
        MethodNode mn = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            DISPLAY_HELPER_METHOD,
            DISPLAY_HELPER_DESC,
            null,
            null);
        InsnList ins = mn.instructions;

        LabelNode lNonNull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lAfterLoop = new LabelNode();
        LabelNode lFallback = new LabelNode();

        // if (modId == null) return "";
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new JumpInsnNode(IFNONNULL, lNonNull));
        ins.add(new LdcInsnNode(""));
        ins.add(new InsnNode(ARETURN));

        // IModFileInfo fileInfo = ModList.get().getModFileById(modId);
        ins.add(lNonNull);
        ins.add(new FrameNode(F_FULL, 1, new Object[]{STR}, 0, new Object[]{}));
        ins.add(new MethodInsnNode(INVOKESTATIC, MODLIST, "get", "()L" + MODLIST + ";", false));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, MODLIST, "getModFileById",
            "(L" + STR + ";)L" + IMODFILEINFO + ";", false));
        ins.add(new VarInsnNode(ASTORE, 1));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new JumpInsnNode(IFNULL, lFallback));

        // List<IModInfo> mods = fileInfo.getMods();
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODFILEINFO, "getMods", "()L" + LIST + ";", true));
        ins.add(new VarInsnNode(ASTORE, 2));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new JumpInsnNode(IFNULL, lFallback));

        // int size = mods.size(); int i = 0;
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        ins.add(new VarInsnNode(ISTORE, 3));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 4));

        // while (i < size)
        ins.add(lLoop);
        ins.add(new FrameNode(F_FULL, 5,
            new Object[]{STR, IMODFILEINFO, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 3));
        ins.add(new JumpInsnNode(IF_ICMPGE, lAfterLoop));

        // IModInfo info = (IModInfo) mods.get(i);
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 4));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        ins.add(new TypeInsnNode(CHECKCAST, IMODINFO));
        ins.add(new VarInsnNode(ASTORE, 5));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new JumpInsnNode(IFNULL, lNext));

        // if (modId.equals(info.getModId())) { String dn = info.getDisplayName(); return dn != null ? dn : modId; }
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODINFO, "getModId", "()L" + STR + ";", true));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(L" + OBJ + ";)Z", false));
        ins.add(new JumpInsnNode(IFEQ, lNext));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODINFO, "getDisplayName", "()L" + STR + ";", true));
        ins.add(new VarInsnNode(ASTORE, 6));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new JumpInsnNode(IFNULL, lFallback));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new InsnNode(ARETURN));

        // i++; goto lLoop;
        ins.add(lNext);
        ins.add(new FrameNode(F_FULL, 5,
            new Object[]{STR, IMODFILEINFO, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ins.add(new IincInsnNode(4, 1));
        ins.add(new JumpInsnNode(GOTO, lLoop));

        // if (size > 0) fallback to first non-null displayName
        ins.add(lAfterLoop);
        ins.add(new FrameNode(F_FULL, 5,
            new Object[]{STR, IMODFILEINFO, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 3));
        ins.add(new JumpInsnNode(IFLE, lFallback));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        ins.add(new TypeInsnNode(CHECKCAST, IMODINFO));
        ins.add(new VarInsnNode(ASTORE, 5));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new JumpInsnNode(IFNULL, lFallback));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODINFO, "getDisplayName", "()L" + STR + ";", true));
        ins.add(new VarInsnNode(ASTORE, 6));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new JumpInsnNode(IFNULL, lFallback));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new InsnNode(ARETURN));

        // return modId;
        ins.add(lFallback);
        ins.add(new FrameNode(F_FULL, 1, new Object[]{STR}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new InsnNode(ARETURN));

        return mn;
    }

    // -------------------------------------------------------------------------
    // Target 3: OPAC PlatformMixinHelperNeoForge
    // -------------------------------------------------------------------------
    private static int patchOpacHelper(Path path, boolean apply) throws Exception {
        ClassNode cn = new ClassNode();
        ClassReader cr = readClass(path, cn);
        if (!OPAC_CLS.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name " + cn.name);
        }

        String getInfoDesc = "(L" + STR + ";)L" + MODFILEINFO + ";";
        String getVerDesc = "(L" + MODFILEINFO + ";)L" + ARTIFACT_VER + ";";
        MethodNode getInfo = findMethod(cn, "getLoadingModInfo", getInfoDesc);
        MethodNode getVer = findMethod(cn, "getModVersion", getVerDesc);
        if (getInfo == null || getVer == null) {
            throw new IllegalStateException("Missing getLoadingModInfo/getModVersion in " + OPAC_CLS);
        }

        boolean hasField = findField(cn, OPAC_TL_FIELD, "L" + THREADLOCAL + ";") != null;
        boolean hasHelper = findMethod(cn, OPAC_HELPER_METHOD, OPAC_HELPER_DESC) != null;
        boolean getVerCallsHelper = callsMethod(getVer, INVOKESTATIC, OPAC_CLS, OPAC_HELPER_METHOD, OPAC_HELPER_DESC);
        boolean getInfoSetsTl = callsMethod(getInfo, INVOKEVIRTUAL, THREADLOCAL, "set", "(L" + OBJ + ";)V");

        if (hasField && hasHelper && getVerCallsHelper && getInfoSetsTl) {
            System.out.println("ALREADY_PATCHED " + OPAC_CLS);
            return 0;
        }
        if (hasField || hasHelper || getVerCallsHelper || getInfoSetsTl) {
            throw new IllegalStateException("Partial patch state in " + OPAC_CLS);
        }
        if (!callsMethod(getVer, INVOKEVIRTUAL, MODFILEINFO, "getMods", "()L" + LIST + ";")
                || !callsMethod(getVer, INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";")) {
            throw new IllegalStateException("Unexpected getModVersion bytecode in " + OPAC_CLS);
        }

        if (!apply) {
            System.out.println("PENDING " + OPAC_CLS);
            return 1;
        }

        cn.fields.add(new FieldNode(
            ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
            OPAC_TL_FIELD,
            "L" + THREADLOCAL + ";",
            "Ljava/lang/ThreadLocal<Ljava/lang/String;>;",
            null));

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList tlInit = new InsnList();
        tlInit.add(new TypeInsnNode(NEW, THREADLOCAL));
        tlInit.add(new InsnNode(DUP));
        tlInit.add(new MethodInsnNode(INVOKESPECIAL, THREADLOCAL, "<init>", "()V", false));
        tlInit.add(new FieldInsnNode(PUTSTATIC, OPAC_CLS, OPAC_TL_FIELD, "L" + THREADLOCAL + ";"));
        if (clinit == null) {
            clinit = new MethodNode(ACC_STATIC, "<clinit>", "()V", null, null);
            tlInit.add(new InsnNode(RETURN));
            clinit.instructions.add(tlInit);
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(tlInit);
        }

        InsnList setTl = new InsnList();
        setTl.add(new FieldInsnNode(GETSTATIC, OPAC_CLS, OPAC_TL_FIELD, "L" + THREADLOCAL + ";"));
        setTl.add(new VarInsnNode(ALOAD, 1));
        setTl.add(new MethodInsnNode(INVOKEVIRTUAL, THREADLOCAL, "set", "(L" + OBJ + ";)V", false));
        getInfo.instructions.insert(setTl);

        InsnList verBody = new InsnList();
        verBody.add(new VarInsnNode(ALOAD, 1));
        verBody.add(new FieldInsnNode(GETSTATIC, OPAC_CLS, OPAC_TL_FIELD, "L" + THREADLOCAL + ";"));
        verBody.add(new MethodInsnNode(INVOKEVIRTUAL, THREADLOCAL, "get", "()L" + OBJ + ";", false));
        verBody.add(new TypeInsnNode(CHECKCAST, STR));
        verBody.add(new MethodInsnNode(INVOKESTATIC, OPAC_CLS, OPAC_HELPER_METHOD, OPAC_HELPER_DESC, false));
        verBody.add(new InsnNode(ARETURN));
        getVer.instructions = verBody;
        getVer.tryCatchBlocks.clear();
        if (getVer.localVariables != null) {
            getVer.localVariables.clear();
        }

        cn.methods.add(buildOpacResolveVersionHelper());

        verifyAndWrite(path, cr, cn);
        System.out.println("PATCHED " + OPAC_CLS);
        return 1;
    }

    private static MethodNode buildOpacResolveVersionHelper() {
        MethodNode mn = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            OPAC_HELPER_METHOD,
            OPAC_HELPER_DESC,
            null,
            null);
        InsnList ins = mn.instructions;

        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lFallback = new LabelNode();

        // List<IModInfo> mods = info.getMods();
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, MODFILEINFO, "getMods", "()L" + LIST + ";", false));
        ins.add(new VarInsnNode(ASTORE, 2));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new JumpInsnNode(IFNULL, lFallback));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        ins.add(new VarInsnNode(ISTORE, 3));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 4));

        // while (i < size)
        ins.add(lLoop);
        ins.add(new FrameNode(F_FULL, 5,
            new Object[]{MODFILEINFO, STR, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 3));
        ins.add(new JumpInsnNode(IF_ICMPGE, lFallback));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 4));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        ins.add(new TypeInsnNode(CHECKCAST, IMODINFO));
        ins.add(new VarInsnNode(ASTORE, 5));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new JumpInsnNode(IFNULL, lNext));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODINFO, "getModId", "()L" + STR + ";", true));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(L" + OBJ + ";)Z", false));
        ins.add(new JumpInsnNode(IFEQ, lNext));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODINFO, "getVersion", "()L" + ARTIFACT_VER + ";", true));
        ins.add(new InsnNode(ARETURN));

        ins.add(lNext);
        ins.add(new FrameNode(F_FULL, 5,
            new Object[]{MODFILEINFO, STR, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ins.add(new IincInsnNode(4, 1));
        ins.add(new JumpInsnNode(GOTO, lLoop));

        // fallback: mods.get(0).getVersion()
        ins.add(lFallback);
        ins.add(new FrameNode(F_FULL, 3, new Object[]{MODFILEINFO, STR, LIST}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        ins.add(new TypeInsnNode(CHECKCAST, IMODINFO));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODINFO, "getVersion", "()L" + ARTIFACT_VER + ";", true));
        ins.add(new InsnNode(ARETURN));

        return mn;
    }

    // -------------------------------------------------------------------------
    // Target 4: PointBlank NeoforgeLoaderImpl & NeoforgePlatform
    // -------------------------------------------------------------------------
    private static int patchPointBlank(Path path, String expectedOwner, boolean apply) throws Exception {
        ClassNode cn = new ClassNode();
        ClassReader cr = readClass(path, cn);
        if (!expectedOwner.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name " + cn.name + " != " + expectedOwner);
        }

        MethodNode target = findMethod(cn, "getModInfo", PB_MODINFO_DESC);
        if (target == null) {
            throw new IllegalStateException("Missing getModInfo in " + expectedOwner);
        }

        boolean hasHelper = findMethod(cn, PB_HELPER_METHOD, PB_HELPER_DESC) != null;
        boolean callsHelper = callsMethod(target, INVOKESTATIC, expectedOwner, PB_HELPER_METHOD, PB_HELPER_DESC);
        MethodInsnNode verCall = null;
        int verCallCount = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && MODFILEINFO.equals(mi.owner)
                    && "versionString".equals(mi.name)
                    && ("()L" + STR + ";").equals(mi.desc)) {
                verCall = mi;
                verCallCount++;
            }
        }

        if (hasHelper && callsHelper && verCallCount == 0) {
            System.out.println("ALREADY_PATCHED " + expectedOwner);
            return 0;
        }
        if (hasHelper || callsHelper || verCallCount != 1) {
            throw new IllegalStateException(
                "Unexpected getModInfo state in " + expectedOwner
                + " (hasHelper=" + hasHelper + ", callsHelper=" + callsHelper + ", verCalls=" + verCallCount + ")");
        }

        if (!apply) {
            System.out.println("PENDING " + expectedOwner);
            return 1;
        }

        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 1));
        repl.add(new MethodInsnNode(INVOKESTATIC, expectedOwner, PB_HELPER_METHOD, PB_HELPER_DESC, false));
        target.instructions.insertBefore(verCall, repl);
        target.instructions.remove(verCall);

        cn.methods.add(buildPointBlankVersionHelper());

        verifyAndWrite(path, cr, cn);
        System.out.println("PATCHED " + expectedOwner);
        return 1;
    }

    private static MethodNode buildPointBlankVersionHelper() {
        MethodNode mn = new MethodNode(
            ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
            PB_HELPER_METHOD,
            PB_HELPER_DESC,
            null,
            null);
        InsnList ins = mn.instructions;

        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lFallback = new LabelNode();

        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new JumpInsnNode(IFNULL, lFallback));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, MODFILEINFO, "getMods", "()L" + LIST + ";", false));
        ins.add(new VarInsnNode(ASTORE, 2));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new JumpInsnNode(IFNULL, lFallback));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "size", "()I", true));
        ins.add(new VarInsnNode(ISTORE, 3));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ISTORE, 4));

        ins.add(lLoop);
        ins.add(new FrameNode(F_FULL, 5,
            new Object[]{MODFILEINFO, STR, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ILOAD, 4));
        ins.add(new VarInsnNode(ILOAD, 3));
        ins.add(new JumpInsnNode(IF_ICMPGE, lFallback));
        ins.add(new VarInsnNode(ALOAD, 2));
        ins.add(new VarInsnNode(ILOAD, 4));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, LIST, "get", "(I)L" + OBJ + ";", true));
        ins.add(new TypeInsnNode(CHECKCAST, IMODINFO));
        ins.add(new VarInsnNode(ASTORE, 5));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new JumpInsnNode(IFNULL, lNext));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODINFO, "getModId", "()L" + STR + ";", true));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, STR, "equals", "(L" + OBJ + ";)Z", false));
        ins.add(new JumpInsnNode(IFEQ, lNext));
        ins.add(new VarInsnNode(ALOAD, 5));
        ins.add(new MethodInsnNode(INVOKEINTERFACE, IMODINFO, "getVersion", "()L" + ARTIFACT_VER + ";", true));
        ins.add(new VarInsnNode(ASTORE, 6));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new JumpInsnNode(IFNULL, lFallback));
        ins.add(new VarInsnNode(ALOAD, 6));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, OBJ, "toString", "()L" + STR + ";", false));
        ins.add(new InsnNode(ARETURN));

        ins.add(lNext);
        ins.add(new FrameNode(F_FULL, 5,
            new Object[]{MODFILEINFO, STR, LIST, INTEGER, INTEGER}, 0, new Object[]{}));
        ins.add(new IincInsnNode(4, 1));
        ins.add(new JumpInsnNode(GOTO, lLoop));

        ins.add(lFallback);
        ins.add(new FrameNode(F_FULL, 2, new Object[]{MODFILEINFO, STR}, 0, new Object[]{}));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, MODFILEINFO, "versionString", "()L" + STR + ";", false));
        ins.add(new InsnNode(ARETURN));

        return mn;
    }

    // -------------------------------------------------------------------------
    // Target 5: DistantHorizonsSeedGen NeoForgePlatform.modRoots() deduplication
    // -------------------------------------------------------------------------
    private static int patchSeedGenModRoots(Path path, boolean apply) throws Exception {
        ClassNode cn = new ClassNode();
        ClassReader cr = readClass(path, cn);
        if (!SEEDGEN_CLS.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name " + cn.name);
        }

        String desc = "()L" + LIST + ";";
        MethodNode modRoots = findMethod(cn, "modRoots", desc);
        MethodNode impl = findMethod(cn, SEEDGEN_IMPL, desc);
        if (modRoots == null) {
            throw new IllegalStateException("Missing modRoots() in " + SEEDGEN_CLS);
        }

        boolean callsImpl = callsMethod(modRoots, INVOKEVIRTUAL, SEEDGEN_CLS, SEEDGEN_IMPL, desc);
        boolean usesLinkedHashSet = callsMethod(
            modRoots, INVOKESPECIAL, LINKEDHASHSET, "<init>", "(L" + COLL + ";)V");

        if (impl != null && callsImpl && usesLinkedHashSet) {
            System.out.println("ALREADY_PATCHED " + SEEDGEN_CLS);
            return 0;
        }
        if (impl != null || callsImpl) {
            throw new IllegalStateException("Partial patch state in " + SEEDGEN_CLS);
        }
        if (!callsMethod(modRoots, INVOKESTATIC, MODLIST, "get", "()L" + MODLIST + ";")) {
            throw new IllegalStateException("Unexpected modRoots() bytecode in " + SEEDGEN_CLS);
        }

        if (!apply) {
            System.out.println("PENDING " + SEEDGEN_CLS);
            return 1;
        }

        String origSig = modRoots.signature;
        int origAccess = modRoots.access;

        // Rename original modRoots() untouched to preserve its exact stack map frames
        modRoots.name = SEEDGEN_IMPL;
        modRoots.access = (origAccess & ~(ACC_PUBLIC | ACC_PROTECTED)) | ACC_PRIVATE | ACC_SYNTHETIC;

        MethodNode wrapper = new MethodNode(origAccess, "modRoots", desc, origSig, null);
        InsnList ins = wrapper.instructions;
        ins.add(new TypeInsnNode(NEW, ARRAYLIST));
        ins.add(new InsnNode(DUP));
        ins.add(new TypeInsnNode(NEW, LINKEDHASHSET));
        ins.add(new InsnNode(DUP));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, SEEDGEN_CLS, SEEDGEN_IMPL, desc, false));
        ins.add(new MethodInsnNode(INVOKESPECIAL, LINKEDHASHSET, "<init>", "(L" + COLL + ";)V", false));
        ins.add(new MethodInsnNode(INVOKESPECIAL, ARRAYLIST, "<init>", "(L" + COLL + ";)V", false));
        ins.add(new InsnNode(ARETURN));
        cn.methods.add(wrapper);

        verifyAndWrite(path, cr, cn);
        System.out.println("PATCHED " + SEEDGEN_CLS);
        return 1;
    }
}
"""


def compile_java_patcher(work_dir: pathlib.Path, javac: str, asm_cp: str) -> None:
    src = work_dir / "S70FusionOwnershipPatcher.java"
    src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")


def find_present_targets(jar_path: pathlib.Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    return [cls for cls in ALL_TARGET_CLASSES if cls in names]


def rewrite_jar_entries(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if (
                        info.is_dir()
                        or info.compress_type == zipfile.ZIP_STORED
                        or (name.startswith("META-INF/jarjar/") and name.endswith(".jar"))
                    ):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def discover_targets(inputs: list[pathlib.Path]) -> list[tuple[pathlib.Path, list[str]]]:
    found: list[tuple[pathlib.Path, list[str]]] = []
    seen_paths: set[pathlib.Path] = set()

    for raw_path in inputs:
        p = raw_path.resolve()
        if p.is_file():
            if p in seen_paths:
                continue
            seen_paths.add(p)
            classes = find_present_targets(p)
            if not classes:
                raise RuntimeError(f"No fusion-ownership target classes found in {p}")
            found.append((p, classes))
        elif p.is_dir():
            for jar in sorted(p.glob("*.jar")):
                if not jar.name.startswith(DIR_SCAN_PREFIXES):
                    continue
                rp = jar.resolve()
                if rp in seen_paths:
                    continue
                classes = find_present_targets(rp)
                if classes:
                    seen_paths.add(rp)
                    found.append((rp, classes))
        else:
            raise FileNotFoundError(f"Path not found: {raw_path}")

    if not found:
        raise RuntimeError("No matching target JARs found in inputs.")
    return found


def process_jar(
    jar_path: pathlib.Path,
    classes: list[str],
    apply: bool,
    java: str,
    cp: str,
    work_dir: pathlib.Path,
    idx: int,
) -> int:
    extract_dir = work_dir / f"jar_{idx}"
    extract_dir.mkdir(parents=True, exist_ok=True)
    orig_bytes: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for rel in classes:
            data = zf.read(rel)
            orig_bytes[rel] = data
            dst = extract_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)

    mode = "apply" if apply else "check"
    cmd = [java, "-cp", cp, "S70FusionOwnershipPatcher", mode, str(extract_dir), *classes]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stdout.strip():
        for line in proc.stdout.strip().splitlines():
            print(f"  [{jar_path.name}] {line}")
    if proc.stderr.strip():
        for line in proc.stderr.strip().splitlines():
            print(f"  [{jar_path.name}] ERR: {line}", file=sys.stderr)

    if not apply:
        if proc.returncode in (0, 1):
            return proc.returncode
        raise RuntimeError(f"Check failed on {jar_path.name} (rc={proc.returncode})")

    if proc.returncode != 0:
        raise RuntimeError(f"Apply failed on {jar_path.name} (rc={proc.returncode})")

    replacements: dict[str, bytes] = {}
    for rel in classes:
        new_data = (extract_dir / rel).read_bytes()
        if new_data != orig_bytes[rel]:
            replacements[rel] = new_data

    if replacements:
        rewrite_jar_entries(jar_path, replacements)
        print(f"  [{jar_path.name}] WROTE {len(replacements)} class(es) | sha256={sha256_file(jar_path)}")
    else:
        print(f"  [{jar_path.name}] NOOP (already patched) | sha256={sha256_file(jar_path)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="OW2 ASM 9.x patcher for multi-mod fused-suite ownership, version lookup, and SeedGen root dedup."
    )
    mode_grp = ap.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true", help="Read-only check (exit 0 if patched, 1 if pending)")
    mode_grp.add_argument("--apply", action="store_true", help="Apply patches atomically and idempotently")
    ap.add_argument("paths", nargs="+", type=pathlib.Path, help="Target JAR file(s) or mods directory")
    args = ap.parse_args(argv)

    try:
        targets = discover_targets(args.paths)
        javac, java = find_java_tools()
        asm_cp = find_asm_classpath()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    sep = ";" if sys.platform == "win32" else ":"
    with tempfile.TemporaryDirectory(prefix="s70_fusion_own_") as td:
        work_dir = pathlib.Path(td)
        try:
            compile_java_patcher(work_dir, javac, asm_cp)
            cp = f"{work_dir}{sep}{asm_cp}"
            any_pending = False
            for idx, (jar_path, classes) in enumerate(targets):
                rc = process_jar(jar_path, classes, args.apply, java, cp, work_dir, idx)
                if rc == 1:
                    any_pending = True
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    if not args.apply:
        return 1 if any_pending else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
