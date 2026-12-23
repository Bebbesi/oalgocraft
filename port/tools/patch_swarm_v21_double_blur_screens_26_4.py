#!/usr/bin/env python3
"""Deterministic ASM patcher fixing MC 26.4 Screen double-blur CTD
(IllegalStateException: Can only blur once per frame) across 5 JARs (7 screens).

In MC 26.4, Screen.extractRenderStateWithTooltipAndSubtitles already calls
extractBackground(extractor) before invoking extractRenderState(extractor).
Calling this.extractBackground(extractor) a second time inside extractRenderState
on a Screen without a non-blur extractBackground override crashes immediately
with IllegalStateException("Can only blur once per frame").

This tool removes the redundant `aload_0; aload_1; invokevirtual extractBackground`
sequence inside extractRenderState(GuiGraphicsExtractor) for:

  --target create            (Create-Suite-26.4.jar, preserves #284/#297/#306/#337/#340/#343):
      - de/mrjulsen/mcdragonlib/client/gui/widgets/base/DLScreen
  --target antiqueatlas      (AntiqueAtlas-Suite-26.4.jar):
      - hunternif/mc/impl/atlas/client/gui/GuiMarkerFinalizer
  --target nourished         (nourished-0.2.7-beta.5.jar):
      - dev/maire/nourished/client/config/ExportConfigScreen
      - dev/maire/nourished/client/config/ExportResultScreen
      - dev/maire/nourished/client/config/ImportConfigScreen
  --target advancednetherite (advancednetherite-neoforge-2.4.5-26.4.jar):
      - com/autovw/advancednetherite/client/screen/ConfigScreen
  --target iris              (iris-neoforge-1.12.5+mc26.4.1.jar):
      - net/irisshaders/iris/gui/FeatureMissingErrorScreen

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS only.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

TARGETS: dict[str, list[str]] = {
    "create": [
        "de/mrjulsen/mcdragonlib/client/gui/widgets/base/DLScreen.class",
    ],
    "antiqueatlas": [
        "hunternif/mc/impl/atlas/client/gui/GuiMarkerFinalizer.class",
    ],
    "nourished": [
        "dev/maire/nourished/client/config/ExportConfigScreen.class",
        "dev/maire/nourished/client/config/ExportResultScreen.class",
        "dev/maire/nourished/client/config/ImportConfigScreen.class",
    ],
    "advancednetherite": [
        "com/autovw/advancednetherite/client/screen/ConfigScreen.class",
    ],
    "iris": [
        "net/irisshaders/iris/gui/FeatureMissingErrorScreen.class",
    ],
}

JAVA_PATCHER = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;

public final class DoubleBlurScreenPatcher implements Opcodes {
    private static final String RENDER_DESC = "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: DoubleBlurScreenPatcher <target> <check|apply> <dir>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path dir = Path.of(args[2]);
        int pending = processTarget(target, dir, apply);
        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }
        System.out.println("ASM_PATCHED_CLASSES=" + pending);
    }

    private static int processTarget(String target, Path dir, boolean apply) throws IOException {
        List<String> classes = switch (target) {
            case "create" -> List.of("de/mrjulsen/mcdragonlib/client/gui/widgets/base/DLScreen");
            case "antiqueatlas" -> List.of("hunternif/mc/impl/atlas/client/gui/GuiMarkerFinalizer");
            case "nourished" -> List.of(
                    "dev/maire/nourished/client/config/ExportConfigScreen",
                    "dev/maire/nourished/client/config/ExportResultScreen",
                    "dev/maire/nourished/client/config/ImportConfigScreen");
            case "advancednetherite" -> List.of("com/autovw/advancednetherite/client/screen/ConfigScreen");
            case "iris" -> List.of("net/irisshaders/iris/gui/FeatureMissingErrorScreen");
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        };
        int changed = 0;
        for (String cls : classes) {
            Path p = dir.resolve(cls + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("Missing class: " + cls);
                System.exit(2);
            }
            ClassReader cr = new ClassReader(Files.readAllBytes(p));
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);
            if (patchScreen(cn)) {
                changed++;
                if (apply) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    Files.write(p, cw.toByteArray());
                }
            }
        }
        return changed;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && p.getOpcode() < 0) {
            p = p.getPrevious();
        }
        return p;
    }

    private static boolean patchScreen(ClassNode cn) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("extractRenderState".equals(mn.name) && RENDER_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("Missing extractRenderState in " + cn.name);
            System.exit(2);
        }
        boolean dirty = false;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && "extractBackground".equals(mi.name)
                    && RENDER_DESC.equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p0 = p1 != null ? prevReal(p1) : null;
                if (p1 instanceof VarInsnNode v1
                        && v1.getOpcode() == ALOAD
                        && v1.var == 1
                        && p0 instanceof VarInsnNode v0
                        && v0.getOpcode() == ALOAD
                        && v0.var == 0) {
                    target.instructions.remove(v0);
                    target.instructions.remove(v1);
                    target.instructions.remove(mi);
                    dirty = true;
                } else {
                    System.err.println("Unexpected stack pattern before extractBackground in " + cn.name);
                    System.exit(2);
                }
            }
            n = next;
        }
        return dirty;
    }
}
"""


def find_asm_jars() -> list[pathlib.Path]:
    env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
    if env_cp:
        parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
        if all(p.is_file() for p in parts) and len(parts) >= 2:
            return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots = [
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        repo_root.parent / "_build",
    ]
    asm_core: pathlib.Path | None = None
    asm_tree: pathlib.Path | None = None
    for root in search_roots:
        if not root.is_dir():
            continue
        candidates = sorted(
            root.rglob("asm-*.jar"),
            key=lambda p: tuple(int(x) for x in p.stem.rsplit("-", 1)[-1].split(".") if x.isdigit()),
            reverse=True,
        )
        for candidate in candidates:
            name = candidate.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-tree-") and asm_tree is None:
                asm_tree = candidate
            elif (
                name.startswith("asm-")
                and not any(
                    name.startswith(p)
                    for p in ("asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
                )
                and asm_core is None
            ):
                asm_core = candidate
        if asm_core and asm_tree:
            return [asm_core, asm_tree]
    raise RuntimeError("Could not locate asm.jar and asm-tree.jar (set OALGO_ASM_CP)")


def find_jdk_bin() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME", "").strip()
    if java_home:
        javac = pathlib.Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac")
        java = pathlib.Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac_path = shutil.which("javac")
    java_path = shutil.which("java")
    if javac_path and java_path:
        return javac_path, java_path
    raise RuntimeError("Could not locate javac/java on PATH or JAVA_HOME")


def run_asm(target: str, mode: str, work_dir: pathlib.Path) -> int:
    asm_jars = find_asm_jars()
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "DoubleBlurScreenPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "DoubleBlurScreenPatcher", target, mode, str(work_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".dblur_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                new_info.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"))
                    else info.compress_type
                )
                new_info.external_attr = info.external_attr
                new_info.create_system = info.create_system
                new_info.comment = info.comment
                new_info.extra = info.extra
                zout.writestr(new_info, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Remove redundant Screen.extractBackground calls inside extractRenderState (MC 26.4 double-blur CTD)"
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Mod target")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply fixes deterministically in-place")
    parser.add_argument("jar", type=pathlib.Path, help="Path to target JAR")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    required_entries = TARGETS[args.target]
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in required_entries:
            if req not in names:
                print(f"ERROR: {jar_path.name} missing {req} for target {args.target}", file=sys.stderr)
                return 2
        extracted = {req: zf.read(req) for req in required_entries}

    with tempfile.TemporaryDirectory(prefix=f"dblur_{args.target}_") as td:
        work_dir = pathlib.Path(td)
        for entry, raw in extracted.items():
            out = work_dir / entry
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw)

        rc_check = run_asm(args.target, "check", work_dir)
        if rc_check not in (0, 1):
            return 2
        pending = rc_check == 1

        if args.check:
            status = "pending" if pending else "up-to-date"
            print(f"{jar_path.name} [{args.target}]: {status}")
            return 1 if pending else 0

        if not pending:
            print(f"{jar_path.name} [{args.target}]: already up-to-date")
            return 0

        rc_apply = run_asm(args.target, "apply", work_dir)
        if rc_apply != 0:
            return 2

        replacements: dict[str, bytes] = {}
        for entry, orig in extracted.items():
            updated = (work_dir / entry).read_bytes()
            if updated != orig:
                replacements[entry] = updated

        rewrite_jar_deterministic(jar_path, replacements)
        print(f"{jar_path.name} [{args.target}]: patched {len(replacements)} class(es)")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
