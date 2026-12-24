#!/usr/bin/env python3
"""Guard unguarded client event handlers reading SERVER/item ModConfigSpec values before load.

Fixes three latent client CTDs (same bug class as Macabre #3038):
  1. goety-3.2.3.jar:
       com/Polarice3/Goety/common/events/ConfiguredItemAttributeEvents
         - onItemAttributes(ItemAttributeModifierEvent)V
         - replaceArmor(...)V
       Guard: if (ItemConfig.SPEC == null || !ItemConfig.SPEC.isLoaded()) return;
  2. IronsSpellbooks-Suite-26.4.jar:
       io/redspace/ironsspellbooks/player/ClientPlayerEvents
         - lambda$imbuedWeaponTooltips$0(ItemTooltipEvent, ItemStack, Player)V
       Guard: if (ServerConfigs.SPEC == null || !ServerConfigs.SPEC.isLoaded()) return;
  3. ntgl-26.4-3.1.8.jar:
       com/nukateam/ntgl/Config -> widen serverSpec field to ACC_PUBLIC
       com/nukateam/ntgl/client/util/handler/SoundHandler
         - deafenPlayer(ClientTickEvent$Pre)V
       Guard: if (Config.serverSpec == null || !Config.serverSpec.isLoaded()) return;

Uses OW2 ASM 9.x ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS with explicit F_SAME
FrameNodes (never COMPUTE_FRAMES). Deterministic, idempotent, preserves ZIP_STORED on JiJ JARs.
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

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class ServerConfigGuardPatcher {
    private static final String MOD_CONFIG_SPEC = "net/neoforged/neoforge/common/ModConfigSpec";
    private static final String MOD_CONFIG_SPEC_DESC = "L" + MOD_CONFIG_SPEC + ";";
    private static final String MARKER_PREFIX = "oalgo$serverCfgGuard";

    private static boolean hasMarker(ClassNode cn, String marker) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (marker.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addMarker(ClassNode cn, String marker) {
        if (!hasMarker(cn, marker)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                marker, "Z", null, 1));
        }
    }

    private static boolean hasIsLoadedCheckAtHead(MethodNode mn, String specOwner, String specField) {
        int seen = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null && seen < 12; insn = insn.getNext()) {
            if (insn instanceof LineNumberNode || insn instanceof LabelNode || insn instanceof FrameNode) continue;
            seen++;
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && specOwner.equals(fi.owner)
                    && specField.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean prependVoidSpecGuard(MethodNode mn, String specOwner, String specField) {
        if (mn.instructions == null || mn.instructions.size() == 0) return false;
        if (!mn.desc.endsWith(")V")) return false;
        if (hasIsLoadedCheckAtHead(mn, specOwner, specField)) return false;

        // Check whether the original head already starts with a LabelNode+FrameNode (e.g. loop at BCI 0)
        LabelNode existingHeadLabel = null;
        boolean headHasFrame = false;
        AbstractInsnNode first = mn.instructions.getFirst();
        if (first instanceof LabelNode ln) {
            existingHeadLabel = ln;
            AbstractInsnNode nxt = ln.getNext();
            while (nxt instanceof LineNumberNode) nxt = nxt.getNext();
            if (nxt instanceof FrameNode) headHasFrame = true;
        }

        LabelNode retLabel = new LabelNode();
        LabelNode origLabel = (headHasFrame && existingHeadLabel != null) ? existingHeadLabel : new LabelNode();

        InsnList prefix = new InsnList();
        prefix.add(new FieldInsnNode(Opcodes.GETSTATIC, specOwner, specField, MOD_CONFIG_SPEC_DESC));
        prefix.add(new JumpInsnNode(Opcodes.IFNULL, retLabel));
        prefix.add(new FieldInsnNode(Opcodes.GETSTATIC, specOwner, specField, MOD_CONFIG_SPEC_DESC));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOD_CONFIG_SPEC, "isLoaded", "()Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFNE, origLabel));
        prefix.add(retLabel);
        prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        prefix.add(new InsnNode(Opcodes.RETURN));
        if (!(headHasFrame && existingHeadLabel != null)) {
            prefix.add(origLabel);
            prefix.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        }

        mn.instructions.insert(prefix);
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // "check" or "apply"
        String kind = args[1]; // "goety", "irons", "ntgl_cfg", "ntgl_snd"
        Path inPath = Path.of(args[2]);
        Path outPath = args.length > 3 ? Path.of(args[3]) : inPath;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        boolean alreadyPatched = false;
        boolean modified = false;

        switch (kind) {
            case "goety" -> {
                String marker = MARKER_PREFIX + "Goety";
                alreadyPatched = hasMarker(cn, marker);
                if ("check".equals(mode)) {
                    System.exit(alreadyPatched ? 0 : 1);
                }
                if (!alreadyPatched) {
                    int count = 0;
                    for (MethodNode mn : cn.methods) {
                        if ("onItemAttributes".equals(mn.name) || "replaceArmor".equals(mn.name)) {
                            if (prependVoidSpecGuard(mn, "com/Polarice3/Goety/config/ItemConfig", "SPEC")) {
                                count++;
                            }
                        }
                    }
                    if (count != 2) {
                        System.err.println("Expected 2 Goety methods patched, got " + count);
                        System.exit(2);
                    }
                    addMarker(cn, marker);
                    modified = true;
                }
            }
            case "irons" -> {
                String marker = MARKER_PREFIX + "Irons";
                alreadyPatched = hasMarker(cn, marker);
                if ("check".equals(mode)) {
                    System.exit(alreadyPatched ? 0 : 1);
                }
                if (!alreadyPatched) {
                    int count = 0;
                    for (MethodNode mn : cn.methods) {
                        if ("lambda$imbuedWeaponTooltips$0".equals(mn.name)) {
                            if (prependVoidSpecGuard(mn, "io/redspace/ironsspellbooks/config/ServerConfigs", "SPEC")) {
                                count++;
                            }
                        }
                    }
                    if (count != 1) {
                        System.err.println("Expected 1 Irons method patched, got " + count);
                        System.exit(2);
                    }
                    addMarker(cn, marker);
                    modified = true;
                }
            }
            case "ntgl_cfg" -> {
                boolean isPublic = false;
                for (FieldNode fn : cn.fields) {
                    if ("serverSpec".equals(fn.name)) {
                        isPublic = (fn.access & Opcodes.ACC_PUBLIC) != 0;
                        if ("apply".equals(mode) && !isPublic) {
                            fn.access = (fn.access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
                            modified = true;
                        }
                    }
                }
                if ("check".equals(mode)) {
                    System.exit(isPublic ? 0 : 1);
                }
            }
            case "ntgl_snd" -> {
                String marker = MARKER_PREFIX + "Ntgl";
                alreadyPatched = hasMarker(cn, marker);
                if ("check".equals(mode)) {
                    System.exit(alreadyPatched ? 0 : 1);
                }
                if (!alreadyPatched) {
                    int count = 0;
                    for (MethodNode mn : cn.methods) {
                        if ("deafenPlayer".equals(mn.name)) {
                            if (prependVoidSpecGuard(mn, "com/nukateam/ntgl/Config", "serverSpec")) {
                                count++;
                            }
                        }
                    }
                    if (count != 1) {
                        System.err.println("Expected 1 NTGL method patched, got " + count);
                        System.exit(2);
                    }
                    addMarker(cn, marker);
                    modified = true;
                }
            }
            default -> {
                System.err.println("Unknown kind: " + kind);
                System.exit(2);
            }
        }

        if (modified) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
        }
    }
}
"""

TARGETS = {
    "goety": [
        ("goety", "com/Polarice3/Goety/common/events/ConfiguredItemAttributeEvents.class"),
    ],
    "irons": [
        ("irons", "io/redspace/ironsspellbooks/player/ClientPlayerEvents.class"),
    ],
    "ntgl": [
        ("ntgl_cfg", "com/nukateam/ntgl/Config.class"),
        ("ntgl_snd", "com/nukateam/ntgl/client/util/handler/SoundHandler.class"),
    ],
}


def find_jdk_bin(tool: str) -> str:
    for base in [
        os.environ.get("JAVA_HOME", ""),
        r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot",
        r"C:\oalgocraft\_build\jdk25",
    ]:
        if base:
            cand = Path(base) / "bin" / f"{tool}.exe"
            if cand.exists():
                return str(cand)
    return tool


def find_asm_classpath() -> list[str]:
    candidates = []
    for root in [
        Path(r"C:\oalgocraft\_tools\asm"),
        Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ]:
        if root.exists():
            for p in sorted(root.rglob("asm-*9.*.jar")):
                if "sources" not in p.name and "javadoc" not in p.name:
                    candidates.append(str(p))
            if candidates:
                break
    if not candidates:
        raise RuntimeError("Could not locate OW2 ASM 9.x jars")
    return candidates


def detect_suite(zf: zipfile.ZipFile) -> str | None:
    names = set(zf.namelist())
    for suite, entries in TARGETS.items():
        if all(cls in names for _, cls in entries):
            return suite
    return None


def compile_helper(work_dir: Path, asm_cp: list[str]) -> str:
    src = work_dir / "ServerConfigGuardPatcher.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cp = os.pathsep.join(asm_cp + [str(work_dir)])
    res = subprocess.run([find_jdk_bin("javac"), "-cp", cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return cp


def run_patcher(jar_path: Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        suite = detect_suite(zf)
        if suite is None:
            print(f"ERROR: Unrecognized target JAR (missing expected target classes): {jar_path}", file=sys.stderr)
            return 2

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="oalgo_srvcfg_") as td:
        work = Path(td)
        cp = compile_helper(work, asm_cp)
        java_exe = find_jdk_bin("java")

        if not apply_mode:
            with zipfile.ZipFile(jar_path, "r") as zf:
                for kind, cls_entry in TARGETS[suite]:
                    cls_file = work / Path(cls_entry).name
                    cls_file.write_bytes(zf.read(cls_entry))
                    r = subprocess.run([java_exe, "-cp", cp, "ServerConfigGuardPatcher", "check", kind, str(cls_file)],
                                       capture_output=True, text=True)
                    if r.returncode != 0:
                        return 1
            return 0

        # Apply mode
        patched_bytes: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            for kind, cls_entry in TARGETS[suite]:
                in_file = work / f"in_{kind}.class"
                out_file = work / f"out_{kind}.class"
                raw = zf.read(cls_entry)
                in_file.write_bytes(raw)
                r = subprocess.run([java_exe, "-cp", cp, "ServerConfigGuardPatcher", "apply", kind, str(in_file), str(out_file)],
                                   capture_output=True, text=True)
                if r.returncode != 0:
                    print(f"ERROR patching {cls_entry}: {r.stdout} {r.stderr}", file=sys.stderr)
                    return 2
                if out_file.exists():
                    patched_bytes[cls_entry] = out_file.read_bytes()

        if not patched_bytes:
            return 0

        tmp_jar = jar_path.with_suffix(".jar.tmp")
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
                for info in zin.infolist():
                    data = patched_bytes.get(info.filename, zin.read(info.filename))
                    new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    new_info.compress_type = info.compress_type
                    new_info.external_attr = info.external_attr
                    if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                        new_info.compress_type = zipfile.ZIP_STORED
                    zout.writestr(new_info, data)
            os.replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink(missing_ok=True)
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched, 2 on error")
    group.add_argument("--apply", action="store_true", help="Apply patch idempotently in-place")
    parser.add_argument("jars", nargs="+", type=Path, help="Target JAR path(s)")
    args = parser.parse_args()

    rc = 0
    for jar in args.jars:
        r = run_patcher(jar, apply_mode=args.apply)
        if r == 2:
            return 2
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
