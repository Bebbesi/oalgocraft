#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar.

Fixes `IllegalStateException: Cannot get config value before config is loaded.`
thrown during client `SessionSearchTrees` tooltip indexing when Create: New Age
block tooltips read `CNAConfig.getServer()` before the server config is loaded.

Root cause:
  `org.antarcticgardens.cna.CreateNewAgeClientNeoForge.onItemTooltip` dispatches
  to `appendBlockTooltip` on `EnergiserBlock` (via `EnergiserBlock.getStrength`),
  `MotorBlock`, `SolarHeatingPlateBlock`, and `StreetLightBlock`, all of which
  call `ModConfigSpec$ConfigValue.get()` on `CNAConfig.getServer()`.

Fix:
  1. Wraps `CreateNewAgeClientNeoForge.onItemTooltip(ItemTooltipEvent)` in
     `try { ... } catch (IllegalStateException ignored) { return; }`.
  2. Wraps `EnergiserBlock.getStrength(int)` in
     `try { ... } catch (IllegalStateException ignored) { return (int) Math.pow(4.0, tier); }`.

Uses OW2 ASM 9.x `ClassWriter.COMPUTE_MAXS` (never `COMPUTE_FRAMES` or
`EXPAND_FRAMES`), explicit `F_FULL` `FrameNode`s, `CheckClassAdapter`,
`BasicVerifier`, signature stripping, `ZIP_STORED` preservation for JiJ entries,
and atomic JAR replacement.
"""
from __future__ import annotations

import argparse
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

MARKER = "oalgo$CnaTooltipConfigGuard"
TARGET_CLASSES = (
    "org/antarcticgardens/cna/CreateNewAgeClientNeoForge.class",
    "org/antarcticgardens/cna/content/energising/EnergiserBlock.class",
)

JAVA_PATCHER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchCreateNewAgeTooltip {
    static final String MARKER = "oalgo$CnaTooltipConfigGuard";

    static final String CLIENT_CLS = "org/antarcticgardens/cna/CreateNewAgeClientNeoForge";
    static final String TOOLTIP_NAME = "onItemTooltip";
    static final String TOOLTIP_DESC =
        "(Lnet/neoforged/neoforge/event/entity/player/ItemTooltipEvent;)V";

    static final String ENERGISER_CLS = "org/antarcticgardens/cna/content/energising/EnergiserBlock";
    static final String STRENGTH_NAME = "getStrength";
    static final String STRENGTH_DESC = "(I)I";

    static final String ISE = "java/lang/IllegalStateException";

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasMarker(cn)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Boolean.TRUE));
        }
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode findLastReturn(MethodNode mn, int returnOpcode) {
        AbstractInsnNode found = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == returnOpcode) {
                found = n;
            }
        }
        if (found == null) {
            throw new IllegalStateException("Missing return opcode " + returnOpcode + " in " + mn.name);
        }
        return found;
    }

    static void patchOnItemTooltip(ClassNode cn) {
        MethodNode mn = reqMethod(cn, TOOLTIP_NAME, TOOLTIP_DESC);
        AbstractInsnNode lastRet = findLastReturn(mn, Opcodes.RETURN);

        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();

        mn.instructions.insert(tryStart);
        mn.instructions.insertBefore(lastRet, tryEnd);

        InsnList handler = new InsnList();
        handler.add(catchHandler);
        handler.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[]{
                CLIENT_CLS,
                "net/neoforged/neoforge/event/entity/player/ItemTooltipEvent"
            },
            1,
            new Object[]{ISE}));
        handler.add(new InsnNode(Opcodes.POP));
        handler.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.insert(lastRet, handler);

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, ISE));
        addMarker(cn);
    }

    static void patchGetStrength(ClassNode cn) {
        MethodNode mn = reqMethod(cn, STRENGTH_NAME, STRENGTH_DESC);
        AbstractInsnNode lastRet = findLastReturn(mn, Opcodes.IRETURN);

        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchHandler = new LabelNode();

        mn.instructions.insert(tryStart);
        mn.instructions.insertBefore(lastRet, tryEnd);

        InsnList handler = new InsnList();
        handler.add(catchHandler);
        handler.add(new FrameNode(
            Opcodes.F_FULL,
            1,
            new Object[]{Opcodes.INTEGER},
            1,
            new Object[]{ISE}));
        handler.add(new InsnNode(Opcodes.POP));
        handler.add(new LdcInsnNode(4.0d));
        handler.add(new VarInsnNode(Opcodes.ILOAD, 0));
        handler.add(new InsnNode(Opcodes.I2D));
        handler.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "pow", "(DD)D", false));
        handler.add(new InsnNode(Opcodes.D2I));
        handler.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.insert(lastRet, handler);

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchHandler, ISE));
        addMarker(cn);
    }

    static void verifyClass(byte[] outBytes) throws Exception {
        ClassReader vcr = new ClassReader(outBytes);
        ClassNode vcn = new ClassNode();
        vcr.accept(new CheckClassAdapter(vcn, false), 0);
        for (MethodNode m : vcn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, m);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Usage: PatchCreateNewAgeTooltip <mode:client|energiser> <in> <out>");
        }
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: read with 0 (never EXPAND_FRAMES) and write with COMPUTE_MAXS only.
        cr.accept(cn, 0);

        if (!hasMarker(cn)) {
            if ("client".equals(mode)) {
                patchOnItemTooltip(cn);
            } else if ("energiser".equals(mode)) {
                patchGetStrength(cn);
            } else {
                throw new IllegalArgumentException("Unknown mode: " + mode);
            }
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(outPath, outBytes);
    }
}
"""


def is_patched(jar_path: Path) -> bool:
    if not jar_path.is_file():
        return False
    marker_bytes = MARKER.encode("utf-8")
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls in TARGET_CLASSES:
            if cls not in names:
                return False
            if marker_bytes not in zf.read(cls):
                return False
    return True


def apply_patch(jar_path: Path) -> bool:
    if is_patched(jar_path):
        return False

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()

    with tempfile.TemporaryDirectory(prefix="oalgo_cna_tooltip_") as td:
        tdir = Path(td)
        src = tdir / "PatchCreateNewAgeTooltip.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([str(javac), "-cp", asm_cp, str(src)], check=True)

        replacements: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zin:
            for cls, mode in (
                (TARGET_CLASSES[0], "client"),
                (TARGET_CLASSES[1], "energiser"),
            ):
                in_file = tdir / f"{mode}_in.class"
                out_file = tdir / f"{mode}_out.class"
                in_file.write_bytes(zin.read(cls))
                subprocess.run(
                    [
                        str(java),
                        "-cp",
                        f"{tdir}{';' if sys.platform == 'win32' else ':'}{asm_cp}",
                        "PatchCreateNewAgeTooltip",
                        mode,
                        str(in_file),
                        str(out_file),
                    ],
                    check=True,
                )
                replacements[cls] = out_file.read_bytes()

        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    fn_low = info.filename.lower()
                    compress = (
                        zipfile.ZIP_STORED
                        if (info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")))
                        else info.compress_type
                    )
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.compress_type = compress
                    out_info.external_attr = info.external_attr
                    zout.writestr(out_info, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink()
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Guard Create: New Age client tooltip handlers against early unloaded server config."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="JAR", help="Apply patch in place (idempotent)")
    args = parser.parse_args()

    if args.check:
        jar = Path(args.check)
        ok = is_patched(jar)
        print(f"CHECK {jar}: {'APPLIED' if ok else 'MISSING'}")
        return 0 if ok else 1

    jar = Path(args.apply)
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2
    changed = apply_patch(jar)
    print(f"APPLY {jar}: {'PATCHED' if changed else 'ALREADY_APPLIED'} sha256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
