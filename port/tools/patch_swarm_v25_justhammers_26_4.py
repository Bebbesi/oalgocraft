#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for JustHammers-Suite-26.4.jar (Wave 3 Slice 07 audit).

Fixes (3 classes, zero COMPUTE_FRAMES):
  1. pro/mikey/justhammers/neoforge/mixin/ServerPlayerGameModeMixinNeoForge:
     - justhammers$beforeRemoveBlock(BlockPos, CallbackInfoReturnable):
       Guard with `if (this.player.preventsBlockDrops())` so Creative mode (which skips
       mineBlock and calls removeBlock directly) triggers causeAoe once, and Survival mode
       (which calls mineBlock then removeBlock in MC 26.4 ServerPlayerGameMode.destroyBlock)
       no longer runs causeAoe twice per block break.
  2. pro/mikey/justhammers/HammerItem:
     - getDestroySpeed(ItemStack, BlockState):
       Return 0.0f instead of -1.0f when !ALLOW_HAMMER_BREAKING && maxDamage - damage <= 1.
       MC 26.4 BlockBehaviour.getDestroyProgress only checks -1.0f on BlockState, not on
       ItemStack, so -1.0f caused MultiPlayerGameMode.destroyProgress to go negative.
     - findAndBreakNearBlocks(BlockHitResult, BlockPos, ItemStack, Level, LivingEntity):
       Call pos = pos.immutable() before comparing/storing/capturing the reused MutableBlockPos
       yielded by BlockPos.betweenClosedStream(BoundingBox) (BlockPos$4 cursor), and replace
       the `pos != blockPos` reference comparison with `!pos.equals(blockPos)`.
  3. pro/mikey/justhammers/recipe/RepairRecipe:
     - getRemainingItems(CraftingInput) & assemble(CraftingInput):
       Guard against repairAmount <= 0.0 or non-finite values (NaN/Infinity; nanitelibrary's
       NETWORK_JSON5 allows NaN/Infinity) before dividing currentDamage / repairAmount, avoiding
       division-by-zero consuming an entire stack of repair items for 0 durability repaired.

Uses OW2 ASM 9.x (EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames + CheckClassAdapter +
BasicVerifier + full-classpath HotSpot java -Xverify:all). Preserves ZIP_STORED JiJ entries.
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

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v2\JustHammers-Suite-26.4.jar")
MC_CACHE_ROOT = Path.home() / ".gradle" / "caches" / "fabric-loom" / "minecraftMaven" / "net" / "minecraft" / "neoforge-26.4.0.32-beta-minecraft-merged-deobf"
TARGET_CLASSES = (
    "pro/mikey/justhammers/neoforge/mixin/ServerPlayerGameModeMixinNeoForge.class",
    "pro/mikey/justhammers/HammerItem.class",
    "pro/mikey/justhammers/recipe/RepairRecipe.class",
)

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchJustHammersSlice07 {
    private static final String MARKER = "oalgo$jhSlice07";
    private static final String MIXIN_CLS = "pro/mikey/justhammers/neoforge/mixin/ServerPlayerGameModeMixinNeoForge";
    private static final String HAMMER_CLS = "pro/mikey/justhammers/HammerItem";
    private static final String REPAIR_CLS = "pro/mikey/justhammers/recipe/RepairRecipe";
    private static final String BPOS = "net/minecraft/core/BlockPos";
    private static final String SPLAYER = "net/minecraft/server/level/ServerPlayer";
    private static final String ISTACK = "net/minecraft/world/item/ItemStack";
    private static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String CINPUT = "net/minecraft/world/item/crafting/CraftingInput";
    private static final String CIR = "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";
    private static final String NONNULL = "net/minecraft/core/NonNullList";
    private static final String PAIR = "com/mojang/datafixers/util/Pair";

    private static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static void patchMixin(ClassNode cn) {
        MethodNode mn = reqMethod(cn, "justhammers$beforeRemoveBlock", "(L" + BPOS + ";L" + CIR + ";)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode end = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MIXIN_CLS, "player", "L" + SPLAYER + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPLAYER, "preventsBlockDrops", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, end));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MIXIN_CLS, "hammerMineBlock", "(L" + BPOS + ";)V", false));
        il.add(end);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MIXIN_CLS, BPOS, CIR}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 2;
        mn.maxLocals = 3;
    }

    private static void patchHammer(ClassNode cn) {
        // 1) getDestroySpeed: -1.0f -> 0.0f
        MethodNode gds = reqMethod(cn, "getDestroySpeed", "(L" + ISTACK + ";L" + BSTATE + ";)F");
        int replacedSpeed = 0;
        for (AbstractInsnNode insn = gds.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.LDC) {
                LdcInsnNode ldc = (LdcInsnNode) insn;
                if (ldc.cst instanceof Float f && f.floatValue() == -1.0f) {
                    AbstractInsnNode nxt = nextReal(insn);
                    if (nxt != null && nxt.getOpcode() == Opcodes.FRETURN) {
                        gds.instructions.set(insn, new InsnNode(Opcodes.FCONST_0));
                        replacedSpeed++;
                    }
                }
            }
        }
        if (replacedSpeed != 1) {
            throw new IllegalStateException("Expected 1 LDC -1.0f before FRETURN in HammerItem.getDestroySpeed, found " + replacedSpeed);
        }

        // 2) findAndBreakNearBlocks: pos = pos.immutable() before `pos != blockPos`, and replace IF_ACMPEQ with !pos.equals(blockPos)
        MethodNode fab = reqMethod(cn, "findAndBreakNearBlocks",
            "(Lnet/minecraft/world/phys/BlockHitResult;L" + BPOS + ";L" + ISTACK + ";Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/LivingEntity;)V");
        int replacedCmp = 0;
        for (AbstractInsnNode insn = fab.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) insn).var == 12) {
                AbstractInsnNode n1 = nextReal(insn);
                AbstractInsnNode n2 = nextReal(n1);
                if (n1 != null && n1.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n1).var == 2
                        && n2 != null && n2.getOpcode() == Opcodes.IF_ACMPEQ) {
                    JumpInsnNode jmp = (JumpInsnNode) n2;
                    InsnList pre = new InsnList();
                    pre.add(new VarInsnNode(Opcodes.ALOAD, 12));
                    pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "immutable", "()L" + BPOS + ";", false));
                    pre.add(new VarInsnNode(Opcodes.ASTORE, 12));
                    fab.instructions.insertBefore(insn, pre);
                    fab.instructions.insertBefore(jmp, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "equals", "(Ljava/lang/Object;)Z", false));
                    fab.instructions.set(jmp, new JumpInsnNode(Opcodes.IFNE, jmp.label));
                    replacedCmp++;
                    break;
                }
            }
        }
        if (replacedCmp != 1) {
            throw new IllegalStateException("Expected 1 (ALOAD 12; ALOAD 2; IF_ACMPEQ) in HammerItem.findAndBreakNearBlocks, found " + replacedCmp);
        }
    }

    private static void patchRepairMethod(MethodNode mn, int repairLocal, boolean returnEmptyStack, Object[] frameLocals) {
        int hits = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKESTATIC) {
                MethodInsnNode mi = (MethodInsnNode) insn;
                if (mi.owner.equals("java/lang/Math") && mi.name.equals("floor") && mi.desc.equals("(D)D")) {
                    AbstractInsnNode nxt = nextReal(insn);
                    if (nxt != null && nxt.getOpcode() == Opcodes.DSTORE && ((VarInsnNode) nxt).var == repairLocal) {
                        InsnList guard = new InsnList();
                        LabelNode invalid = new LabelNode();
                        LabelNode valid = new LabelNode();
                        guard.add(new VarInsnNode(Opcodes.DLOAD, repairLocal));
                        guard.add(new InsnNode(Opcodes.DCONST_0));
                        guard.add(new InsnNode(Opcodes.DCMPL));
                        guard.add(new JumpInsnNode(Opcodes.IFLE, invalid));
                        guard.add(new VarInsnNode(Opcodes.DLOAD, repairLocal));
                        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
                        guard.add(new JumpInsnNode(Opcodes.IFNE, valid));
                        guard.add(invalid);
                        guard.add(new FrameNode(Opcodes.F_NEW, frameLocals.length, frameLocals, 0, new Object[]{}));
                        if (returnEmptyStack) {
                            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, ISTACK, "EMPTY", "L" + ISTACK + ";"));
                        } else {
                            guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        }
                        guard.add(new InsnNode(Opcodes.ARETURN));
                        guard.add(valid);
                        guard.add(new FrameNode(Opcodes.F_NEW, frameLocals.length, frameLocals, 0, new Object[]{}));
                        mn.instructions.insert(nxt, guard);
                        hits++;
                        break;
                    }
                }
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("Expected 1 Math.floor -> DSTORE " + repairLocal + " in RepairRecipe." + mn.name + ", found " + hits);
        }
    }

    private static void patchRepair(ClassNode cn) {
        MethodNode rem = reqMethod(cn, "getRemainingItems", "(L" + CINPUT + ";)L" + NONNULL + ";");
        Object[] remLocals = new Object[]{
            REPAIR_CLS, CINPUT, NONNULL, PAIR, ISTACK, ISTACK, Opcodes.INTEGER, Opcodes.INTEGER, "java/lang/Double", Opcodes.DOUBLE
        };
        patchRepairMethod(rem, 9, false, remLocals);

        MethodNode asm = reqMethod(cn, "assemble", "(L" + CINPUT + ";)L" + ISTACK + ";");
        Object[] asmLocals = new Object[]{
            REPAIR_CLS, CINPUT, PAIR, ISTACK, ISTACK, ISTACK, Opcodes.INTEGER, "java/lang/Double", Opcodes.DOUBLE
        };
        patchRepairMethod(asm, 8, true, asmLocals);
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static byte[] patchClass(byte[] in) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        switch (cn.name) {
            case MIXIN_CLS -> patchMixin(cn);
            case HAMMER_CLS -> patchHammer(cn);
            case REPAIR_CLS -> patchRepair(cn);
            default -> throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    private static boolean checkClass(byte[] in) {
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        if (!cn.name.equals(MIXIN_CLS) && !cn.name.equals(HAMMER_CLS) && !cn.name.equals(REPAIR_CLS)) {
            throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
        return hasMarker(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if (mode.equals("check")) {
            for (int i = 1; i < args.length; i++) {
                if (!checkClass(Files.readAllBytes(Path.of(args[i])))) {
                    System.out.println("UNPATCHED:" + args[i]);
                    return;
                }
            }
            System.out.println("PATCHED");
        } else if (mode.equals("patch")) {
            byte[] res = patchClass(Files.readAllBytes(Path.of(args[1])));
            if (res == null) {
                System.out.println("ALREADY_PATCHED");
            } else {
                Files.write(Path.of(args[2]), res);
                System.out.println("PATCHED");
            }
        } else {
            throw new IllegalArgumentException("Bad mode: " + mode);
        }
    }
}
"""

JVM_VERIFY_JAVA = r"""
public class JvmVerifyJhS07 {
    public static void main(String[] args) throws Exception {
        ClassLoader cl = JvmVerifyJhS07.class.getClassLoader();
        int ok = 0;
        for (String name : args) {
            try {
                Class<?> c = Class.forName(name, false, cl);
                c.getDeclaredMethods();
                System.out.println("OK " + name);
                ok++;
            } catch (VerifyError | ClassFormatError e) {
                System.out.println("VERIFY_FAIL " + name + ": " + e);
                System.exit(1);
            }
        }
        System.out.println("SUMMARY ok=" + ok + " fail=0");
    }
}
"""


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = wd / "PatchJustHammersSlice07.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    java = find_java_tool("java")
    res = subprocess.run([java, "-cp", f"{wd}{os.pathsep}{asm_cp}", "PatchJustHammersSlice07", *args],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Helper failed (rc={res.returncode}):\n{res.stdout}")
    return res.stdout.strip()


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, dups, bad_jij


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    files = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for idx, cls in enumerate(TARGET_CLASSES):
            p = wd / f"chk_{idx}.class"
            p.write_bytes(zf.read(cls))
            files.append(str(p))
    return run_helper(wd, asm_cp, "check", *files)


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for idx, cls in enumerate(TARGET_CLASSES):
            inp = wd / f"in_{idx}.class"
            outp = wd / f"out_{idx}.class"
            inp.write_bytes(zf.read(cls))
            status = run_helper(wd, asm_cp, "patch", str(inp), str(outp))
            if status == "PATCHED":
                replacements[cls] = outp.read_bytes()
    if not replacements:
        return "ALREADY_PATCHED"
    rewrite_jar_atomic(jar_path, replacements)
    bad, dups, bad_jij = verify_jar_integrity(jar_path)
    if bad is not None or dups != 0 or bad_jij:
        raise RuntimeError(f"Integrity failed: testzip={bad}, dups={dups}, bad_jij={bad_jij}")
    return f"PATCHED({len(replacements)})"


def run_jvm_verify(jar_path: Path, wd: Path) -> str:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp_parts = [str(wd), str(jar_path)]
    if MC_CACHE_ROOT.exists():
        for j in sorted(MC_CACHE_ROOT.rglob("*.jar")):
            if "-sources" not in j.name:
                cp_parts.append(str(j))
    lib_dir = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
    if lib_dir.exists():
        cp_parts.extend(str(p) for p in sorted(lib_dir.rglob("*.jar")))
    # Also include JiJ inside the jar
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                jp = wd / Path(info.filename).name
                jp.write_bytes(zf.read(info.filename))
                cp_parts.append(str(jp))
    src = wd / "JvmVerifyJhS07.java"
    src.write_text(JVM_VERIFY_JAVA, encoding="utf-8")
    subprocess.run([javac, str(src)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    argfile = wd / "jh_s07_verify.args"
    argfile.write_text(f"-cp\n{os.pathsep.join(cp_parts)}\n", encoding="utf-8")
    cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
    res = subprocess.run([java, "-Xverify:all", f"@{argfile}", "JvmVerifyJhS07", *cls_names],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if res.returncode != 0 or "VERIFY_FAIL" in res.stdout:
        raise RuntimeError(f"HotSpot -Xverify:all failed:\n{res.stdout}")
    return res.stdout.strip().splitlines()[-1]


def self_test(jar_path: Path) -> None:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="jh_s07_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1, s2 = wd / "c1.jar", wd / "c2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r2 = apply_jar(s1, wd, asm_cp)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == sha256_file(s1))
        apply_jar(s2, wd, asm_cp)
        det = h1 == sha256_file(s2)
        bad, dups, bad_jij = verify_jar_integrity(s1)
        javap = find_java_tool("javap")
        cls_names = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
        jp = subprocess.run([javap, "-cp", str(s1), "-p", "-c", "-v", *cls_names],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        javap_ok = jp.returncode == 0 and "Error:" not in jp.stdout
        jvm_v = run_jvm_verify(s1, wd)
        neg_ok = False
        neg = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg.write_bytes(zf.read("pro/mikey/justhammers/HammerItems.class"))
        try:
            run_helper(wd, asm_cp, "check", str(neg))
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST r1={r1} IDEM={idem} DET={det} NEG={neg_ok} testzip={bad} dups={dups} bad_jij={bad_jij} javap_ok={javap_ok} jvm=[{jvm_v}] sha256={h1}")
        if not (idem and det and neg_ok and bad is None and dups == 0 and not bad_jij and javap_ok):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="jh_s07_patch_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            st = check_jar(args.jar, wd, asm_cp)
            print(f"CHECK {args.jar.name}: {st}")
            return 0 if st == "PATCHED" else 1
        res = apply_jar(args.jar, wd, asm_cp)
        print(f"APPLY {args.jar.name}: {res} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
