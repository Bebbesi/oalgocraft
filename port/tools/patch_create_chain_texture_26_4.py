#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Fix missing vanilla chain textures caused by MC 26.4 renaming
`minecraft:textures/block/chain.png` to `minecraft:textures/block/iron_chain.png`.

Root cause (Create-Suite-26.4.jar):
  In Minecraft 26.4, the vanilla chain block/item and its textures were renamed from
  `chain` to `iron_chain` (`assets/minecraft/textures/block/iron_chain.png`).
  Two classes in `Create-Suite-26.4.jar` still initialize static `Identifier`
  constants with `Identifier.withDefaultNamespace("textures/block/chain.png")`,
  which is passed directly to `RenderTypes.chain(...)` (`entityCutout`) and Flywheel
  `SimpleMaterial.Builder.texture(...)`, rendering magenta/black `missingno`
  checkerboards in-world:
  1. `com/simibubi/create/content/kinetics/chainConveyor/ChainConveyorRenderer.<clinit>()V`
     -> `CHAIN_LOCATION` (used by Create Chain Conveyor and all Create: Casing variants).
  2. `com/kipti/bnb/content/kinetics/cogwheel_chain/types/CogwheelChainType.<clinit>()V`
     -> `DEFAULT_CHAIN_TEXTURE_LOCATION` (used by Create: Bits 'n' Bobs Cogwheel Chain
     in both `CogwheelChainBehaviourRenderer` and Flywheel `CogwheelChainBehaviourVisual`).

Bytecode fix:
  - Rewrites `LDC "textures/block/chain.png"` -> `LDC "textures/block/iron_chain.png"`
    strictly at the verified `Identifier.withDefaultNamespace` -> `PUTSTATIC` sites
    in both `<clinit>()V` methods.
  - Uses `ClassReader.accept(cn, 0)` + `ClassWriter(ClassWriter.COMPUTE_MAXS)` ONLY
    (never `COMPUTE_FRAMES` or `EXPAND_FRAMES`), validates every output class with
    `CheckClassAdapter`, unique `(name, desc)` member checks, and
    `Analyzer<>(new BasicVerifier())`.
  - Rewrites JAR atomically while stripping stale signatures (`.SF/.RSA/.DSA/.EC`)
    and preserving `ZIP_STORED` on `META-INF/jarjar/*.jar` and originally stored entries.

Usage:
  python port/tools/patch_create_chain_texture_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_create_chain_texture_26_4.py --apply <jar_or_mods_dir>
Exit codes: 0 patched/up-to-date, 1 unpatched (--check), 2 error/precondition fail.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
TARGETS: tuple[tuple[str, str], ...] = (
    (
        "com/simibubi/create/content/kinetics/chainConveyor/ChainConveyorRenderer",
        "CHAIN_LOCATION",
    ),
    (
        "com/kipti/bnb/content/kinetics/cogwheel_chain/types/CogwheelChainType",
        "DEFAULT_CHAIN_TEXTURE_LOCATION",
    ),
)

JAVA_HELPER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchCreateChainTexture implements Opcodes {
    static final String OLD_TEX = "textures/block/chain.png";
    static final String NEW_TEX = "textures/block/iron_chain.png";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String IDENTIFIER_DESC = "L" + IDENTIFIER + ";";
    static final String WITH_DEFAULT_NS_DESC = "(Ljava/lang/String;)" + IDENTIFIER_DESC;

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: PatchCreateChainTexture <check|apply> <owner> <field> <in.class> [out.class]");
            System.exit(2);
        }
        String mode = args[0];
        String owner = args[1];
        String fieldName = args[2];
        Path inPath = Path.of(args[3]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = readClass(raw);
        String state = inspect(cn, owner, fieldName);

        if ("check".equals(mode)) {
            if ("PATCHED".equals(state)) {
                System.out.println("PATCHED " + owner + "." + fieldName);
                return;
            }
            if ("UNPATCHED".equals(state)) {
                System.out.println("UNPATCHED " + owner + "." + fieldName);
                System.exit(1);
            }
            System.err.println("UNEXPECTED_STATE " + owner + "." + fieldName + ": " + state);
            System.exit(2);
        }

        if ("apply".equals(mode)) {
            if (args.length < 5) {
                System.err.println("Missing out.class path");
                System.exit(2);
            }
            Path outPath = Path.of(args[4]);
            if ("PATCHED".equals(state)) {
                System.out.println("ALREADY_PATCHED " + owner + "." + fieldName);
                return;
            }
            if (!"UNPATCHED".equals(state)) {
                System.err.println("PRECONDITION_FAIL " + owner + "." + fieldName + ": " + state);
                System.exit(2);
            }
            patch(cn, owner, fieldName);
            byte[] out = writeAndVerify(cn);
            String after = inspect(readClass(out), owner, fieldName);
            if (!"PATCHED".equals(after)) {
                throw new IllegalStateException("POSTCONDITION_FAIL " + owner + "." + fieldName + ": " + after);
            }
            Files.write(outPath, out);
            System.out.println("PATCHED " + owner + "." + fieldName);
            return;
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(2);
    }

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) {
            return null;
        }
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        if (cn.fields == null) {
            return false;
        }
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean matchesPutStaticSite(LdcInsnNode ldc, String owner, String fieldName) {
        AbstractInsnNode n1 = nextReal(ldc.getNext());
        if (!(n1 instanceof MethodInsnNode mi)
                || mi.getOpcode() != INVOKESTATIC
                || !IDENTIFIER.equals(mi.owner)
                || !"withDefaultNamespace".equals(mi.name)
                || !WITH_DEFAULT_NS_DESC.equals(mi.desc)) {
            return false;
        }
        AbstractInsnNode n2 = nextReal(mi.getNext());
        return (n2 instanceof FieldInsnNode fi)
                && fi.getOpcode() == PUTSTATIC
                && owner.equals(fi.owner)
                && fieldName.equals(fi.name)
                && IDENTIFIER_DESC.equals(fi.desc);
    }

    static String inspect(ClassNode cn, String owner, String fieldName) {
        if (!owner.equals(cn.name)) {
            return "WRONG_CLASS(" + cn.name + ")";
        }
        if (!hasField(cn, fieldName, IDENTIFIER_DESC)) {
            return "MISSING_FIELD(" + fieldName + ")";
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            return "MISSING_CLINIT";
        }
        int unpatchedSite = 0;
        int patchedSite = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if (matchesPutStaticSite(ldc, owner, fieldName)) {
                    if (OLD_TEX.equals(s)) {
                        unpatchedSite++;
                    } else if (NEW_TEX.equals(s)) {
                        patchedSite++;
                    }
                }
            }
        }
        int strayOldRefs = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && OLD_TEX.equals(ldc.cst)) {
                    if (mn == clinit && matchesPutStaticSite(ldc, owner, fieldName)) {
                        continue;
                    }
                    strayOldRefs++;
                }
            }
        }
        if (unpatchedSite == 1 && patchedSite == 0 && strayOldRefs == 0) {
            return "UNPATCHED";
        }
        if (unpatchedSite == 0 && patchedSite == 1 && strayOldRefs == 0) {
            return "PATCHED";
        }
        return "MIXED(unpatched=" + unpatchedSite + ",patched=" + patchedSite + ",stray=" + strayOldRefs + ")";
    }

    static void patch(ClassNode cn, String owner, String fieldName) {
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            throw new IllegalStateException("Missing <clinit> in " + owner);
        }
        int replaced = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && OLD_TEX.equals(ldc.cst) && matchesPutStaticSite(ldc, owner, fieldName)) {
                ldc.cst = NEW_TEX;
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 chain texture site in " + owner + ", replaced=" + replaced);
        }
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES.
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, true), 0);

        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException("Duplicate field " + key + " in " + vcn.name);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            String key = mn.name + mn.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException("Duplicate method " + key + " in " + vcn.name);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, mn);
        }
        return out;
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchCreateChainTexture.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    javac, _ = find_java_tools()
    res = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(wd), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    _, java = find_java_tools()
    cp = f"{wd}{os.pathsep}{asm_cp}"
    res = subprocess.run(
        [java, "-cp", cp, "PatchCreateChainTexture", *args],
        capture_output=True,
        text=True,
    )
    out = (res.stdout + "\n" + res.stderr).strip()
    return res.returncode, out


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    messages: list[str] = []
    any_unpatched = False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for idx, (owner, field_name) in enumerate(TARGETS):
            entry = owner + ".class"
            if entry not in names:
                return 2, f"MISSING_CLASS {entry}"
            cls_file = wd / f"check_{idx}.class"
            cls_file.write_bytes(zf.read(entry))
            rc, msg = run_helper(wd, asm_cp, "check", owner, field_name, str(cls_file))
            messages.append(msg)
            if rc == 1:
                any_unpatched = True
            elif rc != 0:
                return 2, "; ".join(messages)
    return (1 if any_unpatched else 0), "; ".join(messages)


def rewrite_jar_safe(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                    seen.add(name)
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    fn_low = name.lower()
                    must_store = (
                        info.is_dir()
                        or info.compress_type == zipfile.ZIP_STORED
                        or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                    )
                    out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    out_info.compress_type = zipfile.ZIP_STORED if must_store else zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            out_names = zchk.namelist()
            if len(out_names) != len(set(out_names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise ValueError(f"Corrupt ZIP entry in {jar_path.name}: {bad}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    replacements: dict[str, bytes] = {}
    messages: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for idx, (owner, field_name) in enumerate(TARGETS):
            entry = owner + ".class"
            if entry not in names:
                return 2, f"MISSING_CLASS {entry}"
            in_cls = wd / f"in_{idx}.class"
            out_cls = wd / f"out_{idx}.class"
            if out_cls.exists():
                out_cls.unlink()
            in_cls.write_bytes(zf.read(entry))
            rc, msg = run_helper(wd, asm_cp, "apply", owner, field_name, str(in_cls), str(out_cls))
            messages.append(msg)
            if rc != 0:
                return rc, "; ".join(messages)
            if out_cls.exists():
                replacements[entry] = out_cls.read_bytes()
    if not replacements:
        return 0, "; ".join(messages)
    rewrite_jar_safe(jar_path, replacements)
    verify_zip_integrity(jar_path)
    return 0, "; ".join(messages)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently in place")
    args = ap.parse_args()

    jar_path = resolve_jar(Path(args.check or args.apply))
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="create_chain_texture_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            rc, msg = check_jar(jar_path, wd, asm_cp)
            print(f"CHECK {jar_path.name}: {msg}")
            return rc
        before_sha = sha256_file(jar_path)
        rc, msg = apply_jar(jar_path, wd, asm_cp)
        if rc != 0:
            print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
            return rc
        after_sha = sha256_file(jar_path)
        print(f"APPLY {jar_path.name}: {msg} sha256={before_sha[:12]}->{after_sha[:12]}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
