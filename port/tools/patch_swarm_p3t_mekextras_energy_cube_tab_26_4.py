#!/usr/bin/env python3
"""p3t fix: Mekanism Extras ItemBlockExtraEnergyCube.addItems throws duplicate Creative tab entry.

Root cause (Step 2A 215-JAR server boot / ServerStartedEvent CreativeModeTabs rebuild 2026-12-22):
  CreativeTabDeferredRegister.addToDisplay first adds the default empty ItemStack(holder)
  (addDefault() == true), then invokes ItemBlockExtraEnergyCube.addItems(params, holder, output).
  ItemBlockExtraEnergyCube.addItems opened a Transaction via TransactionHelper.openTransactionSafe()
  and passed it to ContainerType.ENERGY.getFilledVariant(holder, tx) without committing, producing
  an unfilled stack identical to the default stack and crashing CreativeModeTabs with:
    IllegalArgumentException: Stack [Absolute Energy Cube] has already been added to the tab
    Mekanism:Extras previously

Fix (idempotent, OW2 ASM 9.x):
  Rewrite com.jerry.mekextras.common.item.block.ItemBlockExtraEnergyCube.addItems (after verifying
  the expected openTransactionSafe + getFilledVariant bytecode precondition) to match vanilla
  Mekanism ItemBlockEnergyCube (`ContainerType.ENERGY.getFilledVariant(holder, null)`) and guard
  `output.accept(filled)` with `!filled.isEmpty() && !ItemStack.isSameItemSameComponents(filled,
  new ItemStack(holder))` so a duplicate stack can never be submitted. Preserves all
  META-INF/jarjar/*.jar entries as ZIP_STORED.

Usage:
  python -B patch_swarm_p3t_mekextras_energy_cube_tab_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_mekextras_energy_cube_tab_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchMekExtrasEnergyCubeTab"
MARKERS = {"com/jerry/mekextras/common/item/block/ItemBlockExtraEnergyCube.class"}
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
DEFAULT_ASM_DIRS = [os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm")]

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMekExtrasEnergyCubeTab {
    static final String CUBE = "com/jerry/mekextras/common/item/block/ItemBlockExtraEnergyCube";
    static final String PARAMS = "net/minecraft/world/item/CreativeModeTab$ItemDisplayParameters";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String CONSUMER = "java/util/function/Consumer";
    static final String STACK = "net/minecraft/world/item/ItemStack";
    static final String CT = "mekanism/common/component/containers/type/ContainerType";
    static final String ECT = "mekanism/common/component/containers/type/EnergyContainerType";
    static final String TX_HELPER = "mekanism/common/lib/transaction/TransactionHelper";
    static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String ADD_DESC = "(L" + PARAMS + ";L" + HOLDER + ";L" + CONSUMER + ";)V";
    static final String FILLED_DESC = "(L" + HOLDER + ";L" + TX_CTX + ";)L" + STACK + ";";

    static boolean patch(ClassNode c) {
        MethodNode target = null;
        for (MethodNode m : c.methods) {
            if (m.name.equals("addItems") && m.desc.equals(ADD_DESC)) {
                target = m;
                break;
            }
        }
        if (target == null) throw new IllegalStateException("addItems not found in " + c.name);

        boolean hasSameCmp = false;
        boolean hasOpenTx = false;
        boolean hasFilled = false;
        boolean hasAccept = false;
        for (AbstractInsnNode i : target.instructions) {
            if (i instanceof MethodInsnNode x) {
                if (x.owner.equals(STACK) && x.name.equals("isSameItemSameComponents")) hasSameCmp = true;
                else if (x.owner.equals(TX_HELPER) && x.name.equals("openTransactionSafe")) hasOpenTx = true;
                else if (x.owner.equals(ECT) && x.name.equals("getFilledVariant") && x.desc.equals(FILLED_DESC)) hasFilled = true;
                else if (x.owner.equals(CONSUMER) && x.name.equals("accept")) hasAccept = true;
            }
        }
        if (hasSameCmp && hasFilled && hasAccept && !hasOpenTx) return false;
        if (!hasOpenTx || !hasFilled || !hasAccept) {
            throw new IllegalStateException("unexpected ItemBlockExtraEnergyCube.addItems body: "
                    + "openTx=" + hasOpenTx + " getFilledVariant=" + hasFilled + " accept=" + hasAccept);
        }

        target.instructions.clear();
        target.tryCatchBlocks.clear();
        target.localVariables = null;

        LabelNode lEnd = new LabelNode();
        InsnList ins = target.instructions;
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, CT, "ENERGY", "L" + ECT + ";"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ECT, "getFilledVariant", FILLED_DESC, false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lEnd));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new TypeInsnNode(Opcodes.NEW, STACK));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, STACK, "<init>", "(L" + HOLDER + ";)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STACK, "isSameItemSameComponents", "(L" + STACK + ";L" + STACK + ";)Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lEnd));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONSUMER, "accept", "(Ljava/lang/Object;)V", true));

        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{CUBE, PARAMS, HOLDER, CONSUMER, STACK}, 0, new Object[0]));
        ins.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    public static void main(String[] args) throws Exception {
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            ZipEntry en = z.getEntry(CUBE + ".class");
            if (en != null) {
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, ClassReader.EXPAND_FRAMES);
                if (patch(c)) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    c.accept(cw);
                    byte[] out = cw.toByteArray();
                    new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
                    changed.put(en.getName(), out);
                }
            }
        }
        System.out.println("SITES " + changed.size());
        if (args.length < 3 || !args[2].equals("apply")) return;
        for (var en : changed.entrySet()) {
            Path p = Path.of(args[1]).resolve(en.getKey());
            Files.createDirectories(p.getParent());
            Files.write(p, en.getValue());
            System.out.println("M " + en.getKey());
        }
    }
}
"""


def java_tool(name: str) -> str:
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = Path(home) / "bin" / (f"{name}.exe" if os.name == "nt" else name)
        if cand.is_file():
            return str(cand)
    return name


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
                    jars[prefix[1] if prefix[1] in ("commons", "tree", "util", "analysis") else "core"] = p
    missing = [k for k in ("core", "tree", "util", "analysis") if k not in jars]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({missing}) in {dirs}")
    return os.pathsep.join(str(jars[k]) for k in ("core", "tree", "util", "analysis"))


def compile_helper(tmp: Path, asm_cp: str) -> str:
    src = tmp / f"{HELPER}.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([java_tool("javac"), "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return f"{tmp}{os.pathsep}{asm_cp}"


def has_marker(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return not MARKERS.isdisjoint(z.namelist())
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if has_marker(c)]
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


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3t_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                stored = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr, stored)
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar: Path, cp: str, apply: bool, tmp: Path) -> int:
    outd = Path(tempfile.mkdtemp(dir=tmp))
    res = subprocess.run([java_tool("java"), "-cp", cp, HELPER, str(jar), str(outd)] + (["apply"] if apply else []),
                         capture_output=True, text=True, check=True)
    lines = res.stdout.split()
    sites = int(lines[lines.index("SITES") + 1])
    if sites == 0:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({sites} class(es))")
        return 1
    replace = {ln[2:]: (outd / ln[2:]).read_bytes() for ln in res.stdout.splitlines() if ln.startswith("M ")}
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({len(replace)} class(es))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no Mekanism Extras jar with ItemBlockExtraEnergyCube found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_mekex_") as td:
            cp = compile_helper(Path(td), asm_cp)
            rc = 0
            for j in jars:
                rc = max(rc, process_jar(j, cp, args.apply, Path(td)))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
