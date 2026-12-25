#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for RefinedStorage-Suite-26.4.jar (Wave 4 Slice 24 audit).

Real, proven runtime bugs fixed (missed in Wave 3):
  1. StaticResourceHandlerProvider$2.computeNext:
     - Guards amount <= 0L before constructing ResourceAmount (ResourceAmount.<init> calls
       CoreValidations.validateLargerThanZero and throws IllegalArgumentException on amount <= 0).
       Wave 3 (#779/#862) fixed this on CapabilityCacheResourceHandlerProvider$2 and
       ChemicalCapabilityCache$1, but missed StaticResourceHandlerProvider$2.
     - Reads amount before incrementing index and increments index on both skip (amount <= 0)
       and return paths (zero infinite-loop risk).
  2. ResourceHandlerExternalPatternSinkStrategyImpl.insert:
     - Replaces unchecked l2i truncation of resourceAmount.amount() with Ints.saturatedCast(long)
       before ResourceHandler.insert (prevents negative-wrap IllegalArgumentException inside
       NeoForge TransferPreconditions.checkNonEmptyNonNegative when amount > Integer.MAX_VALUE;
       exact equality check on the returned amount still rejects oversized requests cleanly).
  3. AbstractContainerMenuMixin.doClick:
     - Adds slotId < this.slots.size() guard alongside existing slotId >= 0 before this.slots.get(slotId)
       (prevents IndexOutOfBoundsException on CLONE click with out-of-range slot index).

OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier). Preserves ZIP_STORED on any nested JARs.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\RefinedStorage-Suite-26.4.jar")

TARGET_CLASSES = [
    "com/refinedmods/refinedstorage/neoforge/storage/StaticResourceHandlerProvider$2.class",
    "com/refinedmods/refinedstorage/neoforge/autocrafting/ResourceHandlerExternalPatternSinkStrategyImpl.class",
    "com/refinedmods/refinedstorage/neoforge/mixin/AbstractContainerMenuMixin.class",
]

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;

public class PatchRsW4 {
    static final String MARKER = "oalgo$rsW4Audit264";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (MARKER.equals(mn.name) && "()V".equals(mn.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    static byte[] toBytes(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] out = cw.toByteArray();
        ClassNode v = new ClassNode();
        new ClassReader(out).accept(v, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : v.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static byte[] patchStaticProviderIter(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = findMethod(cn, "computeNext",
                "()Lcom/refinedmods/refinedstorage/api/resource/ResourceAmount;");
        // Rebuild computeNext cleanly with explicit F_NEW frames (matches #862 safe pattern + amount > 0L guard):
        //   int size = this.this$0.handler.size();
        //   while (this.index < size) {
        //       Resource r = this.this$0.handler.getResource(this.index);
        //       if (!r.isEmpty()) {
        //           long amt = this.this$0.handler.getAmountAsLong(this.index);
        //           if (amt > 0L) {
        //               this.index++;
        //               return new ResourceAmount((ResourceKey) this.this$0.mapper.apply(r), amt);
        //           }
        //       }
        //       this.index++;
        //   }
        //   return (ResourceAmount) this.endOfData();
        String owner = cn.name;
        String outer = "com/refinedmods/refinedstorage/neoforge/storage/StaticResourceHandlerProvider";
        String outerDesc = "L" + outer + ";";
        String rh = "net/neoforged/neoforge/transfer/ResourceHandler";
        String rhDesc = "L" + rh + ";";
        String res = "net/neoforged/neoforge/transfer/resource/Resource";
        String ra = "com/refinedmods/refinedstorage/api/resource/ResourceAmount";
        String rk = "com/refinedmods/refinedstorage/api/resource/ResourceKey";

        InsnList il = new InsnList();
        LabelNode loopHead = new LabelNode();
        LabelNode incAndLoop = new LabelNode();
        LabelNode done = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "this$0", outerDesc));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "handler", rhDesc));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));

        il.add(loopHead);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{owner, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "index", "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "this$0", outerDesc));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "handler", rhDesc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "index", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "getResource", "(I)L" + res + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, res, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, incAndLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "this$0", outerDesc));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "handler", rhDesc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "index", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, rh, "getAmountAsLong", "(I)J", true));
        il.add(new VarInsnNode(Opcodes.LSTORE, 3));

        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, incAndLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "index", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "index", "I"));

        il.add(new TypeInsnNode(Opcodes.NEW, ra));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "this$0", outerDesc));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, outer, "mapper", "Ljava/util/function/Function;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, rk));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ra, "<init>", "(L" + rk + ";J)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(incAndLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{owner, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "index", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "index", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopHead));

        il.add(done);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{owner, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "endOfData", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ra));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.clear();
        mn.instructions.add(il);
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchExternalPatternSink(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = findMethod(cn, "insert",
                "(Lnet/neoforged/neoforge/transfer/transaction/Transaction;Lcom/refinedmods/refinedstorage/api/resource/ResourceAmount;)Lcom/refinedmods/refinedstorage/api/autocrafting/task/ExternalPatternSink$Result;");
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.L2I) {
                mn.instructions.set(n, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "com/google/common/primitives/Ints", "saturatedCast", "(J)I", false));
                replaced++;
                break;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException(cn.name + ": expected 1 L2I in insert(), found " + replaced);
        }
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchAbstractContainerMenuMixin(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = findMethod(cn, "doClick",
                "(IILnet/minecraft/world/inventory/ContainerInput;Lnet/minecraft/world/entity/player/Player;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        // Find `iload 1; ifge Lproceed; return` and insert `iload 1; aload 0; getfield slots; invokevirtual size; if_icmpge Lret`
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 1) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFGE) {
                    AbstractInsnNode ret = nextReal(ji);
                    if (ret != null && ret.getOpcode() == Opcodes.RETURN) {
                        // Reuse any existing FrameNode immediately before `ret` so at most one frame exists at `ret`.
                        AbstractInsnNode insertPos = ret;
                        boolean hasFrame = false;
                        for (AbstractInsnNode p = ret.getPrevious(); p != null && (p instanceof LineNumberNode || p instanceof LabelNode || p instanceof FrameNode); p = p.getPrevious()) {
                            insertPos = p;
                            if (p instanceof FrameNode) hasFrame = true;
                        }
                        LabelNode retLabel = new LabelNode();
                        mn.instructions.insertBefore(insertPos, retLabel);
                        if (!hasFrame) {
                            mn.instructions.insertBefore(insertPos, new FrameNode(
                                    Opcodes.F_NEW,
                                    6,
                                    new Object[]{
                                        cn.name,
                                        Opcodes.INTEGER,
                                        Opcodes.INTEGER,
                                        "net/minecraft/world/inventory/ContainerInput",
                                        "net/minecraft/world/entity/player/Player",
                                        "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
                                    },
                                    0,
                                    new Object[]{}));
                        }
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "Lnet/minecraft/core/NonNullList;"));
                        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
                        guard.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retLabel));
                        // Insert right before the first real instruction of `proceed` (after proceed's LabelNode/FrameNode!)
                        AbstractInsnNode firstProceedInsn = nextReal(ji.label);
                        if (firstProceedInsn == null) {
                            throw new IllegalStateException(cn.name + ": missing proceed instruction after slotId >= 0");
                        }
                        mn.instructions.insertBefore(firstProceedInsn, guard);
                        patched = true;
                        break;
                    }
                }
            }
        }
        if (!patched) {
            throw new IllegalStateException(cn.name + ": slotId >= 0 guard pattern not found in doClick");
        }
        addMarker(cn);
        return toBytes(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        int pending = 0;

        String[] targets = {
            "com/refinedmods/refinedstorage/neoforge/storage/StaticResourceHandlerProvider$2.class",
            "com/refinedmods/refinedstorage/neoforge/autocrafting/ResourceHandlerExternalPatternSinkStrategyImpl.class",
            "com/refinedmods/refinedstorage/neoforge/mixin/AbstractContainerMenuMixin.class",
        };
        for (int i = 0; i < targets.length; i++) {
            String rel = targets[i];
            byte[] src = Files.readAllBytes(inDir.resolve(rel));
            byte[] dst = switch (i) {
                case 0 -> patchStaticProviderIter(src);
                case 1 -> patchExternalPatternSink(src);
                case 2 -> patchAbstractContainerMenuMixin(src);
                default -> throw new AssertionError();
            };
            if (dst != null) {
                pending++;
                if ("apply".equals(mode)) {
                    Path out = outDir.resolve(rel);
                    Files.createDirectories(out.getParent());
                    Files.write(out, dst);
                }
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _run_patcher(jar_path: Path, mode: str) -> tuple[int, dict[str, bytes]]:
    asm_cp = find_asm_classpath()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="rs_w4_") as td:
        work = Path(td)
        src = work / "PatchRsW4.java"
        cls = work / "cls"
        in_dir = work / "in"
        out_dir = work / "out"
        cls.mkdir()
        in_dir.mkdir()
        out_dir.mkdir()
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        r = subprocess.run([javac, "-cp", asm_cp, "-d", str(cls), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for tc in TARGET_CLASSES:
                if tc not in names:
                    raise RuntimeError(f"Missing target class in {jar_path.name}: {tc}")
                dst = in_dir / tc
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(tc))
        r = subprocess.run(
            [java, "-cp", f"{asm_cp};{cls}", "PatchRsW4", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchRsW4 failed:\n{r.stdout}\n{r.stderr}")
        pending = 0
        for line in r.stdout.splitlines():
            if line.startswith("PENDING="):
                pending = int(line.split("=", 1)[1].strip())
        repl: dict[str, bytes] = {}
        if mode == "apply":
            for tc in TARGET_CLASSES:
                p = out_dir / tc
                if p.exists():
                    repl[tc] = p.read_bytes()
        return pending, repl


def check_jar(jar_path: Path) -> int:
    pending, _ = _run_patcher(jar_path, "check")
    if pending == 0:
        print(f"CHECK {jar_path.name}: OK (0 pending)")
        return 0
    print(f"CHECK {jar_path.name}: PENDING ({pending} classes)")
    return 1


def apply_jar(jar_path: Path) -> int:
    pending, repl = _run_patcher(jar_path, "apply")
    if pending == 0 or not repl:
        print(f"APPLY {jar_path.name}: already up-to-date (0 pending)")
        return 0
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    print(f"APPLY {jar_path.name}: patched {len(repl)} entries (sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="rs_w4_st_") as td:
        td_p = Path(td)
        a = td_p / "a.jar"
        b = td_p / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg = check_jar(a) == 1
        assert apply_jar(a) == 0
        sha1 = sha256_file(a)
        assert check_jar(a) == 0
        assert apply_jar(a) == 0
        sha2 = sha256_file(a)
        idem = sha1 == sha2
        assert apply_jar(b) == 0
        det = sha1 == sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            ns = z.namelist()
            dups = len(ns) - len(set(ns))
            bad_jij = [
                i.filename for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
