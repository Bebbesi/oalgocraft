#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for IronFurnaces MC 26.4 GUI
screen background and label override signatures.

Fixes the transparent/missing background GUI in ironfurnaces-neoforge-26.4-4.4.2.jar
where opening any IronFurnaces furnace or Wireless Energy Heater shows only
floating title/"Inventory" labels over the 3D world with no GUI background
texture, slots, flame, progress arrow, energy bar, config buttons, or tooltips.

Root cause:
MC 26.4 changed Screen.extractBackground and AbstractContainerScreen.extractLabels
from multi-argument signatures to 1-argument GuiGraphicsExtractor overrides
(mouseX, mouseY, and partialTicks are now read directly from GuiGraphicsExtractor):
  - Screen.extractBackground(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V
  - AbstractContainerScreen.extractLabels(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V

Both base screen classes in ironfurnaces-neoforge-26.4-4.4.2.jar still declared
stale multi-argument signatures that MC 26.4 never invokes:
  1. ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase (inherited by all 13 furnace screens)
  2. ironfurnaces/gui/BlockWirelessEnergyHeaterScreenBase (inherited by BlockWirelessEnergyHeaterScreen)
     - extractBackground(GuiGraphicsExtractor, int, int, float)
     - extractLabels(GuiGraphicsExtractor, int, int)

Fix (ClassWriter.COMPUTE_MAXS only, zero COMPUTE_FRAMES, preserving all original
StackMapTables verbatim):
Adds branch-free MC 26.4 1-arg override bridge methods on both base screen classes:
  - extractBackground(GuiGraphicsExtractor g) ->
      this.extractBackground(g, g.mouseX(), g.mouseY(), g.partialTicks())
  - extractLabels(GuiGraphicsExtractor g) ->
      this.extractLabels(g, g.mouseX(), g.mouseY())

Whole-JAR invariant check verifies that every class declaring a legacy multi-arg
extractBackground/extractLabels method also defines the MC 26.4 1-arg override.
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

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21IronFurnacesUiPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String GUI_GRAPHICS = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String GUI_GRAPHICS_DESC = "L" + GUI_GRAPHICS + ";";
    static final String ABSTRACT_CONTAINER_SCREEN =
            "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";

    static final String BG_NAME = "extractBackground";
    static final String LEGACY_BG_DESC = "(" + GUI_GRAPHICS_DESC + "IIF)V";
    static final String NEW_BG_DESC = "(" + GUI_GRAPHICS_DESC + ")V";

    static final String LABELS_NAME = "extractLabels";
    static final String LEGACY_LABELS_DESC = "(" + GUI_GRAPHICS_DESC + "II)V";
    static final String NEW_LABELS_DESC = "(" + GUI_GRAPHICS_DESC + ")V";

    static final class ScreenTarget {
        final String relPath;
        final String owner;
        final int labelsAccess;

        ScreenTarget(String relPath, String owner, int labelsAccess) {
            this.relPath = relPath;
            this.owner = owner;
            this.labelsAccess = labelsAccess;
        }
    }

    static final List<ScreenTarget> TARGETS = List.of(
            new ScreenTarget(
                    "ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase.class",
                    "ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase",
                    Opcodes.ACC_PUBLIC
            ),
            new ScreenTarget(
                    "ironfurnaces/gui/BlockWirelessEnergyHeaterScreenBase.class",
                    "ironfurnaces/gui/BlockWirelessEnergyHeaterScreenBase",
                    Opcodes.ACC_PROTECTED
            )
    );

    static final Set<String> TARGET_OWNERS = Set.of(
            "ironfurnaces/gui/furnaces/BlockIronFurnaceScreenBase",
            "ironfurnaces/gui/BlockWirelessEnergyHeaterScreenBase"
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21IronFurnacesUiPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        for (ScreenTarget target : TARGETS) {
            pending += patchScreen(inDir, outDir, target, checkOnly);
        }

        // Whole-JAR invariant check: no unexpected screen class has stale multi-arg
        // extractBackground / extractLabels without a 1-arg MC 26.4 override.
        int unbridged = verifyWholeJarClean(inDir, outDir, checkOnly && pending > 0);
        if (unbridged > 0) {
            System.err.println("PRECOND_FAIL: unbridged legacy screen methods=" + unbridged);
            System.exit(RC_PRECOND_FAIL);
        }

        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path dir, String rel) throws Exception {
        Path p = dir.resolve(rel);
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
        // Never use COMPUTE_FRAMES; COMPUTE_MAXS preserves all original StackMapTables verbatim.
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

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() >= 0) {
                list.add(insn);
            }
        }
        return list;
    }

    private static boolean hasSuperExtractBackgroundCall(MethodNode legacyBg) {
        for (AbstractInsnNode insn = legacyBg.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && mi.owner.equals(ABSTRACT_CONTAINER_SCREEN)
                    && mi.name.equals(BG_NAME)
                    && mi.desc.equals(NEW_BG_DESC)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isExpectedBgBridge(MethodNode mn, String owner) {
        if ((mn.access & (Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT)) != Opcodes.ACC_PUBLIC) {
            return false;
        }
        List<AbstractInsnNode> insns = realInsns(mn);
        if (insns.size() != 10) return false;
        return isVar(insns.get(0), Opcodes.ALOAD, 0)
                && isVar(insns.get(1), Opcodes.ALOAD, 1)
                && isVar(insns.get(2), Opcodes.ALOAD, 1)
                && isMethod(insns.get(3), Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "mouseX", "()I")
                && isVar(insns.get(4), Opcodes.ALOAD, 1)
                && isMethod(insns.get(5), Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "mouseY", "()I")
                && isVar(insns.get(6), Opcodes.ALOAD, 1)
                && isMethod(insns.get(7), Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "partialTicks", "()F")
                && isMethod(insns.get(8), Opcodes.INVOKEVIRTUAL, owner, BG_NAME, LEGACY_BG_DESC)
                && insns.get(9).getOpcode() == Opcodes.RETURN;
    }

    private static boolean isExpectedLabelsBridge(MethodNode mn, String owner, int expectedAccess) {
        if ((mn.access & (Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED | Opcodes.ACC_PRIVATE
                | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT)) != expectedAccess) {
            return false;
        }
        List<AbstractInsnNode> insns = realInsns(mn);
        if (insns.size() != 8) return false;
        return isVar(insns.get(0), Opcodes.ALOAD, 0)
                && isVar(insns.get(1), Opcodes.ALOAD, 1)
                && isVar(insns.get(2), Opcodes.ALOAD, 1)
                && isMethod(insns.get(3), Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "mouseX", "()I")
                && isVar(insns.get(4), Opcodes.ALOAD, 1)
                && isMethod(insns.get(5), Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "mouseY", "()I")
                && isMethod(insns.get(6), Opcodes.INVOKEVIRTUAL, owner, LABELS_NAME, LEGACY_LABELS_DESC)
                && insns.get(7).getOpcode() == Opcodes.RETURN;
    }

    private static boolean isVar(AbstractInsnNode insn, int opcode, int varIdx) {
        return insn instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == varIdx;
    }

    private static boolean isMethod(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        return insn instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && mi.owner.equals(owner)
                && mi.name.equals(name)
                && mi.desc.equals(desc);
    }

    private static MethodNode buildBgBridge(String owner) {
        // Branch-free bridge: requires zero StackMapTable FrameNodes.
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, BG_NAME, NEW_BG_DESC, null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "mouseX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "mouseY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "partialTicks", "()F", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, BG_NAME, LEGACY_BG_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static MethodNode buildLabelsBridge(String owner, int access) {
        // Branch-free bridge: requires zero StackMapTable FrameNodes.
        MethodNode mn = new MethodNode(access, LABELS_NAME, NEW_LABELS_DESC, null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "mouseX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI_GRAPHICS, "mouseY", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, LABELS_NAME, LEGACY_LABELS_DESC, false));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static int patchScreen(Path inDir, Path outDir, ScreenTarget target, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, target.relPath);
        if (!target.owner.equals(cn.name) || !ABSTRACT_CONTAINER_SCREEN.equals(cn.superName)) {
            System.err.println("PRECOND_FAIL: unexpected class header for " + target.relPath
                    + " name=" + cn.name + " super=" + cn.superName);
            System.exit(RC_PRECOND_FAIL);
        }

        MethodNode legacyBg = findMethod(cn, BG_NAME, LEGACY_BG_DESC);
        if (legacyBg == null
                || (legacyBg.access & (Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT)) != 0
                || !hasSuperExtractBackgroundCall(legacyBg)) {
            System.err.println("PRECOND_FAIL: missing or invalid legacy extractBackground in " + target.relPath);
            System.exit(RC_PRECOND_FAIL);
        }

        MethodNode legacyLabels = findMethod(cn, LABELS_NAME, LEGACY_LABELS_DESC);
        if (legacyLabels == null
                || (legacyLabels.access & (Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT)) != 0) {
            System.err.println("PRECOND_FAIL: missing or invalid legacy extractLabels in " + target.relPath);
            System.exit(RC_PRECOND_FAIL);
        }

        boolean needBg = false;
        MethodNode newBg = findMethod(cn, BG_NAME, NEW_BG_DESC);
        if (newBg == null) {
            needBg = true;
        } else if (!isExpectedBgBridge(newBg, target.owner)) {
            System.err.println("PRECOND_FAIL: unexpected existing 1-arg extractBackground in " + target.relPath);
            System.exit(RC_PRECOND_FAIL);
        }

        boolean needLabels = false;
        MethodNode newLabels = findMethod(cn, LABELS_NAME, NEW_LABELS_DESC);
        if (newLabels == null) {
            needLabels = true;
        } else if (!isExpectedLabelsBridge(newLabels, target.owner, target.labelsAccess)) {
            System.err.println("PRECOND_FAIL: unexpected existing 1-arg extractLabels in " + target.relPath);
            System.exit(RC_PRECOND_FAIL);
        }

        if (!needBg && !needLabels) {
            return 0;
        }

        if (!checkOnly) {
            if (needBg) {
                cn.methods.add(buildBgBridge(target.owner));
            }
            if (needLabels) {
                cn.methods.add(buildLabelsBridge(target.owner, target.labelsAccess));
            }
            writeClassPreserveFrames(inDir, outDir, target.relPath, cn);
        }
        return 1;
    }

    private static int verifyWholeJarClean(Path inDir, Path outDir, boolean allowExpectedUnpatched) throws Exception {
        int bad = 0;
        List<Path> allClasses = new ArrayList<>();
        try (var stream = Files.walk(inDir)) {
            stream.filter(p -> Files.isRegularFile(p) && p.toString().endsWith(".class"))
                    .forEach(allClasses::add);
        }
        allClasses.sort(Comparator.comparing(Path::toString));

        for (Path inPath : allClasses) {
            String rel = inDir.relativize(inPath).toString().replace('\\', '/');
            Path effective = outDir.resolve(rel);
            Path toRead = Files.isRegularFile(effective) ? effective : inPath;
            ClassReader cr = new ClassReader(Files.readAllBytes(toRead));
            ClassNode cn = new ClassNode();
            cr.accept(cn, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);

            boolean hasLegacyBg = findMethod(cn, BG_NAME, LEGACY_BG_DESC) != null;
            boolean hasNewBg = findMethod(cn, BG_NAME, NEW_BG_DESC) != null;
            boolean hasLegacyLabels = findMethod(cn, LABELS_NAME, LEGACY_LABELS_DESC) != null;
            boolean hasNewLabels = findMethod(cn, LABELS_NAME, NEW_LABELS_DESC) != null;

            if (hasLegacyBg && !hasNewBg) {
                if (!(allowExpectedUnpatched && TARGET_OWNERS.contains(cn.name))) {
                    System.err.println("UNBRIDGED_BG: " + rel);
                    bad++;
                }
            }
            if (hasLegacyLabels && !hasNewLabels) {
                if (!(allowExpectedUnpatched && TARGET_OWNERS.contains(cn.name))) {
                    System.err.println("UNBRIDGED_LABELS: " + rel);
                    bad++;
                }
            }
        }
        return bad;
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
        candidates.append(pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    else:
        candidates.append(pathlib.Path("/usr/share/java"))

    for base in candidates:
        if not base.exists():
            continue
        asm_jar = None
        tree_jar = None
        for p in sorted(base.rglob("*.jar")):
            n = p.name.lower()
            if n.startswith("asm-9") and "tree" not in n and "util" not in n and "commons" not in n and "analysis" not in n and "sources" not in n and "javadoc" not in n:
                asm_jar = p
            elif n.startswith("asm-tree-9") and "sources" not in n and "javadoc" not in n:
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
    java_src = work_dir / "V21IronFurnacesUiPatcher.java"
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
    ap = argparse.ArgumentParser(
        description="Patch ironfurnaces-neoforge-26.4-4.4.2.jar GUI extractBackground/extractLabels MC 26.4 overrides."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to ironfurnaces-neoforge-26.4-4.4.2.jar")
    ap.add_argument(
        "--check",
        action="store_true",
        help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)",
    )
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

    with tempfile.TemporaryDirectory(prefix="v21_ironfurnaces_ui_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        # Extract ALL .class files for whole-JAR invariant verification
        with zipfile.ZipFile(src_jar, "r") as zf:
            for info in zf.infolist():
                if info.is_dir() or not info.filename.endswith(".class"):
                    continue
                dest = in_dir / info.filename
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(info.filename))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21IronFurnacesUiPatcher", mode, str(in_dir), str(out_dir)],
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
