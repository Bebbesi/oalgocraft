#!/usr/bin/env python3
"""p3t fix: Share singleton Recipe instance between MapCodec.unit and StreamCodec.unit in MC 26.4.

Root cause (v3 client boot run12 on nerv 2026-12-22):
  In MC 26.4, `StreamCodec.unit(expected)` enforces `expected.equals(value)` during encoding
  (`StreamCodec$3.encode`). Several mods construct a `RecipeSerializer` using
  `MapCodec.unit(Supplier)` (which invokes `supplier.get()` on every JSON decode, creating a new
  `CustomRecipe` instance without overriding `equals`) paired with `StreamCodec.unit(supplier.get())`
  (or `StreamCodec.unit(new Recipe())`), causing `neoforge:recipe_content` to disconnect every SP
  and MP player on login with:
    `IllegalStateException: Can't encode '...@152c7e70', expected '...@7ac93d96'`
  Full pack scan across all 221 v3 JARs identified 3 affected classes across 3 JARs:
    1. `hexerei-26.4.jar` -> `net/joefoxe/hexerei/data/recipes/ModRecipeTypes.simpleSerializer`
       (8 recipes including `hexerei:add_base_to_candle`)
    2. `ImmersiveEngineering-Suite-26.4.jar` -> `blusunrize/immersiveengineering/common/util/RecipeSerializers.lambda$special$0`
    3. `AntiqueAtlas-Suite-26.4.jar` -> `hunternif/mc/impl/atlas/item/AntiqueAtlasItems$Recipes.<clinit>`
       (`CLONE` and `COMBINE`)

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Rewrite each target so BOTH `MapCodec.unit(Object)` and `StreamCodec.unit(Object)` receive the
  exact same singleton `Recipe` instance. Enforces strict bytecode preconditions (exit code 2 on
  mismatch), validates patched classes with `CheckClassAdapter` + `BasicVerifier`, strips JAR
  signatures, and preserves all `META-INF/jarjar/*.jar` entries as `ZIP_STORED`.

Usage:
  python -B patch_swarm_p3t_unit_recipe_serializers_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_unit_recipe_serializers_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchUnitRecipeSerializers"
TARGETS = (
    "net/joefoxe/hexerei/data/recipes/ModRecipeTypes",
    "blusunrize/immersiveengineering/common/util/RecipeSerializers",
    "hunternif/mc/impl/atlas/item/AntiqueAtlasItems$Recipes",
)
MARKERS = {t + ".class" for t in TARGETS}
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

public final class PatchUnitRecipeSerializers {
    static final String HEX_CLS = "net/joefoxe/hexerei/data/recipes/ModRecipeTypes";
    static final String IE_CLS = "blusunrize/immersiveengineering/common/util/RecipeSerializers";
    static final String AA_CLS = "hunternif/mc/impl/atlas/item/AntiqueAtlasItems$Recipes";

    static final String SUPPLIER = "java/util/function/Supplier";
    static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    static final String SER = "net/minecraft/world/item/crafting/RecipeSerializer";
    static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    static final String STREAM_CODEC = "net/minecraft/network/codec/StreamCodec";

    static final String SER_INIT_DESC = "(L" + MAP_CODEC + ";L" + STREAM_CODEC + ";)V";
    static final String MC_UNIT_SUP = "(L" + SUPPLIER + ";)L" + MAP_CODEC + ";";
    static final String MC_UNIT_OBJ = "(Ljava/lang/Object;)L" + MAP_CODEC + ";";
    static final String SC_UNIT_OBJ = "(Ljava/lang/Object;)L" + STREAM_CODEC + ";";
    static final String SUP_SER_DESC = "(L" + SUPPLIER + ";)L" + SER + ";";

    static final String AA_CLONE = "hunternif/mc/impl/atlas/item/RecipeAtlasCloning";
    static final String AA_COMBINE = "hunternif/mc/impl/atlas/item/RecipeAtlasCombining";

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

    static boolean isType(AbstractInsnNode n, int op, String desc) {
        return n instanceof TypeInsnNode t && t.getOpcode() == op && t.desc.equals(desc);
    }

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op
                && m.owner.equals(owner)
                && m.name.equals(name)
                && m.desc.equals(desc);
    }

    static boolean isField(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof FieldInsnNode f
                && f.getOpcode() == op
                && f.owner.equals(owner)
                && f.name.equals(name)
                && f.desc.equals(desc);
    }

    static boolean isPatchedSupplierFactory(List<AbstractInsnNode> r) {
        return r.size() == 12
                && isVar(r.get(0), Opcodes.ALOAD, 0)
                && isMethod(r.get(1), Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;")
                && isType(r.get(2), Opcodes.CHECKCAST, RECIPE)
                && isVar(r.get(3), Opcodes.ASTORE, 1)
                && isType(r.get(4), Opcodes.NEW, SER)
                && r.get(5).getOpcode() == Opcodes.DUP
                && isVar(r.get(6), Opcodes.ALOAD, 1)
                && isMethod(r.get(7), Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MC_UNIT_OBJ)
                && isVar(r.get(8), Opcodes.ALOAD, 1)
                && isMethod(r.get(9), Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", SC_UNIT_OBJ)
                && isMethod(r.get(10), Opcodes.INVOKESPECIAL, SER, "<init>", SER_INIT_DESC)
                && r.get(11).getOpcode() == Opcodes.ARETURN;
    }

    static void emitSingletonSupplierFactory(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList ins = m.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;", true));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new TypeInsnNode(Opcodes.NEW, SER));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MC_UNIT_OBJ, false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", SC_UNIT_OBJ, true));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SER, "<init>", SER_INIT_DESC, false));
        ins.add(new InsnNode(Opcodes.ARETURN));
    }

    static boolean patchHexerei(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (!m.name.equals("simpleSerializer") || !m.desc.equals(SUP_SER_DESC)) continue;
            List<AbstractInsnNode> r = realInsns(m.instructions);
            if (isPatchedSupplierFactory(r)) return false;
            boolean unpatched = r.size() == 12
                    && isVar(r.get(0), Opcodes.ALOAD, 0)
                    && isMethod(r.get(1), Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;")
                    && isType(r.get(2), Opcodes.CHECKCAST, RECIPE)
                    && isVar(r.get(3), Opcodes.ASTORE, 1)
                    && isType(r.get(4), Opcodes.NEW, SER)
                    && r.get(5).getOpcode() == Opcodes.DUP
                    && isVar(r.get(6), Opcodes.ALOAD, 0)
                    && isMethod(r.get(7), Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MC_UNIT_SUP)
                    && isVar(r.get(8), Opcodes.ALOAD, 1)
                    && isMethod(r.get(9), Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", SC_UNIT_OBJ)
                    && isMethod(r.get(10), Opcodes.INVOKESPECIAL, SER, "<init>", SER_INIT_DESC)
                    && r.get(11).getOpcode() == Opcodes.ARETURN;
            if (!unpatched) {
                throw new IllegalStateException("unexpected bytecode in " + c.name + ".simpleSerializer (len=" + r.size() + ")");
            }
            ((VarInsnNode) r.get(6)).var = 1;
            ((MethodInsnNode) r.get(7)).desc = MC_UNIT_OBJ;
            return true;
        }
        throw new IllegalStateException("missing simpleSerializer in " + c.name);
    }

    static boolean patchIE(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (!m.name.equals("lambda$special$0") || !m.desc.equals(SUP_SER_DESC)) continue;
            List<AbstractInsnNode> r = realInsns(m.instructions);
            if (isPatchedSupplierFactory(r)) return false;
            boolean unpatched = r.size() == 10
                    && isType(r.get(0), Opcodes.NEW, SER)
                    && r.get(1).getOpcode() == Opcodes.DUP
                    && isVar(r.get(2), Opcodes.ALOAD, 0)
                    && isMethod(r.get(3), Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MC_UNIT_SUP)
                    && isVar(r.get(4), Opcodes.ALOAD, 0)
                    && isMethod(r.get(5), Opcodes.INVOKEINTERFACE, SUPPLIER, "get", "()Ljava/lang/Object;")
                    && isType(r.get(6), Opcodes.CHECKCAST, RECIPE)
                    && isMethod(r.get(7), Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", SC_UNIT_OBJ)
                    && isMethod(r.get(8), Opcodes.INVOKESPECIAL, SER, "<init>", SER_INIT_DESC)
                    && r.get(9).getOpcode() == Opcodes.ARETURN;
            if (!unpatched) {
                throw new IllegalStateException("unexpected bytecode in " + c.name + ".lambda$special$0 (len=" + r.size() + ")");
            }
            emitSingletonSupplierFactory(m);
            return true;
        }
        throw new IllegalStateException("missing lambda$special$0 in " + c.name);
    }

    static boolean matchAaUnpatchedBlock(List<AbstractInsnNode> r, int off, String recipeCls, String fieldName) {
        return isType(r.get(off), Opcodes.NEW, SER)
                && r.get(off + 1).getOpcode() == Opcodes.DUP
                && r.get(off + 2) instanceof InvokeDynamicInsnNode
                && isMethod(r.get(off + 3), Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MC_UNIT_SUP)
                && isType(r.get(off + 4), Opcodes.NEW, recipeCls)
                && r.get(off + 5).getOpcode() == Opcodes.DUP
                && isMethod(r.get(off + 6), Opcodes.INVOKESPECIAL, recipeCls, "<init>", "()V")
                && isMethod(r.get(off + 7), Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", SC_UNIT_OBJ)
                && isMethod(r.get(off + 8), Opcodes.INVOKESPECIAL, SER, "<init>", SER_INIT_DESC)
                && isField(r.get(off + 9), Opcodes.PUTSTATIC, AA_CLS, fieldName, "L" + SER + ";");
    }

    static boolean matchAaPatchedBlock(List<AbstractInsnNode> r, int off, String recipeCls, String fieldName, int slot) {
        return isType(r.get(off), Opcodes.NEW, recipeCls)
                && r.get(off + 1).getOpcode() == Opcodes.DUP
                && isMethod(r.get(off + 2), Opcodes.INVOKESPECIAL, recipeCls, "<init>", "()V")
                && isVar(r.get(off + 3), Opcodes.ASTORE, slot)
                && isType(r.get(off + 4), Opcodes.NEW, SER)
                && r.get(off + 5).getOpcode() == Opcodes.DUP
                && isVar(r.get(off + 6), Opcodes.ALOAD, slot)
                && isMethod(r.get(off + 7), Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MC_UNIT_OBJ)
                && isVar(r.get(off + 8), Opcodes.ALOAD, slot)
                && isMethod(r.get(off + 9), Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", SC_UNIT_OBJ)
                && isMethod(r.get(off + 10), Opcodes.INVOKESPECIAL, SER, "<init>", SER_INIT_DESC)
                && isField(r.get(off + 11), Opcodes.PUTSTATIC, AA_CLS, fieldName, "L" + SER + ";");
    }

    static void emitAaBlock(InsnList ins, String recipeCls, String fieldName, int slot) {
        ins.add(new TypeInsnNode(Opcodes.NEW, recipeCls));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, recipeCls, "<init>", "()V", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, slot));
        ins.add(new TypeInsnNode(Opcodes.NEW, SER));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, slot));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAP_CODEC, "unit", MC_UNIT_OBJ, false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, slot));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STREAM_CODEC, "unit", SC_UNIT_OBJ, true));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SER, "<init>", SER_INIT_DESC, false));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, AA_CLS, fieldName, "L" + SER + ";"));
    }

    static boolean patchAntiqueAtlas(ClassNode c) {
        for (MethodNode m : c.methods) {
            if (!m.name.equals("<clinit>") || !m.desc.equals("()V")) continue;
            List<AbstractInsnNode> r = realInsns(m.instructions);
            if (r.size() == 25
                    && matchAaPatchedBlock(r, 0, AA_CLONE, "CLONE", 0)
                    && matchAaPatchedBlock(r, 12, AA_COMBINE, "COMBINE", 1)
                    && r.get(24).getOpcode() == Opcodes.RETURN) {
                return false;
            }
            if (r.size() == 21
                    && matchAaUnpatchedBlock(r, 0, AA_CLONE, "CLONE")
                    && matchAaUnpatchedBlock(r, 10, AA_COMBINE, "COMBINE")
                    && r.get(20).getOpcode() == Opcodes.RETURN) {
                m.instructions.clear();
                m.tryCatchBlocks.clear();
                m.localVariables = null;
                emitAaBlock(m.instructions, AA_CLONE, "CLONE", 0);
                emitAaBlock(m.instructions, AA_COMBINE, "COMBINE", 1);
                m.instructions.add(new InsnNode(Opcodes.RETURN));
                return true;
            }
            throw new IllegalStateException("unexpected bytecode in " + c.name + ".<clinit> (len=" + r.size() + ")");
        }
        throw new IllegalStateException("missing <clinit> in " + c.name);
    }

    static byte[] verifyAndWrite(ClassNode c) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        c.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode checked = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checked, true), 0);
        for (MethodNode mn : checked.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(checked.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        List<String> targets = List.of(HEX_CLS, IE_CLS, AA_CLS);
        TreeMap<String, byte[]> changed = new TreeMap<>();
        int matched = 0;
        try (ZipFile z = new ZipFile(args[0])) {
            for (String cn : targets) {
                ZipEntry en = z.getEntry(cn + ".class");
                if (en == null) continue;
                matched++;
                ClassNode c = new ClassNode();
                new ClassReader(z.getInputStream(en).readAllBytes()).accept(c, ClassReader.EXPAND_FRAMES);
                boolean mod = switch (cn) {
                    case HEX_CLS -> patchHexerei(c);
                    case IE_CLS -> patchIE(c);
                    case AA_CLS -> patchAntiqueAtlas(c);
                    default -> throw new IllegalStateException("unexpected target " + cn);
                };
                if (!mod) continue;
                changed.put(en.getName(), verifyAndWrite(c));
            }
        }
        if (matched == 0) {
            throw new IllegalStateException("no target recipe serializer class found in " + args[0]);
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
        print(f"ERROR: no target unit recipe serializer jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_unit_rec_") as td:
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
