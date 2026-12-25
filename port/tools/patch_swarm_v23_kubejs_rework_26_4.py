#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for KubeJS-Suite-26.4.jar (MC 26.4).

Slice 1 rework, thread-safety & allocation reduction (preserves all prior KubeJS/Rhino/BAT patches):
1. `dev/latvian/mods/kubejs/recipe/RecipesKubeEvent#applyChanges`:
   Replaces both `Collection.parallelStream()` calls (which contend on `ForkJoinPool.commonPool()`
   across 4-core CPUs and risk races in `peek(consumer)`) with sequential `Collection.stream()`.
2. `dev/latvian/mods/kubejs/player/KubeJSPlayerEventHandler#{inventoryOpened,inventoryClosed}`:
   Skips calling `menu.getType()` when `menu instanceof InventoryMenu` (which otherwise throws and
   silently catches `UnsupportedOperationException` on every player inventory open/close).
3. `dev/latvian/mods/kubejs/util/ScheduledEvents$ScheduledEvent#tick`:
   Replaces raw `Throwable.printStackTrace()` with `ConsoleJS.SERVER.error(Throwable)` so script
   scheduler errors route cleanly through KubeJS logging.
4. `dev/latvian/mods/kubejs/plugin/builtin/wrapper/UtilsWrapper#regex(String, int)`:
   Adds bounded `ConcurrentHashMap<String, Pattern>` cache (`MAX_ENTRIES = 512`) to avoid
   recompiling identical script regexes on every event invocation.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_swarm_v23_kubejs_rework_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_swarm_v23_kubejs_rework_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_swarm_v23_kubejs_rework_26_4.py --self-test <jar_or_dir>
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGET_JAR = "KubeJS-Suite-26.4.jar"

TARGET_CLASSES = [
    "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent.class",
    "dev/latvian/mods/kubejs/player/KubeJSPlayerEventHandler.class",
    "dev/latvian/mods/kubejs/util/ScheduledEvents$ScheduledEvent.class",
    "dev/latvian/mods/kubejs/plugin/builtin/wrapper/UtilsWrapper.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class KubeJSReworkPatcher {
    static final String RKE = "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent";
    static final String PEH = "dev/latvian/mods/kubejs/player/KubeJSPlayerEventHandler";
    static final String SEV = "dev/latvian/mods/kubejs/util/ScheduledEvents$ScheduledEvent";
    static final String UTW = "dev/latvian/mods/kubejs/plugin/builtin/wrapper/UtilsWrapper";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path dir = Path.of(args[1]);
        int already = 0;
        int changed = 0;

        for (String cls : new String[]{RKE, PEH, SEV, UTW}) {
            Path p = dir.resolve(cls.replace('/', File.separatorChar) + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            byte[] in = Files.readAllBytes(p);
            ClassNode cn = new ClassNode();
            new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean done = switch (cls) {
                case RKE -> patchRecipesKubeEvent(cn, mode.equals("check"));
                case PEH -> patchPlayerEventHandler(cn, mode.equals("check"));
                case SEV -> patchScheduledEvent(cn, mode.equals("check"));
                case UTW -> patchUtilsWrapper(cn, mode.equals("check"));
                default -> throw new IllegalStateException(cls);
            };
            if (done) {
                already++;
            } else if (mode.equals("check")) {
                changed++;
            } else {
                Files.write(p, emitAndVerify(cn));
                changed++;
            }
        }
        System.out.println("MODE=" + mode + " ALREADY=" + already + " CHANGED=" + changed);
        if (mode.equals("check") && changed > 0) System.exit(1);
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassWriter sink = new ClassWriter(0);
        new ClassReader(bytes).accept(new CheckClassAdapter(sink, true), ClassReader.EXPAND_FRAMES);
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(vn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vn.methods) {
            try {
                analyzer.analyze(vn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed for " + vn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    // 1. RecipesKubeEvent#applyChanges: replace parallelStream() with stream()
    static boolean patchRecipesKubeEvent(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "applyChanges", "(Ljava/util/Map;)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + RKE + "#applyChanges");
            System.exit(2);
        }
        int parallelCount = 0;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/Collection")
                    && mi.name.equals("parallelStream") && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                parallelCount++;
                if (!checkOnly) mi.name = "stream";
            }
        }
        if (parallelCount == 0) {
            // Check marker: ensure method still calls Collection.stream() at least twice
            int streamCount = 0;
            for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
                if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/Collection")
                        && mi.name.equals("stream") && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                    streamCount++;
                }
            }
            if (streamCount >= 2) return true;
            System.err.println("PATTERN_MISMATCH: " + RKE + "#applyChanges");
            System.exit(2);
        }
        return false;
    }

    // 2. KubeJSPlayerEventHandler: skip getType() on InventoryMenu (avoids throwing every inventory open/close)
    static boolean patchPlayerEventHandler(ClassNode cn, boolean checkOnly) {
        boolean already = false;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("oalgo$menuKey")) {
                already = true;
                break;
            }
        }
        if (already) return true;

        MethodNode open = findMethod(cn, "inventoryOpened",
            "(Lnet/neoforged/neoforge/event/entity/player/PlayerContainerEvent$Open;)V");
        MethodNode close = findMethod(cn, "inventoryClosed",
            "(Lnet/neoforged/neoforge/event/entity/player/PlayerContainerEvent$Close;)V");
        if (open == null || close == null) {
            System.err.println("MISSING_METHOD: " + PEH + "#inventoryOpened/Closed");
            System.exit(2);
        }
        MethodInsnNode openCall = findGetTypeCall(open);
        MethodInsnNode closeCall = findGetTypeCall(close);
        if (openCall == null || closeCall == null) {
            System.err.println("PATTERN_MISMATCH: " + PEH + "#getType");
            System.exit(2);
        }
        if (checkOnly) return false;

        // Add private static ResourceKey oalgo$menuKey(AbstractContainerMenu)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$menuKey",
            "(Lnet/minecraft/world/inventory/AbstractContainerMenu;)Lnet/minecraft/resources/ResourceKey;",
            null, null);
        InsnList il = helper.instructions;
        LabelNode lNotInv = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/inventory/InventoryMenu"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotInv));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNotInv);
        il.add(fnew(new Object[]{"net/minecraft/world/inventory/AbstractContainerMenu"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/AbstractContainerMenu",
            "getType", "()Lnet/minecraft/world/inventory/MenuType;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/MenuType",
            "kjs$getKey", "()Lnet/minecraft/resources/ResourceKey;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        // Replace `menu.getType().kjs$getKey()` with `oalgo$menuKey(menu)`
        for (MethodNode target : new MethodNode[]{open, close}) {
            MethodInsnNode gt = findGetTypeCall(target);
            AbstractInsnNode kk = gt.getNext();
            target.instructions.set(gt, new MethodInsnNode(Opcodes.INVOKESTATIC, PEH, "oalgo$menuKey",
                "(Lnet/minecraft/world/inventory/AbstractContainerMenu;)Lnet/minecraft/resources/ResourceKey;", false));
            target.instructions.remove(kk);
        }
        return false;
    }

    static MethodInsnNode findGetTypeCall(MethodNode mn) {
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi
                    && mi.owner.equals("net/minecraft/world/inventory/AbstractContainerMenu")
                    && mi.name.equals("getType")
                    && mi.desc.equals("()Lnet/minecraft/world/inventory/MenuType;")
                    && ins.getNext() instanceof MethodInsnNode next
                    && next.name.equals("kjs$getKey")) {
                return mi;
            }
        }
        return null;
    }

    // 3. ScheduledEvents$ScheduledEvent#tick: route unexpected Throwable to ConsoleJS.SERVER.error
    static boolean patchScheduledEvent(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "tick", "()Z");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + SEV + "#tick");
            System.exit(2);
        }
        MethodInsnNode target = null;
        boolean already = false;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Throwable")
                    && mi.name.equals("printStackTrace") && mi.desc.equals("()V")) {
                target = mi;
                break;
            }
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("dev/latvian/mods/kubejs/script/ConsoleJS")
                    && mi.name.equals("error") && mi.desc.equals("(Ljava/lang/String;Ljava/lang/Throwable;)Ldev/latvian/mods/kubejs/script/ConsoleLine;")) {
                already = true;
            }
        }
        if (target == null) {
            if (already) return true;
            System.err.println("PATTERN_MISMATCH: " + SEV + "#tick printStackTrace");
            System.exit(2);
        }
        if (checkOnly) return false;

        InsnList rep = new InsnList();
        // stack currently has [Throwable] (from ALOAD 1 right before target)
        // Remove ALOAD 1 and emit: GETSTATIC ConsoleJS.SERVER; LDC "..."; ALOAD 1; INVOKEVIRTUAL ConsoleJS.error; POP
        AbstractInsnNode prev = target.getPrevious();
        if (!(prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD)) {
            System.err.println("PATTERN_MISMATCH: " + SEV + "#tick prev not ALOAD");
            System.exit(2);
        }
        int errSlot = ((VarInsnNode) prev).var;
        rep.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/latvian/mods/kubejs/script/ConsoleJS",
            "SERVER", "Ldev/latvian/mods/kubejs/script/ConsoleJS;"));
        rep.add(new LdcInsnNode("Error in scheduled event"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, errSlot));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/latvian/mods/kubejs/script/ConsoleJS",
            "error", "(Ljava/lang/String;Ljava/lang/Throwable;)Ldev/latvian/mods/kubejs/script/ConsoleLine;", false));
        rep.add(new InsnNode(Opcodes.POP));
        mn.instructions.insertBefore(prev, rep);
        mn.instructions.remove(prev);
        mn.instructions.remove(target);
        return false;
    }

    // 4. UtilsWrapper#regex(String, int): bounded cache (<=512) to avoid recompiling identical regexes
    static boolean patchUtilsWrapper(ClassNode cn, boolean checkOnly) {
        int fieldAcc = ((cn.access & Opcodes.ACC_INTERFACE) != 0 ? Opcodes.ACC_PUBLIC : Opcodes.ACC_PRIVATE)
            | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL;
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("oalgo$REGEX_CACHE")) {
                if (fn.access != fieldAcc) {
                    if (checkOnly) return false;
                    fn.access = fieldAcc;
                    return false;
                }
                return true;
            }
        }
        MethodNode mn = findMethod(cn, "regex", "(Ljava/lang/String;I)Ljava/util/regex/Pattern;");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + UTW + "#regex(String, int)");
            System.exit(2);
        }
        if (checkOnly) return false;

        cn.fields.add(new FieldNode(fieldAcc,
            "oalgo$REGEX_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        // Add or update <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        InsnList initCache = new InsnList();
        initCache.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        initCache.add(new InsnNode(Opcodes.DUP));
        initCache.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        initCache.add(new FieldInsnNode(Opcodes.PUTSTATIC, UTW, "oalgo$REGEX_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(initCache);
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            clinit.instructions.insert(initCache);
        }

        // Replace body of regex(String, int)
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lCompile = new LabelNode();
        LabelNode lNoPut = new LabelNode();

        // key = flags + ":" + pattern
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InvokeDynamicInsnNode("makeConcatWithConstants", "(ILjava/lang/String;)Ljava/lang/String;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/StringConcatFactory", "makeConcatWithConstants",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;",
                false),
            "\u0001:\u0001"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UTW, "oalgo$REGEX_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
            "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/regex/Pattern"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCompile));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCompile);
        il.add(fnew(new Object[]{"java/lang/String", Opcodes.INTEGER, "java/lang/String", "java/util/regex/Pattern"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/regex/Pattern",
            "compile", "(Ljava/lang/String;I)Ljava/util/regex/Pattern;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UTW, "oalgo$REGEX_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNoPut));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UTW, "oalgo$REGEX_CACHE", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
            "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNoPut);
        il.add(fnew(new Object[]{"java/lang/String", Opcodes.INTEGER, "java/lang/String", "java/util/regex/Pattern"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        return false;
    }
}
"""


def resolve_jar(arg: Path) -> Path:
    return arg / TARGET_JAR if arg.is_dir() else arg


def run_patcher(jar_path: Path, mode: str, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(find_asm_paths(asm_dir))

    with tempfile.TemporaryDirectory(prefix="kubejs_rework_") as td:
        tmp = Path(td)
        cls_dir = tmp / "classes"
        cls_dir.mkdir()
        extracted: list[str] = []
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    print(f"MISSING_ENTRY: {rel}", file=sys.stderr)
                    return 2
                dst = cls_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
                extracted.append(rel)

        src_file = tmp / "KubeJSReworkPatcher.java"
        src_file.write_text(JAVA_SRC, encoding="utf-8")
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        res = subprocess.run([javac, "-cp", asm_cp, "-d", str(bin_dir), str(src_file)],
                             capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return 2

        run = subprocess.run([java, "-cp", asm_cp + os.pathsep + str(bin_dir),
                              "KubeJSReworkPatcher", mode, str(cls_dir)],
                             capture_output=True, text=True)
        if run.stdout:
            print(run.stdout.strip())
        if run.stderr:
            print(run.stderr.strip(), file=sys.stderr)
        if run.returncode != 0:
            return run.returncode

        if mode == "apply":
            if "CHANGED=0" in run.stdout:
                return 0
            replacements = {rel: (cls_dir / rel).read_bytes() for rel in extracted}
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {jar_path.name} SHA256={sha256_file(jar_path)}")
        return 0


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="kubejs_selftest_") as td:
        tmp = Path(td)
        c1 = tmp / "c1.jar"
        c2 = tmp / "c2.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r1 = run_patcher(c1, "apply", asm_dir)
        h1 = sha256_file(c1)
        chk = run_patcher(c1, "check", asm_dir)
        r_idem = run_patcher(c1, "apply", asm_dir)
        h1_idem = sha256_file(c1)
        r2 = run_patcher(c2, "apply", asm_dir)
        h2 = sha256_file(c2)

        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASSES[0]:
                    zout.writestr(info, zin.read(info.filename))
        r_neg = run_patcher(neg, "check", asm_dir)

        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()

        idem = (r1 == 0 and chk == 0 and r_idem == 0 and h1 == h1_idem)
        det = (r2 == 0 and h1 == h2)
        neg_ok = (r_neg == 2)
        print(f"SELF_TEST r1={r1} chk={chk} r_idem={r_idem} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} SHA256={h1}")
        return 0 if (idem and det and neg_ok and tz is None) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target")
    args = ap.parse_args()
    jar = resolve_jar(Path(args.target))
    if args.self_test:
        return self_test(jar, args.asm_dir)
    return run_patcher(jar, "check" if args.check else "apply", args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
