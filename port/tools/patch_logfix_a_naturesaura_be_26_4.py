#!/usr/bin/env python3
"""Log Forensics Batch A (SRV-H4, P1): NaturesAura LevelGenAuraBloom placement guard.

Target JAR: NaturesAura-Suite-26.4.jar
Target class:
  de/ellpeck/naturesaura/gen/LevelGenAuraBloom.class

Root cause (2026-12-25-7.log.gz, 2026-12-26-3.log.gz):
  LevelGenAuraBloom.tryPlace(WorldGenLevel, BlockPos) only checks state.canSurvive(level, pos),
  which inspects the block BELOW pos without checking whether pos itself is empty/replaceable,
  non-fluid, or already holds a BlockEntity (e.g., minecraft:sign overwritten by aura_cactus).
  It also passes flag 3 (UPDATE_ALL) during worldgen, ignores setBlock()'s boolean return value,
  and unconditionally calls level.getBlockEntity(pos) afterwards.

Fix:
  1. Adds `private static boolean oalgo$canReplaceForBloom(WorldGenLevel, BlockPos)` verifying
     `BlockState existing = level.getBlockState(pos)` satisfies:
     `!existing.hasBlockEntity() && existing.getFluidState().isEmpty() && (existing.isAir() || existing.canBeReplaced())`.
  2. Returns false immediately from tryPlace() if `!oalgo$canReplaceForBloom(level, pos)`.
  3. Changes setBlock(pos, state, 3) to worldgen-safe setBlock(pos, state, 2) and returns false
     if setBlock returns false.
  4. Verifies `level.getBlockState(pos).getBlock() == state.getBlock()` before calling
     level.getBlockEntity(pos) to set `justGenerated = true`.

Note:
  This fixes NaturesAura's side of SRV-H4 (preventing aura_bloom/aura_cactus/aura_mushroom from
  overwriting signs/block-entities/solids or promoting mismatched BEs). Cases where an external
  feature/structure later overwrites an already-placed aura_bloom with stone or
  iceandfire:pixie_house_birch (or replaces minecraft:chest with minecraft:air) without clearing
  pending BE NBT originate outside NaturesAura-Suite-26.4.jar.

Uses ClassReader.EXPAND_FRAMES + ClassWriter(0) (no COMPUTE_FRAMES), explicit F_FULL frames,
CheckClassAdapter + BasicVerifier, atomic JAR rewrite, and testzip() verification.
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
import zlib
from pathlib import Path

TARGET_JAR_NAME = "NaturesAura-Suite-26.4.jar"
TARGET_CLASS = "de/ellpeck/naturesaura/gen/LevelGenAuraBloom.class"

JAVA_PATCHER_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class LogfixANaturesAuraPatcher {
    static final String OWNER = "de/ellpeck/naturesaura/gen/LevelGenAuraBloom";
    static final String MARKER = "oalgo$auraBloomPlaceGuard";
    static final String HELPER = "oalgo$canReplaceForBloom";
    static final String HELPER_DESC =
        "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;)Z";
    static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    static final String BPOS = "net/minecraft/core/BlockPos";
    static final String BSTATE = "net/minecraft/world/level/block/state/BlockState";
    static final String BSTATE_BASE =
        "net/minecraft/world/level/block/state/BlockBehaviour$BlockStateBase";
    static final String FSTATE = "net/minecraft/world/level/material/FluidState";
    static final String METHOD = "tryPlace";
    static final String DESC =
        "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/core/BlockPos;)Z";

    private static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static MethodNode buildHelper() {
        // private static boolean oalgo$canReplaceForBloom(WorldGenLevel level, BlockPos pos)
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER,
            HELPER_DESC,
            null,
            null
        );
        InsnList il = mn.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lTrue = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, WGL, "getBlockState",
            "(L" + BPOS + ";)L" + BSTATE + ";", true
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (existing.hasBlockEntity()) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "hasBlockEntity", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFalse));

        // if (!existing.getFluidState().isEmpty()) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, BSTATE, "getFluidState", "()L" + FSTATE + ";", false
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FSTATE, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));

        // if (existing.isAir()) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lTrue));

        // return existing.canBeReplaced();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BSTATE, "canBeReplaced", "()Z", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lTrue);
        il.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] { WGL, BPOS, BSTATE }, 0, new Object[0]
        ));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lFalse);
        il.add(new FrameNode(
            Opcodes.F_NEW, 3, new Object[] { WGL, BPOS, BSTATE }, 0, new Object[0]
        ));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        mn.maxStack = 2;
        mn.maxLocals = 3;
        return mn;
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : cn.methods) {
            new Analyzer<BasicValue>(new BasicVerifier()).analyze(cn.name, m);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean patched = hasMarker(cn);
        if ("check".equals(mode)) {
            if (patched) {
                verify(raw);
                System.out.println("OK LevelGenAuraBloom placement guard present");
                return;
            }
            System.out.println("UNPATCHED LevelGenAuraBloom missing placement guard");
            System.exit(1);
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        if (patched) {
            verify(raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        MethodNode mn = reqMethod(cn, METHOD, DESC);
        // Locate `astore 3` (BlockState state), `setBlock(pos, state, 3)` + `pop`, and `if (canSurvive) ... else return false`.
        VarInsnNode stateStore = null;
        MethodInsnNode setBlockCall = null;
        InsnNode flag3 = null;
        InsnNode setBlockPop = null;
        JumpInsnNode canSurviveIf = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (stateStore == null && n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 3) {
                stateStore = v;
            }
            if (canSurviveIf == null && n instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                canSurviveIf = j;
            }
            if (setBlockCall == null
                && n instanceof MethodInsnNode m
                && m.getOpcode() == Opcodes.INVOKEINTERFACE
                && WGL.equals(m.owner)
                && "setBlock".equals(m.name)
                && ("(L" + BPOS + ";L" + BSTATE + ";I)Z").equals(m.desc)) {
                AbstractInsnNode p = prevReal(n);
                AbstractInsnNode nx = nextReal(n);
                if (p instanceof InsnNode fi && fi.getOpcode() == Opcodes.ICONST_3
                    && nx instanceof InsnNode pp && pp.getOpcode() == Opcodes.POP) {
                    setBlockCall = m;
                    flag3 = fi;
                    setBlockPop = pp;
                }
            }
        }
        if (stateStore == null || canSurviveIf == null || setBlockCall == null || flag3 == null || setBlockPop == null) {
            throw new IllegalStateException("Failed to locate anchors in tryPlace");
        }

        // 1. Insert `if (!oalgo$canReplaceForBloom(level, pos)) return false;` right after `astore 3`
        LabelNode lReplaceOk = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 2));
        pre.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER, HELPER_DESC, false));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lReplaceOk));
        pre.add(new InsnNode(Opcodes.ICONST_0));
        pre.add(new InsnNode(Opcodes.IRETURN));
        pre.add(lReplaceOk);
        pre.add(new FrameNode(
            Opcodes.F_NEW, 4, new Object[] { OWNER, WGL, BPOS, BSTATE }, 0, new Object[0]
        ));
        mn.instructions.insert(stateStore, pre);

        // 2. Replace `iconst_3` with `iconst_2`
        mn.instructions.set(flag3, new InsnNode(Opcodes.ICONST_2));

        // 3. Replace `pop` after `setBlock` with:
        //    if (!ok) return false;
        //    if (level.getBlockState(pos).getBlock() != state.getBlock()) return true;
        LabelNode lGetBe = new LabelNode();
        InsnList post = new InsnList();
        post.add(new JumpInsnNode(Opcodes.IFNE, lGetBe));
        post.add(new InsnNode(Opcodes.ICONST_0));
        post.add(new InsnNode(Opcodes.IRETURN));
        post.add(lGetBe);
        post.add(new FrameNode(
            Opcodes.F_NEW, 4, new Object[] { OWNER, WGL, BPOS, BSTATE }, 0, new Object[0]
        ));
        LabelNode lSameBlock = new LabelNode();
        post.add(new VarInsnNode(Opcodes.ALOAD, 1));
        post.add(new VarInsnNode(Opcodes.ALOAD, 2));
        post.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE, WGL, "getBlockState",
            "(L" + BPOS + ";)L" + BSTATE + ";", true
        ));
        post.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, BSTATE, "getBlock",
            "()Lnet/minecraft/world/level/block/Block;", false
        ));
        post.add(new VarInsnNode(Opcodes.ALOAD, 3));
        post.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, BSTATE, "getBlock",
            "()Lnet/minecraft/world/level/block/Block;", false
        ));
        post.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lSameBlock));
        post.add(new InsnNode(Opcodes.ICONST_1));
        post.add(new InsnNode(Opcodes.IRETURN));
        post.add(lSameBlock);
        post.add(new FrameNode(
            Opcodes.F_NEW, 4, new Object[] { OWNER, WGL, BPOS, BSTATE }, 0, new Object[0]
        ));
        mn.instructions.insertBefore(setBlockPop, post);
        mn.instructions.remove(setBlockPop);

        if (mn.maxStack < 4) {
            mn.maxStack = 4;
        }
        cn.methods.add(buildHelper());
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE
        ));

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, out);
        System.out.println("PATCHED LevelGenAuraBloom.tryPlace bytes=" + out.length);
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tool(tool: str) -> str:
    jdk25 = Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin") / f"{tool}.exe"
    if jdk25.is_file():
        return str(jdk25)
    found = shutil.which(tool)
    if found:
        return found
    raise RuntimeError(f"Java tool not found: {tool}")


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    if asm_dir:
        d = Path(asm_dir)
        return [next(d.glob(f"{n}-*.jar")) for n in needed]
    gradle_asm = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_asm.is_dir():
        versions = sorted(
            {p.name for p in (gradle_asm / "asm").iterdir() if p.is_dir()},
            key=lambda v: tuple(int(x) for x in v.split(".") if x.isdigit()),
            reverse=True,
        )
        for ver in versions:
            picks = []
            for mod in needed:
                matches = sorted((gradle_asm / mod / ver).glob(f"*/{mod}-{ver}.jar"))
                if matches:
                    picks.append(matches[0])
            if len(picks) == len(needed):
                return picks
    raise RuntimeError("OW2 ASM 9.x jars not found; pass --asm-dir")


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError(f"DUPLICATE_ENTRIES: {jar_path.name}")
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b"" if info.filename in replacements else info.extra
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def _run_java_helper(mode: str, in_file: Path, out_file: Path, wd: Path, asm_dir: str | None) -> subprocess.CompletedProcess[str]:
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = wd / "LogfixANaturesAuraPatcher.java"
    cls = wd / "LogfixANaturesAuraPatcher.class"
    if not cls.exists():
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        comp = subprocess.run([find_java_tool("javac"), "-cp", cp, str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}{comp.stderr}")
    return subprocess.run(
        [find_java_tool("java"), "-cp", str(wd) + os.pathsep + cp, "LogfixANaturesAuraPatcher", mode, str(in_file), str(out_file)],
        capture_output=True,
        text=True,
    )


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise RuntimeError(f"Missing {TARGET_CLASS} in {jar_path.name}")
        raw = zf.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory(prefix="logfix_a_na_chk_") as td:
        wd = Path(td)
        in_f = wd / "in.class"
        out_f = wd / "out.class"
        in_f.write_bytes(raw)
        res = _run_java_helper("check", in_f, out_f, wd, asm_dir)
        return res.returncode == 0, (res.stdout + res.stderr).strip()


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise RuntimeError(f"Missing {TARGET_CLASS} in {jar_path.name}")
        raw = zf.read(TARGET_CLASS)
    with tempfile.TemporaryDirectory(prefix="logfix_a_na_app_") as td:
        wd = Path(td)
        in_f = wd / "in.class"
        out_f = wd / "out.class"
        in_f.write_bytes(raw)
        res = _run_java_helper("apply", in_f, out_f, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        if not out_f.exists():
            return "ALREADY_PATCHED", msg
        rewrite_jar_atomic(jar_path, {TARGET_CLASS: out_f.read_bytes()})
        return "PATCHED", msg


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="logfix_a_na_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        r2, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r2 == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a, asm_dir)
        verify_zip_integrity(a)
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg, asm_dir)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST {TARGET_JAR_NAME}: r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok):
            sys.exit(1)


def resolve_jar(jar_arg: Path | None, target_pos: Path | None) -> Path:
    p = jar_arg or target_pos
    if p is None:
        raise RuntimeError(f"Specify --jar <path> or positional path to {TARGET_JAR_NAME}")
    if p.is_dir():
        p = p / TARGET_JAR_NAME
    if not p.is_file():
        raise RuntimeError(f"JAR not found: {p}")
    return p


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=None)
    ap.add_argument("target", nargs="?", type=Path, default=None)
    ap.add_argument("--asm-dir", default=None)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar = resolve_jar(args.jar, args.target)
    if args.self_test:
        self_test(jar, args.asm_dir)
        return 0
    if args.check:
        ok, msg = check_jar(jar, args.asm_dir)
        print(f"CHECK {jar.name}: {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(jar, args.asm_dir)
    print(f"APPLY {jar.name}: {st} ({msg}) sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
