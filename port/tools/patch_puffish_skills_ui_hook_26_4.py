#!/usr/bin/env python3
"""Minimal, deterministic, idempotent OW2 ASM 9.x UI hook patcher for Puffish-Suite-26.4.jar.

Clean-room surgical patch touching ONLY one class:
  - `net/puffish/skillsmod/client/SkillsClientMod.class`
    (0% overlap with all 5 prior Puffish-Suite patchers:
     patch_swarm_p1_size_opt_26_4, patch_swarm_v21_adastra_puffish_goety_26_4,
     patch_swarm_v25_35_26_4, patch_mega_magic_26_4, patch_s50_jar_9_26_4.)

What it adds:
  1. `public synthetic ClientSkillScreenData oalgo$getScreenData()`
     Exposes the private `screenData` field for OalgoCraft's clean-room `PuffishBridge`.
  2. `private static synthetic boolean oalgo$tryOpenCustomScreen(SkillsClientMod, Optional)`
     - Respects kill-switch `-Doalgocraft.skills.ui=false` (returns `false` immediately).
     - Reflectively invokes `com.oalgocraft.client.skills.OalgoSkillsScreen.tryCreate(Object, Object, Optional)`
       passing `(self, self.screenData, categoryId)`.
     - If a non-null `net.minecraft.client.gui.screens.Screen` is returned and
       `Minecraft.getInstance()` / `mc.gui` are non-null, calls `mc.gui.setScreen(screen)` and returns `true`.
     - Guards ALL `Throwable` (`ClassNotFoundException`, `LinkageError`, etc.) and returns `false`
       so Puffish falls back 100% unchanged to its original `SkillsScreen` when `oalgocraft-client`
       is absent, disabled, or declines to handle the requested category.
  3. 5-instruction entry guard at the start of `openScreen(Ljava/util/Optional;)V`:
     calls `oalgo$tryOpenCustomScreen(this, categoryId)`; returns immediately if `true`,
     otherwise falls through untouched to original `openScreen`.

Hard invariants:
  - Zero hard/constant-pool class references to `com/oalgocraft/*` (string literal + reflection only).
  - Zero legacy graphics or windowing state references (Vulkan-safe).
  - Zero ARR `puffish_skills` source code copied.
  - Uses `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` with explicit `FrameNode`s (never `COMPUTE_FRAMES`),
    validated via `CheckClassAdapter` and ASM `BasicVerifier`.
  - Deterministic ZIP output (sorted entries, fixed 1980-01-01 00:00:00 timestamps, ZIP_DEFLATED level 6
    for class/data entries, ZIP_STORED preserved for nested `META-INF/jarjar/*.jar`), atomic replace.
  - Strict bytecode preconditions return exit code 2 on mismatch.

Usage:
  python port/tools/patch_puffish_skills_ui_hook_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_puffish_skills_ui_hook_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_puffish_skills_ui_hook_26_4.py --check --mods <mods_dir>
  python port/tools/patch_puffish_skills_ui_hook_26_4.py --apply --mods <mods_dir>
  python port/tools/patch_puffish_skills_ui_hook_26_4.py --check --jar <path/to/Puffish-Suite-26.4.jar>
  python port/tools/patch_puffish_skills_ui_hook_26_4.py --apply --jar <path/to/Puffish-Suite-26.4.jar>

Exit codes:
  --check: 0 already patched, 1 needs patch, 2 invalid jar / precondition failure / error
  --apply: 0 patched or already patched (no-op), 2 invalid jar / precondition failure / error
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    ASM_PARTS,
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR_NAME = "Puffish-Suite-26.4.jar"
TARGET_CLASS_ENTRY = "net/puffish/skillsmod/client/SkillsClientMod.class"
ZIP_DT = (1980, 1, 1, 0, 0, 0)

RC_OK = 0
RC_NEEDS_PATCH = 1
RC_ERROR = 2

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchPuffishSkillsUiHook {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SKILLS_CLIENT_MOD = "net/puffish/skillsmod/client/SkillsClientMod";
    static final String SCREEN_DATA = "net/puffish/skillsmod/client/data/ClientSkillScreenData";
    static final String SCREEN_DATA_DESC = "L" + SCREEN_DATA + ";";
    static final String SKILLS_SCREEN = "net/puffish/skillsmod/client/gui/SkillsScreen";
    static final String MC_CLASS = "net/minecraft/client/Minecraft";
    static final String GUI_CLASS = "net/minecraft/client/gui/Gui";
    static final String SCREEN_CLASS = "net/minecraft/client/gui/screens/Screen";

    static final String OPEN_SCREEN_NAME = "openScreen";
    static final String OPEN_SCREEN_DESC = "(Ljava/util/Optional;)V";

    static final String GET_SCREEN_DATA_NAME = "oalgo$getScreenData";
    static final String GET_SCREEN_DATA_DESC = "()" + SCREEN_DATA_DESC;

    static final String TRY_OPEN_NAME = "oalgo$tryOpenCustomScreen";
    static final String TRY_OPEN_DESC = "(L" + SKILLS_CLIENT_MOD + ";Ljava/util/Optional;)Z";

    static final String CUSTOM_SCREEN_CLASS_DOT = "com.oalgocraft.client.skills.OalgoSkillsScreen";
    static final String CUSTOM_TRY_CREATE_NAME = "tryCreate";
    static final String KILL_SWITCH_PROPERTY = "oalgocraft.skills.ui";

    static boolean isRealInsn(AbstractInsnNode n) {
        int t = n.getType();
        return t != AbstractInsnNode.LABEL
            && t != AbstractInsnNode.LINE
            && t != AbstractInsnNode.FRAME;
    }

    static AbstractInsnNode firstRealInsn(InsnList list) {
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (isRealInsn(n)) {
                return n;
            }
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && !isRealInsn(cur)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static MethodNode findUniqueMethod(ClassNode cn, String name, String desc) {
        MethodNode found = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                if (found != null) {
                    throw new IllegalStateException("Duplicate method " + cn.name + "." + name + desc);
                }
                found = m;
            }
        }
        return found;
    }

    static boolean hasUniqueField(ClassNode cn, String name, String desc) {
        int count = 0;
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) {
                count++;
            }
        }
        return count == 1;
    }

    static void checkUniqueMembers(ClassNode cn) {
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
    }

    static int countTryOpenCalls(MethodNode m) {
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && SKILLS_CLIENT_MOD.equals(mi.owner)
                    && TRY_OPEN_NAME.equals(mi.name)
                    && TRY_OPEN_DESC.equals(mi.desc)) {
                count++;
            }
        }
        return count;
    }

    static boolean hasVanillaOpenSequence(MethodNode m) {
        boolean hasNewSkillsScreen = false;
        boolean hasSetScreen = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && SKILLS_SCREEN.equals(ti.desc)) {
                hasNewSkillsScreen = true;
            } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && GUI_CLASS.equals(mi.owner)
                    && "setScreen".equals(mi.name)
                    && ("(L" + SCREEN_CLASS + ";)V").equals(mi.desc)) {
                hasSetScreen = true;
            }
        }
        return hasNewSkillsScreen && hasSetScreen;
    }

    static int countFrameNodes(MethodNode m) {
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode) {
                count++;
            }
        }
        return count;
    }

    static boolean startsWithEntryHook(MethodNode m) {
        AbstractInsnNode i0 = firstRealInsn(m.instructions);
        AbstractInsnNode i1 = nextReal(i0);
        AbstractInsnNode i2 = nextReal(i1);
        AbstractInsnNode i3 = nextReal(i2);
        AbstractInsnNode i4 = nextReal(i3);
        return (i0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0)
            && (i1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1)
            && (i2 instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && SKILLS_CLIENT_MOD.equals(mi.owner)
                && TRY_OPEN_NAME.equals(mi.name)
                && TRY_OPEN_DESC.equals(mi.desc))
            && (i3 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ)
            && (i4 instanceof InsnNode ret && ret.getOpcode() == Opcodes.RETURN);
    }

    static MethodNode buildGetScreenDataMethod() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_SYNTHETIC,
            GET_SCREEN_DATA_NAME,
            GET_SCREEN_DATA_DESC,
            null,
            null);
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SKILLS_CLIENT_MOD, "screenData", SCREEN_DATA_DESC));
        il.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static MethodNode buildTryOpenCustomScreenMethod() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            TRY_OPEN_NAME,
            TRY_OPEN_DESC,
            null,
            null);
        InsnList il = m.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lReturnFalse = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        il.add(lTryStart);

        // if (self == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnFalse));

        // if ("false".equalsIgnoreCase(System.getProperty("oalgocraft.skills.ui", "true"))) return false;
        il.add(new LdcInsnNode("false"));
        il.add(new LdcInsnNode(KILL_SWITCH_PROPERTY));
        il.add(new LdcInsnNode("true"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "java/lang/System",
            "getProperty",
            "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;",
            false));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "java/lang/String",
            "equalsIgnoreCase",
            "(Ljava/lang/String;)Z",
            false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lReturnFalse));

        // Class<?> cls = Class.forName("com.oalgocraft.client.skills.OalgoSkillsScreen");
        il.add(new LdcInsnNode(CUSTOM_SCREEN_CLASS_DOT));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "java/lang/Class",
            "forName",
            "(Ljava/lang/String;)Ljava/lang/Class;",
            false));

        // Method method = cls.getMethod("tryCreate", Object.class, Object.class, Optional.class);
        il.add(new LdcInsnNode(CUSTOM_TRY_CREATE_NAME));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new LdcInsnNode(Type.getObjectType("java/lang/Object")));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new LdcInsnNode(Type.getObjectType("java/lang/Object")));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new LdcInsnNode(Type.getObjectType("java/util/Optional")));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "java/lang/Class",
            "getMethod",
            "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;",
            false));

        // Object result = method.invoke(null, self, self.screenData, categoryId);
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SKILLS_CLIENT_MOD, "screenData", SCREEN_DATA_DESC));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "java/lang/reflect/Method",
            "invoke",
            "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;",
            false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (!(result instanceof Screen)) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SCREEN_CLASS));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lReturnFalse));

        // Minecraft mc = Minecraft.getInstance();
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            MC_CLASS,
            "getInstance",
            "()L" + MC_CLASS + ";",
            false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnFalse));

        // if (mc.gui == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC_CLASS, "gui", "L" + GUI_CLASS + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lReturnFalse));

        // mc.gui.setScreen((Screen) result);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC_CLASS, "gui", "L" + GUI_CLASS + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SCREEN_CLASS));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            GUI_CLASS,
            "setScreen",
            "(L" + SCREEN_CLASS + ";)V",
            false));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lTryEnd);

        // catch (Throwable ignored) { return false; }
        il.add(lCatch);
        il.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] { SKILLS_CLIENT_MOD, "java/util/Optional" },
            1,
            new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lReturnFalse);
        il.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] { SKILLS_CLIENT_MOD, "java/util/Optional" },
            0,
            new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        return m;
    }

    static byte[] emitAndVerify(ClassReader origCr, ClassNode cn) throws Exception {
        checkUniqueMembers(cn);
        // HARD INVARIANT: ClassWriter(origCr, COMPUTE_MAXS) ONLY -- never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        ClassReader verifyCr = new ClassReader(out);
        verifyCr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode verifyCn = new ClassNode(Opcodes.ASM9);
        verifyCr.accept(verifyCn, 0);
        if (verifyCn.version > Opcodes.V25) {
            throw new IllegalStateException("Emitted class major > JAVA_25: " + verifyCn.version);
        }
        checkUniqueMembers(verifyCn);
        for (MethodNode m : verifyCn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyCn.name, m);
        }
        MethodNode verifyOpen = findUniqueMethod(verifyCn, OPEN_SCREEN_NAME, OPEN_SCREEN_DESC);
        if (verifyOpen == null
                || findUniqueMethod(verifyCn, GET_SCREEN_DATA_NAME, GET_SCREEN_DATA_DESC) == null
                || findUniqueMethod(verifyCn, TRY_OPEN_NAME, TRY_OPEN_DESC) == null
                || countTryOpenCalls(verifyOpen) != 1
                || !startsWithEntryHook(verifyOpen)) {
            throw new IllegalStateException("Post-emit self-check failed for " + verifyCn.name);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchPuffishSkillsUiHook <check|apply> <inClass> <outClass>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly;
        if ("check".equals(args[0])) {
            checkOnly = true;
        } else if ("apply".equals(args[0])) {
            checkOnly = false;
        } else {
            System.err.println("PRECOND_FAIL: invalid mode " + args[0]);
            System.exit(RC_PRECOND_FAIL);
            return;
        }

        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        if (!SKILLS_CLIENT_MOD.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class name " + cn.name);
            System.exit(RC_PRECOND_FAIL);
        }
        if (cn.version > Opcodes.V25) {
            System.err.println("PRECOND_FAIL: class major > JAVA_25: " + cn.version);
            System.exit(RC_PRECOND_FAIL);
        }
        if (!hasUniqueField(cn, "screenData", SCREEN_DATA_DESC)) {
            System.err.println("PRECOND_FAIL: missing unique field screenData:" + SCREEN_DATA_DESC);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode openScreen = findUniqueMethod(cn, OPEN_SCREEN_NAME, OPEN_SCREEN_DESC);
        if (openScreen == null || (openScreen.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
            System.err.println("PRECOND_FAIL: missing concrete method " + OPEN_SCREEN_NAME + OPEN_SCREEN_DESC);
            System.exit(RC_PRECOND_FAIL);
        }
        if (!hasVanillaOpenSequence(openScreen)) {
            System.err.println("PRECOND_FAIL: openScreen lacks expected SkillsScreen/Gui.setScreen fallback");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasGetter = findUniqueMethod(cn, GET_SCREEN_DATA_NAME, GET_SCREEN_DATA_DESC) != null;
        boolean hasTryOpen = findUniqueMethod(cn, TRY_OPEN_NAME, TRY_OPEN_DESC) != null;
        int hookCalls = countTryOpenCalls(openScreen);
        boolean startsWithHook = startsWithEntryHook(openScreen);

        if (hasGetter && hasTryOpen && hookCalls == 1 && startsWithHook) {
            System.out.println("STATUS=ALREADY_PATCHED CLASS=" + cn.name);
            System.exit(RC_OK);
        }
        if (hasGetter || hasTryOpen || hookCalls != 0 || startsWithHook) {
            System.err.println(
                "PRECOND_FAIL: partial/inconsistent hook state in " + cn.name
                + " (getter=" + hasGetter + ", tryOpen=" + hasTryOpen
                + ", calls=" + hookCalls + ", entry=" + startsWithHook + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (countFrameNodes(openScreen) != 0) {
            System.err.println("PRECOND_FAIL: unexpected StackMapTable frames in unpatched openScreen");
            System.exit(RC_PRECOND_FAIL);
        }

        if (checkOnly) {
            System.out.println("STATUS=NEEDS_PATCH CLASS=" + cn.name);
            System.exit(RC_NEEDS_PATCH);
        }

        AbstractInsnNode firstReal = firstRealInsn(openScreen.instructions);
        if (firstReal == null) {
            System.err.println("PRECOND_FAIL: empty openScreen bytecode");
            System.exit(RC_PRECOND_FAIL);
        }

        LabelNode lFallback = new LabelNode();
        InsnList prefix = new InsnList();
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 0));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, 1));
        prefix.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SKILLS_CLIENT_MOD, TRY_OPEN_NAME, TRY_OPEN_DESC, false));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));
        prefix.add(new InsnNode(Opcodes.RETURN));
        prefix.add(lFallback);
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        openScreen.instructions.insertBefore(firstReal, prefix);

        cn.methods.add(buildGetScreenDataMethod());
        cn.methods.add(buildTryOpenCustomScreenMethod());

        byte[] patched = emitAndVerify(cr, cn);
        Files.write(outPath, patched);
        System.out.println("STATUS=PATCHED CLASS=" + cn.name + " BYTES=" + raw.length + "->" + patched.length);
        System.exit(RC_OK);
    }
}
"""


def _resolve_java_tools() -> tuple[str, str]:
    """Locate JDK 25 javac/java, honoring JAVA_HOME, OALGO_JDK25, then jar_tools."""
    if not os.environ.get("JAVA_HOME"):
        jdk25 = os.environ.get("OALGO_JDK25")
        if jdk25:
            suffix = ".exe" if os.name == "nt" else ""
            bin_dir = Path(jdk25) / "bin"
            javac = bin_dir / f"javac{suffix}"
            java = bin_dir / f"java{suffix}"
            if javac.is_file() and java.is_file():
                return str(javac), str(java)
    return find_java_tools()


def _resolve_asm_cp(asm_dir: Path | None) -> str:
    if asm_dir is not None:
        if not asm_dir.is_dir():
            raise FileNotFoundError(f"ASM directory not found: {asm_dir}")
        jars: list[str] = []
        for part in ASM_PARTS:
            matches = sorted(
                (p for p in asm_dir.rglob(f"{part}-*.jar") if "-sources" not in p.name and "-javadoc" not in p.name),
                reverse=True,
            )
            if not matches:
                raise FileNotFoundError(f"Missing {part}-*.jar in {asm_dir}")
            jars.append(str(matches[0]))
        return os.pathsep.join(jars)
    return find_asm_classpath()


def _resolve_jar_path(args: argparse.Namespace) -> Path:
    specified = sum(x is not None for x in (args.jar, args.mods, args.target))
    if specified != 1:
        raise ValueError("Provide exactly one target: positional <jar_or_mods_dir>, --mods <dir>, or --jar <path>")
    if args.jar is not None:
        jar_path = args.jar
    elif args.mods is not None:
        if not args.mods.is_dir():
            raise FileNotFoundError(f"Mods directory not found: {args.mods}")
        jar_path = args.mods / DEFAULT_JAR_NAME
    else:
        target: Path = args.target
        jar_path = (target / DEFAULT_JAR_NAME) if target.is_dir() else target
    if not jar_path.is_file():
        raise FileNotFoundError(f"Target JAR not found: {jar_path}")
    return jar_path.resolve()


def _rewrite_jar_deterministic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Rewrite JAR deterministically (sorted entries, fixed timestamps, JiJ ZIP_STORED preserved)."""
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        seen: set[str] = set()
        for info in zin.infolist():
            name = info.filename
            if info.is_dir() or is_signature_entry(name):
                continue
            if name in seen:
                raise ValueError(f"Duplicate entry in source JAR {jar_path.name}: {name}")
            seen.add(name)
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                elif info.compress_type == zipfile.ZIP_STORED:
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = zipfile.ZIP_DEFLATED
            entries[name] = (data, compress_type)

    for name, data in replacements.items():
        if name not in entries:
            entries[name] = (data, zipfile.ZIP_DEFLATED)

    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for name in sorted(entries.keys()):
                data, compress_type = entries[name]
                zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
                zi.compress_type = compress_type
                zi.external_attr = 0o644 << 16
                if compress_type == zipfile.ZIP_STORED:
                    zi.file_size = len(data)
                    zi.compress_size = len(data)
                    zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _run_patcher(jar_path: Path, check_only: bool, asm_dir: Path | None) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS_ENTRY not in zf.namelist():
            print(f"PRECOND_FAIL: missing {TARGET_CLASS_ENTRY} in {jar_path}", file=sys.stderr)
            return RC_ERROR
        class_bytes = zf.read(TARGET_CLASS_ENTRY)

    javac, java = _resolve_java_tools()
    asm_cp = _resolve_asm_cp(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_puffish_ui_hook_") as tmp:
        tmp_dir = Path(tmp)
        src_file = tmp_dir / "PatchPuffishSkillsUiHook.java"
        classes_dir = tmp_dir / "classes"
        classes_dir.mkdir(parents=True, exist_ok=True)
        in_class = tmp_dir / "SkillsClientMod.in.class"
        out_class = tmp_dir / "SkillsClientMod.out.class"

        src_file.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        in_class.write_bytes(class_bytes)

        compile_proc = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(classes_dir), str(src_file)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if compile_proc.returncode != 0:
            sys.stderr.write(compile_proc.stdout)
            sys.stderr.write(compile_proc.stderr)
            print(f"ERROR: javac failed (rc={compile_proc.returncode})", file=sys.stderr)
            return RC_ERROR

        mode = "check" if check_only else "apply"
        run_cp = os.pathsep.join([str(classes_dir), asm_cp])
        run_proc = subprocess.run(
            [java, "-cp", run_cp, "PatchPuffishSkillsUiHook", mode, str(in_class), str(out_class)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run_proc.stdout:
            sys.stdout.write(run_proc.stdout)
        if run_proc.stderr:
            sys.stderr.write(run_proc.stderr)

        if run_proc.returncode != RC_OK:
            return run_proc.returncode

        if check_only:
            return RC_OK

        if not out_class.is_file():
            # Already patched: no-op preserves exact bytes and SHA-256.
            print(f"UNCHANGED {jar_path.name} sha256={sha256_file(jar_path)}")
            return RC_OK

        patched_bytes = out_class.read_bytes()
        _rewrite_jar_deterministic(jar_path, {TARGET_CLASS_ENTRY: patched_bytes})
        print(f"APPLIED {jar_path.name} sha256={sha256_file(jar_path)}")
        return RC_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check",
        action="store_true",
        help="Check whether the UI hook is applied (exit 0=patched, 1=unpatched, 2=error)",
    )
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Apply the UI hook idempotently in place (exit 0=ok, 2=error)",
    )
    parser.add_argument("--mods", type=Path, help=f"Mods folder containing {DEFAULT_JAR_NAME}")
    parser.add_argument("--jar", type=Path, help=f"Direct path to {DEFAULT_JAR_NAME}")
    parser.add_argument("--asm-dir", type=Path, help="Optional directory containing OW2 ASM 9.x jars")
    parser.add_argument("target", nargs="?", type=Path, help=f"Positional {DEFAULT_JAR_NAME} or mods folder")
    args = parser.parse_args(argv)

    try:
        jar_path = _resolve_jar_path(args)
        return _run_patcher(jar_path, check_only=args.check, asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return RC_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
