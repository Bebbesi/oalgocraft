#!/usr/bin/env python3
"""p3t fix: Eliminate infinite capability recursion in IE FluidBucketWrapper.getFluid() for MC 26.4.

Root cause (v3 client boot run17 on nerv 2026-12-22):
  Opening the Creative Inventory (or querying fluid contents on any Immersive Engineering bucket)
  triggers an infinite `StackOverflowError` recursion:
    `FluidUtil.getFirstStackContained(stack)` -> `IECapabilities` item capability ->
    `IETransferBridge$ToFluidResourceHandler(FluidBucketWrapper)` ->
    `FluidBucketWrapper.getFluidInTank(0)` -> `FluidBucketWrapper.getFluid()` ->
    `FluidUtil.getFirstStackContained(this.container)` (infinite loop).

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Rewrite `blusunrize/immersiveengineering/api/compat/transfer/FluidBucketWrapper.getFluid()` inside
  `ImmersiveEngineering-Suite-26.4.jar` to inspect `this.container` directly (mirroring NeoForge
  26.4 `BucketResourceHandler`):
    - if `container == null || container.isEmpty()` -> `FluidStack.EMPTY`
    - if `container.getItem() instanceof BucketItem b`:
        if `b.getContent() == Fluids.EMPTY` -> `FluidStack.EMPTY`
        else -> `b.getContent().getFluidStackFromItemStack(container)`
    - if `container.getItem() == Items.MILK_BUCKET && NeoForgeMod.MILK.isBound()` ->
        `new FluidStack((Fluid) NeoForgeMod.MILK.get(), 1000)`
    - else -> `FluidStack.EMPTY`
  Enforces strict bytecode preconditions (exit code 2 on mismatch), validates patched class with
  `CheckClassAdapter` + `BasicVerifier`, strips JAR signatures, and preserves `ZIP_STORED` JiJ entries.

Usage:
  python -B patch_swarm_p3t_ie_fluid_bucket_wrapper_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_ie_fluid_bucket_wrapper_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchIEFluidBucketWrapper"
TARGET_CLS = "blusunrize/immersiveengineering/api/compat/transfer/FluidBucketWrapper"
MARKER = TARGET_CLS + ".class"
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
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchIEFluidBucketWrapper {
    static final String CLS = "blusunrize/immersiveengineering/api/compat/transfer/FluidBucketWrapper";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEMS = "net/minecraft/world/item/Items";
    static final String BUCKET_ITEM = "net/minecraft/world/item/BucketItem";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String FLUIDS = "net/minecraft/world/level/material/Fluids";
    static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";
    static final String FLUID_UTIL = "net/neoforged/neoforge/transfer/fluid/FluidUtil";
    static final String NEOFORGE_MOD = "net/neoforged/neoforge/common/NeoForgeMod";
    static final String DEFERRED_HOLDER = "net/neoforged/neoforge/registries/DeferredHolder";

    static final String GET_FLUID_DESC = "()L" + FLUID_STACK + ";";

    static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static boolean isVar(AbstractInsnNode n, int op, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == op && v.var == var;
    }

    static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
                && f.getOpcode() == op
                && f.owner.equals(owner)
                && f.name.equals(name)
                && f.desc.equals(desc);
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op
                && m.owner.equals(owner)
                && m.name.equals(name)
                && m.desc.equals(desc);
    }

    static boolean isUnpatched(List<AbstractInsnNode> r) {
        return r.size() == 4
                && isVar(r.get(0), Opcodes.ALOAD, 0)
                && isField(r.get(1), Opcodes.GETFIELD, CLS, "container", "L" + ITEM_STACK + ";")
                && isMethod(r.get(2), Opcodes.INVOKESTATIC, FLUID_UTIL, "getFirstStackContained",
                        "(L" + ITEM_STACK + ";)L" + FLUID_STACK + ";")
                && r.get(3).getOpcode() == Opcodes.ARETURN;
    }

    static boolean isPatched(List<AbstractInsnNode> r) {
        if (r.size() < 20) return false;
        boolean hasBucket = false;
        boolean hasGetFromStack = false;
        boolean hasMilk = false;
        for (AbstractInsnNode n : r) {
            if (isMethod(n, Opcodes.INVOKESTATIC, FLUID_UTIL, "getFirstStackContained",
                    "(L" + ITEM_STACK + ";)L" + FLUID_STACK + ";")) {
                return false;
            }
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.INSTANCEOF && t.desc.equals(BUCKET_ITEM)) {
                hasBucket = true;
            }
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, FLUID, "getFluidStackFromItemStack",
                    "(L" + ITEM_STACK + ";)L" + FLUID_STACK + ";")) {
                hasGetFromStack = true;
            }
            if (isField(n, Opcodes.GETSTATIC, NEOFORGE_MOD, "MILK", "L" + DEFERRED_HOLDER + ";")) {
                hasMilk = true;
            }
        }
        return hasBucket && hasGetFromStack && hasMilk;
    }

    static void emitFixedGetFluid(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList ins = m.instructions;
        LabelNode emptyRet = new LabelNode();
        LabelNode checkMilk = new LabelNode();

        // ItemStack stack = this.container; (slot 1)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, CLS, "container", "L" + ITEM_STACK + ";"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // if (stack == null || stack.isEmpty()) return FluidStack.EMPTY;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, emptyRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, emptyRet));

        // Item item = stack.getItem(); (slot 2)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // if (item instanceof BucketItem bucket)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, BUCKET_ITEM));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, checkMilk));

        // Fluid content = ((BucketItem) item).getContent(); (slot 3)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, BUCKET_ITEM));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BUCKET_ITEM, "getContent", "()L" + FLUID + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (content == Fluids.EMPTY) return FluidStack.EMPTY;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";"));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, emptyRet));

        // return content.getFluidStackFromItemStack(stack);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID, "getFluidStackFromItemStack",
                "(L" + ITEM_STACK + ";)L" + FLUID_STACK + ";", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // checkMilk:
        ins.add(checkMilk);
        ins.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[]{ITEM_STACK, ITEM}, 0, null));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "MILK_BUCKET", "L" + ITEM + ";"));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, emptyRet));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, NEOFORGE_MOD, "MILK", "L" + DEFERRED_HOLDER + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEFERRED_HOLDER, "isBound", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, emptyRet));
        ins.add(new TypeInsnNode(Opcodes.NEW, FLUID_STACK));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, NEOFORGE_MOD, "MILK", "L" + DEFERRED_HOLDER + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEFERRED_HOLDER, "get", "()Ljava/lang/Object;", false));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 1000));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FLUID_STACK, "<init>", "(L" + FLUID + ";I)V", false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // emptyRet:
        ins.add(emptyRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CLS}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, FLUID_STACK, "EMPTY", "L" + FLUID_STACK + ";"));
        ins.add(new InsnNode(Opcodes.ARETURN));

        m.maxStack = 4;
        m.maxLocals = 4;
    }

    static boolean patchTarget(ClassNode c) {
        MethodNode m = null;
        for (MethodNode cand : c.methods) {
            if (cand.name.equals("getFluid") && cand.desc.equals(GET_FLUID_DESC)) {
                m = cand;
                break;
            }
        }
        if (m == null) {
            throw new IllegalStateException("missing getFluid() in " + CLS);
        }
        List<AbstractInsnNode> r = realInsns(m.instructions);
        if (isPatched(r)) return false;
        if (!isUnpatched(r)) {
            throw new IllegalStateException("unexpected getFluid() bytecode in " + CLS + " (size=" + r.size() + ")");
        }
        emitFixedGetFluid(m);
        return true;
    }

    static byte[] emitAndVerify(ClassNode c) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        c.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vn, true), 0);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : vn.methods) {
            an.analyze(vn.name, m);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        Map<String, byte[]> changed = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(args[0])) {
            String entryName = CLS + ".class";
            ZipEntry e = zf.getEntry(entryName);
            if (e == null) {
                throw new IllegalStateException("missing " + entryName + " in " + args[0]);
            }
            byte[] raw = zf.getInputStream(e).readAllBytes();
            ClassNode c = new ClassNode();
            new ClassReader(raw).accept(c, 0);
            if (patchTarget(c)) {
                changed.put(entryName, emitAndVerify(c));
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
            return MARKER in z.namelist()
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
                         capture_output=True, text=True)
    if res.returncode != 0:
        detail = res.stderr.strip() or res.stdout.strip() or f"exit {res.returncode}"
        raise RuntimeError(f"{HELPER} failed on {jar}: {detail}")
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
        print(f"ERROR: no target IE FluidBucketWrapper jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_ie_bucket_") as td:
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
