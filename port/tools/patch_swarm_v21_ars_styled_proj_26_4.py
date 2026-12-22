#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ArsNouveau-Suite-26.4.jar
StyledProjectileModel and StyledSpellRender null ModelProperty / selectedResource guards.

Fixes the client render NPE on timeline-less / command-spawned ars_nouveau:spell_proj:
  java.lang.NullPointerException: Cannot read field "selectedResource" because "modelProperty" is null
    at com.hollingsworth.arsnouveau.client.renderer.entity.StyledProjectileModel.getModelRes(StyledProjectileModel.java:56)
    at com.hollingsworth.arsnouveau.client.renderer.entity.StyledProjectileModel.addAdditionalStateData(StyledProjectileModel.java:25)

All modified classes are written with ClassWriter.COMPUTE_MAXS (never
COMPUTE_FRAMES) plus explicit FrameNodes strictly in newly added helper methods
so every untouched method preserves its original StackMapTable verbatim:

1. com/hollingsworth/arsnouveau/client/renderer/entity/StyledProjectileModel (3 sites):
   Routes ModelProperty.selectedResource field reads in addAdditionalStateData,
   getAnimationResource, and getModelRes through oalgo$safeSelectedModel(ModelProperty),
   returning ModelProperty.NONE when modelProperty or selectedResource is null.
2. com/hollingsworth/arsnouveau/client/renderer/entity/StyledSpellRender (4 sites):
   Routes ModelProperty.selectedResource field reads in getRenderColor (2) and
   addRenderData (2) through oalgo$safeSelectedModel(ModelProperty), returning
   ModelProperty.NONE when modelProperty or selectedResource is null.

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/hollingsworth/arsnouveau/client/renderer/entity/StyledProjectileModel.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/StyledSpellRender.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21ArsStyledProjPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MODEL_PROP_OWNER =
            "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ModelProperty";
    static final String MODEL_OWNER =
            "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ModelProperty$Model";
    static final String MODEL_DESC = "L" + MODEL_OWNER + ";";
    static final String HELPER_NAME = "oalgo$safeSelectedModel";
    static final String HELPER_DESC = "(L" + MODEL_PROP_OWNER + ";)" + MODEL_DESC;

    static final Map<String, Integer> EXPECTED_SITES;
    static {
        Map<String, Integer> m = new LinkedHashMap<>();
        m.put("com/hollingsworth/arsnouveau/client/renderer/entity/StyledProjectileModel.class", 3);
        m.put("com/hollingsworth/arsnouveau/client/renderer/entity/StyledSpellRender.class", 4);
        EXPECTED_SITES = Collections.unmodifiableMap(m);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21ArsStyledProjPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        for (Map.Entry<String, Integer> entry : EXPECTED_SITES.entrySet()) {
            pending += patchSelectedResourceReads(inDir, outDir, entry.getKey(), entry.getValue(), checkOnly);
        }

        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path inDir, String rel) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClassPreserveFrames(Path inDir, Path outDir, String rel, ClassNode cn) throws Exception {
        // Never use COMPUTE_FRAMES; COMPUTE_MAXS preserves all original StackMapTable frames verbatim.
        ClassReader orig = new ClassReader(Files.readAllBytes(inDir.resolve(rel)));
        ClassWriter cw = new ClassWriter(orig, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    private static int patchSelectedResourceReads(
            Path inDir, Path outDir, String rel, int expectedSites, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, rel);
        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;

        List<AbstractMap.SimpleEntry<MethodNode, FieldInsnNode>> rawSites = new ArrayList<>();
        int patchedSites = 0;

        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(HELPER_NAME) && mn.desc.equals(HELPER_DESC)) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETFIELD
                        && fi.owner.equals(MODEL_PROP_OWNER)
                        && fi.name.equals("selectedResource")
                        && fi.desc.equals(MODEL_DESC)) {
                    rawSites.add(new AbstractMap.SimpleEntry<>(mn, fi));
                } else if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && mi.owner.equals(cn.name)
                        && mi.name.equals(HELPER_NAME)
                        && mi.desc.equals(HELPER_DESC)) {
                    patchedSites++;
                }
            }
        }

        if (hasHelper && rawSites.isEmpty() && patchedSites == expectedSites) {
            return 0;
        }
        if (hasHelper || patchedSites > 0 || rawSites.size() != expectedSites) {
            System.err.println("PRECOND_FAIL: " + rel + " selectedResource sites mismatch (hasHelper="
                    + hasHelper + ", raw=" + rawSites.size() + ", patched=" + patchedSites
                    + ", expected=" + expectedSites + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            return 1;
        }

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                HELPER_NAME, HELPER_DESC, null, null);
        InsnList hi = helper.instructions;
        LabelNode fallback = new LabelNode();
        LabelNode done = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, fallback));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_PROP_OWNER, "selectedResource", MODEL_DESC));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, done));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(fallback);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, MODEL_PROP_OWNER, "NONE", MODEL_DESC));
        hi.add(done);
        hi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{MODEL_OWNER}));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        for (AbstractMap.SimpleEntry<MethodNode, FieldInsnNode> site : rawSites) {
            site.getKey().instructions.set(
                    site.getValue(),
                    new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, HELPER_NAME, HELPER_DESC, false)
            );
        }

        writeClassPreserveFrames(inDir, outDir, rel, cn);
        return 1;
    }
}
'''


def find_java_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {name} via JAVA_HOME or PATH")


def find_asm_classpath(explicit_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if explicit_dir:
        candidates.append(pathlib.Path(explicit_dir))
    env_dir = os.environ.get("ASM_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    if os.name == "nt":
        candidates.append(pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    else:
        candidates.append(pathlib.Path("/usr/share/java"))

    for base in candidates:
        if not base.exists():
            continue
        asm_jar = None
        tree_jar = None
        for p in sorted(base.rglob("*.jar")):
            n = p.name.lower()
            if n.startswith("asm-9") and "tree" not in n and "util" not in n and "commons" not in n and "analysis" not in n:
                asm_jar = p
            elif n.startswith("asm-tree-9"):
                tree_jar = p
        if asm_jar and tree_jar:
            return os.pathsep.join([str(asm_jar), str(tree_jar)])
    raise FileNotFoundError("Could not locate OW2 ASM 9.x (asm-9*.jar and asm-tree-9*.jar); pass --asm-dir")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21ArsStyledProjPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Patch ArsNouveau-Suite-26.4.jar StyledProjectileModel & StyledSpellRender.")
    ap.add_argument("jar", type=pathlib.Path, help="Path to ArsNouveau-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_ars_styled_proj_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21ArsStyledProjPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode

        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(f"PATCHED {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
