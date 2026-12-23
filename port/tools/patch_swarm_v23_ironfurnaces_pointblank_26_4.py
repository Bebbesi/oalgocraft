#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing two live client QA issues (#2580 / #2591):

  --target ironfurnaces (QoL-Bundle-26.4.jar):
      - `ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase`:
        Moves the closed-state configuration gear icon from floating outside the
        left edge of the furnace window (`getLeftPos() - 13, getTopPos() + 2`)
        to cleanly inside the top-left header (`getLeftPos() + 4, getTopPos() + 4`),
        symmetric with the top-right Augment button (`getLeftPos() + 161, getTopPos() + 4`),
        and updates its click hitbox in `mouseClickedInventoryButtons` from
        `x in [-17, 1], y in [-1, 17]` to `x in [3, 17], y in [3, 17]`.

  --target pointblank (pointblank-neoforge-26.4-2.2.0.jar):
      - `com/vicmatskiv/pointblank/compat/iris/IrisCompat.getInstance()`:
        Downgrades the false `[Render thread/ERROR]` log ("Iris mod version {}
        detected, but compatibility could not be enabled.") to `LOGGER.debug(...)`
        because `IrisCompatImpl` is not shipped in this JAR and the no-op fallback
        is expected.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + CheckClassAdapter + BasicVerifier.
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
    "ironfurnaces": [
        "ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase.class",
    ],
    "pointblank": [
        "com/vicmatskiv/pointblank/compat/iris/IrisCompat.class",
    ],
}

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class V23IronFurnacesPointBlankPatcher implements Opcodes {
    private static final String CLS_IF = "ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase";
    private static final String CLS_PB = "com/vicmatskiv/pointblank/compat/iris/IrisCompat";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V23IronFurnacesPointBlankPatcher <target> <check|apply> <classFile>");
            System.exit(2);
        }
        String target = args[0];
        boolean apply = "apply".equals(args[1]);
        if (!apply && !"check".equals(args[1])) {
            System.err.println("Unknown mode: " + args[1]);
            System.exit(2);
        }
        Path p = Path.of(args[2]);
        if (!Files.isRegularFile(p)) {
            System.err.println("Missing class: " + p);
            System.exit(2);
        }

        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int pending = switch (target) {
            case "ironfurnaces" -> patchIronFurnaces(cn, apply);
            case "pointblank" -> patchPointBlank(cn, apply);
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(2);
                yield 0;
            }
        };

        if (!apply) {
            System.exit(pending > 0 ? 1 : 0);
        }

        if (pending > 0) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClassBytes(out);
            Files.write(p, out);
        }
        System.out.println("ASM_PATCHED_SITES=" + pending);
    }

    private static int patchIronFurnaces(ClassNode cn, boolean apply) {
        if (!CLS_IF.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }
        int pending = 0;

        // 1. addInventoryButtons: getLeftPos() - 13 -> + 4, getTopPos() + 2 -> + 4
        MethodNode addInv = requireMethod(
                cn, "addInventoryButtons", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V");
        boolean blitOrig = false;
        boolean blitPatched = false;
        for (AbstractInsnNode n = addInv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getLeftPos".equals(mi.name) && "()I".equals(mi.desc)) {
                AbstractInsnNode a1 = nextReal(mi);
                AbstractInsnNode a2 = nextReal(a1);
                AbstractInsnNode a3 = nextReal(a2);
                AbstractInsnNode a4 = nextReal(a3);
                AbstractInsnNode a5 = nextReal(a4);
                AbstractInsnNode a6 = nextReal(a5);
                if (a1 instanceof IntInsnNode i1 && i1.getOpcode() == BIPUSH && i1.operand == 13
                        && a2 != null && a2.getOpcode() == ISUB
                        && a4 instanceof MethodInsnNode mTop && "getTopPos".equals(mTop.name)
                        && a5 != null && a5.getOpcode() == ICONST_2
                        && a6 != null && a6.getOpcode() == IADD) {
                    blitOrig = true;
                    if (apply) {
                        addInv.instructions.set(a1, new InsnNode(ICONST_4));
                        addInv.instructions.set(a2, new InsnNode(IADD));
                        addInv.instructions.set(a5, new InsnNode(ICONST_4));
                    }
                    break;
                }
                if (a1 != null && a1.getOpcode() == ICONST_4
                        && a2 != null && a2.getOpcode() == IADD
                        && a4 instanceof MethodInsnNode mTop2 && "getTopPos".equals(mTop2.name)
                        && a5 != null && a5.getOpcode() == ICONST_4
                        && a6 != null && a6.getOpcode() == IADD) {
                    blitPatched = true;
                    break;
                }
            }
        }
        if (!blitOrig && !blitPatched) {
            System.err.println("Could not match gear blit in addInventoryButtons");
            System.exit(2);
        }
        if (blitOrig) {
            pending++;
        }

        // 2. mouseClickedInventoryButtons: [-17.0, 1.0] x [-1.0, 17.0] -> [3.0, 17.0] x [3.0, 17.0]
        MethodNode clickInv = requireMethod(cn, "mouseClickedInventoryButtons", "(IDD)V");
        AbstractInsnNode cMinX = null, cMaxX = null, cMinY = null;
        boolean clickOrig = false;
        boolean clickPatched = false;
        for (AbstractInsnNode n = clickInv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "showInventoryButtons".equals(mi.name)) {
                AbstractInsnNode scan = nextReal(mi);
                // Walk up to 24 insns in the !showInventoryButtons() branch
                int steps = 0;
                while (scan != null && steps < 24) {
                    if (scan instanceof LdcInsnNode ldc && ldc.cst instanceof Double dv) {
                        if (dv == -17.0d && cMinX == null) cMinX = scan;
                        else if (dv == -1.0d && cMinY == null) cMinY = scan;
                        else if (dv == 3.0d && cMinX == null) cMinX = scan;
                        else if (dv == 3.0d && cMinX != null && cMinY == null) cMinY = scan;
                        else if (dv == 17.0d && cMinX != null && cMaxX == null) cMaxX = scan;
                    } else if (scan.getOpcode() == DCONST_1 && cMinX != null && cMaxX == null) {
                        cMaxX = scan;
                    }
                    scan = nextReal(scan);
                    steps++;
                }
                break;
            }
        }
        if (cMinX instanceof LdcInsnNode lx && lx.cst instanceof Double dx && dx == -17.0d
                && cMaxX != null && cMaxX.getOpcode() == DCONST_1
                && cMinY instanceof LdcInsnNode ly && ly.cst instanceof Double dy && dy == -1.0d) {
            clickOrig = true;
            if (apply) {
                clickInv.instructions.set(cMinX, new LdcInsnNode(3.0d));
                clickInv.instructions.set(cMaxX, new LdcInsnNode(17.0d));
                clickInv.instructions.set(cMinY, new LdcInsnNode(3.0d));
            }
        } else if (cMinX instanceof LdcInsnNode lx2 && lx2.cst instanceof Double dx2 && dx2 == 3.0d
                && cMaxX instanceof LdcInsnNode lmx && lmx.cst instanceof Double dmx && dmx == 17.0d
                && cMinY instanceof LdcInsnNode ly2 && ly2.cst instanceof Double dy2 && dy2 == 3.0d) {
            clickPatched = true;
        }
        if (!clickOrig && !clickPatched) {
            System.err.println("Could not match gear click hitbox in mouseClickedInventoryButtons");
            System.exit(2);
        }
        if (clickOrig) {
            pending++;
        }

        return pending;
    }

    private static int patchPointBlank(ClassNode cn, boolean apply) {
        if (!CLS_PB.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }
        MethodNode mn = requireMethod(
                cn, "getInstance", "()Lcom/vicmatskiv/pointblank/compat/iris/IrisCompat;");
        boolean sawMsg = false;
        int unpatched = 0;
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s
                    && s.contains("compatibility could not be enabled")) {
                sawMsg = true;
            } else if (sawMsg && n instanceof MethodInsnNode mi
                    && "org/apache/logging/log4j/Logger".equals(mi.owner)
                    && "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V".equals(mi.desc)) {
                if ("error".equals(mi.name)) {
                    unpatched++;
                    if (apply) {
                        mi.name = "debug";
                    }
                } else if ("debug".equals(mi.name)) {
                    patched++;
                }
                break;
            }
        }
        if (unpatched + patched != 1) {
            System.err.println("Expected 1 IrisCompat logger call, found " + (unpatched + patched));
            System.exit(2);
        }
        return unpatched;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() == -1) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        System.err.println("Missing method: " + cn.name + "#" + name + desc);
        System.exit(2);
        return null;
    }

    private static void verifyClassBytes(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
        ClassNode verifyNode = new ClassNode();
        cr.accept(verifyNode, 0);
        for (MethodNode mn : verifyNode.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyNode.name, mn);
        }
    }
}
"""


def find_asm_jars(asm_dir: str | None = None) -> list[pathlib.Path]:
    required_prefixes = ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")
    if not asm_dir:
        env_cp = os.environ.get("OALGO_ASM_CP", "").strip()
        if env_cp:
            parts = [pathlib.Path(p) for p in env_cp.split(os.pathsep) if p.strip()]
            if all(p.is_file() for p in parts) and len(parts) >= 4:
                return parts

    repo_root = pathlib.Path(__file__).resolve().parents[2]
    search_roots: list[pathlib.Path] = []
    if asm_dir:
        search_roots.append(pathlib.Path(asm_dir))
    else:
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            search_roots.append(
                pathlib.Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"
            )
        search_roots.extend(
            [
                pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
                repo_root.parent / "_build",
            ]
        )

    for root in search_roots:
        if not root.is_dir():
            continue
        by_prefix: dict[str, pathlib.Path] = {}
        for candidate in sorted(root.rglob("asm*.jar")):
            name = candidate.name
            if "-sources" in name or "-javadoc" in name:
                continue
            for pfx in required_prefixes:
                if name.startswith(pfx):
                    by_prefix[pfx] = candidate
        if all(pfx in by_prefix for pfx in required_prefixes):
            return [by_prefix[pfx] for pfx in required_prefixes]

    raise RuntimeError("Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis)")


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
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    for base in (
        repo_root.parent / "_build" / "jdk25" / "bin",
        pathlib.Path(r"C:\oalgocraft\_build\jdk25\bin"),
    ):
        javac = base / ("javac.exe" if os.name == "nt" else "javac")
        java = base / ("java.exe" if os.name == "nt" else "java")
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    raise RuntimeError("Could not locate javac/java on PATH, JAVA_HOME, or _build/jdk25")


def run_asm(target: str, mode: str, work_dir: pathlib.Path, class_path: pathlib.Path, asm_dir: str | None) -> int:
    asm_jars = find_asm_jars(asm_dir)
    javac, java = find_jdk_bin()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work_dir / "V23IronFurnacesPointBlankPatcher.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
    comp = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
    if comp.returncode != 0:
        sys.stderr.write(comp.stdout + comp.stderr)
        return 2
    run_cp = str(work_dir) + os.pathsep + cp
    res = subprocess.run(
        [java, "-cp", run_cp, "V23IronFurnacesPointBlankPatcher", target, mode, str(class_path)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    return res.returncode


def is_sig_entry(name: str) -> bool:
    if not name.startswith("META-INF/"):
        return False
    up = name.upper()
    return up.endswith(".SF") or up.endswith(".RSA") or up.endswith(".DSA") or up.endswith(".EC")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".v23_ifpb_", suffix=".jar", dir=str(jar_path.parent))
    os.close(tmp_fd)
    tmp_path = pathlib.Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if is_sig_entry(info.filename):
                    continue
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
        description="Align Iron Furnaces config gear inside header & downgrade PointBlank IrisCompat error"
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGETS), help="Mod target")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if up-to-date, 1 if pending, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch deterministically in-place")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x jars")
    parser.add_argument("jar", type=pathlib.Path, help="Path to target JAR")
    args = parser.parse_args(argv)

    jar_path: pathlib.Path = args.jar
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    target_entry = TARGETS[args.target][0]
    with zipfile.ZipFile(jar_path, "r") as zf:
        if target_entry not in zf.namelist():
            print(f"ERROR: {jar_path.name} missing {target_entry} for target {args.target}", file=sys.stderr)
            return 2
        orig = zf.read(target_entry)

    with tempfile.TemporaryDirectory(prefix=f"v23_ifpb_{args.target}_") as td:
        work_dir = pathlib.Path(td)
        cls_path = work_dir / pathlib.Path(target_entry).name
        cls_path.write_bytes(orig)

        rc_check = run_asm(args.target, "check", work_dir, cls_path, args.asm_dir)
        if rc_check not in (0, 1):
            return 2
        pending = rc_check == 1

        if args.check:
            print(f"{jar_path.name} [{args.target}]: {'pending' if pending else 'up-to-date'}")
            return 1 if pending else 0

        if not pending:
            print(f"{jar_path.name} [{args.target}]: already up-to-date")
            return 0

        rc_apply = run_asm(args.target, "apply", work_dir, cls_path, args.asm_dir)
        if rc_apply != 0:
            return 2

        updated = cls_path.read_bytes()
        rewrite_jar_deterministic(jar_path, {target_entry: updated})
        print(f"{jar_path.name} [{args.target}]: patched {target_entry}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
