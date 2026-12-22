r"""Swarm Phase 3s Point Blank scope, reticle and glow fix (MC 26.4).

Deterministic, idempotent --apply / --check OW2 ASM 9.x patcher for `pointblank-neoforge-26.4-2.2.0.jar`.

- **Symptom:** aiming the ST AR-15 (`star15`, default optic `eaglescope`) shows neither the scope, nor its reticle, nor
  the gun. Every other scope does the same, and red dot / holographic sights have no reticle. Glowing parts and muzzle
  flashes use the same pipelines.
- **Root causes**, all in the pipelines Point Blank builds itself (`PointBlankRenderPipelines`,
  `DefaultRenderTypeProvider`):
  1. MC 26.4 has a reverse-Z depth buffer (`DepthStencilState.DEFAULT` is `GREATER_THAN_OR_EQUAL`, and
     `GameRenderer.render3dHud` clears the hand depth to 0.0, the far plane). They still compare with
     `LESS_THAN_OR_EQUAL`, so every fragment is rejected.
  2. In MC 26.4 a pipeline without a `ColorTargetState` writes no colour. Four of them never set one, among them
     `entity_cutout_stencil`, which draws the gun and its attachments while a see-through scope is aimed.
  3. The scope tube is cut open with a stencil mask, but the main target has no stencil on 26.4 (`oalgocraft-core`
     `ConfigureMainRenderTargetEventMixin`), so the tube would block the view.
- **Fix:**
  1. Compare depth with `GREATER_THAN_OR_EQUAL`. `StencilState` also names `LESS_THAN_OR_EQUAL`, but as a stencil
     function: it is left alone.
  2. Add `ColorTargetState.DEFAULT` to every pipeline that sets no colour target.
  3. `SEE_THROUGH_MASK_PASS_1` writes depth. It draws the lens before the gun and without colour, so the tube behind
     the lens is hidden and the world stays visible through it. Undo this part if the stencil comes back: the second
     mask pass is drawn behind the lens and would then fail its depth test.

Other jar entries keep their bytes, order, dates and compression method.

Usage:
    python port/tools/patch_swarm_p3s_pointblank_reverse_z_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p3s_pointblank_reverse_z_26_4.py --check <mods_dir> [--asm-dir <path>]
Exit codes: 0 ok / patched, 1 pending (--check) or failure, 2 usage / tooling error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

POINTBLANK_JAR = "pointblank-neoforge-26.4-2.2.0.jar"
RENDER = "com/vicmatskiv/pointblank/client/render/"
CLASSES = (RENDER + "PointBlankRenderPipelines.class", RENDER + "DefaultRenderTypeProvider.class")

JAVA_PATCHER_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

/** Patches the class files given as arguments in place, and prints what was wrong with each. */
public final class PointBlankPipelinesPatcher {
    private static final String COMPARE_OP = "com/mojang/renderpearl/api/pipeline/CompareOp";
    private static final String COLOR_TARGET = "com/mojang/renderpearl/api/pipeline/ColorTargetState";
    private static final String PIPELINE = "com/mojang/blaze3d/pipeline/RenderPipeline";
    private static final String BUILDER = PIPELINE + "$Builder";
    private static final String MASK_CLASS = "PointBlankRenderPipelines.class";

    public static void main(String[] args) throws Exception {
        for (String arg : args) {
            Path file = Path.of(arg);
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(file)).accept(cn, 0);
            int depth = 0;
            int color = 0;
            int mask = 0;
            boolean maskSeen = false;
            for (MethodNode mn : cn.methods) {
                MethodInsnNode builder = null;
                boolean hasColor = false;
                for (AbstractInsnNode n : mn.instructions.toArray()) {
                    if (n instanceof FieldInsnNode f && f.owner.equals(COMPARE_OP) && f.name.equals("LESS_THAN_OR_EQUAL")) {
                        f.name = "GREATER_THAN_OR_EQUAL";
                        depth++;
                    }
                    // StencilState.MASK_PASS_1.toDepthStencilState(<CompareOp>, false)
                    if (n instanceof FieldInsnNode f && f.name.equals("MASK_PASS_1")) {
                        AbstractInsnNode writeDepth = f.getNext().getNext();
                        int op = writeDepth.getOpcode();
                        if (maskSeen || op != Opcodes.ICONST_0 && op != Opcodes.ICONST_1) {
                            throw new IllegalStateException("Unexpected MASK_PASS_1 use in " + cn.name + "." + mn.name);
                        }
                        maskSeen = true;
                        if (op == Opcodes.ICONST_0) {
                            mn.instructions.set(writeDepth, new InsnNode(Opcodes.ICONST_1));
                            mask++;
                        }
                    }
                    if (!(n instanceof MethodInsnNode call)) {
                        continue;
                    }
                    if (call.owner.equals(PIPELINE) && call.name.equals("builder")) {
                        builder = call;
                        hasColor = false;
                    } else if (call.owner.equals(BUILDER) && call.name.startsWith("withColorTargetState")) {
                        hasColor = true;
                    } else if (call.owner.equals(BUILDER) && call.name.equals("build")) {
                        if (builder == null) {
                            throw new IllegalStateException("build() without builder() in " + cn.name + "." + mn.name);
                        }
                        if (!hasColor) {
                            InsnList set = new InsnList();
                            set.add(new FieldInsnNode(Opcodes.GETSTATIC, COLOR_TARGET, "DEFAULT", "L" + COLOR_TARGET + ";"));
                            set.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BUILDER, "withColorTargetState",
                                    "(L" + COLOR_TARGET + ";)L" + BUILDER + ";", false));
                            mn.instructions.insert(builder, set);
                            color++;
                        }
                        builder = null;
                    }
                }
            }
            if (file.endsWith(MASK_CLASS) && !maskSeen) {
                throw new IllegalStateException("MASK_PASS_1 not found in " + cn.name);
            }
            System.out.println(file.getFileName() + ": " + depth + " old depth compares, " + color
                    + " pipelines without colour, " + mask + " masks without depth");
            if (depth + color + mask > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                new ClassReader(cw.toByteArray()).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
                Files.write(file, cw.toByteArray());
            }
        }
    }
}
"""


def find_java() -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    roots = [Path(os.environ[k]) for k in ("JAVA_HOME",) if os.environ.get(k)]
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "OalgoCraft" / "_client" / "runtime" / "java-25")
    if os.environ.get("ProgramFiles"):
        roots += sorted((Path(os.environ["ProgramFiles"]) / "Eclipse Adoptium").glob("jdk-25*"), reverse=True)
    for root in roots:
        if (root / "bin" / exe).is_file():
            return str(root / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise FileNotFoundError("no JDK found: set JAVA_HOME")
    return found


def find_asm(asm_dir: Path | None) -> list[str]:
    roots = [asm_dir] if asm_dir else []
    roots += [Path(os.environ[k]) for k in ("OALGO_ASM_DIR", "ASM_DIR") if os.environ.get(k)]
    roots.append(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    jars = []
    for name in ("asm", "asm-tree", "asm-util", "asm-analysis"):
        found = [p for root in roots for p in root.rglob(f"{name}-9*.jar") if "sources" not in p.name]
        if not found:
            raise FileNotFoundError(f"no {name} 9.x jar under {', '.join(map(str, roots))}")
        jars.append(str(max(found, key=lambda p: [int(x) for x in p.stem.rsplit("-", 1)[1].split(".")])))
    return jars


def patched_classes(jar: Path, java: str, asm: list[str]) -> dict[str, bytes]:
    """Run the patcher on the jar's two classes; return those that changed (none: the jar is patched)."""
    with zipfile.ZipFile(jar) as zf:
        before = {name: zf.read(name) for name in CLASSES}
    with tempfile.TemporaryDirectory(prefix="oalgo_p3s_pb_") as td:
        source = Path(td) / "PointBlankPipelinesPatcher.java"
        source.write_text(JAVA_PATCHER_SOURCE.lstrip("\n"), encoding="utf-8", newline="\n")
        files = {name: Path(td) / name.rsplit("/", 1)[1] for name in CLASSES}
        for name, path in files.items():
            path.write_bytes(before[name])
        subprocess.run([java, "-cp", os.pathsep.join(asm), str(source), *map(str, files.values())], check=True)
        return {name: path.read_bytes() for name, path in files.items() if path.read_bytes() != before[name]}


def rewrite(jar: Path, new: dict[str, bytes]) -> None:
    """Write a new jar and swap it in, so a hard link to the old one keeps its content."""
    tmp = jar.with_name(jar.name + ".tmp")
    try:
        with zipfile.ZipFile(jar) as src, zipfile.ZipFile(tmp, "w") as dst:
            for info in src.infolist():
                data = src.read(info)
                dst.writestr(info, new.get(info.filename, data))
        os.replace(tmp, jar)
    finally:
        tmp.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply or check the MC 26.4 Point Blank scope and reticle fix.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Patch the jar.")
    mode.add_argument("--check", action="store_true", help="Exit 1 if the jar is not patched.")
    parser.add_argument("mods_dir", type=Path, help=f"Directory containing {POINTBLANK_JAR}.")
    parser.add_argument("--asm-dir", type=Path, help="Directory containing the OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jar = args.mods_dir / POINTBLANK_JAR
    if not jar.is_file():
        print(f"ERROR: missing {jar}", file=sys.stderr)
        return 1
    try:
        java, asm = find_java(), find_asm(args.asm_dir)
    except FileNotFoundError as exc:
        print(f"TOOLING_ERROR: {exc}", file=sys.stderr)
        return 2

    new = patched_classes(jar, java, asm)
    if args.check:
        print("CHECK_RESULT=" + ("PENDING" if new else "PATCHED"))
        return 1 if new else 0
    if new:
        rewrite(jar, new)
        if patched_classes(jar, java, asm):
            print("ERROR: the patched jar fails its own check", file=sys.stderr)
            return 1
    print("APPLY_RESULT=" + ("OK" if new else "ALREADY_PATCHED"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
