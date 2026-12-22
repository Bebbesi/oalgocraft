#!/usr/bin/env python3
"""p3t fix: Implement value equality (equals/hashCode) on stateless singleton SerializableArgument classes in MC 26.4.

Root cause (v3 client boot run13 on nerv 2026-12-22):
  In MC 26.4, `SerializableArgument.singletonType(A instance)` builds a `SerializableArgument$Type`
  backed by `StreamCodec.unit(instance)`. During `clientbound/minecraft:commands` encoding,
  `StreamCodec$3.encode` enforces `value.equals(expected)` and throws `IllegalStateException` on
  identity mismatch, disconnecting every SP and MP player on login:
    `io.netty.handler.codec.EncoderException: Failed to encode packet 'clientbound/minecraft:commands'`
    `Caused by: java.lang.IllegalStateException: Can't encode '...@6f2418e2', expected '...@72ea66e2'`
  Full pack scan across all 221 unique v3 JARs identified 7 stateless (`0` instance fields)
  `SerializableArgument` implementations registered via `SerializableArgument.singletonType(...)`
  whose command factories construct fresh instances without overriding `equals(Object)`:
    1. `eternalstarlight-26.4.jar`:
       - `cn/leolezury/eternalstarlight/common/command/PostEffectArgument`
    2. `AmbientSounds-Suite-26.4.jar`:
       - `team/creative/creativecore/common/util/argument/StringArrayArgumentType`
    3. `ImmersiveEngineering-Suite-26.4.jar`:
       - `blusunrize/immersiveengineering/common/util/commands/MineralArgument`
    4. `eidolon_repraised-26.4.jar`:
       - `alexthw/eidolon_repraised/capability/KnowledgeCommand$ResearchArgument`
       - `alexthw/eidolon_repraised/capability/KnowledgeCommand$RuneArgument`
       - `alexthw/eidolon_repraised/capability/KnowledgeCommand$SignArgument`
       - `alexthw/eidolon_repraised/capability/ReputationCommand$DeityArgument`

Fix (idempotent, deterministic, OW2 ASM 9.x):
  For each of the 7 stateless `SerializableArgument` target classes, synthesize standard exact-class
  `equals(Object)` (`o != null && o.getClass() == this.getClass()`) and `hashCode()`
  (`this.getClass().hashCode()`). Enforces strict bytecode preconditions (implements
  `SerializableArgument` or `SerializableArgument$ContextFree`, zero instance fields, exit code 2 on
  mismatch), validates patched classes with `CheckClassAdapter` + `BasicVerifier`, strips JAR
  signatures, and preserves all `META-INF/jarjar/*.jar` entries as `ZIP_STORED`.

Usage:
  python -B patch_swarm_p3t_singleton_command_args_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B patch_swarm_p3t_singleton_command_args_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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

HELPER = "PatchSingletonCommandArgs"
TARGETS = (
    "cn/leolezury/eternalstarlight/common/command/PostEffectArgument",
    "team/creative/creativecore/common/util/argument/StringArrayArgumentType",
    "blusunrize/immersiveengineering/common/util/commands/MineralArgument",
    "alexthw/eidolon_repraised/capability/KnowledgeCommand$ResearchArgument",
    "alexthw/eidolon_repraised/capability/KnowledgeCommand$RuneArgument",
    "alexthw/eidolon_repraised/capability/KnowledgeCommand$SignArgument",
    "alexthw/eidolon_repraised/capability/ReputationCommand$DeityArgument",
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

public final class PatchSingletonCommandArgs {
    static final Set<String> TARGETS = new LinkedHashSet<>(List.of(
        "cn/leolezury/eternalstarlight/common/command/PostEffectArgument",
        "team/creative/creativecore/common/util/argument/StringArrayArgumentType",
        "blusunrize/immersiveengineering/common/util/commands/MineralArgument",
        "alexthw/eidolon_repraised/capability/KnowledgeCommand$ResearchArgument",
        "alexthw/eidolon_repraised/capability/KnowledgeCommand$RuneArgument",
        "alexthw/eidolon_repraised/capability/KnowledgeCommand$SignArgument",
        "alexthw/eidolon_repraised/capability/ReputationCommand$DeityArgument"
    ));

    static final String SA_IFACE = "net/minecraft/commands/arguments/SerializableArgument";
    static final String SA_CF_IFACE = "net/minecraft/commands/arguments/SerializableArgument$ContextFree";
    static final String OBJECT = "java/lang/Object";
    static final String EQ_DESC = "(Ljava/lang/Object;)Z";
    static final String HC_DESC = "()I";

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

    static boolean isMethod(AbstractInsnNode n, int op, String owner, String name, String desc) {
        return n instanceof MethodInsnNode m
                && m.getOpcode() == op
                && m.owner.equals(owner)
                && m.name.equals(name)
                && m.desc.equals(desc);
    }

    static boolean isPatchedEquals(MethodNode m) {
        if ((m.access & Opcodes.ACC_PUBLIC) == 0 || (m.access & Opcodes.ACC_STATIC) != 0) return false;
        List<AbstractInsnNode> r = realInsns(m.instructions);
        return r.size() == 13
                && isVar(r.get(0), Opcodes.ALOAD, 1)
                && r.get(1).getOpcode() == Opcodes.IFNONNULL
                && r.get(2).getOpcode() == Opcodes.ICONST_0
                && r.get(3).getOpcode() == Opcodes.IRETURN
                && isVar(r.get(4), Opcodes.ALOAD, 1)
                && isMethod(r.get(5), Opcodes.INVOKEVIRTUAL, OBJECT, "getClass", "()Ljava/lang/Class;")
                && isVar(r.get(6), Opcodes.ALOAD, 0)
                && isMethod(r.get(7), Opcodes.INVOKEVIRTUAL, OBJECT, "getClass", "()Ljava/lang/Class;")
                && r.get(8).getOpcode() == Opcodes.IF_ACMPNE
                && r.get(9).getOpcode() == Opcodes.ICONST_1
                && r.get(10).getOpcode() == Opcodes.IRETURN
                && r.get(11).getOpcode() == Opcodes.ICONST_0
                && r.get(12).getOpcode() == Opcodes.IRETURN;
    }

    static boolean isPatchedHashCode(MethodNode m) {
        if ((m.access & Opcodes.ACC_PUBLIC) == 0 || (m.access & Opcodes.ACC_STATIC) != 0) return false;
        List<AbstractInsnNode> r = realInsns(m.instructions);
        return r.size() == 4
                && isVar(r.get(0), Opcodes.ALOAD, 0)
                && isMethod(r.get(1), Opcodes.INVOKEVIRTUAL, OBJECT, "getClass", "()Ljava/lang/Class;")
                && isMethod(r.get(2), Opcodes.INVOKEVIRTUAL, OBJECT, "hashCode", "()I")
                && r.get(3).getOpcode() == Opcodes.IRETURN;
    }

    static MethodNode buildEquals() {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "equals", EQ_DESC, null, null);
        InsnList ins = m.instructions;
        LabelNode nonNull = new LabelNode();
        LabelNode notEq = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, nonNull));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(nonNull);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBJECT, "getClass", "()Ljava/lang/Class;", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBJECT, "getClass", "()Ljava/lang/Class;", false));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, notEq));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(notEq);
        ins.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 2;
        m.maxLocals = 2;
        return m;
    }

    static MethodNode buildHashCode() {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "hashCode", HC_DESC, null, null);
        InsnList ins = m.instructions;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBJECT, "getClass", "()Ljava/lang/Class;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OBJECT, "hashCode", "()I", false));
        ins.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 1;
        m.maxLocals = 1;
        return m;
    }

    static boolean patchTarget(ClassNode c) {
        boolean implementsSa = c.interfaces != null
                && (c.interfaces.contains(SA_IFACE) || c.interfaces.contains(SA_CF_IFACE));
        if (!implementsSa) {
            throw new IllegalStateException(c.name + " does not directly implement SerializableArgument");
        }
        int instanceFields = 0;
        for (FieldNode f : c.fields) {
            if ((f.access & Opcodes.ACC_STATIC) == 0) instanceFields++;
        }
        if (instanceFields != 0) {
            throw new IllegalStateException(c.name + " has " + instanceFields + " instance field(s); refusing stateless equals");
        }
        MethodNode eq = null;
        MethodNode hc = null;
        for (MethodNode m : c.methods) {
            if (m.name.equals("equals") && m.desc.equals(EQ_DESC)) eq = m;
            if (m.name.equals("hashCode") && m.desc.equals(HC_DESC)) hc = m;
        }
        if (eq != null && hc != null) {
            if (isPatchedEquals(eq) && isPatchedHashCode(hc)) return false;
            throw new IllegalStateException(c.name + " already defines unexpected equals/hashCode");
        }
        if (eq != null || hc != null) {
            throw new IllegalStateException(c.name + " defines only one of equals/hashCode");
        }
        c.methods.add(buildEquals());
        c.methods.add(buildHashCode());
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
        int found = 0;
        try (ZipFile zf = new ZipFile(args[0])) {
            for (String target : TARGETS) {
                String entryName = target + ".class";
                ZipEntry e = zf.getEntry(entryName);
                if (e == null) continue;
                found++;
                byte[] raw = zf.getInputStream(e).readAllBytes();
                ClassNode c = new ClassNode();
                new ClassReader(raw).accept(c, 0);
                if (patchTarget(c)) {
                    changed.put(entryName, emitAndVerify(c));
                }
            }
        }
        if (found == 0) {
            throw new IllegalStateException("no target singleton command argument class found in " + args[0]);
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
        print(f"ERROR: no target singleton command argument jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3t_cmd_args_") as td:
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
