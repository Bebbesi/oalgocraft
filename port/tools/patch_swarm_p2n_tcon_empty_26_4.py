#!/usr/bin/env python3
"""Swarm Phase 2n (Goal Wave G8A) Tinkers' Construct EmptyFluidHandlerItem IOOBE patcher.

Target: MC 26.4 / NeoForge 26.4.0.32-beta (TinkersConstruct-26.4-3.12.1-port.11.jar).
Deterministic, idempotent --apply / --check patcher using Python stdlib plus
OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) + explicit
FrameNode(F_FULL) + CheckClassAdapter(..., true)) fixing
IndexOutOfBoundsException("Index out of range: 0") from NeoForge 26.4's
0-slot EmptyResourceHandler:

  1. EmptyFluidHandlerItem.getResource(int):
     - Previously delegated to EmptyResourceHandler.instance().getResource(slot),
       which unconditionally throws IndexOutOfBoundsException, even though all
       other methods (getAmountAsLong, getCapacityAsLong, isValid, insert,
       extract) already return 0 / 0L / false.
     - Return FluidResource.EMPTY directly.
  2. ProxyItemTank.getFluidInTank(int) & ProxyItemTank.getTankCapacity(int):
     - Guard handler == null || tank < 0 || tank >= handler.size() before
       indexing into the underlying item fluid ResourceHandler (returns
       FluidStack.EMPTY / 0), protecting against any 0-slot or out-of-range
       capability (e.g. seared/scorched_proxy_tank holding an empty/non-fluid
       item during ProxyTankBlockEntityRenderer.extractRenderState).
  3. MultitankFuelModule (9 fallback sites):
     - Replace EmptyResourceHandler.instance() fallbacks in handlerAt (x2),
       tryFuelPosition, findFuel, getFuelInfo (x3), getLastFluid, and getTank
       with EmptyFluidHandlerItem.INSTANCE so slot-0 reads never throw IOOBE
       when a smeltery/foundry tank lacks a fluid capability.

Archives are written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED
entries (including any nested Jar-in-Jar archives), verified with testzip()
and full entry (file_size, CRC32, compress_type) checks plus nested-jar
testzip() before retry atomic replacement.

Usage:
  python -B port/tools/patch_swarm_p2n_tcon_empty_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2n_tcon_empty_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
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

TCON_JAR = "TinkersConstruct-26.4-3.12.1-port.11.jar"
TARGET_JARS = (TCON_JAR,)

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

TARGET_CLASSES = (
    "slimeknights/tconstruct/library/fluid/EmptyFluidHandlerItem.class",
    "slimeknights/tconstruct/smeltery/block/entity/tank/ProxyItemTank.class",
    "slimeknights/tconstruct/smeltery/block/entity/module/MultitankFuelModule.class",
)

JAVA_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

/**
 * Patches TinkersConstruct EmptyFluidHandlerItem, ProxyItemTank, and
 * MultitankFuelModule against NeoForge 26.4 EmptyResourceHandler IOOBE.
 * Prints space-separated status integers: 1 = patched, 0 = already patched.
 */
public final class SwarmP2nTconEmpty {
    private static final String EMPTY_FLUID =
            "slimeknights/tconstruct/library/fluid/EmptyFluidHandlerItem";
    private static final String EMPTY_FLUID_DESC = "L" + EMPTY_FLUID + ";";
    private static final String PROXY_TANK =
            "slimeknights/tconstruct/smeltery/block/entity/tank/ProxyItemTank";
    private static final String MULTITANK =
            "slimeknights/tconstruct/smeltery/block/entity/module/MultitankFuelModule";

    private static final String EMPTY_RH =
            "net/neoforged/neoforge/transfer/EmptyResourceHandler";
    private static final String RES_HANDLER =
            "net/neoforged/neoforge/transfer/ResourceHandler";
    private static final String RESOURCE =
            "net/neoforged/neoforge/transfer/resource/Resource";
    private static final String FLUID_RES =
            "net/neoforged/neoforge/transfer/fluid/FluidResource";
    private static final String FLUID_RES_DESC = "L" + FLUID_RES + ";";
    private static final String FLUID_STACK =
            "net/neoforged/neoforge/fluids/FluidStack";
    private static final String FLUID_STACK_DESC = "L" + FLUID_STACK + ";";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

    private static AbstractInsnNode firstReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        return firstReal(n != null ? n.getNext() : null);
    }

    private static int findMethodIndex(ClassNode cn, String name, String desc) {
        for (int i = 0; i < cn.methods.size(); i++) {
            MethodNode mn = cn.methods.get(i);
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return i;
            }
        }
        return -1;
    }

    private static boolean callsHandlerSize(MethodNode mn) {
        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; cur = cur.getNext()) {
            if (cur instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && RES_HANDLER.equals(mi.owner)
                    && "size".equals(mi.name)
                    && "()I".equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static int patchEmptyFluidHandlerItem(ClassNode cn) {
        String desc = "(I)" + FLUID_RES_DESC;
        int idx = findMethodIndex(cn, "getResource", desc);
        if (idx < 0) {
            throw new IllegalStateException("Missing getResource" + desc + " in " + cn.name);
        }
        MethodNode mn = cn.methods.get(idx);
        AbstractInsnNode a = firstReal(mn.instructions.getFirst());
        AbstractInsnNode b = nextReal(a);
        if (a instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.GETSTATIC
                && FLUID_RES.equals(fi.owner)
                && "EMPTY".equals(fi.name)
                && FLUID_RES_DESC.equals(fi.desc)
                && b != null
                && b.getOpcode() == Opcodes.ARETURN
                && nextReal(b) == null) {
            return 0;
        }

        MethodNode repl = new MethodNode(Opcodes.ACC_PUBLIC, "getResource", desc, null, null);
        repl.instructions.add(
                new FieldInsnNode(Opcodes.GETSTATIC, FLUID_RES, "EMPTY", FLUID_RES_DESC));
        repl.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.set(idx, repl);
        return 1;
    }

    private static MethodNode buildProxyGetFluidInTank() {
        String desc = "(I)" + FLUID_STACK_DESC;
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "getFluidInTank", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lEmpty = new LabelNode();
        LabelNode lOk = new LabelNode();
        Object[] locals3 = new Object[] {PROXY_TANK, Opcodes.INTEGER, RES_HANDLER};

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, PROXY_TANK, "getStack", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                PROXY_TANK,
                "getItemTank",
                "(L" + ITEM_STACK + ";)L" + RES_HANDLER + ";",
                false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLT, lEmpty));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lOk));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, locals3.length, locals3, 0, new Object[] {}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_STACK, "EMPTY", FLUID_STACK_DESC));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_FULL, locals3.length, locals3, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                RES_HANDLER,
                "getResource",
                "(I)L" + RESOURCE + ";",
                true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID_RES));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, RES_HANDLER, "getAmountAsInt", "(I)I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_RES, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFLE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, FLUID_RES, "toStack", "(I)" + FLUID_STACK_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static MethodNode buildProxyGetTankCapacity() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "getTankCapacity", "(I)I", null, null);
        InsnList il = mn.instructions;
        LabelNode lZero = new LabelNode();
        LabelNode lOk = new LabelNode();
        Object[] locals3 = new Object[] {PROXY_TANK, Opcodes.INTEGER, RES_HANDLER};

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, PROXY_TANK, "getStack", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                PROXY_TANK,
                "getItemTank",
                "(L" + ITEM_STACK + ";)L" + RES_HANDLER + ";",
                false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLT, lZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RES_HANDLER, "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lOk));

        il.add(lZero);
        il.add(new FrameNode(Opcodes.F_FULL, locals3.length, locals3, 0, new Object[] {}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lOk);
        il.add(new FrameNode(Opcodes.F_FULL, locals3.length, locals3, 0, new Object[] {}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_RES, "EMPTY", FLUID_RES_DESC));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                RES_HANDLER,
                "getCapacityAsInt",
                "(IL" + RESOURCE + ";)I",
                true));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static int patchProxyItemTank(ClassNode cn) {
        int fluidIdx = findMethodIndex(cn, "getFluidInTank", "(I)" + FLUID_STACK_DESC);
        int capIdx = findMethodIndex(cn, "getTankCapacity", "(I)I");
        if (fluidIdx < 0 || capIdx < 0) {
            throw new IllegalStateException("Missing getFluidInTank or getTankCapacity in " + cn.name);
        }
        int changed = 0;
        if (!callsHandlerSize(cn.methods.get(fluidIdx))) {
            cn.methods.set(fluidIdx, buildProxyGetFluidInTank());
            changed++;
        }
        if (!callsHandlerSize(cn.methods.get(capIdx))) {
            cn.methods.set(capIdx, buildProxyGetTankCapacity());
            changed++;
        }
        return changed > 0 ? 1 : 0;
    }

    private static int patchMultitankFuelModule(ClassNode cn) {
        int replaced = 0;
        int already = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; ) {
                AbstractInsnNode next = cur.getNext();
                if (cur instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && EMPTY_RH.equals(mi.owner)
                        && "instance".equals(mi.name)
                        && ("()L" + EMPTY_RH + ";").equals(mi.desc)) {
                    mn.instructions.set(
                            cur,
                            new FieldInsnNode(
                                    Opcodes.GETSTATIC, EMPTY_FLUID, "INSTANCE", EMPTY_FLUID_DESC));
                    replaced++;
                } else if (cur instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && EMPTY_FLUID.equals(fi.owner)
                        && "INSTANCE".equals(fi.name)
                        && EMPTY_FLUID_DESC.equals(fi.desc)) {
                    already++;
                }
                cur = next;
            }
        }
        if (replaced + already != 9) {
            throw new IllegalStateException(
                    "Expected 9 EmptyResourceHandler.instance() sites in " + cn.name
                            + ", found replaced=" + replaced + " already=" + already);
        }
        return replaced > 0 ? 1 : 0;
    }

    private static int patchClass(ClassNode cn) {
        if (EMPTY_FLUID.equals(cn.name)) {
            return patchEmptyFluidHandlerItem(cn);
        }
        if (PROXY_TANK.equals(cn.name)) {
            return patchProxyItemTank(cn);
        }
        if (MULTITANK.equals(cn.name)) {
            return patchMultitankFuelModule(cn);
        }
        throw new IllegalStateException("Unexpected target class: " + cn.name);
    }

    public static void main(String[] args) throws Exception {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < args.length; i++) {
            Path p = Path.of(args[i]);
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            int changed = patchClass(cn);
            if (changed > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                Files.write(p, cw.toByteArray());
            }
            if (i > 0) {
                out.append(' ');
            }
            out.append(changed);
        }
        System.out.println(out);
    }
}
"""


class PatchError(Exception):
    pass


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    if explicit_dir:
        roots = [Path(explicit_dir)]
    else:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        roots = [local / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"]
    for root in roots:
        if root.is_dir():
            jars = sorted(
                p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
            )
            if jars:
                return jars
    raise PatchError("No OW2 ASM jars found; pass --asm-dir pointing to libraries/org/ow2/asm")


def find_jdk_java() -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    javac = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[5-9]*"), reverse=True))
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[1-4]*"), reverse=True))
    for home in homes:
        if (home / "bin" / exe).is_file() and (home / "bin" / javac).is_file():
            return str(home / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise PatchError("No JDK found; set JAVA_HOME to a JDK 21+ installation")
    return found


def run_tcon_asm(class_blobs: list[bytes], asm_dir: str | None) -> list[tuple[int, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="swarm_p2n_tcon_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2nTconEmpty.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, blob in enumerate(class_blobs):
            p = tmp / f"{idx}.class"
            p.write_bytes(blob)
            cli.append(p.name)
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2nTconEmpty.java", *cli],
            capture_output=True,
            cwd=tmp,
        )
        if res.returncode != 0:
            raise PatchError(
                "ASM helper failed:\n"
                + res.stdout.decode("utf-8", "replace")
                + res.stderr.decode("utf-8", "replace")
            )
        tokens = res.stdout.decode("utf-8", "replace").split()
        if len(tokens) != len(class_blobs):
            raise PatchError(
                f"ASM helper returned {len(tokens)} statuses for {len(class_blobs)} classes"
            )
        return [(int(tok), (tmp / f"{idx}.class").read_bytes()) for idx, tok in enumerate(tokens)]


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path} after {retries} attempts: {last_exc}")


def plan_jar(jar_path: Path, asm_dir: str | None) -> tuple[dict[str, bytes], list[str]]:
    name = jar_path.name
    replacements: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise PatchError(f"Duplicate ZIP entries already present in {name}")
        for entry in names:
            if SIG_RE.match(entry):
                raise PatchError(f"Refusing to modify signed JAR {name} ({entry})")
        name_set = set(names)

        blobs: list[bytes] = []
        for cls in TARGET_CLASSES:
            if cls not in name_set:
                raise PatchError(f"Missing {cls} in {name}")
            blobs.append(zf.read(cls))

        results = run_tcon_asm(blobs, asm_dir)
        for cls, (changed, out_bytes) in zip(TARGET_CLASSES, results):
            if changed:
                replacements[cls] = out_bytes
                notes.append(f"guard EmptyResourceHandler IOOBE in {cls.rsplit('/', 1)[-1]}")

    return replacements, notes


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    expected_meta: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []
    with tempfile.NamedTemporaryFile(
        dir=jar_path.parent, prefix=f".{jar_path.name}.", suffix=".tmp", delete=False
    ) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                ename = info.filename
                if ename in seen:
                    raise PatchError(f"Duplicate entry {ename} in {jar_path.name}")
                seen.add(ename)
                data = replacements.get(ename, zin.read(ename))
                zi = zipfile.ZipInfo(
                    ename, date_time=ENTRY_TIME if ename in replacements else info.date_time
                )
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                if ename not in replacements:
                    zi.extra = info.extra
                if zi.compress_type == zipfile.ZIP_DEFLATED:
                    zout.writestr(
                        zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
                    )
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                expected_meta[ename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                if ename.endswith(".jar") and not info.is_dir():
                    nested_jars.append(ename)

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt entry {bad} after writing {jar_path.name}")
            infos = zchk.infolist()
            if len(infos) != len(expected_meta):
                raise PatchError(
                    f"Entry count mismatch in {jar_path.name}: {len(infos)} vs {len(expected_meta)}"
                )
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise PatchError(f"Metadata mismatch on {jar_path.name}!{info.filename}")
            for nj in nested_jars:
                with zipfile.ZipFile(io.BytesIO(zchk.read(nj)), "r") as nz:
                    nbad = nz.testzip()
                    if nbad is not None:
                        raise PatchError(f"Corrupt nested jar entry {nj}!{nbad} in {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def resolve_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
        else:
            raise PatchError(f"Path not found: {p}")
    return [found[name] for name in TARGET_JARS if name in found]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2n Tinkers' Construct EmptyFluidHandlerItem IOOBE patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        apply_mode = args.apply is not None
        targets = resolve_targets(args.apply if apply_mode else args.check)
        if not targets:
            raise PatchError(f"No matching target jar found (expected {TCON_JAR})")
        pending = 0
        for jar in targets:
            replacements, notes = plan_jar(jar, args.asm_dir)
            if not replacements:
                print(f"OK   {jar.name}")
                continue
            if apply_mode:
                rewrite_jar(jar, replacements)
                print(f"FIX  {jar.name}: {'; '.join(notes)}")
            else:
                pending += 1
                print(f"NEED {jar.name}: {'; '.join(notes)}")
        return 1 if (not apply_mode and pending > 0) else 0
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
