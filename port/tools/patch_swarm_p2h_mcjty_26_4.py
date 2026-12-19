#!/usr/bin/env python3
"""Swarm Phase 2h-1 (#399) McJty-Suite containerdata / setRSModeInt ASM patcher for MC 26.4.

Target: MC 26.4 / NeoForge 26.4.0.32-beta (McJty-Suite-26.4.jar, mcjtylib 26.4-11.0.6).
Deterministic, idempotent --apply / --check patcher using OW2 ASM 9.x
(EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames), verified with
CheckClassAdapter(..., true), full zip CRC/stream verification (testzip),
atomic replacement with retry, and ZIP_DEFLATED level 6 while preserving
ZIP_STORED entries with exact file_size and CRC32.

Root cause (Run B6 L9212/L9233/L9261/L9283 & Run B7 L9540/L9561/L9589/L9611):
  PacketContainerDataToClient carries only (Identifier containerId, RegistryFriendlyByteBuf)
  with no windowId, BlockPos, or BlockEntityType. When a client holds a stale or
  different GenericTileEntity/GenericContainer while a mcjtylib:containerdata packet
  arrives (e.g. AnalogTileEntity receiving RedstoneTransmitter/Sequencer payloads,
  or rapid container switching in flight):
  1. GenericTileEntity.setRSModeInt(int) (GenericTileEntity.java:150) indexes
     RedstoneMode.values()[i] (length 3) without a bounds check, throwing
     ArrayIndexOutOfBoundsException (observed: 256/3 and 17125230/3).
  2. PacketContainerDataToClient.lambda$handle$0() invokes listener.readBuf(buffer)
     directly on the mismatched GenericTileEntity valueMap; after skipping an
     out-of-range RedstoneMode index, reading remaining fields from a shorter
     payload would still throw IndexOutOfBoundsException in NetworkRegistry.

Fixes applied (1 jar, 2 classes, 2 sites):
  McJty-Suite-26.4.jar:
    - mcjty/lib/tileentity/GenericTileEntity.class:
        * setRSModeInt(I)V: guard (i < 0 || i >= RedstoneMode.values().length) -> return
          before indexing RedstoneMode.values()[i].
    - mcjty/lib/network/PacketContainerDataToClient.class:
        * Add private static synthetic helper
          oalgo$safeReadBuf(IContainerDataListener, RegistryFriendlyByteBuf)V
          wrapping listener.readBuf(buf) with null checks and catching
          IndexOutOfBoundsException for mismatched/truncated in-flight payloads.
        * lambda$handle$0()V: redirect INVOKEINTERFACE
          IContainerDataListener.readBuf(RegistryFriendlyByteBuf)V to
          oalgo$safeReadBuf (leaves caller control flow and StackMapTable intact).

Note: The client-BE sync freeze after batch 5182 was audited separately and is
NOT patched here because McJty-Suite-26.4.jar has 0 mixins, 0 runtime background
threads/executors, and 0 re-entrant sendBlockUpdated calls inside update packet
serialization (and Run B6 unfroze chunk (1,0) independently of chunk (0,0)).

Usage:
  python -B port/tools/patch_swarm_p2h_mcjty_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python -B port/tools/patch_swarm_p2h_mcjty_26_4.py --apply [mods_dir] [--asm-dir <dir>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))

MCJTY_JAR = "McJty-Suite-26.4.jar"
TARGETS: tuple[tuple[str, str, str], ...] = (
    ("gte_rsmode", MCJTY_JAR, "mcjty/lib/tileentity/GenericTileEntity.class"),
    ("pkt_cdata", MCJTY_JAR, "mcjty/lib/network/PacketContainerDataToClient.class"),
)
OWNED_JARS = frozenset({MCJTY_JAR})
FIXED_ZIP_TIME = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP2hMcjtyAsmPatcher {
    private static final String GTE = "mcjty/lib/tileentity/GenericTileEntity";
    private static final String RSMODE = "mcjty/lib/varia/RedstoneMode";
    private static final String RSMODE_DESC = "Lmcjty/lib/varia/RedstoneMode;";
    private static final String RSMODE_ARR_DESC = "[Lmcjty/lib/varia/RedstoneMode;";

    private static final String PKT = "mcjty/lib/network/PacketContainerDataToClient";
    private static final String LISTENER = "mcjty/lib/api/container/IContainerDataListener";
    private static final String LISTENER_DESC = "Lmcjty/lib/api/container/IContainerDataListener;";
    private static final String RFBB = "net/minecraft/network/RegistryFriendlyByteBuf";
    private static final String RFBB_DESC = "Lnet/minecraft/network/RegistryFriendlyByteBuf;";
    private static final String IOOBE = "java/lang/IndexOutOfBoundsException";
    private static final String SAFE_HELPER = "oalgo$safeReadBuf";
    private static final String SAFE_HELPER_DESC = "(" + LISTENER_DESC + RFBB_DESC + ")V";

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmP2hMcjtyAsmPatcher (--check|--apply) (<key> <classFile>)...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
            return;
        }

        for (int i = 1; i < args.length; i += 2) {
            String key = args[i];
            Path clsPath = Path.of(args[i + 1]);
            byte[] raw = Files.readAllBytes(clsPath);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

            int pending;
            if ("gte_rsmode".equals(key)) {
                pending = patchSetRSModeInt(cn, apply);
            } else if ("pkt_cdata".equals(key)) {
                pending = patchPacketContainerData(cn, apply);
            } else {
                throw new IllegalArgumentException("Unknown patch key: " + key);
            }

            if (pending == 0) {
                System.out.println("OK|" + key);
            } else if (!apply) {
                System.out.println("PENDING|" + key + "|" + pending);
            } else {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                Files.write(clsPath, cw.toByteArray());
                System.out.println("PATCHED|" + key + "|" + pending);
            }
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static int patchSetRSModeInt(ClassNode cn, boolean apply) {
        if (!GTE.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, "setRSModeInt", "(I)V");
        if (mn == null) {
            throw new IllegalStateException("Missing GenericTileEntity.setRSModeInt(I)V");
        }
        boolean hasValues = false;
        boolean hasSetRS = false;
        boolean hasArrayLen = false;
        boolean hasIfLt = false;
        boolean hasIfGe = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            int op = insn.getOpcode();
            if (op == Opcodes.ARRAYLENGTH) {
                hasArrayLen = true;
            } else if (op == Opcodes.IFLT) {
                hasIfLt = true;
            } else if (op == Opcodes.IF_ICMPGE) {
                hasIfGe = true;
            } else if (insn instanceof MethodInsnNode min) {
                if (op == Opcodes.INVOKESTATIC && RSMODE.equals(min.owner)
                        && "values".equals(min.name) && ("()" + RSMODE_ARR_DESC).equals(min.desc)) {
                    hasValues = true;
                } else if (op == Opcodes.INVOKEVIRTUAL && GTE.equals(min.owner)
                        && "setRSMode".equals(min.name) && ("(" + RSMODE_DESC + ")V").equals(min.desc)) {
                    hasSetRS = true;
                }
            }
        }
        if (!hasValues || !hasSetRS) {
            throw new IllegalStateException("Unexpected setRSModeInt body (missing values/setRSMode)");
        }
        if (hasArrayLen && hasIfLt && hasIfGe) {
            return 0;
        }
        if (!apply) {
            return 1;
        }

        InsnList code = new InsnList();
        LabelNode lRet = new LabelNode();
        // if (i < 0) return;
        code.add(new VarInsnNode(Opcodes.ILOAD, 1));
        code.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        // RedstoneMode[] vals = RedstoneMode.values();
        code.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RSMODE, "values", "()" + RSMODE_ARR_DESC, false));
        code.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // if (i >= vals.length) return;
        code.add(new VarInsnNode(Opcodes.ILOAD, 1));
        code.add(new VarInsnNode(Opcodes.ALOAD, 2));
        code.add(new InsnNode(Opcodes.ARRAYLENGTH));
        code.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        // this.setRSMode(vals[i]);
        code.add(new VarInsnNode(Opcodes.ALOAD, 0));
        code.add(new VarInsnNode(Opcodes.ALOAD, 2));
        code.add(new VarInsnNode(Opcodes.ILOAD, 1));
        code.add(new InsnNode(Opcodes.AALOAD));
        code.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GTE, "setRSMode", "(" + RSMODE_DESC + ")V", false));
        // lRet: return;
        code.add(lRet);
        code.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {GTE, Opcodes.INTEGER}, 0, new Object[0]));
        code.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = code;
        if (mn.tryCatchBlocks != null) {
            mn.tryCatchBlocks.clear();
        }
        mn.localVariables = null;
        return 1;
    }

    private static int patchPacketContainerData(ClassNode cn, boolean apply) {
        if (!PKT.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, "lambda$handle$0", "()V");
        if (mn == null) {
            throw new IllegalStateException("Missing PacketContainerDataToClient.lambda$handle$0()V");
        }
        MethodInsnNode targetCall = null;
        boolean alreadyRedirected = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min) {
                if (min.getOpcode() == Opcodes.INVOKEINTERFACE
                        && LISTENER.equals(min.owner)
                        && "readBuf".equals(min.name)
                        && ("(" + RFBB_DESC + ")V").equals(min.desc)) {
                    if (targetCall != null) {
                        throw new IllegalStateException("Multiple readBuf calls in lambda$handle$0");
                    }
                    targetCall = min;
                } else if (min.getOpcode() == Opcodes.INVOKESTATIC
                        && PKT.equals(min.owner)
                        && SAFE_HELPER.equals(min.name)
                        && SAFE_HELPER_DESC.equals(min.desc)) {
                    alreadyRedirected = true;
                }
            }
        }
        boolean hasHelper = findMethod(cn, SAFE_HELPER, SAFE_HELPER_DESC) != null;
        if (alreadyRedirected && hasHelper && targetCall == null) {
            return 0;
        }
        if (targetCall == null && !alreadyRedirected) {
            throw new IllegalStateException("Missing IContainerDataListener.readBuf call in lambda$handle$0");
        }
        if (!apply) {
            return 1;
        }

        if (targetCall != null) {
            mn.instructions.set(
                targetCall,
                new MethodInsnNode(Opcodes.INVOKESTATIC, PKT, SAFE_HELPER, SAFE_HELPER_DESC, false)
            );
        }
        if (!hasHelper) {
            MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                SAFE_HELPER,
                SAFE_HELPER_DESC,
                null,
                null
            );
            LabelNode lTryStart = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lRet = new LabelNode();
            helper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, IOOBE));
            // if (listener == null || buf == null) return;
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            // try { listener.readBuf(buf); }
            helper.instructions.add(lTryStart);
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, LISTENER, "readBuf", "(" + RFBB_DESC + ")V", true
            ));
            helper.instructions.add(lTryEnd);
            helper.instructions.add(new JumpInsnNode(Opcodes.GOTO, lRet));
            // catch (IndexOutOfBoundsException ignored) {}
            helper.instructions.add(lCatch);
            helper.instructions.add(new FrameNode(
                Opcodes.F_NEW,
                2, new Object[] {LISTENER, RFBB},
                1, new Object[] {IOOBE}
            ));
            helper.instructions.add(new InsnNode(Opcodes.POP));
            // return;
            helper.instructions.add(lRet);
            helper.instructions.add(new FrameNode(
                Opcodes.F_NEW,
                2, new Object[] {LISTENER, RFBB},
                0, new Object[0]
            ));
            helper.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(helper);
        }
        return 1;
    }
}
"""


def _default_java() -> Path:
    env = os.environ.get("OALGO_JAVA_EXE")
    if env:
        return Path(env)
    exe = "java.exe" if os.name == "nt" else "java"
    bundled = CLIENT_DIR / "runtime" / "java-25" / "bin" / exe
    if bundled.is_file():
        return bundled
    found = shutil.which("java")
    return Path(found) if found else bundled


def _default_javac() -> Path:
    env = os.environ.get("OALGO_JAVAC_EXE")
    if env:
        return Path(env)
    exe = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2*"), reverse=True))
    for home in homes:
        cand = home / "bin" / exe
        if cand.is_file():
            return cand
    found = shutil.which("javac")
    return Path(found) if found else Path(exe)


def find_asm_jars(asm_dir: Path) -> list[Path]:
    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    found: list[Path] = []
    for mod in needed:
        cands = sorted(asm_dir.glob(f"{mod}/*/{mod}-*.jar"))
        cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            cands = sorted(asm_dir.glob(f"{mod}-*.jar"))
            cands = [c for c in cands if not c.name.endswith(("-sources.jar", "-javadoc.jar"))]
        if not cands:
            raise FileNotFoundError(f"Could not locate OW2 {mod} jar under {asm_dir}")
        found.append(cands[-1])
    return found


def compile_asm_helper(work_dir: Path, asm_jars: list[Path], javac_exe: Path) -> Path:
    src_path = work_dir / "SwarmP2hMcjtyAsmPatcher.java"
    out_dir = work_dir / "classes"
    out_dir.mkdir(parents=True, exist_ok=True)
    src_path.write_text(JAVA_ASM_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(out_dir), str(src_path)],
        capture_output=True,
    )
    if res.returncode != 0:
        msg = (res.stdout + res.stderr).decode("utf-8", "replace")
        raise RuntimeError(f"javac failed (rc={res.returncode}):\n{msg}")
    return out_dir


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def _write_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, payload: bytes, modified: bool) -> None:
    zinfo = zipfile.ZipInfo(
        filename=zi.filename,
        date_time=FIXED_ZIP_TIME if modified else zi.date_time,
    )
    ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
    zinfo.compress_type = ctype
    zinfo.external_attr = zi.external_attr
    if not modified:
        zinfo.comment = zi.comment
        zinfo.extra = zi.extra
    if ctype == zipfile.ZIP_STORED:
        zinfo.file_size = len(payload)
        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
        zout.writestr(zinfo, payload)
    else:
        zout.writestr(zinfo, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)


def rewrite_outer_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        seen_upd: set[str] = set()
        expected_meta: dict[str, tuple[int, int, int]] = {}
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in updates:
                    seen_upd.add(name)
                    payload = updates[name]
                    modified = True
                else:
                    payload = zin.read(name)
                    modified = False
                ctype = zipfile.ZIP_STORED if zi.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                expected_meta[name] = (len(payload), zlib.crc32(payload) & 0xFFFFFFFF, ctype)
                _write_entry(zout, zi, payload, modified=modified)
        missing = set(updates) - seen_upd
        if missing:
            raise RuntimeError(f"{jar_path.name}: missing updated entries {sorted(missing)}")
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"{jar_path.name}: corrupt entry after rewrite: {bad}")
            infos = zchk.infolist()
            if len(infos) != len({i.filename for i in infos}):
                raise RuntimeError(f"{jar_path.name}: duplicate entries after rewrite")
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise RuntimeError(f"{jar_path.name}: metadata mismatch for {info.filename}")
        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def run_patcher(mods_dir: Path, apply: bool, asm_dir: Path, java_exe: Path, javac_exe: Path) -> int:
    asm_jars = find_asm_jars(asm_dir)
    if not java_exe.is_file():
        raise FileNotFoundError(f"java executable not found: {java_exe}")
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac executable not found: {javac_exe}")

    unique_jars = sorted(OWNED_JARS)
    missing_jars = [j for j in unique_jars if not (mods_dir / j).is_file()]
    if missing_jars:
        for mj in missing_jars:
            print(f"[MISS] {mj} not found in {mods_dir}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="swarm_p2h_mcjty_") as td:
        work_dir = Path(td)
        cls_out = compile_asm_helper(work_dir, asm_jars, javac_exe)
        cp = os.pathsep.join([str(cls_out), *(str(p) for p in asm_jars)])

        cli_args: list[str] = ["--apply" if apply else "--check"]
        key_to_file: dict[str, Path] = {}
        key_to_meta: dict[str, tuple[str, str]] = {}

        by_jar: dict[str, list[tuple[str, str]]] = {}
        for k, j, e in TARGETS:
            by_jar.setdefault(j, []).append((k, e))

        for jar_name, items in by_jar.items():
            jar_path = mods_dir / jar_name
            with zipfile.ZipFile(jar_path, "r") as zf:
                names = set(zf.namelist())
                for k, cls_entry in items:
                    if cls_entry not in names:
                        raise RuntimeError(f"{jar_name}: missing {cls_entry}")
                    tmp_cls = work_dir / f"{k}.class"
                    tmp_cls.write_bytes(zf.read(cls_entry))
                    key_to_file[k] = tmp_cls
                    key_to_meta[k] = (jar_name, cls_entry)
                    cli_args.extend([k, str(tmp_cls)])

        res = subprocess.run(
            [str(java_exe), "-cp", cp, "SwarmP2hMcjtyAsmPatcher", *cli_args],
            capture_output=True,
        )
        stdout = res.stdout.decode("utf-8", "replace")
        stderr = res.stderr.decode("utf-8", "replace")
        if res.returncode != 0:
            raise RuntimeError(f"ASM helper failed (rc={res.returncode}):\n{stdout}{stderr}")

        upd_by_jar: dict[str, dict[str, bytes]] = {}
        problems = 0
        patched_sites = 0

        for line in stdout.splitlines():
            parts = line.strip().split("|")
            if len(parts) < 2:
                continue
            status, key = parts[0], parts[1]
            jar_name, cls_entry = key_to_meta[key]
            loc = f"{jar_name} :: {cls_entry}"
            if status == "OK":
                print(f"[{'SKIP' if apply else 'OK':5s}] {loc}")
            elif status == "PENDING":
                cnt = int(parts[2])
                print(f"[FAIL ] {loc} ({cnt} site(s) pending)")
                problems += cnt
            elif status == "PATCHED":
                cnt = int(parts[2])
                patched_sites += cnt
                upd_by_jar.setdefault(jar_name, {})[cls_entry] = key_to_file[key].read_bytes()
                print(f"[PATCH] {loc} ({cnt} site(s))")
            else:
                raise RuntimeError(f"Unexpected ASM helper output line: {line!r}")

        if apply:
            jars_to_write = sorted(upd_by_jar)
            for jar_name in jars_to_write:
                rewrite_outer_jar(mods_dir / jar_name, upd_by_jar[jar_name])
            print(
                f"SUMMARY: applied {patched_sites} site(s) across "
                f"{len(jars_to_write)}/{len(unique_jars)} jar(s) in {mods_dir}"
            )
            return 0

        print(f"Checked {len(unique_jars)} jar(s) ({len(TARGETS)} class(es)): {problems} problem(s).")
        return 0 if problems == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2h-1 (#399) McJty-Suite ASM patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument("mods_dir", nargs="?", default=str(DEFAULT_MODS_DIR), help="Mods directory.")
    parser.add_argument("--asm-dir", default=str(DEFAULT_ASM_DIR), help="OW2 ASM 9.x libraries directory.")
    parser.add_argument("--java", default=str(_default_java()), help="Java 21+ executable.")
    parser.add_argument("--javac", default=str(_default_javac()), help="javac executable (JDK 21+).")
    args = parser.parse_args(argv)

    mods_dir = Path(args.mods_dir)
    if not mods_dir.is_dir():
        print(f"Mods directory not found: {mods_dir}", file=sys.stderr)
        return 2
    try:
        return run_patcher(
            mods_dir=mods_dir,
            apply=args.apply,
            asm_dir=Path(args.asm_dir),
            java_exe=Path(args.java),
            javac_exe=Path(args.javac),
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
