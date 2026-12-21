#!/usr/bin/env python3
"""p3f fix for oalgocraft-core-1.0.0-mc26.4.jar (JEI shows only a fraction of items after /gamemode creative).

Root cause (client logs 2026-12-19 and 2026-12-20, multiplayer):
  AgeJeiPlugin removes every future-Age item from JEI at runtime (48778 of 53332 ingredients for an
  Age-1 survival player). Creative players are Age-exempt (`exempt_creative: true`, AgeLock.requiredAge),
  but JEI visibility is only recomputed from ClientState.fireChanged(), which fires on age change or rules
  sync - never on a game-mode change. After "Your game mode has been updated to Creative Mode" no
  "Ingredients are being added at runtime" follows, so JEI stays at ~9% of the list while the creative
  tabs show everything (player report: "JEI does not load all the pages of the mods, only a part").
  The reverse (creative -> survival) leaks future-Age items until relog.

Fix (idempotent, 2 classes, OW2 ASM 9.x) - bytecode twin of the source change in
port/mods-src/oalgocraft-core (ClientState.setCreative + ClientEvents.onClientTick):
  ClientState: + `private static volatile int creativeState` (0 none, 1 not creative, 2 creative),
               + `public static void setCreative(Boolean)` firing listeners only on a 1<->2 flip,
               reset() also zeroes creativeState.
  ClientEvents (@EventBusSubscriber, Dist.CLIENT): + `@SubscribeEvent onClientTick(ClientTickEvent.Post)`
               calling ClientState.setCreative(player == null ? null : player.isCreative()).

Usage:
  python -B patch_swarm_p3f_jei_agelock_gamemode_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3f_jei_agelock_gamemode_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "oalgocraft-core-1.0.0-mc26.4.jar"
STATE_CLASS = "com/oalgocraft/core/sync/ClientState.class"
EVENTS_CLASS = "com/oalgocraft/core/events/ClientEvents.class"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
]

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAgeCreativeRefresh {
    static final String STATE = "com/oalgocraft/core/sync/ClientState";
    static final String FIELD = "creativeState";
    static final String SET_NAME = "setCreative";
    static final String SET_DESC = "(Ljava/lang/Boolean;)V";
    static final String POST = "net/neoforged/neoforge/client/event/ClientTickEvent$Post";
    static final String TICK_NAME = "onClientTick";
    static final String TICK_DESC = "(L" + POST + ";)V";
    static final String MC = "net/minecraft/client/Minecraft";
    static final String LOCAL_PLAYER = "net/minecraft/client/player/LocalPlayer";
    static final String BOOL = "java/lang/Boolean";

    static MethodNode find(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (name.equals(m.name) && desc.equals(m.desc)) return m;
        return null;
    }

    static boolean patchState(ClassNode cn) {
        if (find(cn, SET_NAME, SET_DESC) != null) return false;
        MethodNode reset = find(cn, "reset", "()V");
        if (reset == null || find(cn, "fireChanged", "()V") == null) {
            throw new IllegalStateException("ClientState.reset/fireChanged missing");
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, FIELD, "I", null, null));

        InsnList r = new InsnList();
        r.add(new InsnNode(Opcodes.ICONST_0));
        r.add(new FieldInsnNode(Opcodes.PUTSTATIC, STATE, FIELD, "I"));
        reset.instructions.insert(r);

        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, SET_NAME, SET_DESC, null, null);
        InsnList il = m.instructions;
        LabelNode lNonNull = new LabelNode(), lFalse = new LabelNode(), lHave = new LabelNode(), lRet = new LabelNode();
        Object[] loc1 = {BOOL};
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHave));
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, loc1, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BOOL, "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHave));
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 1, loc1, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(lHave);
        il.add(new FrameNode(Opcodes.F_FULL, 1, loc1, 1, new Object[] {Opcodes.INTEGER}));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));                       // now
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, STATE, FIELD, "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));                       // old
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, STATE, FIELD, "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRet));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STATE, "fireChanged", "()V", false));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {BOOL, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        return true;
    }

    static boolean patchEvents(ClassNode cn) {
        if (find(cn, TICK_NAME, TICK_DESC) != null) return false;
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, TICK_NAME, TICK_DESC, null, null);
        m.visitAnnotation("Lnet/neoforged/bus/api/SubscribeEvent;", true).visitEnd();
        InsnList il = m.instructions;
        LabelNode lNonNull = new LabelNode(), lCall = new LabelNode();
        Object[] loc = {POST, LOCAL_PLAYER};
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "player", "L" + LOCAL_PLAYER + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCall));
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, 2, loc, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOCAL_PLAYER, "isCreative", "()Z", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BOOL, "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_FULL, 2, loc, 1, new Object[] {BOOL}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STATE, SET_NAME, SET_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        boolean hasInner = false;
        for (InnerClassNode ic : cn.innerClasses) if (POST.equals(ic.name)) hasInner = true;
        if (!hasInner) {
            cn.innerClasses.add(new InnerClassNode(POST, "net/neoforged/neoforge/client/event/ClientTickEvent", "Post",
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC));
        }
        return true;
    }

    static int process(Path p, boolean state) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        boolean changed = state ? patchState(cn) : patchEvents(cn);
        if (!changed) return 0;
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        return 1;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 2) throw new IllegalArgumentException("Expected <ClientState.class> <ClientEvents.class>");
        int a = process(Path.of(args[0]), true);
        int b = process(Path.of(args[1]), false);
        System.out.println(a + "" + b);
    }
}
"""


def find_asm_cp(explicit: str | None) -> str:
    dirs = [explicit] if explicit else DEFAULT_ASM_DIRS
    jars: dict[str, Path] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for p in sorted(Path(d).rglob("*.jar")):
            name = p.name
            if name.startswith("asm-") and not name.endswith(("-sources.jar", "-javadoc.jar")):
                prefix = name.split("-", 2)
                if len(prefix) >= 2:
                    key = prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"
                    jars[key] = p
    needed = ("core", "tree", "util", "analysis")
    missing = [k for k in needed if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in needed)


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / "PatchAgeCreativeRefresh.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name == TARGET_JAR:
            out.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                out.append(cand)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, cp: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for c in (STATE_CLASS, EVENTS_CLASS):
            if c not in names:
                raise RuntimeError(f"{c} not found in {jar_path}")
        raw = {c: z.read(c) for c in (STATE_CLASS, EVENTS_CLASS)}

    files = {c: tmp / Path(c).name for c in raw}
    for c, f in files.items():
        f.write_bytes(raw[c])
    res = subprocess.run(
        ["java", "-cp", cp, "PatchAgeCreativeRefresh", str(files[STATE_CLASS]), str(files[EVENTS_CLASS])],
        capture_output=True,
        text=True,
        check=True,
    )
    flags = res.stdout.strip()
    changed = [c for c, bit in zip((STATE_CLASS, EVENTS_CLASS), flags) if bit == "1"]
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(Path(c).stem for c in changed)})")
        return 1

    new_bytes = {c: files[c].read_bytes() for c in changed}
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_age_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = new_bytes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        sizes = ", ".join(f"{Path(c).name} {len(raw[c])} -> {len(new_bytes[c])} B" for c in changed)
        print(f"PATCHED: {jar_path} ({sizes})")
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or jar file path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3f_age_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
