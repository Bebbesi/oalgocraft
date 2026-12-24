#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for MacabreGorescytheBlackHole#onLevelTick (#3121 /boost Wave A).

Eliminates per-tick whole-dimension `ServerLevel.getEntities(EntityTypes.BLOCK_DISPLAY, ...)` scans
across all 36 loaded dimensions when zero Gorescythe Black Holes are active.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Adds `private static volatile int oalgo$activeCooldown` initialized to `1` in `<clinit>` (so the first
  server tick after world reload still checks for any persisted black-hole displays).
- In `whirlpool(ServerLevel, Entity)` at HEAD: refreshes `oalgo$activeCooldown = 600`.
- In `onLevelTick(LevelTickEvent$Post)`: returns immediately in O(1) when `oalgo$activeCooldown <= 0`;
  otherwise scans once, refreshing `oalgo$activeCooldown = 200` if any displays exist or decrementing
  toward `0` when empty.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\macabre-26.4.jar")
TARGET_CLASS = "com/curseforge/macabrefix/MacabreGorescytheBlackHole.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchMacabreBlackHoleTick {
    private static final String OWNER = "com/curseforge/macabrefix/MacabreGorescytheBlackHole";
    private static final String FIELD_NAME = "oalgo$activeCooldown";
    private static final String EVENT_DESC = "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Post;)V";
    private static final String WHIRLPOOL_DESC = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;)V";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_DISPLAY = "net/minecraft/world/entity/Display$BlockDisplay";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        boolean hasField = false;
        for (FieldNode fn : cn.fields) {
            if (FIELD_NAME.equals(fn.name) && "I".equals(fn.desc)) hasField = true;
        }
        MethodNode mTick = null, mWhirl = null, mClinit = null;
        for (MethodNode mn : cn.methods) {
            if ("onLevelTick".equals(mn.name) && EVENT_DESC.equals(mn.desc)) mTick = mn;
            else if ("whirlpool".equals(mn.name) && WHIRLPOOL_DESC.equals(mn.desc)) mWhirl = mn;
            else if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) mClinit = mn;
        }
        if (mTick == null || mWhirl == null) {
            System.err.println("MISSING_METHODS onLevelTick/whirlpool");
            System.exit(2);
        }

        boolean alreadyPatched = hasField && touchesField(mTick) && touchesField(mWhirl);

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED MacabreGorescytheBlackHole (O(1) idle early-exit)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH MacabreGorescytheBlackHole");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED MacabreGorescytheBlackHole");
                System.exit(0);
            }
            // Extract existing InvokeDynamic predicate from onLevelTick before rewriting
            InvokeDynamicInsnNode predIndy = null;
            for (AbstractInsnNode i = mTick.instructions.getFirst(); i != null; i = i.getNext()) {
                if (i instanceof InvokeDynamicInsnNode indy) {
                    predIndy = (InvokeDynamicInsnNode) indy.clone(null);
                    break;
                }
            }
            if (predIndy == null) {
                System.err.println("MISSING_PREDICATE_INDY");
                System.exit(2);
            }

            if (!hasField) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, FIELD_NAME, "I", null, null));
            }
            if (mClinit == null) {
                mClinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                mClinit.instructions.add(new InsnNode(Opcodes.ICONST_1));
                mClinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, "I"));
                mClinit.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(mClinit);
            } else if (!touchesField(mClinit)) {
                InsnList init = new InsnList();
                init.add(new InsnNode(Opcodes.ICONST_1));
                init.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, "I"));
                mClinit.instructions.insert(init);
            }

            if (!touchesField(mWhirl)) {
                InsnList setActive = new InsnList();
                setActive.add(new IntInsnNode(Opcodes.SIPUSH, 600));
                setActive.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, "I"));
                mWhirl.instructions.insert(setActive);
            }

            // Rewrite onLevelTick cleanly with explicit FrameNodes
            mTick.instructions.clear();
            mTick.tryCatchBlocks.clear();
            if (mTick.localVariables != null) mTick.localVariables.clear();
            LabelNode retLbl = new LabelNode();
            LabelNode nonEmpty = new LabelNode();
            LabelNode loopStart = new LabelNode();

            Object[] baseLocals = new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post"};
            Object[] listLocals = new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post", SERVER_LEVEL, "java/util/List"};
            Object[] loopLocals = new Object[]{"net/neoforged/neoforge/event/tick/LevelTickEvent$Post", SERVER_LEVEL, "java/util/List", "java/util/Iterator"};

            InsnList insns = mTick.instructions;
            // if (oalgo$activeCooldown <= 0) return;
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, "I"));
            insns.add(new JumpInsnNode(Opcodes.IFLE, retLbl));
            // if (event.getLevel().isClientSide()) return;
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "getLevel", "()L" + LEVEL + ";", false));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isClientSide", "()Z", false));
            insns.add(new JumpInsnNode(Opcodes.IFNE, retLbl));
            // ServerLevel sl = (ServerLevel) event.getLevel();
            insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/tick/LevelTickEvent$Post", "getLevel", "()L" + LEVEL + ";", false));
            insns.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_LEVEL));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
            // List list = sl.getEntities(EntityTypes.BLOCK_DISPLAY, pred);
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/entity/EntityTypes", "BLOCK_DISPLAY", "Lnet/minecraft/world/entity/EntityType;"));
            insns.add(predIndy);
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_LEVEL, "getEntities",
                    "(Lnet/minecraft/world/level/entity/EntityTypeTest;Ljava/util/function/Predicate;)Ljava/util/List;", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
            // if (list.isEmpty()) { int c = oalgo$activeCooldown; if (c > 0) oalgo$activeCooldown = c - 1; return; }
            insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            insns.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
            insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_NAME, "I"));
            insns.add(new InsnNode(Opcodes.ICONST_1));
            insns.add(new InsnNode(Opcodes.ISUB));
            insns.add(new InsnNode(Opcodes.ICONST_0));
            insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, "I"));
            insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

            insns.add(nonEmpty);
            insns.add(new FrameNode(Opcodes.F_FULL, listLocals.length, listLocals, 0, new Object[]{}));
            insns.add(new IntInsnNode(Opcodes.SIPUSH, 200));
            insns.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, "I"));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

            insns.add(loopStart);
            insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            insns.add(new JumpInsnNode(Opcodes.IFEQ, retLbl));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            insns.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_DISPLAY));
            insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "tickDisplay", "(L" + SERVER_LEVEL + ";L" + BLOCK_DISPLAY + ";)V", false));
            insns.add(new JumpInsnNode(Opcodes.GOTO, loopStart));

            insns.add(retLbl);
            insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
            insns.add(new InsnNode(Opcodes.RETURN));

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED MacabreGorescytheBlackHole (O(1) idle early-exit)");
            System.exit(0);
        }
        System.exit(2);
    }

    private static boolean touchesField(MethodNode mn) {
        for (AbstractInsnNode i = mn.instructions.getFirst(); i != null; i = i.getNext()) {
            if (i instanceof FieldInsnNode fi && OWNER.equals(fi.owner) && FIELD_NAME.equals(fi.name)) return true;
        }
        return false;
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="macabre_bh_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchMacabreBlackHoleTick.java"
        in_file = td_path / "in.class"
        out_file = td_path / "out.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchMacabreBlackHoleTick", mode, str(in_file)]
        if args.apply:
            cmd.append(str(out_file))
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply:
            new_bytes = out_file.read_bytes()
            if new_bytes != cls_bytes:
                rewrite_jar(args.jar, TARGET_CLASS, new_bytes)
                print(f"WROTE {TARGET_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
