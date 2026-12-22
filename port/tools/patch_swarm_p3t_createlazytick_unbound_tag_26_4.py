#!/usr/bin/env python3
"""p3t fix: CreateLazyTick BasinRecipeIndex.rebuild crashes on unbound tag Ingredients in MC 26.4.

Root cause (Step 2A 215-JAR server boot ServerStartedEvent 2026-12-22):
  In MC 26.4, any recipe Ingredient referencing an unbound/non-existent tag holds HolderSet$1
  (`emptyNamed`), whose size()/isEmpty()/items() throws:
    UnsupportedOperationException: Tag TagKey[minecraft:item / ad_astra:calorite_ingots] can't be
    dereferenced during construction
  When CreateLazyTick.onServerStarted calls BasinRecipeIndex.rebuild(RecipeManager), calling
  Ingredient.isEmpty() or Ingredient.items() directly on such an Ingredient aborts ServerStartedEvent
  on both dedicated servers and singleplayer worlds.

Fix (idempotent, OW2 ASM 9.x):
  Add private static helpers `oalgo$safeIsEmpty(Ingredient)` and `oalgo$safeItems(Ingredient)` on
  `net.pinkcats.createlazytick.bridge.Basin.BasinRecipeIndex` that catch
  `UnsupportedOperationException` and `IllegalStateException` (treating unbound ingredients as
  empty), and perform a 1-for-1 redirect of `Ingredient.isEmpty()` and `Ingredient.items()` inside
  `BasinRecipeIndex.rebuild(RecipeManager)`. Preserves all `META-INF/jarjar/*.jar` entries as
  `ZIP_STORED`.

Usage:
  python -B patch_swarm_p3t_createlazytick_unbound_tag_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_createlazytick_unbound_tag_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchCreateLazyTickUnboundTag"
MARKERS = {"net/pinkcats/createlazytick/bridge/Basin/BasinRecipeIndex.class"}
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

public final class PatchCreateLazyTickUnboundTag {
    static final String BRI = "net/pinkcats/createlazytick/bridge/Basin/BasinRecipeIndex";
    static final String RM = "net/minecraft/world/item/crafting/RecipeManager";
    static final String ING = "net/minecraft/world/item/crafting/Ingredient";
    static final String STREAM = "java/util/stream/Stream";
    static final String UOE = "java/lang/UnsupportedOperationException";
    static final String ISE = "java/lang/IllegalStateException";
    static final String SAFE_EMPTY = "oalgo$safeIsEmpty";
    static final String SAFE_EMPTY_DESC = "(L" + ING + ";)Z";
    static final String SAFE_ITEMS = "oalgo$safeItems";
    static final String SAFE_ITEMS_DESC = "(L" + ING + ";)L" + STREAM + ";";

    static MethodNode buildSafeIsEmpty() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, SAFE_EMPTY, SAFE_EMPTY_DESC, null, null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lNull = new LabelNode();
        LabelNode lCatchUoe = new LabelNode();
        LabelNode lCatchIse = new LabelNode();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatchUoe, UOE));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatchIse, ISE));

        InsnList ins = m.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        ins.add(lStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "isEmpty", "()Z", false));
        ins.add(lEnd);
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lNull);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 0, new Object[0]));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lCatchUoe);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 1, new Object[]{UOE}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lCatchIse);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 1, new Object[]{ISE}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static MethodNode buildSafeItems() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, SAFE_ITEMS, SAFE_ITEMS_DESC, null, null);
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lNull = new LabelNode();
        LabelNode lCatchUoe = new LabelNode();
        LabelNode lCatchIse = new LabelNode();
        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatchUoe, UOE));
        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatchIse, ISE));

        InsnList ins = m.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        ins.add(lStart);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING, "items", "()L" + STREAM + ";", false));
        ins.add(lEnd);
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lNull);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 0, new Object[0]));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lCatchUoe);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 1, new Object[]{UOE}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lCatchIse);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ING}, 1, new Object[]{ISE}));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM, "empty", "()L" + STREAM + ";", true));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static boolean patch(ClassNode c) {
        MethodNode rebuild = null;
        boolean hasSafeEmpty = false;
        boolean hasSafeItems = false;
        for (MethodNode m : c.methods) {
            if (m.name.equals("rebuild") && m.desc.equals("(L" + RM + ";)V")) rebuild = m;
            if (m.name.equals(SAFE_EMPTY) && m.desc.equals(SAFE_EMPTY_DESC)) hasSafeEmpty = true;
            if (m.name.equals(SAFE_ITEMS) && m.desc.equals(SAFE_ITEMS_DESC)) hasSafeItems = true;
        }
        if (rebuild == null) throw new IllegalStateException("rebuild(RecipeManager) not found in " + c.name);

        int repEmpty = 0, repItems = 0, alreadyEmpty = 0, alreadyItems = 0;
        for (AbstractInsnNode i : rebuild.instructions.toArray()) {
            if (i instanceof MethodInsnNode x) {
                if (x.getOpcode() == Opcodes.INVOKEVIRTUAL && x.owner.equals(ING) && x.name.equals("isEmpty") && x.desc.equals("()Z")) {
                    rebuild.instructions.set(x, new MethodInsnNode(Opcodes.INVOKESTATIC, BRI, SAFE_EMPTY, SAFE_EMPTY_DESC, false));
                    repEmpty++;
                } else if (x.getOpcode() == Opcodes.INVOKEVIRTUAL && x.owner.equals(ING) && x.name.equals("items") && x.desc.equals("()L" + STREAM + ";")) {
                    rebuild.instructions.set(x, new MethodInsnNode(Opcodes.INVOKESTATIC, BRI, SAFE_ITEMS, SAFE_ITEMS_DESC, false));
                    repItems++;
                } else if (x.getOpcode() == Opcodes.INVOKESTATIC && x.owner.equals(BRI) && x.name.equals(SAFE_EMPTY)) {
                    alreadyEmpty++;
                } else if (x.getOpcode() == Opcodes.INVOKESTATIC && x.owner.equals(BRI) && x.name.equals(SAFE_ITEMS)) {
                    alreadyItems++;
                }
            }
        }
        if ((repEmpty == 0 && alreadyEmpty == 0) || (repItems == 0 && alreadyItems == 0)) {
            throw new IllegalStateException("expected Ingredient.isEmpty()/items() calls not found in BasinRecipeIndex.rebuild");
        }
        boolean changed = (repEmpty > 0) || (repItems > 0);
        if (!hasSafeEmpty) {
            c.methods.add(buildSafeIsEmpty());
            changed = true;
        }
        if (!hasSafeItems) {
            c.methods.add(buildSafeItems());
            changed = true;
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        TreeMap<String, byte[]> changed = new TreeMap<>();
        try (ZipFile z = new ZipFile(args[0])) {
            ZipEntry en = z.getEntry(BRI + ".class");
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
        print(f"ERROR: no CreateLazyTick jar with BasinRecipeIndex found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_clt_") as td:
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
