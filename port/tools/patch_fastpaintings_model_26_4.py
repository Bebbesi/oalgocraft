#!/usr/bin/env python3
"""Deterministic, idempotent patcher for fastpaintings-26.4-1.4.1-neoforge.jar.

Fixes client boot WARN on every resource reload:
  Missing texture references in model fastpaintings:block/painting_model:
      #painting

Root cause:
  `assets/fastpaintings/models/block/painting_model.json` intentionally left `#painting`
  unbound in `textures` so Minecraft's `MaterialBaker` bound those 5 faces to
  `MissingTextureAtlasSprite` (`minecraft:missingno`) — emitting the warning — while
  `PaintingBlockModel.emitQuads(...)` matched `MissingTextureAtlasSprite.getLocation()` to
  identify painting-front/edge quads (distinct from `#back` -> `minecraft:painting/back`)
  and dynamically swapped them to the painting variant sprite with UV unlerp remapping.

Fix (model JSON + `PaintingBlockModel.class` in lockstep):
  1. `assets/fastpaintings/models/block/painting_model.json`:
     Binds `"painting": "minecraft:painting/kebab"` in `textures` (a guaranteed vanilla
     painting sprite stitched into `minecraft:blocks` by FastPaintings' own
     `assets/minecraft/atlases/blocks.json`, distinct from `minecraft:painting/back`),
     eliminating the unresolved `#painting` reference warning cleanly with zero extra atlas cost.
  2. `net/mehvahdjukaar/fastpaintings/PaintingBlockModel.class`:
     Adds `private static final Identifier OALGO$PLACEHOLDER_SPRITE = Identifier.fromNamespaceAndPath("minecraft", "painting/kebab")`
     and `private static boolean oalgo$isPaintingPlaceholder(Identifier)` (matching BOTH
     `OALGO$PLACEHOLDER_SPRITE` and `MissingTextureAtlasSprite.getLocation()` for full
     compatibility with custom resource packs), and rewrites the single sprite check in
     `emitQuads(...)` to call `oalgo$isPaintingPlaceholder(...)`.

ASM / JAR invariants:
  - Uses `ClassReader.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY
    (NEVER `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Helper and static initializer are compiled by Temurin `javac` so StackMapTable frames are exact.
  - Verified with `CheckClassAdapter`, `BasicVerifier`, `major <= 69`, and binary duplicate
    `(name, desc)` member checks.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` on nested JARs and dirs.

Usage:
  python port/tools/patch_fastpaintings_model_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_fastpaintings_model_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_fastpaintings_model_26_4.py --self-test <jar_or_mods_dir>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / precondition mismatch
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "fastpaintings-26.4-1.4.1-neoforge.jar"
MODEL_ENTRY = "assets/fastpaintings/models/block/painting_model.json"
CLASS_ENTRY = "net/mehvahdjukaar/fastpaintings/PaintingBlockModel.class"
PLACEHOLDER_TEXTURE = "minecraft:painting/kebab"

STUB_SOURCES: dict[str, str] = {
    "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public class Identifier {
    public static Identifier fromNamespaceAndPath(String ns, String path) { return null; }
}
""",
    "net/minecraft/client/renderer/texture/MissingTextureAtlasSprite.java": r"""
package net.minecraft.client.renderer.texture;
import net.minecraft.resources.Identifier;
public class MissingTextureAtlasSprite {
    public static Identifier getLocation() { return null; }
}
""",
    "net/mehvahdjukaar/fastpaintings/PaintingBlockModel.java": r"""
package net.mehvahdjukaar.fastpaintings;
import net.minecraft.client.renderer.texture.MissingTextureAtlasSprite;
import net.minecraft.resources.Identifier;

public class PaintingBlockModel {
    private static final Identifier OALGO$PLACEHOLDER_SPRITE =
        Identifier.fromNamespaceAndPath("minecraft", "painting/kebab");

    private static boolean oalgo$isPaintingPlaceholder(Identifier spriteId) {
        return spriteId != null
            && (spriteId.equals(OALGO$PLACEHOLDER_SPRITE)
                || spriteId.equals(MissingTextureAtlasSprite.getLocation()));
    }
}
""",
}

PATCHER_JAVA = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchFastPaintingsModel {
    static final String OWNER = "net/mehvahdjukaar/fastpaintings/PaintingBlockModel";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String MISSING_SPRITE = "net/minecraft/client/renderer/texture/MissingTextureAtlasSprite";
    static final String FIELD_NAME = "OALGO$PLACEHOLDER_SPRITE";
    static final String FIELD_DESC = "L" + IDENTIFIER + ";";
    static final String HELPER_NAME = "oalgo$isPaintingPlaceholder";
    static final String HELPER_DESC = "(L" + IDENTIFIER + ";)Z";
    static final String EMIT_QUADS_DESC =
        "(Lnet/mehvahdjukaar/fastpaintings/ml/QuadEmitter;"
        + "Ljava/util/List;"
        + "Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;"
        + "IIII)V";

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return fn;
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
        return mn;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode cur = n != null ? n.getNext() : null; cur != null; cur = cur.getNext()) {
            if (cur.getOpcode() >= 0) return cur;
        }
        return null;
    }

    static int countCalls(MethodNode mn, String owner, String name, String desc) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                count++;
            }
        }
        return count;
    }

    static void verifyClass(byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!methods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method " + mn.name + mn.desc);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || mn.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inClass = Path.of(args[1]);
        Path stubClass = Path.of(args[2]);
        Path outClass = Path.of(args[3]);

        byte[] orig = Files.readAllBytes(inClass);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode emitQuads = requireMethod(cn, "emitQuads", EMIT_QUADS_DESC);
        boolean hasField = findField(cn, FIELD_NAME, FIELD_DESC) != null;
        boolean hasHelper = findMethod(cn, HELPER_NAME, HELPER_DESC) != null;
        int helperCalls = countCalls(emitQuads, OWNER, HELPER_NAME, HELPER_DESC);

        if (hasField && hasHelper && helperCalls == 1) {
            verifyClass(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if ("check".equals(mode)) {
            if (hasField || hasHelper || helperCalls != 0) {
                System.err.println("PRECOND_FAIL partial PaintingBlockModel state");
                System.exit(2);
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if (hasField || hasHelper || helperCalls != 0) {
            throw new IllegalStateException("Partial PaintingBlockModel patch state");
        }

        // Find exact 2-insn sequence:
        //   invokestatic MissingTextureAtlasSprite.getLocation()LIdentifier;
        //   invokevirtual Identifier.equals(Ljava/lang/Object;)Z
        MethodInsnNode getLoc = null;
        MethodInsnNode eqCall = null;
        int matches = 0;
        for (AbstractInsnNode n = emitQuads.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && MISSING_SPRITE.equals(mi.owner)
                    && "getLocation".equals(mi.name)
                    && ("()L" + IDENTIFIER + ";").equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof MethodInsnNode eq
                        && eq.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && IDENTIFIER.equals(eq.owner)
                        && "equals".equals(eq.name)
                        && "(Ljava/lang/Object;)Z".equals(eq.desc)) {
                    getLoc = mi;
                    eqCall = eq;
                    matches++;
                }
            }
        }
        if (matches != 1 || getLoc == null || eqCall == null) {
            throw new IllegalStateException("Expected 1 MissingTextureAtlasSprite.getLocation().equals match in emitQuads, found " + matches);
        }

        ClassNode stub = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(stubClass)).accept(stub, 0);

        FieldNode stubField = findField(stub, FIELD_NAME, FIELD_DESC);
        if (stubField == null) {
            throw new IllegalStateException("Missing stub field " + FIELD_NAME);
        }
        cn.fields.add(stubField);
        cn.methods.add(requireMethod(stub, HELPER_NAME, HELPER_DESC));

        MethodNode existingClinit = findMethod(cn, "<clinit>", "()V");
        if (existingClinit == null) {
            cn.methods.add(requireMethod(stub, "<clinit>", "()V"));
        } else {
            InsnList init = new InsnList();
            init.add(new LdcInsnNode("minecraft"));
            init.add(new LdcInsnNode("painting/kebab"));
            init.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, IDENTIFIER, "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)L" + IDENTIFIER + ";", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_NAME, FIELD_DESC));
            existingClinit.instructions.insert(init);
        }

        emitQuads.instructions.set(
            getLoc,
            new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false)
        );
        emitQuads.instructions.remove(eqCall);

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES or EXPAND_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patched = cw.toByteArray();
        verifyClass(patched);
        Files.write(outClass, patched);
        System.out.println("PATCHED PaintingBlockModel");
    }
}
"""


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    low = name.lower()
    if (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise RuntimeError(f"Duplicate ZIP entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_zi.external_attr = info.external_attr
                    out_zi.create_system = info.create_system
                    out_zi.comment = info.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(info.filename, info.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in output JAR {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_tools(tmp: Path, asm_dir: str | None) -> tuple[str, str, Path]:
    asm_cp = find_asm_classpath(asm_dir)
    javac, java_exe = find_java_tools()

    stub_src = tmp / "stub_src"
    stub_out = tmp / "stub_out"
    stub_out.mkdir(parents=True, exist_ok=True)
    stub_files: list[str] = []
    for rel, content in STUB_SOURCES.items():
        path = stub_src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        stub_files.append(str(path))
    subprocess.run([javac, "-d", str(stub_out), *stub_files], check=True)

    patch_src = tmp / "PatchFastPaintingsModel.java"
    patch_out = tmp / "patch_out"
    patch_out.mkdir(parents=True, exist_ok=True)
    patch_src.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(patch_out), str(patch_src)], check=True)

    cp = str(patch_out) + os.pathsep + asm_cp
    stub_class = stub_out / "net/mehvahdjukaar/fastpaintings/PaintingBlockModel.class"
    return cp, java_exe, stub_class


def resolve_jar(target: Path) -> Path:
    return target / JAR_NAME if target.is_dir() else target


def check_and_patch_model_json(raw: bytes) -> tuple[bool, bytes]:
    data = json.loads(raw.decode("utf-8"))
    textures = data.get("textures")
    if not isinstance(textures, dict):
        raise ValueError("painting_model.json missing textures object")
    if textures.get("painting") == PLACEHOLDER_TEXTURE:
        return True, raw
    textures["painting"] = PLACEHOLDER_TEXTURE
    out = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    return False, out


def run_mode(jar_path: Path, apply: bool, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if MODEL_ENTRY not in names or CLASS_ENTRY not in names:
            print(f"ERROR: Missing expected entries in {jar_path}", file=sys.stderr)
            return 2
        model_raw = zf.read(MODEL_ENTRY)
        class_raw = zf.read(CLASS_ENTRY)

    model_patched, model_new = check_and_patch_model_json(model_raw)

    in_class = tmp / "in.class"
    out_class = tmp / "out.class"
    if out_class.exists():
        out_class.unlink()
    in_class.write_bytes(class_raw)

    mode = "apply" if apply else "check"
    proc = subprocess.run(
        [java_exe, "-cp", cp, "PatchFastPaintingsModel", mode, str(in_class), str(stub_class), str(out_class)],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()

    if not apply:
        class_patched = (proc.returncode == 0)
        if proc.returncode not in (0, 1):
            print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
            return 2
        if model_patched and class_patched:
            print(f"OK {jar_path.name}: model+class ALREADY_PATCHED")
            return 0
        if not model_patched and not class_patched:
            print(f"UNPATCHED {jar_path.name}: model+class UNPATCHED")
            return 1
        print(f"UNPATCHED {jar_path.name}: partial (model={model_patched}, class={class_patched})")
        return 1

    if proc.returncode != 0:
        print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
        return 2

    replacements: dict[str, bytes] = {}
    if not model_patched:
        replacements[MODEL_ENTRY] = model_new
    if out_class.exists():
        class_new = out_class.read_bytes()
        if class_new != class_raw:
            replacements[CLASS_ENTRY] = class_new

    if not replacements:
        print(f"OK {jar_path.name}: ALREADY_PATCHED")
        return 0
    rewrite_jar_clean(jar_path, replacements)
    print(f"PATCHED {jar_path.name}: {len(replacements)} entries ({msg}) sha256={sha256_file(jar_path)}")
    return 0


def run_self_test(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    work1 = tmp / "st1.jar"
    work2 = tmp / "st2.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)

    c0 = run_mode(work1, False, cp, java_exe, stub_class, tmp)
    if c0 != 1:
        print(f"SELF_TEST FAIL: expected unpatched exit 1, got {c0}", file=sys.stderr)
        return 2
    if run_mode(work1, True, cp, java_exe, stub_class, tmp) != 0:
        return 2
    if run_mode(work2, True, cp, java_exe, stub_class, tmp) != 0:
        return 2
    sha1 = sha256_file(work1)
    sha2 = sha256_file(work2)
    if sha1 != sha2:
        print(f"SELF_TEST FAIL: non-deterministic output {sha1} != {sha2}", file=sys.stderr)
        return 2
    if run_mode(work1, False, cp, java_exe, stub_class, tmp) != 0:
        print("SELF_TEST FAIL: check after apply != 0", file=sys.stderr)
        return 2
    if run_mode(work1, True, cp, java_exe, stub_class, tmp) != 0:
        return 2
    if sha256_file(work1) != sha1:
        print("SELF_TEST FAIL: non-idempotent second apply", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as old, zipfile.ZipFile(work1, "r") as new:
        old_names = [n for n in old.namelist() if not is_signature_entry(n)]
        if old_names != new.namelist():
            print("SELF_TEST FAIL: unexpected entry list diff", file=sys.stderr)
            return 2
        for n in old_names:
            if n not in (MODEL_ENTRY, CLASS_ENTRY) and old.read(n) != new.read(n):
                print(f"SELF_TEST FAIL: unrelated entry modified: {n}", file=sys.stderr)
                return 2
    print(f"SELF_TEST PASS: NEG=True DET=True IDEM=True sha256={sha1}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run NEG/apply/DET/IDEM/check on temp copies")
    parser.add_argument("target", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="oalgo_fastpaintings_model_") as td:
            tmp = Path(td)
            cp, java_exe, stub_class = compile_tools(tmp, args.asm_dir)
            if args.self_test:
                return run_self_test(jar_path, cp, java_exe, stub_class, tmp)
            return run_mode(jar_path, args.apply, cp, java_exe, stub_class, tmp)
    except (OSError, zipfile.BadZipFile, subprocess.CalledProcessError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
