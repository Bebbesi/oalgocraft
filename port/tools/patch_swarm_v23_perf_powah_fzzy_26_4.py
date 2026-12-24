#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x patcher for two measured JFR hotspots (#2802 / #2809):

1. Powah-26.4.0-alpha.jar
   - owmii/powah/lib/block/PowahBaseEnergyStorageBlockEntity:
     * Adds `private static final Direction[] OALGO$DIRS = Direction.values();`
       and replaces all 3 `Direction.values()` array-cloning calls (constructor,
       `extractFromSides`, capability adapter lookup) with `GETSTATIC OALGO$DIRS`.
     * Adds an immediate `if (this.getEnergy().getStored() <= 0L) return 0L;`
       short-circuit at entry of `extractFromSides(Level)` so empty Powah energy
       blocks skip the 6-side loop entirely.

2. Fzzy-Effects-Suite-26.4.jar
   - einstein/subtle_effects/mixin/client/particle/QuadParticleGroupMixin:
     * In `enhancedFrustumCull(boolean, Frustum, Camera, float, SingleQuadParticle)`:
       When vanilla `Frustum.pointInFrustum` already returned `false`, skips the
       expensive 6-plane `Frustum.isVisible(AABB)` re-test for small standard
       particles (`dx <= 0.3 && dy <= 0.3 && dz <= 0.3`), preserving full AABB
       edge-culling for large particles (`> 0.3` blocks).

Uses OW2 ASM 9.x ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (never COMPUTE_FRAMES).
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

POWAH_OWNER = "owmii/powah/lib/block/PowahBaseEnergyStorageBlockEntity"
POWAH_CLASS = POWAH_OWNER + ".class"
FZZY_OWNER = "einstein/subtle_effects/mixin/client/particle/QuadParticleGroupMixin"
FZZY_CLASS = FZZY_OWNER + ".class"

POWAH_DEFAULT = r"C:\oalgocraft\_build\missing-mods-staged\Powah-26.4.0-alpha.jar"
FZZY_DEFAULT = r"C:\oalgocraft\_build\merged-suites-v2\Fzzy-Effects-Suite-26.4.jar"

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchPowahFzzy {
    private static final String POWAH_OWNER = "owmii/powah/lib/block/PowahBaseEnergyStorageBlockEntity";
    private static final String POWAH_CLASS = POWAH_OWNER + ".class";
    private static final String POWAH_DIRS_FIELD = "OALGO$DIRS";
    private static final String FZZY_OWNER = "einstein/subtle_effects/mixin/client/particle/QuadParticleGroupMixin";
    private static final String FZZY_CLASS = FZZY_OWNER + ".class";
    private static final String FZZY_MARKER_FIELD = "OALGO$SMALL_PARTICLE_FASTPATH";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchPowahFzzy <check|apply> <powah|fzzy> <jarPath>");
            System.exit(2);
        }
        String mode = args[0];
        String target = args[1];
        Path jarPath = Path.of(args[2]);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("JAR not found: " + jarPath);
            System.exit(2);
        }
        String targetEntry = "powah".equals(target) ? POWAH_CLASS : "fzzy".equals(target) ? FZZY_CLASS : null;
        if (targetEntry == null) {
            System.err.println("Unknown target: " + target);
            System.exit(2);
        }

        byte[] origBytes = null;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(targetEntry);
            if (ze == null) {
                System.err.println("Target entry missing in JAR: " + targetEntry);
                System.exit(2);
            }
            try (InputStream in = zf.getInputStream(ze)) {
                origBytes = in.readAllBytes();
            }
        }

        boolean alreadyPatched = "powah".equals(target)
                ? isPowahPatched(origBytes)
                : isFzzyPatched(origBytes);

        if ("check".equals(mode)) {
            System.out.println(target.toUpperCase(Locale.ROOT) + "_CHECK=" + (alreadyPatched ? "UP_TO_DATE" : "NEEDS_PATCH"));
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (alreadyPatched) {
            System.out.println(target.toUpperCase(Locale.ROOT) + "_APPLY=ALREADY_UP_TO_DATE");
            System.exit(0);
        }

        byte[] patchedBytes = "powah".equals(target)
                ? patchPowah(origBytes)
                : patchFzzy(origBytes);

        // Atomic deterministic JAR rewrite preserving all other entries verbatim.
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".oalgo_tmp");
        try (ZipFile zf = new ZipFile(jarPath.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                ZipEntry outE = new ZipEntry(e.getName());
                outE.setTime(e.getTime());
                if (e.getName().equals(targetEntry)) {
                    zos.putNextEntry(outE);
                    zos.write(patchedBytes);
                    zos.closeEntry();
                } else {
                    if (e.getMethod() == ZipEntry.STORED) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(e.getSize());
                        outE.setCompressedSize(e.getCompressedSize());
                        outE.setCrc(e.getCrc());
                    }
                    zos.putNextEntry(outE);
                    try (InputStream in = zf.getInputStream(e)) {
                        in.transferTo(zos);
                    }
                    zos.closeEntry();
                }
            }
        }
        Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        System.out.println(target.toUpperCase(Locale.ROOT) + "_APPLY=PATCHED");
    }

    private static boolean isPowahPatched(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        boolean hasField = false;
        for (FieldNode f : cn.fields) {
            if (POWAH_DIRS_FIELD.equals(f.name)) {
                hasField = true;
                break;
            }
        }
        if (!hasField) {
            return false;
        }
        // Verify extractFromSides has the valid F_APPEND([LONG]) frame before GETSTATIC OALGO$DIRS
        for (MethodNode m : cn.methods) {
            if ("extractFromSides".equals(m.name) && "(Lnet/minecraft/world/level/Level;)J".equals(m.desc)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.GETSTATIC && insn instanceof FieldInsnNode fi
                            && POWAH_OWNER.equals(fi.owner) && POWAH_DIRS_FIELD.equals(fi.name)) {
                        AbstractInsnNode prev = fi.getPrevious();
                        while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode)) {
                            prev = prev.getPrevious();
                        }
                        if (prev instanceof FrameNode fn
                                && fn.type == Opcodes.F_APPEND
                                && fn.local != null
                                && fn.local.size() == 1
                                && Opcodes.LONG.equals(fn.local.get(0))) {
                            return true;
                        }
                        return false;
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchPowah(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean hasField = false;
        for (FieldNode f : cn.fields) {
            if (POWAH_DIRS_FIELD.equals(f.name)) {
                hasField = true;
                break;
            }
        }

        if (!hasField) {
            // 1. Add private static final Direction[] OALGO$DIRS
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                    POWAH_DIRS_FIELD,
                    "[Lnet/minecraft/core/Direction;",
                    null,
                    null));

            // 2. Initialize OALGO$DIRS in <clinit>
            MethodNode clinit = null;
            for (MethodNode m : cn.methods) {
                if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                    clinit = m;
                    break;
                }
            }
            if (clinit == null) {
                clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
                clinit.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "values", "()[Lnet/minecraft/core/Direction;", false));
                clinit.instructions.add(new FieldInsnNode(
                        Opcodes.PUTSTATIC, POWAH_OWNER, POWAH_DIRS_FIELD, "[Lnet/minecraft/core/Direction;"));
                clinit.instructions.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(clinit);
            } else {
                InsnList init = new InsnList();
                init.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "net/minecraft/core/Direction", "values", "()[Lnet/minecraft/core/Direction;", false));
                init.add(new FieldInsnNode(
                        Opcodes.PUTSTATIC, POWAH_OWNER, POWAH_DIRS_FIELD, "[Lnet/minecraft/core/Direction;"));
                clinit.instructions.insert(init);
            }
        }

        // 3. Replace all Direction.values() calls with GETSTATIC OALGO$DIRS (except in <clinit>)
        int replacedCalls = 0;
        boolean patchedExtract = false;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name)) {
                continue;
            }
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode mi) {
                    if ("net/minecraft/core/Direction".equals(mi.owner)
                            && "values".equals(mi.name)
                            && "()[Lnet/minecraft/core/Direction;".equals(mi.desc)) {
                        m.instructions.set(mi, new FieldInsnNode(
                                Opcodes.GETSTATIC, POWAH_OWNER, POWAH_DIRS_FIELD, "[Lnet/minecraft/core/Direction;"));
                        replacedCalls++;
                    }
                }
                insn = next;
            }

            // 4. Add or repair early-out `if (this.getEnergy().getStored() <= 0L) return 0L;` in extractFromSides
            if ("extractFromSides".equals(m.name) && "(Lnet/minecraft/world/level/Level;)J".equals(m.desc)) {
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.GETSTATIC && insn instanceof FieldInsnNode fi
                            && POWAH_OWNER.equals(fi.owner) && POWAH_DIRS_FIELD.equals(fi.name)) {
                        AbstractInsnNode prev = fi.getPrevious();
                        while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode)) {
                            prev = prev.getPrevious();
                        }
                        if (hasField && prev instanceof FrameNode fn && fn.type == Opcodes.F_SAME) {
                            // Upgrade v1-patched JAR in-place: replace broken F_SAME with F_APPEND([LONG])
                            m.instructions.set(fn, new FrameNode(
                                    Opcodes.F_APPEND, 1, new Object[] { Opcodes.LONG }, 0, null));
                            patchedExtract = true;
                            break;
                        }
                        if (!hasField) {
                            LabelNode continueLoop = new LabelNode();
                            InsnList guard = new InsnList();
                            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            guard.add(new MethodInsnNode(
                                    Opcodes.INVOKEVIRTUAL, POWAH_OWNER, "getEnergy", "()Lowmii/powah/lib/logistics/energy/Energy;", false));
                            guard.add(new MethodInsnNode(
                                    Opcodes.INVOKEVIRTUAL, "owmii/powah/lib/logistics/energy/Energy", "getStored", "()J", false));
                            guard.add(new InsnNode(Opcodes.LCONST_0));
                            guard.add(new InsnNode(Opcodes.LCMP));
                            guard.add(new JumpInsnNode(Opcodes.IFGT, continueLoop));
                            guard.add(new InsnNode(Opcodes.LCONST_0));
                            guard.add(new InsnNode(Opcodes.LRETURN));
                            guard.add(continueLoop);
                            guard.add(new FrameNode(
                                    Opcodes.F_APPEND, 1, new Object[] { Opcodes.LONG }, 0, null));
                            m.instructions.insertBefore(fi, guard);
                            patchedExtract = true;
                            break;
                        }
                    }
                }
            }
        }
        if ((!hasField && replacedCalls < 1) || !patchedExtract) {
            throw new IllegalStateException("Unexpected Powah bytecode shape: hasField=" + hasField
                    + " replacedCalls=" + replacedCalls + " patchedExtract=" + patchedExtract);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isFzzyPatched(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.SKIP_CODE);
        for (FieldNode f : cn.fields) {
            if (FZZY_MARKER_FIELD.equals(f.name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchFzzy(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                FZZY_MARKER_FIELD,
                "Z",
                null,
                Boolean.TRUE));

        boolean patched = false;
        for (MethodNode m : cn.methods) {
            if ("enhancedFrustumCull".equals(m.name)
                    && "(ZLnet/minecraft/client/renderer/culling/Frustum;Lnet/minecraft/client/Camera;FLnet/minecraft/client/particle/SingleQuadParticle;)Z".equals(m.desc)) {
                // Find `INVOKEVIRTUAL Frustum.isVisible(AABB)Z`
                MethodInsnNode targetCall = null;
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode mi
                            && "net/minecraft/client/renderer/culling/Frustum".equals(mi.owner)
                            && "isVisible".equals(mi.name)
                            && "(Lnet/minecraft/world/phys/AABB;)Z".equals(mi.desc)) {
                        targetCall = mi;
                        break;
                    }
                }
                if (targetCall == null) {
                    throw new IllegalStateException("Frustum.isVisible(AABB)Z not found in enhancedFrustumCull");
                }
                // Stack right before targetCall: [Frustum, AABB]
                // Store AABB in a new local slot, check if (maxX - minX) <= 0.3 && (maxY - minY) <= 0.3 && (maxZ - minZ) <= 0.3:
                // if all <= 0.3, pop Frustum and return false (0) immediately!
                // Otherwise push AABB back and run original Frustum.isVisible(AABB)Z.
                int bbLocal = m.maxLocals;
                m.maxLocals = bbLocal + 1;

                LabelNode doFullTest = new LabelNode();
                InsnList fastPath = new InsnList();
                fastPath.add(new VarInsnNode(Opcodes.ASTORE, bbLocal)); // stack: [Frustum]

                // if (bb.maxX - bb.minX > 0.3) goto doFullTest
                fastPath.add(new VarInsnNode(Opcodes.ALOAD, bbLocal));
                fastPath.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxX", "D"));
                fastPath.add(new VarInsnNode(Opcodes.ALOAD, bbLocal));
                fastPath.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minX", "D"));
                fastPath.add(new InsnNode(Opcodes.DSUB));
                fastPath.add(new LdcInsnNode(0.3D));
                fastPath.add(new InsnNode(Opcodes.DCMPG));
                fastPath.add(new JumpInsnNode(Opcodes.IFGT, doFullTest));

                // if (bb.maxY - bb.minY > 0.3) goto doFullTest
                fastPath.add(new VarInsnNode(Opcodes.ALOAD, bbLocal));
                fastPath.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxY", "D"));
                fastPath.add(new VarInsnNode(Opcodes.ALOAD, bbLocal));
                fastPath.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minY", "D"));
                fastPath.add(new InsnNode(Opcodes.DSUB));
                fastPath.add(new LdcInsnNode(0.3D));
                fastPath.add(new InsnNode(Opcodes.DCMPG));
                fastPath.add(new JumpInsnNode(Opcodes.IFGT, doFullTest));

                // if (bb.maxZ - bb.minZ > 0.3) goto doFullTest
                fastPath.add(new VarInsnNode(Opcodes.ALOAD, bbLocal));
                fastPath.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxZ", "D"));
                fastPath.add(new VarInsnNode(Opcodes.ALOAD, bbLocal));
                fastPath.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minZ", "D"));
                fastPath.add(new InsnNode(Opcodes.DSUB));
                fastPath.add(new LdcInsnNode(0.3D));
                fastPath.add(new InsnNode(Opcodes.DCMPG));
                fastPath.add(new JumpInsnNode(Opcodes.IFGT, doFullTest));

                // Small particle: pop Frustum and return false (0)
                fastPath.add(new InsnNode(Opcodes.POP));
                fastPath.add(new InsnNode(Opcodes.ICONST_0));
                fastPath.add(new InsnNode(Opcodes.IRETURN));

                // Large particle: explicit F_FULL frame (locals: this, Z, Frustum, Camera, F, SingleQuadParticle, ParticleAccessor, AABB; stack: [Frustum])
                fastPath.add(doFullTest);
                Object[] locals = new Object[] {
                        FZZY_OWNER,
                        Opcodes.INTEGER,
                        "net/minecraft/client/renderer/culling/Frustum",
                        "net/minecraft/client/Camera",
                        Opcodes.FLOAT,
                        "net/minecraft/client/particle/SingleQuadParticle",
                        "einstein/subtle_effects/util/accesssors/ParticleAccessor",
                        "net/minecraft/world/phys/AABB"
                };
                Object[] stack = new Object[] { "net/minecraft/client/renderer/culling/Frustum" };
                fastPath.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, stack.length, stack));
                fastPath.add(new VarInsnNode(Opcodes.ALOAD, bbLocal)); // stack: [Frustum, AABB]

                m.instructions.insertBefore(targetCall, fastPath);
                patched = true;
                break;
            }
        }
        if (!patched) {
            throw new IllegalStateException("enhancedFrustumCull not found in QuadParticleGroupMixin");
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_jdk_bin() -> Path:
    candidates = [
        Path(os.environ.get("JAVA_HOME", "")) / "bin",
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
    ]
    for c in candidates:
        if (c / "javac.exe").is_file() and (c / "java.exe").is_file():
            return c
    raise FileNotFoundError("JDK 25 javac/java not found")


def find_asm_cp() -> str:
    asm_dirs = [
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
    ]
    jars: list[str] = []
    for root in asm_dirs:
        if root.is_dir():
            for name in ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9."):
                for p in sorted(root.rglob(f"{name}*.jar")):
                    if not p.name.endswith(("-sources.jar", "-javadoc.jar")):
                        jars.append(str(p))
                        break
        if len(jars) >= 2:
            break
    if len(jars) < 2:
        raise FileNotFoundError(f"OW2 ASM 9.x jars not found (found: {jars})")
    return os.pathsep.join(jars)


def compile_java_tool(work_dir: Path, jdk_bin: Path, asm_cp: str) -> None:
    src = work_dir / "PatchPowahFzzy.java"
    src.write_text(JAVA_TOOL_SRC, encoding="utf-8")
    res = subprocess.run(
        [str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def run_tool(work_dir: Path, jdk_bin: Path, asm_cp: str, mode: str, target: str, jar: Path) -> subprocess.CompletedProcess:
    cp = str(work_dir) + os.pathsep + asm_cp
    return subprocess.run(
        [str(jdk_bin / "java.exe"), "-cp", cp, "PatchPowahFzzy", mode, target, str(jar)],
        capture_output=True,
        text=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch Powah extractFromSides and Fzzy-Effects particle culling")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check whether target JAR(s) are already patched")
    group.add_argument("--apply", action="store_true", help="Apply patch idempotently to target JAR(s)")
    parser.add_argument("--target", choices=("all", "powah", "fzzy"), default="all")
    parser.add_argument("--powah-jar", default=POWAH_DEFAULT)
    parser.add_argument("--fzzy-jar", default=FZZY_DEFAULT)
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    jdk_bin = find_jdk_bin()
    asm_cp = find_asm_cp()

    targets: list[tuple[str, Path]] = []
    if args.target in ("all", "powah"):
        targets.append(("powah", Path(args.powah_jar)))
    if args.target in ("all", "fzzy"):
        targets.append(("fzzy", Path(args.fzzy_jar)))

    with tempfile.TemporaryDirectory(prefix="oalgo_powah_fzzy_") as td:
        work_dir = Path(td)
        compile_java_tool(work_dir, jdk_bin, asm_cp)
        worst_rc = 0
        for tname, jpath in targets:
            res = run_tool(work_dir, jdk_bin, asm_cp, mode, tname, jpath)
            if res.stdout.strip():
                print(res.stdout.strip())
            if res.stderr.strip():
                print(res.stderr.strip(), file=sys.stderr)
            if res.returncode != 0:
                worst_rc = max(worst_rc, res.returncode)
        return worst_rc


if __name__ == "__main__":
    raise SystemExit(main())
