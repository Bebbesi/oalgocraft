#!/usr/bin/env python3
"""p3f fix for FTB-Core-Suite-26.4.jar (FTB Teams: "Local player id ... was not found in the known players list").

Root cause (found in client log 2026-12-20-1, 03:40:29):
  The OalgoCraft server runs `online-mode=false` (offline accounts are
  supported by the launcher), so the server knows a Microsoft-account player by
  the OFFLINE uuid (`UUID.nameUUIDFromBytes("OfflinePlayer:<name>")`, e.g.
  derived from the player name). FTB Teams'
  `ClientTeamManagerImpl.initSelfDetails` looks the local player up with
  `Minecraft.getUser().getProfileId()` = the Mojang session uuid (the online-mode uuid),
  which is not in the server's known-players list -> selfKnownPlayer = NONE and
  FTB Teams "will not be able to function correctly" (own rank/party GUI).

Fix (idempotent, 1 class, OW2 ASM 9.x):
  In `initSelfDetails`, replace `User.getProfileId()` with a static helper that
  returns the uuid the SERVER assigned (`ClientPacketListener.getLocalGameProfile().id()`,
  taken from the login-finished packet), falling back to the session uuid when
  there is no connection. Identical on online-mode servers and singleplayer.

Usage:
  python -B port/tools/patch_swarm_p3f_ftbteams_offline_uuid_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p3f_ftbteams_offline_uuid_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

TARGET_JAR = "FTB-Core-Suite-26.4.jar"
TARGET_CLASS = "dev/ftb/mods/ftbteams/data/ClientTeamManagerImpl.class"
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

public final class PatchFtbTeamsSelfId {
    static final String MC = "net/minecraft/client/Minecraft";
    static final String USER = "net/minecraft/client/User";
    static final String CPL = "net/minecraft/client/multiplayer/ClientPacketListener";
    static final String GP = "com/mojang/authlib/GameProfile";
    static final String HELPER = "oalgo$selfId";
    static final String HELPER_DESC = "(L" + USER + ";)Ljava/util/UUID;";

    public static void main(String[] args) throws Exception {
        if (args.length != 1) {
            throw new IllegalArgumentException("Expected <classFile>");
        }
        Path p = Path.of(args[0]);
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        MethodNode existingHelper = null;
        for (MethodNode m : cn.methods) {
            if (HELPER.equals(m.name) && HELPER_DESC.equals(m.desc)) {
                existingHelper = m;
            }
            if ("initSelfDetails".equals(m.name) && "(Ljava/util/UUID;)V".equals(m.desc)) {
                target = m;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing " + cn.name + ".initSelfDetails(UUID)V");
        }

        // Check whether existing helper already has full null-guards (mc, connection, profile, id -> 4 IFNULLs).
        if (existingHelper != null) {
            int ifNullCount = 0;
            for (AbstractInsnNode insn : existingHelper.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.IFNULL) {
                    ifNullCount++;
                }
            }
            if (ifNullCount >= 4) {
                System.out.println("0");
                return;
            }
            // Upgrade unguarded v1 helper in-place
            cn.methods.remove(existingHelper);
        } else {
            int replaced = 0;
            for (AbstractInsnNode n : target.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && USER.equals(mi.owner) && "getProfileId".equals(mi.name) && "()Ljava/util/UUID;".equals(mi.desc)) {
                    target.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER, HELPER_DESC, false));
                    replaced++;
                }
            }
            if (replaced != 1) {
                throw new IllegalStateException("Expected 1 User.getProfileId() in initSelfDetails, found " + replaced);
            }
        }

        // static UUID oalgo$selfId(User u) {
        //   Minecraft mc = Minecraft.getInstance();
        //   if (mc != null) {
        //     ClientPacketListener c = mc.getConnection();
        //     if (c != null) {
        //       GameProfile gp = c.getLocalGameProfile();
        //       if (gp != null) {
        //         UUID id = gp.id();
        //         if (id != null) return id;
        //       }
        //     }
        //   }
        //   return u.getProfileId();
        // }
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, HELPER, HELPER_DESC, null, null);
        InsnList il = h.instructions;
        LabelNode lFallback = new LabelNode();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "getConnection", "()L" + CPL + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CPL, "getLocalGameProfile", "()L" + GP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GP, "id", "()Ljava/util/UUID;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {USER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, USER, "getProfileId", "()Ljava/util/UUID;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(h);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        System.out.println("1");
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
    src = tmp / "PatchFtbTeamsSelfId.java"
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
        if TARGET_CLASS not in z.namelist():
            raise RuntimeError(f"{TARGET_CLASS} not found in {jar_path}")
        raw = z.read(TARGET_CLASS)

    cls_file = tmp / "ClientTeamManagerImpl.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", cp, "PatchFtbTeamsSelfId", str(cls_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    changed = int(res.stdout.strip())
    if changed == 0:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path}")
        return 1

    new_bytes = cls_file.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3f_ftbt_", suffix=".jar", dir=str(jar_path.parent))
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
                data = new_bytes if info.filename == TARGET_CLASS else zin.read(info.filename)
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
        print(f"PATCHED: {jar_path} (ClientTeamManagerImpl.class, {len(raw)} -> {len(new_bytes)} B)")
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
        with tempfile.TemporaryDirectory(prefix="p3f_ftbt_") as td:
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
