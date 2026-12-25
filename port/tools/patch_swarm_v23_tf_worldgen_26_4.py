#!/usr/bin/env python3
"""Idempotent, deterministic OW2 ASM 9.x patcher for TwilightForest-Suite-26.4.jar worldgen fixes (#3618).

Fixes:
  1. twilightforest.client.event.FogHandler.colorFog(ViewportEvent$ComputeFogColor):
     - Resets static `spookyPercent = 0.0f` when the player is outside Twilight Forest (prevents
       stale Spooky Forest tint on dimension re-entry).
     - Early-returns unless `event.getCamera().getFogType() == FogType.NONE` (prevents tinting
       underwater, lava, powder-snow, and atmospheric fogs purple-gray in/near Spooky Forest).
  2. twilightforest.block.TFPortalBlock.playersNotified:
     - Replaces static `HashSet<ServerPlayer>` (add/contains only, never removed/cleared) with
       `Collections.newSetFromMap(new WeakHashMap<>())` (`Set<ServerPlayer>`), eliminating strong
       static retention of disconnected `ServerPlayer` / `ServerLevel` instances if
       `portalUnlockedByAdvancement` is ever configured.

Exit codes:
  0: patched (or already patched under --check)
  1: pending changes (under --check) or runtime failure
  2: precondition mismatch (refuses to mutate unexpected bytecode)
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

CLASS_ENTRIES = (
    "twilightforest/client/event/FogHandler.class",
    "twilightforest/block/TFPortalBlock.class",
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;
import java.nio.file.*;
import java.util.*;

public final class PatchTfWorldgen {
    private static final String FOG_OWNER = "twilightforest/client/event/FogHandler";
    private static final String FOG_EVENT = "net/neoforged/neoforge/client/event/ViewportEvent$ComputeFogColor";
    private static final String FOG_DESC = "(L" + FOG_EVENT + ";)V";
    private static final String PORTAL_OWNER = "twilightforest/block/TFPortalBlock";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean patchFogHandler(ClassNode cn) {
        MethodNode mn = findMethod(cn, "colorFog", FOG_DESC);
        // Check idempotency: already calls Camera.getFogType() and resets spookyPercent
        boolean hasFogType = false;
        boolean hasReset = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/Camera")
                    && mi.name.equals("getFogType")) {
                hasFogType = true;
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && fi.owner.equals(FOG_OWNER) && fi.name.equals("spookyPercent")) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev instanceof InsnNode in && in.getOpcode() == Opcodes.FCONST_0) {
                    hasReset = true;
                }
            }
        }
        if (hasFogType && hasReset) return false;
        if (hasFogType != hasReset) {
            throw new IllegalStateException("FogHandler.colorFog partially patched: fogType=" + hasFogType + " reset=" + hasReset);
        }

        // Find the dimension check: GETSTATIC TFDimension.DIMENSION_KEY; IF_ACMPNE exitLabel
        JumpInsnNode dimJump = null;
        int matches = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && fi.owner.equals("twilightforest/init/TFDimension")
                    && fi.name.equals("DIMENSION_KEY")) {
                AbstractInsnNode nxt = nextReal(n.getNext());
                if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPNE) {
                    dimJump = j;
                    matches++;
                }
            }
        }
        if (matches != 1 || dimJump == null) {
            throw new IllegalStateException("FogHandler.colorFog: expected 1 DIMENSION_KEY IF_ACMPNE, got " + matches);
        }

        LabelNode exitLabel = dimJump.label;
        LabelNode resetLabel = new LabelNode();
        // Redirect non-TF branch to resetLabel (clears spookyPercent = 0f, then returns)
        dimJump.label = resetLabel;

        // Right after dimJump (when inside TF), early-return unless fogType == FogType.NONE
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, FOG_EVENT, "getCamera",
                "()Lnet/minecraft/client/Camera;", false));
        guard.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Camera", "getFogType",
                "()Lnet/minecraft/world/level/material/FogType;", false));
        guard.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "net/minecraft/world/level/material/FogType", "NONE",
                "Lnet/minecraft/world/level/material/FogType;"));
        guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, exitLabel));
        mn.instructions.insert(dimJump, guard);

        // Append resetLabel block after the final RETURN (unreachable by fallthrough)
        InsnList tail = new InsnList();
        tail.add(resetLabel);
        tail.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{FOG_EVENT}, 0, new Object[]{}));
        tail.add(new InsnNode(Opcodes.FCONST_0));
        tail.add(new FieldInsnNode(Opcodes.PUTSTATIC, FOG_OWNER, "spookyPercent", "F"));
        tail.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.add(tail);
        return true;
    }

    private static boolean patchPortalBlock(ClassNode cn) {
        FieldNode field = null;
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("playersNotified")) {
                field = fn;
                break;
            }
        }
        if (field == null) {
            throw new IllegalStateException("TFPortalBlock: missing playersNotified field");
        }
        if (field.desc.equals("Ljava/util/Set;")) {
            return false;
        }
        if (!field.desc.equals("Ljava/util/HashSet;")) {
            throw new IllegalStateException("TFPortalBlock: unexpected playersNotified desc " + field.desc);
        }

        // Switch field to Set<ServerPlayer> backed by WeakHashMap
        field.desc = "Ljava/util/Set;";
        if (field.signature != null && field.signature.startsWith("Ljava/util/HashSet<")) {
            field.signature = "Ljava/util/Set<" + field.signature.substring("Ljava/util/HashSet<".length());
        }

        int clinitFixed = 0;
        int containsFixed = 0;
        int addFixed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.owner.equals(PORTAL_OWNER) && fi.name.equals("playersNotified")) {
                    if (!fi.desc.equals("Ljava/util/HashSet;")) {
                        throw new IllegalStateException("TFPortalBlock: unexpected ref desc " + fi.desc + " in " + mn.name);
                    }
                    fi.desc = "Ljava/util/Set;";
                    if (fi.getOpcode() == Opcodes.PUTSTATIC && mn.name.equals("<clinit>")) {
                        // Expect: NEW HashSet; DUP; INVOKESPECIAL HashSet.<init>()V; PUTSTATIC
                        AbstractInsnNode init = fi.getPrevious();
                        AbstractInsnNode dup = init == null ? null : init.getPrevious();
                        AbstractInsnNode nw = dup == null ? null : dup.getPrevious();
                        if (!(nw instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.equals("java/util/HashSet")
                                && dup instanceof InsnNode d && d.getOpcode() == Opcodes.DUP
                                && init instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                                && mi.owner.equals("java/util/HashSet") && mi.name.equals("<init>") && mi.desc.equals("()V"))) {
                            throw new IllegalStateException("TFPortalBlock.<clinit>: unexpected HashSet init sequence");
                        }
                        ti.desc = "java/util/WeakHashMap";
                        mi.owner = "java/util/WeakHashMap";
                        mn.instructions.insertBefore(fi, new MethodInsnNode(
                                Opcodes.INVOKESTATIC, "java/util/Collections", "newSetFromMap",
                                "(Ljava/util/Map;)Ljava/util/Set;", false));
                        clinitFixed++;
                    }
                } else if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals("java/util/HashSet")) {
                    if (mn.name.equals("isPlayerNotifiedOfRequirement") && mi.name.equals("contains")) {
                        mi.setOpcode(Opcodes.INVOKEINTERFACE);
                        mi.owner = "java/util/Set";
                        mi.itf = true;
                        containsFixed++;
                    } else if (mn.name.equals("playerNotifiedOfRequirement") && mi.name.equals("add")) {
                        mi.setOpcode(Opcodes.INVOKEINTERFACE);
                        mi.owner = "java/util/Set";
                        mi.itf = true;
                        addFixed++;
                    }
                }
            }
        }
        if (clinitFixed != 1 || containsFixed != 1 || addFixed != 1) {
            throw new IllegalStateException("TFPortalBlock: unexpected counts clinit=" + clinitFixed + " contains=" + containsFixed + " add=" + addFixed);
        }
        return true;
    }

    private static byte[] verifyAndWrite(byte[] original, String kind) throws Exception {
        ClassReader cr = new ClassReader(original);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        boolean changed = switch (kind) {
            case "fog" -> patchFogHandler(cn);
            case "portal" -> patchPortalBlock(cn);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
        if (!changed) return null;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            analyzer.analyze(vcn.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchTfWorldgen <check|apply> <in_dir> <out_dir>");
            System.exit(2);
        }
        boolean apply = args[0].equals("apply");
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        String[][] specs = new String[][]{
            {"fog", "FogHandler.class"},
            {"portal", "TFPortalBlock.class"},
        };
        int pending = 0;
        for (String[] s : specs) {
            byte[] orig = Files.readAllBytes(inDir.resolve(s[1]));
            byte[] patched = verifyAndWrite(orig, s[0]);
            if (patched != null) {
                pending++;
                if (apply) Files.write(outDir.resolve(s[1]), patched);
                System.out.println("PENDING:" + s[1] + ":" + patched.length);
            } else {
                System.out.println("PATCHED:" + s[1]);
            }
        }
        if (!apply && pending > 0) System.exit(1);
    }
}
"""


def compile_java_patcher(work_dir: Path) -> tuple[str, str]:
    java_exe = str(find_java_tool("java"))
    javac_exe = str(find_java_tool("javac"))
    asm_cp = find_asm_classpath()
    src_file = work_dir / "PatchTfWorldgen.java"
    src_file.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
    cp = os.pathsep.join([asm_cp, str(work_dir)])
    proc = subprocess.run([javac_exe, "-cp", asm_cp, "-d", str(work_dir), str(src_file)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return java_exe, cp


def run_on_jar(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        for ce in CLASS_ENTRIES:
            if ce not in zf.namelist():
                print(f"ERROR: missing class entry {ce} in {jar_path}", file=sys.stderr)
                return 2
        with tempfile.TemporaryDirectory(prefix="tf_wg_") as td:
            work_dir = Path(td)
            in_dir = work_dir / "in"
            out_dir = work_dir / "out"
            in_dir.mkdir()
            out_dir.mkdir()
            for ce in CLASS_ENTRIES:
                (in_dir / Path(ce).name).write_bytes(zf.read(ce))

            java_exe, cp = compile_java_patcher(work_dir)
            mode = "apply" if apply else "check"
            proc = subprocess.run([java_exe, "-cp", cp, "PatchTfWorldgen", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
            if proc.returncode == 2 or (proc.returncode != 0 and not (not apply and proc.returncode == 1)):
                print(f"ASM_ERROR (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
                return 2

            class_repls: dict[str, bytes] = {}
            class_pending = 0
            for line in proc.stdout.splitlines():
                if line.startswith("PENDING:"):
                    class_pending += 1
                    fname = line.split(":")[1]
                    if apply:
                        for ce in CLASS_ENTRIES:
                            if ce.endswith("/" + fname):
                                class_repls[ce] = (out_dir / fname).read_bytes()

    if not apply:
        if class_pending == 0:
            print(f"CHECK_OK (already patched): {jar_path.name}")
            return 0
        print(f"CHECK_PENDING: classes={class_pending}")
        return 1

    if not class_repls:
        print(f"NOOP (already patched): {jar_path.name}")
        return 0

    rewrite_jar_atomic(jar_path, class_repls)
    verify_zip_integrity(jar_path)
    print(f"PATCHED: {jar_path.name} classes={len(class_repls)} sha256={sha256_file(jar_path)}")
    return 0


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="tf_wg_test_") as td:
        tdir = Path(td)
        a = tdir / "copy_a.jar"
        b = tdir / "copy_b.jar"
        neg = tdir / "neg.jar"
        a.write_bytes(jar_path.read_bytes())
        b.write_bytes(jar_path.read_bytes())
        neg.write_bytes(jar_path.read_bytes())

        with zipfile.ZipFile(a, "r") as z:
            jij_before = sorted(n for n in z.namelist() if n.endswith(".jar"))

        rc1 = run_on_jar(a, apply=True)
        if rc1 != 0:
            print(f"SELF_TEST FAIL: apply copy_a rc={rc1}")
            return 1
        sha1 = sha256_file(a)

        rc_chk = run_on_jar(a, apply=False)
        rc2 = run_on_jar(a, apply=True)
        sha2 = sha256_file(a)
        idem = rc_chk == 0 and rc2 == 0 and sha1 == sha2

        rc3 = run_on_jar(b, apply=True)
        sha3 = sha256_file(b)
        det = rc3 == 0 and sha1 == sha3

        zip_ok = True
        bad_jij = 0
        try:
            verify_zip_integrity(a)
        except Exception:
            zip_ok = False
        with zipfile.ZipFile(a, "r") as z:
            jij_after = sorted(n for n in z.namelist() if n.endswith(".jar"))
            if jij_after != jij_before:
                bad_jij += 1
            for jn in jij_after:
                try:
                    with zipfile.ZipFile(io.BytesIO(z.read(jn)), "r") as nz:
                        if nz.testzip() is not None:
                            bad_jij += 1
                except Exception:
                    bad_jij += 1

        # Negative test: corrupt class bytes in neg.jar -> must return rc=2
        rewrite_jar_atomic(neg, {"twilightforest/client/event/FogHandler.class": b"CORRUPT"})
        rc_neg = run_on_jar(neg, apply=True)
        neg_ok = rc_neg == 2

        print(f"IDEM={idem} DET={det} NEG={neg_ok} zip_ok={zip_ok} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and zip_ok and bad_jij == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", type=Path)
    args = ap.parse_args()

    if args.self_test:
        return run_self_test(args.jar)
    return run_on_jar(args.jar, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
