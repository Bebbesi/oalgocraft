#!/usr/bin/env python3
"""p3i MC 26.4 patcher: fix Patchouli JEI keybinding lookup timing on MC 26.4.

Root cause:
  `vazkii.patchouli.client.jei.PatchouliJeiPlugin` looks up `"key.jei.showRecipe"`
  and `"key.jei.showUses"` via `AccessorKeyMapping.getAllKeyMappings()` inside its
  static initializer (`<clinit>`), which runs during mod loading BEFORE NeoForge
  fires `RegisterKeyMappingsEvent` (where JEI's `InternalKeyMappings` registers
  those keys into `KeyMapping.ALL`). Both `static final` fields remain `null`
  permanently, logging:
    `Could not locate JEI keybindings, lookups in books may not work`
  and breaking `R`/`U` JEI recipe/uses lookups inside every Patchouli guidebook.

Fix (`Patchouli-26.4-94-NEOFORGE.jar`, 1 class):
  `vazkii/patchouli/client/jei/PatchouliJeiPlugin.class`:
  1. Clear `ACC_FINAL` on `showRecipe` and `showUses` static fields.
  2. Trim `<clinit>` to only initialize `UID = Identifier.fromNamespaceAndPath("patchouli", "patchouli")`.
  3. Resolve `showRecipe` and `showUses` from `AccessorKeyMapping.getAllKeyMappings()`
     inside `onRuntimeAvailable(IJeiRuntime)` (after `RegisterKeyMappingsEvent` has
     populated `KeyMapping.ALL`), keeping the warning only if either key is still null.

Usage:
  python port/tools/patch_swarm_p3i_patchouli_jei_keys_26_4.py --check <mods_dir|jar> [--asm-dir <dir>]
  python port/tools/patch_swarm_p3i_patchouli_jei_keys_26_4.py --apply <mods_dir|jar> [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "Patchouli-26.4-94-NEOFORGE.jar"
PLUGIN_CLASS = "vazkii/patchouli/client/jei/PatchouliJeiPlugin.class"
ENTRY_TIME = (2026, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchPatchouliJeiKeys {
    private static final String OWNER = "vazkii/patchouli/client/jei/PatchouliJeiPlugin";
    private static final String ACCESSOR = "vazkii/patchouli/mixin/client/AccessorKeyMapping";
    private static final String KEY_MAPPING = "net/minecraft/client/KeyMapping";
    private static final String KEY_MAPPING_DESC = "L" + KEY_MAPPING + ";";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String IDENTIFIER_DESC = "L" + IDENTIFIER + ";";
    private static final String JEI_RUNTIME_DESC = "Lmezz/jei/api/runtime/IJeiRuntime;";
    private static final String PATCHOULI_API = "vazkii/patchouli/api/PatchouliAPI";
    private static final String LOGGER_DESC = "Lorg/apache/logging/log4j/Logger;";

    private static boolean callsKeyAccessor(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && ACCESSOR.equals(mi.owner)
                    && "getAllKeyMappings".equals(mi.name)
                    && "()Ljava/util/Map;".equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static FieldNode requireField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return f;
            }
        }
        throw new IllegalStateException("Missing field " + name + ":" + desc + " in " + cn.name);
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    private static boolean patchPlugin(Path p) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        FieldNode showRecipe = requireField(cn, "showRecipe", KEY_MAPPING_DESC);
        FieldNode showUses = requireField(cn, "showUses", KEY_MAPPING_DESC);
        requireField(cn, "UID", IDENTIFIER_DESC);
        requireField(cn, "jeiRuntime", JEI_RUNTIME_DESC);

        MethodNode clinit = requireMethod(cn, "<clinit>", "()V");
        MethodNode onRuntimeAvailable = requireMethod(cn, "onRuntimeAvailable", "(" + JEI_RUNTIME_DESC + ")V");

        boolean fieldsFinal = ((showRecipe.access & Opcodes.ACC_FINAL) != 0)
                || ((showUses.access & Opcodes.ACC_FINAL) != 0);
        boolean clinitHasLookup = callsKeyAccessor(clinit);
        boolean runtimeHasLookup = callsKeyAccessor(onRuntimeAvailable);

        if (!fieldsFinal && !clinitHasLookup && runtimeHasLookup) {
            return false;
        }

        // 1. Allow deferred static assignment from onRuntimeAvailable.
        showRecipe.access &= ~Opcodes.ACC_FINAL;
        showUses.access &= ~Opcodes.ACC_FINAL;

        // 2. Keep only UID initialization in <clinit>.
        clinit.instructions.clear();
        clinit.tryCatchBlocks.clear();
        clinit.localVariables = null;
        InsnList cl = clinit.instructions;
        cl.add(new LdcInsnNode("patchouli"));
        cl.add(new LdcInsnNode("patchouli"));
        cl.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                IDENTIFIER,
                "fromNamespaceAndPath",
                "(Ljava/lang/String;Ljava/lang/String;)" + IDENTIFIER_DESC,
                false));
        cl.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "UID", IDENTIFIER_DESC));
        cl.add(new InsnNode(Opcodes.RETURN));
        clinit.maxStack = 2;
        clinit.maxLocals = 0;

        // 3. Resolve JEI keybindings inside onRuntimeAvailable (post-RegisterKeyMappingsEvent).
        onRuntimeAvailable.instructions.clear();
        onRuntimeAvailable.tryCatchBlocks.clear();
        onRuntimeAvailable.localVariables = null;
        InsnList il = onRuntimeAvailable.instructions;
        LabelNode lWarn = new LabelNode();
        LabelNode lDone = new LabelNode();

        // jeiRuntime = runtime;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "jeiRuntime", JEI_RUNTIME_DESC));

        // Map allKeys = AccessorKeyMapping.getAllKeyMappings();
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                ACCESSOR,
                "getAllKeyMappings",
                "()Ljava/util/Map;",
                true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // showRecipe = (KeyMapping) allKeys.get("key.jei.showRecipe");
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("key.jei.showRecipe"));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "java/util/Map",
                "get",
                "(Ljava/lang/Object;)Ljava/lang/Object;",
                true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, KEY_MAPPING));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "showRecipe", KEY_MAPPING_DESC));

        // showUses = (KeyMapping) allKeys.get("key.jei.showUses");
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new LdcInsnNode("key.jei.showUses"));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "java/util/Map",
                "get",
                "(Ljava/lang/Object;)Ljava/lang/Object;",
                true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, KEY_MAPPING));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "showUses", KEY_MAPPING_DESC));

        // if (showRecipe == null || showUses == null) LOGGER.warn(...);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "showRecipe", KEY_MAPPING_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lWarn));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "showUses", KEY_MAPPING_DESC));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lDone));

        il.add(lWarn);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { "java/util/Map" }, 0, null));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PATCHOULI_API, "LOGGER", LOGGER_DESC));
        il.add(new LdcInsnNode("Could not locate JEI keybindings, lookups in books may not work"));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                "org/apache/logging/log4j/Logger",
                "warn",
                "(Ljava/lang/String;)V",
                true));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        onRuntimeAvailable.maxStack = 2;
        onRuntimeAvailable.maxLocals = 3;

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(p, out);
        return true;
    }

    public static void main(String[] args) throws Exception {
        boolean changed = patchPlugin(Path.of(args[0]));
        System.out.println(changed ? "1" : "0");
    }
}
"""


def find_asm_cp(asm_dir_arg: str | None) -> str:
    candidates: list[Path] = []
    if asm_dir_arg:
        candidates.append(Path(asm_dir_arg))
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.append(Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(j) for j in base.rglob("*.jar"))
            if any("asm-tree" in j for j in jars) and any("asm-util" in j for j in jars):
                return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM jars (asm, asm-tree, asm-util); pass --asm-dir")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("OALGO_JAVAC_EXE") or shutil.which("javac")
    java = os.environ.get("OALGO_JAVA_EXE") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\oalgocraft\_build")):
        if root.is_dir():
            for jc in sorted(root.rglob("javac.exe"), reverse=True):
                jv = jc.with_name("java.exe")
                if jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK javac/java not found")


def compile_helper(tmp: Path, asm_cp: str, javac: str) -> str:
    src = tmp / "PatchPatchouliJeiKeys.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}")
    return f"{asm_cp}{os.pathsep}{tmp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
        elif p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                try:
                    with zipfile.ZipFile(cand, "r") as z:
                        if PLUGIN_CLASS not in z.namelist():
                            continue
                except zipfile.BadZipFile:
                    continue
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    out.append(rp)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, cp: str, java: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if PLUGIN_CLASS not in z.namelist():
            raise RuntimeError(f"Expected {PLUGIN_CLASS} not found in {jar_path}")
        raw_plugin = z.read(PLUGIN_CLASS)

    f_plugin = tmp / "PatchouliJeiPlugin.class"
    f_plugin.write_bytes(raw_plugin)

    res = subprocess.run(
        [java, "-cp", cp, "PatchPatchouliJeiKeys", str(f_plugin)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    changed = res.stdout.strip() == "1"
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (Patchouli JEI keybindings)")
        return 1

    patched_bytes = f_plugin.read_bytes()
    out_fd, out_name = tempfile.mkstemp(prefix=".p3i_patchouli_jei_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = patched_bytes if info.filename == PLUGIN_CLASS else zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        print(
            f"PATCHED: {jar_path} ("
            f"PatchouliJeiPlugin {len(raw_plugin)}->{len(patched_bytes)}B)"
        )
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or Patchouli jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        javac, java = find_jdk()
        with tempfile.TemporaryDirectory(prefix="p3i_patchouli_jei_") as td:
            cp = compile_helper(Path(td), asm_cp, javac)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, java, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
