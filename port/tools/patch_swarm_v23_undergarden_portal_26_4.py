#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for The_Undergarden-26.4-0.9.9.jar (#3623/#3654).

Fixes portal & spawn-safety bugs in UndergardenPortalForcer & UndergardenSpawnEvents:
1. UndergardenPortalForcer.<clinit>: removes classload-time ModConfigSpec.get() and
   Objects.requireNonNull(Identifier.tryParse(...)) NPE; adds lazy null-safe
   oalgo$frame() helper falling back to Blocks.STONE_BRICKS.defaultBlockState().
2. UndergardenPortalForcer.createPortal: scans down to level.getMinY() (fixes
   skipping Depths y=-64..-1).
3. UndergardenPortalForcer.canHostFrame: fixes `i * directionClockWise` typo ->
   `i * direction` so portal width is checked along the portal axis.
4. UndergardenSpawnEvents.getUndergardenRespawnPos: scans down to level.getMinY()
   and checks 2 blocks of air headroom via oalgo$hasHeadroom(LevelReader, BlockPos).

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no COMPUTE_FRAMES),
CheckClassAdapter + BasicVerifier, and real HotSpot JVM `-Xverify:all`.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DEFAULT_MC_LIB_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\The_Undergarden-26.4-0.9.9.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchUndergardenPortal {
    static final String UPF = "quek/undergarden/block/portal/UndergardenPortalForcer";
    static final String USE = "quek/undergarden/event/UndergardenSpawnEvents";
    static final String UGC = "quek/undergarden/UndergardenConfig$Common";
    static final String CV = "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String REG = "net/minecraft/core/registries/BuiltInRegistries";
    static final String DREG = "net/minecraft/core/DefaultedRegistry";
    static final String BLK = "net/minecraft/world/level/block/Block";
    static final String BLKS = "net/minecraft/world/level/block/Blocks";
    static final String BS = "net/minecraft/world/level/block/state/BlockState";
    static final String SL = "net/minecraft/server/level/ServerLevel";
    static final String LR = "net/minecraft/world/level/LevelReader";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String DIR = "net/minecraft/core/Direction";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return cn.methods.stream().anyMatch(m -> name.equals(m.name) && desc.equals(m.desc));
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) n = n.getPrevious();
        return n;
    }

    static void addFrameHelper(ClassNode cn) {
        String desc = "()L" + BS + ";";
        if (hasMethod(cn, "oalgo$frame", desc)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$frame", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode tryParseDone = new LabelNode();
        LabelNode fallback = new LabelNode();
        // String raw = UndergardenConfig.Common.return_portal_frame_block_id.get();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, UGC, "return_portal_frame_block_id", "L" + CV + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CV, "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID, "tryParse", "(Ljava/lang/String;)L" + ID + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REG, "BLOCK", "L" + DREG + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DREG, "containsKey", "(L" + ID + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, fallback));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REG, "BLOCK", "L" + DREG + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DREG, "getValue", "(L" + ID + ";)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, BLK));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLK, "defaultBlockState", "()L" + BS + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(fallback);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BLKS, "STONE_BRICKS", "L" + BLK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLK, "defaultBlockState", "()L" + BS + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        cn.methods.add(mn);
    }

    static void addHeadroomHelper(ClassNode cn) {
        String desc = "(L" + LR + ";L" + BP + ";)Z";
        if (hasMethod(cn, "oalgo$hasHeadroom", desc)) return;
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, "oalgo$hasHeadroom", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode retFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LR, "isEmptyBlock", "(L" + BP + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BP, "above", "()L" + BP + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LR, "isEmptyBlock", "(L" + BP + ";)Z", true));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        cn.methods.add(mn);
    }

    static int patchPortalForcer(ClassNode cn) {
        if (hasMethod(cn, "oalgo$frame", "()L" + BS + ";")) return 0;
        int changes = 0;
        addFrameHelper(cn);

        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) {
                // Keep only PUTSTATIC PLAY_PORTAL_SOUND (remove everything up to and including PUTSTATIC FRAME)
                AbstractInsnNode cutEnd = null;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.PUTSTATIC
                            && UPF.equals(fin.owner) && "FRAME".equals(fin.name)) {
                        cutEnd = n;
                        break;
                    }
                }
                if (cutEnd == null) throw new IllegalStateException("PUTSTATIC FRAME not found in <clinit>");
                AbstractInsnNode cur = mn.instructions.getFirst();
                while (cur != null) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    if (cur == cutEnd) break;
                    cur = nxt;
                }
                changes++;
                continue;
            }
            if (mn.name.startsWith("oalgo$")) continue;

            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                        && UPF.equals(fin.owner) && "FRAME".equals(fin.name)) {
                    mn.instructions.set(fin, new MethodInsnNode(Opcodes.INVOKESTATIC, UPF, "oalgo$frame", "()L" + BS + ";", false));
                    changes++;
                }
                if ("createPortal".equals(mn.name)) {
                    // Replace iload 15; iflt -> iload 15; aload_0; getMinY(); if_icmplt
                    // Replace iload 15; ifle -> iload 15; aload_0; getMinY(); if_icmple
                    if (insn instanceof JumpInsnNode jin && (jin.getOpcode() == Opcodes.IFLT || jin.getOpcode() == Opcodes.IFLE)) {
                        AbstractInsnNode prev = prevReal(jin);
                        if (prev instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ILOAD && vin.var == 15) {
                            int newOp = jin.getOpcode() == Opcodes.IFLT ? Opcodes.IF_ICMPLT : Opcodes.IF_ICMPLE;
                            mn.instructions.insertBefore(jin, new VarInsnNode(Opcodes.ALOAD, 0));
                            mn.instructions.insertBefore(jin, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SL, "getMinY", "()I", false));
                            mn.instructions.set(jin, new JumpInsnNode(newOp, jin.label));
                            changes++;
                        }
                    }
                }
                if ("canHostFrame".equals(mn.name)) {
                    // Fix: aload 5 (directionClockWise); getStepX/Z; iload 6 (i); imul  ->  aload 3 (direction)
                    if (insn instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ALOAD && vin.var == 5) {
                        AbstractInsnNode n1 = insn.getNext();
                        while (n1 != null && (n1 instanceof LabelNode || n1 instanceof LineNumberNode)) n1 = n1.getNext();
                        AbstractInsnNode n2 = n1 == null ? null : n1.getNext();
                        while (n2 != null && (n2 instanceof LabelNode || n2 instanceof LineNumberNode)) n2 = n2.getNext();
                        if (n1 instanceof MethodInsnNode min && DIR.equals(min.owner)
                                && ("getStepX".equals(min.name) || "getStepZ".equals(min.name))
                                && n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD && v2.var == 6) {
                            vin.var = 3;
                            changes++;
                        }
                    }
                }
                insn = next;
            }
        }
        return changes;
    }

    static int patchSpawnEvents(ClassNode cn) {
        if (hasMethod(cn, "oalgo$hasHeadroom", "(L" + LR + ";L" + BP + ";)Z")) return 0;
        int changes = 0;
        addHeadroomHelper(cn);
        for (MethodNode mn : cn.methods) {
            if (!"getUndergardenRespawnPos".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFLT) {
                    AbstractInsnNode prev = prevReal(jin);
                    if (prev instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ILOAD && (vin.var == 3 || vin.var == 5)) {
                        mn.instructions.insertBefore(jin, new VarInsnNode(Opcodes.ALOAD, 0));
                        mn.instructions.insertBefore(jin, new MethodInsnNode(Opcodes.INVOKEINTERFACE, LR, "getMinY", "()I", true));
                        mn.instructions.set(jin, new JumpInsnNode(Opcodes.IF_ICMPLT, jin.label));
                        changes++;
                    }
                }
                if (insn instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKEINTERFACE
                        && LR.equals(min.owner) && "isEmptyBlock".equals(min.name) && ("(L" + BP + ";)Z").equals(min.desc)) {
                    mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKESTATIC, USE, "oalgo$hasHeadroom", "(L" + LR + ";L" + BP + ";)Z", false));
                    changes++;
                }
                insn = next;
            }
        }
        return changes;
    }

    static void verifyAsm(byte[] bytes, String clsName) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) analyzer.analyze(cn.name, mn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);
        String[] targets = { UPF + ".class", USE + ".class" };
        int totalChanges = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entryName : targets) {
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) throw new FileNotFoundException("Missing required entry: " + entryName);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) { orig = is.readAllBytes(); }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                int c = entryName.equals(UPF + ".class") ? patchPortalForcer(cn) : patchSpawnEvents(cn);
                if (c > 0) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    verifyAsm(out, cn.name);
                    totalChanges += c;
                    System.out.println("PATCHED " + entryName + " changes=" + c + " bytes=" + out.length);
                    if ("apply".equals(mode)) {
                        Path dest = outDir.resolve(entryName);
                        Files.createDirectories(dest.getParent());
                        Files.write(dest, out);
                    }
                } else {
                    verifyAsm(orig, cn.name);
                    System.out.println("ALREADY_PATCHED " + entryName);
                }
            }
        }
        System.out.println("ASM_SUMMARY changes=" + totalChanges);
    }
}
"""

JAVA_JVM_VERIFY = r"""
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyClasses {
    public static void main(String[] args) throws Exception {
        List<URL> urls = new ArrayList<>();
        for (int i = 0; i < args.length; i++) {
            if ("--classes".equals(args[i])) {
                String[] names = args[i + 1].split(",");
                try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), ClassLoader.getPlatformClassLoader())) {
                    int ok = 0;
                    for (String n : names) {
                        Class<?> c = Class.forName(n, false, cl);
                        c.getDeclaredMethods();
                        ok++;
                    }
                    System.out.println("JVM_VERIFY_OK classes=" + ok);
                }
                return;
            }
            Path p = Paths.get(args[i]);
            if (Files.isDirectory(p)) {
                try (var stream = Files.walk(p)) {
                    for (Path f : stream.filter(x -> x.toString().endsWith(".jar")).toList()) {
                        urls.add(f.toUri().toURL());
                    }
                }
            } else if (Files.exists(p)) {
                urls.add(p.toUri().toURL());
            }
        }
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_cp(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise FileNotFoundError(f"No OW2 ASM jars under {asm_dir}")
    return os.pathsep.join(jars)


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
        for info in zin.infolist():
            name = info.filename
            data = updates[name] if name in updates else zin.read(name)
            zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DATE)
            zi.external_attr = info.external_attr
            is_jij = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
            zi.compress_type = zipfile.ZIP_STORED if (is_jij or info.is_dir()) else zipfile.ZIP_DEFLATED
            zout.writestr(zi, data)
    os.replace(tmp_path, jar_path)


def check_jar_health(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"testzip failed on entry: {bad}")
        bad_jij = [
            info.filename for info in zf.infolist()
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
            and info.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jij:
            raise RuntimeError(f"Compressed JiJ entries: {bad_jij}")


def run_jvm_verify(jar_path: Path, jdk_bin: Path, mc_lib_dir: Path, td: Path) -> None:
    src = td / "VerifyClasses.java"
    src.write_text(JAVA_JVM_VERIFY, encoding="utf-8")
    subprocess.check_call([str(jdk_bin / "javac.exe"), str(src)])
    classes = ",".join([
        "quek.undergarden.block.portal.UndergardenPortalForcer",
        "quek.undergarden.event.UndergardenSpawnEvents",
    ])
    out = subprocess.check_output(
        [str(jdk_bin / "java.exe"), "-Xverify:all", "-cp", str(td), "VerifyClasses", str(jar_path), str(mc_lib_dir), "--classes", classes],
        text=True,
    )
    print(out.strip())


def process_jar(jar_path: Path, mode: str, asm_dir: Path, jdk_bin: Path, mc_lib_dir: Path, verify_jvm: bool) -> int:
    asm_cp = find_asm_cp(asm_dir)
    with tempfile.TemporaryDirectory(prefix="ug_portal_") as td_s:
        td = Path(td_s)
        src = td / "PatchUndergardenPortal.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        out_dir = td / "out"
        subprocess.check_call([str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(src)])
        out = subprocess.check_output(
            [str(jdk_bin / "java.exe"), "-cp", f"{td}{os.pathsep}{asm_cp}", "PatchUndergardenPortal", mode, str(jar_path), str(out_dir)],
            text=True,
        )
        print(out.strip())
        changes = 0
        for line in out.splitlines():
            if line.startswith("ASM_SUMMARY changes="):
                changes = int(line.split("changes=")[1].split()[0])
        updates: dict[str, bytes] = {}
        if mode == "apply" and out_dir.exists():
            for f in sorted(out_dir.rglob("*.class")):
                updates[f.relative_to(out_dir).as_posix()] = f.read_bytes()
        if mode == "apply" and updates:
            rewrite_jar(jar_path, updates)
            check_jar_health(jar_path)
            if verify_jvm:
                run_jvm_verify(jar_path, jdk_bin, mc_lib_dir, td)
            print(f"APPLIED entries={len(updates)} sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        elif mode == "apply":
            check_jar_health(jar_path)
            if verify_jvm:
                run_jvm_verify(jar_path, jdk_bin, mc_lib_dir, td)
            print(f"NO-OP sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 1 if changes > 0 else 0


def run_self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path, mc_lib_dir: Path) -> None:
    print("=== SELF-TEST undergarden_portal ===")
    with tempfile.TemporaryDirectory(prefix="ug_portal_st_") as td_s:
        td = Path(td_s)
        c1, c2 = td / "u1.jar", td / "u2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        p1 = process_jar(c1, "apply", asm_dir, jdk_bin, mc_lib_dir, True)
        h1 = sha256_file(c1)
        assert process_jar(c1, "check", asm_dir, jdk_bin, mc_lib_dir, False) == 0
        assert process_jar(c1, "apply", asm_dir, jdk_bin, mc_lib_dir, False) == 0
        assert h1 == sha256_file(c1)
        process_jar(c2, "apply", asm_dir, jdk_bin, mc_lib_dir, False)
        assert h1 == sha256_file(c2)
        neg = td / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zn:
            zn.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            process_jar(neg, "check", asm_dir, jdk_bin, mc_lib_dir, False)
        except Exception:
            neg_ok = True
        assert neg_ok
        print(f"SELF-TEST PASS pre_pending={p1} IDEM=True DET=True NEG=True testzip=None bad_jij=0 sha256={h1}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_TARGET_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    ap.add_argument("--jdk-bin", type=Path, default=DEFAULT_JDK_BIN)
    ap.add_argument("--mc-lib-dir", type=Path, default=DEFAULT_MC_LIB_DIR)
    ap.add_argument("--verify-jvm", action="store_true")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        run_self_test(args.jar, args.asm_dir, args.jdk_bin, args.mc_lib_dir)
        return 0
    mode = "check" if args.check else "apply"
    pending = process_jar(args.jar, mode, args.asm_dir, args.jdk_bin, args.mc_lib_dir, args.verify_jvm or mode == "apply")
    if args.check:
        print(f"CHECK_RESULT={'NEEDS_PATCH' if pending > 0 else 'CLEAN'} pending={pending}")
        return 1 if pending > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
