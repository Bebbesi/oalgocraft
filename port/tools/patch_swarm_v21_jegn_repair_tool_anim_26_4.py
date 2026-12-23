#!/usr/bin/env python3
"""Deterministic, idempotent patcher for Just Enough Guns (jegn-1.8.5+neoforge26.4.jar)
RepairToolItemModel GeckoLib 5 animation path mismatch.

Root cause:
  - ttv/migami/jeg/client/render/item/RepairToolItemModel.getAnimationResource(RepairToolItem)
    still returns Reference.id("animations/repair_tool.animation.json"), whereas
    the GeckoLib 5 animation asset is at
    assets/jeg/geckolib/animations/item/repair_tool.animation.json (cache key
    "jeg:item/repair_tool", matching getModelResource's Reference.id("item/repair_tool")).
  - GeckoLib 5 BakedAnimationCache.stripLegacyPath only strips ".animations" (plural)
    and does not add the "item/" subdir, logging both
    'Superfluous prefix or suffix found in animation resource path' and
    'Unable to find animation file jeg:repair_tool.animation'.

Fix (ClassWriter.COMPUTE_MAXS only):
  - Rewrite the single LDC string constant in RepairToolItemModel.getAnimationResource
    from "animations/repair_tool.animation.json" -> "item/repair_tool" (after verifying
    assets/jeg/geckolib/animations/item/repair_tool.animation.json exists in the JAR).

Strict precondition guards return exit code 2 on mismatch.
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

TARGET_CLASS = "ttv/migami/jeg/client/render/item/RepairToolItemModel.class"
TARGET_ANIM_ASSET = "assets/jeg/geckolib/animations/item/repair_tool.animation.json"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class V21JegnRepairToolAnimPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String REL = "ttv/migami/jeg/client/render/item/RepairToolItemModel.class";
    static final String METHOD_NAME = "getAnimationResource";
    static final String METHOD_DESC = "(Lttv/migami/jeg/item/RepairToolItem;)Lnet/minecraft/resources/Identifier;";
    static final String OLD_PATH = "animations/repair_tool.animation.json";
    static final String NEW_PATH = "item/repair_tool";
    static final String REF_OWNER = "ttv/migami/jeg/Reference";
    static final String REF_DESC = "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21JegnRepairToolAnimPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Path src = inDir.resolve(REL);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + REL);
            System.exit(RC_PRECOND_FAIL);
        }

        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode m = null;
        for (MethodNode cand : cn.methods) {
            if (METHOD_NAME.equals(cand.name) && METHOD_DESC.equals(cand.desc)) {
                m = cand;
                break;
            }
        }
        if (m == null) {
            System.err.println("PRECOND_FAIL: missing " + METHOD_NAME + METHOD_DESC);
            System.exit(RC_PRECOND_FAIL);
        }

        LdcInsnNode oldLdc = null;
        int oldCount = 0;
        int newCount = 0;
        boolean callsRefId = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                if (OLD_PATH.equals(s)) {
                    oldCount++;
                    oldLdc = ldc;
                } else if (NEW_PATH.equals(s)) {
                    newCount++;
                }
            } else if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && REF_OWNER.equals(mi.owner)
                    && "id".equals(mi.name)
                    && REF_DESC.equals(mi.desc)) {
                callsRefId = true;
            }
        }

        if (!callsRefId) {
            System.err.println("PRECOND_FAIL: Reference.id(String) not found in " + METHOD_NAME);
            System.exit(RC_PRECOND_FAIL);
        }
        if (oldCount == 0 && newCount == 1) {
            if (checkOnly) {
                System.out.println("CHECK_OK: jegn RepairToolItemModel.getAnimationResource already uses " + NEW_PATH);
            }
            System.exit(RC_OK);
        }
        if (oldCount != 1 || newCount != 0) {
            System.err.println("PRECOND_FAIL: unexpected LDC counts old=" + oldCount + " new=" + newCount);
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: jegn RepairToolItemModel.getAnimationResource uses " + OLD_PATH);
            System.exit(RC_NEEDS_PATCH);
        }

        oldLdc.cst = NEW_PATH;
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(REL);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        System.exit(RC_OK);
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    for env_var in ("OALGO_ASM_DIR", "ASM_LIB_DIR"):
        env_dir = os.environ.get(env_var)
        if env_dir:
            candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set OALGO_ASM_DIR / ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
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

    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def patch_jegn(src_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool, asm_dir: str | None) -> int:
    with zipfile.ZipFile(src_jar, "r") as zin:
        names = set(zin.namelist())
        if TARGET_CLASS not in names:
            print(f"PRECOND_FAIL: missing {TARGET_CLASS} in {src_jar}", file=sys.stderr)
            return 2
        if TARGET_ANIM_ASSET not in names:
            print(f"PRECOND_FAIL: missing {TARGET_ANIM_ASSET} in {src_jar}", file=sys.stderr)
            return 2
        cls_bytes = zin.read(TARGET_CLASS)

    asm_cp = find_asm_classpath(asm_dir)
    javac = find_java_tool("javac")
    java = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_jegn_anim_patch_") as td:
        work_dir = pathlib.Path(td)
        in_dir = work_dir / "in"
        out_dir = work_dir / "out"
        cls_dir = work_dir / "classes"
        in_dir.mkdir()
        out_dir.mkdir()
        cls_dir.mkdir()

        in_file = in_dir / TARGET_CLASS
        in_file.parent.mkdir(parents=True, exist_ok=True)
        in_file.write_bytes(cls_bytes)

        java_src = work_dir / "V21JegnRepairToolAnimPatcher.java"
        java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
        cproc = subprocess.run([javac, "-cp", asm_cp, "-d", str(cls_dir), str(java_src)], capture_output=True, text=True)
        if cproc.returncode != 0:
            sys.stderr.write(cproc.stdout)
            sys.stderr.write(cproc.stderr)
            raise RuntimeError(f"javac failed with rc={cproc.returncode}")

        mode = "check" if check_only else "apply"
        proc = subprocess.run(
            [java, "-cp", f"{cls_dir}{os.pathsep}{asm_cp}", "V21JegnRepairToolAnimPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if check_only or proc.returncode != 0:
            return proc.returncode

        patched = out_dir / TARGET_CLASS
        if patched.is_file():
            rewrite_jar_deterministic(src_jar, out_jar, {TARGET_CLASS: patched.read_bytes()})
        elif out_jar != src_jar:
            shutil.copy2(src_jar, out_jar)

        print(f"PATCH_OK: target=jegn jar={out_jar} size={out_jar.stat().st_size} sha256={sha256_file(out_jar)}")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fix JEGN RepairToolItemModel GeckoLib 5 animation path (animations/repair_tool.animation.json -> item/repair_tool)."
    )
    parser.add_argument("--jar", required=True, help="Path to jegn-1.8.5+neoforge26.4.jar")
    parser.add_argument("--out", default=None, help="Output JAR path (defaults to in-place --jar)")
    parser.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precondition failed)")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    src_jar = pathlib.Path(args.jar).resolve()
    out_jar = pathlib.Path(args.out).resolve() if args.out else src_jar
    if not src_jar.is_file():
        print(f"PRECOND_FAIL: JAR not found: {src_jar}", file=sys.stderr)
        return 2
    return patch_jegn(src_jar, out_jar, args.check, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
