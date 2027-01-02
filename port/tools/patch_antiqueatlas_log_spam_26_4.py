#!/usr/bin/env python3
"""Idempotent ASM patcher downgrading repetitive AntiqueAtlas INFO log spam to DEBUG.

Targets `AntiqueAtlas-Suite-26.4.jar`:
  1. `hunternif.mc.impl.atlas.client.TileTextureMap.autoRegister`
     - Downgrades `Log.info("Auto-registered standard texture set for biome ...")` -> `Log.debug(...)`.
  2. `hunternif.mc.impl.atlas.client.TextureConfig.lambda$apply$0`
     - Downgrades `Log.info("Loaded texture ...")` -> `Log.debug(...)`.
  3. `hunternif.mc.impl.atlas.client.TextureSetConfig.lambda$apply$0`
     - Downgrades `Log.info("Loaded texture set ...")` & `Log.info("Loaded water texture ...")` -> `Log.debug(...)`.
  4. `hunternif.mc.impl.atlas.client.TileTextureConfig.lambda$apply$0`
     - Downgrades `Log.info("Loaded tile ...")` -> `Log.debug(...)`.
  5. `hunternif.mc.impl.atlas.structure.JigsawConfig.{lambda$apply$1,lambda$load$0}`
     - Downgrades `AntiqueAtlas.LOG.info("Apply/Found structure piece config: ...")` -> `Logger.debug(...)`.
  6. `hunternif.mc.impl.atlas.core.{AtlasData,WorldData}.syncToPlayer`,
     `hunternif.mc.impl.atlas.marker.MarkersData.{save,createAndSaveMarker,syncToPlayer}`,
     `hunternif.mc.impl.atlas.util.RenderedImageScanned.redrawToBuffer`
     - Downgrades repetitive per-sync, per-autosave, and per-scanline `Log.info(...)` -> `Log.debug(...)`.

Preserves all WARN/ERROR/FATAL calls and user-initiated export INFO messages (`GuiAtlas`, `ExportImageUtil`).

Usage:
  python port/tools/patch_antiqueatlas_log_spam_26_4.py --check <jar-or-mods-dir>
  python port/tools/patch_antiqueatlas_log_spam_26_4.py --apply <jar-or-mods-dir>
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

DEFAULT_JAR_NAME = "AntiqueAtlas-Suite-26.4.jar"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "hunternif/mc/impl/atlas/client/TileTextureMap.class",
    "hunternif/mc/impl/atlas/client/TextureConfig.class",
    "hunternif/mc/impl/atlas/client/TextureSetConfig.class",
    "hunternif/mc/impl/atlas/client/TileTextureConfig.class",
    "hunternif/mc/impl/atlas/structure/JigsawConfig.class",
    "hunternif/mc/impl/atlas/core/AtlasData.class",
    "hunternif/mc/impl/atlas/core/WorldData.class",
    "hunternif/mc/impl/atlas/marker/MarkersData.class",
    "hunternif/mc/impl/atlas/util/RenderedImageScanned.class",
)

JAVA_ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAntiqueAtlasLogSpam26_4 {
    static final String LOG_OWNER = "hunternif/mc/impl/atlas/util/Log";
    static final String LOG_DESC = "(Ljava/lang/String;[Ljava/lang/Object;)V";
    static final String LOG4J_OWNER = "org/apache/logging/log4j/Logger";
    static final String LOG4J_DESC = "(Ljava/lang/String;)V";

    static final Map<String, Set<String>> TARGET_METHODS = Map.of(
        "hunternif/mc/impl/atlas/client/TileTextureMap", Set.of("autoRegister"),
        "hunternif/mc/impl/atlas/client/TextureConfig", Set.of("lambda$apply$0"),
        "hunternif/mc/impl/atlas/client/TextureSetConfig", Set.of("lambda$apply$0"),
        "hunternif/mc/impl/atlas/client/TileTextureConfig", Set.of("lambda$apply$0"),
        "hunternif/mc/impl/atlas/structure/JigsawConfig", Set.of("lambda$apply$1", "lambda$load$0"),
        "hunternif/mc/impl/atlas/core/AtlasData", Set.of("syncToPlayer"),
        "hunternif/mc/impl/atlas/core/WorldData", Set.of("syncToPlayer"),
        "hunternif/mc/impl/atlas/marker/MarkersData", Set.of("save", "createAndSaveMarker", "syncToPlayer"),
        "hunternif/mc/impl/atlas/util/RenderedImageScanned", Set.of("redrawToBuffer")
    );

    static boolean matchesLogCall(MethodInsnNode mi, String methodName) {
        if (mi.getOpcode() == Opcodes.INVOKESTATIC
            && LOG_OWNER.equals(mi.owner)
            && LOG_DESC.equals(mi.desc)
            && methodName.equals(mi.name)) {
            return true;
        }
        if (mi.getOpcode() == Opcodes.INVOKEINTERFACE
            && LOG4J_OWNER.equals(mi.owner)
            && LOG4J_DESC.equals(mi.desc)
            && methodName.equals(mi.name)) {
            return true;
        }
        return false;
    }

    static void verifyClass(byte[] bytes, String label) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), 0);
        if (vn.version > Opcodes.V25) {
            throw new IllegalStateException("Class major > JAVA_25 in " + label + ": " + vn.version);
        }
        Set<String> fields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + f.name + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!methods.add(m.name + ":" + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
                analyzer.analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                    "BasicVerifier failed in " + label + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static int[] inspectClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        Set<String> wanted = TARGET_METHODS.get(cn.name);
        if (wanted == null) {
            throw new IllegalArgumentException("Unexpected class: " + cn.name);
        }
        int infoCount = 0;
        int debugCount = 0;
        Set<String> foundMethods = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            if (!wanted.contains(mn.name)) {
                continue;
            }
            foundMethods.add(mn.name);
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi) {
                    if (matchesLogCall(mi, "info")) {
                        infoCount++;
                    } else if (matchesLogCall(mi, "debug")) {
                        debugCount++;
                    }
                }
            }
        }
        if (foundMethods.size() != wanted.size()) {
            throw new IllegalStateException(
                "Missing expected target methods in " + cn.name + ": expected=" + wanted + " found=" + foundMethods);
        }
        return new int[] { infoCount, debugCount };
    }

    static byte[] patchClass(byte[] raw) {
        int[] counts = inspectClass(raw);
        if (counts[0] == 0) {
            if (counts[1] <= 0) {
                throw new IllegalStateException("Neither info nor debug logging calls found in target methods");
            }
            return null;
        }
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        final String[] ownerHolder = { null };
        final int[] rewritten = { 0 };
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            private Set<String> wanted;

            @Override
            public void visit(int version, int access, String name, String sig, String superName, String[] itfs) {
                ownerHolder[0] = name;
                wanted = TARGET_METHODS.get(name);
                super.visit(version, access, name, sig, superName, itfs);
            }

            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                MethodVisitor mv = super.visitMethod(access, name, desc, sig, ex);
                if (wanted == null || !wanted.contains(name)) {
                    return mv;
                }
                return new MethodVisitor(Opcodes.ASM9, mv) {
                    @Override
                    public void visitMethodInsn(int opcode, String owner, String mName, String mDesc, boolean isItf) {
                        if ("info".equals(mName)
                            && ((opcode == Opcodes.INVOKESTATIC && LOG_OWNER.equals(owner) && LOG_DESC.equals(mDesc))
                                || (opcode == Opcodes.INVOKEINTERFACE && LOG4J_OWNER.equals(owner) && LOG4J_DESC.equals(mDesc)))) {
                            rewritten[0]++;
                            super.visitMethodInsn(opcode, owner, "debug", mDesc, isItf);
                            return;
                        }
                        super.visitMethodInsn(opcode, owner, mName, mDesc, isItf);
                    }
                };
            }
        };
        cr.accept(cv, 0);
        if (rewritten[0] != counts[0]) {
            throw new IllegalStateException(
                "Expected " + counts[0] + " rewrites in " + ownerHolder[0] + ", got " + rewritten[0]);
        }
        byte[] out = cw.toByteArray();
        verifyClass(out, ownerHolder[0]);
        int[] after = inspectClass(out);
        if (after[0] != 0 || after[1] < counts[0]) {
            throw new IllegalStateException("Post-check failed for " + ownerHolder[0]);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        String op = args[0];
        Path workDir = Path.of(args[1]);
        int pending = 0;
        int patched = 0;
        int totalDebug = 0;

        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path inPath = workDir.resolve("in").resolve(rel);
            byte[] raw = Files.readAllBytes(inPath);
            if ("check".equals(op)) {
                int[] counts = inspectClass(raw);
                if (counts[0] > 0 || counts[1] <= 0) {
                    pending++;
                    System.out.println("PENDING " + rel + " info=" + counts[0] + " debug=" + counts[1]);
                } else {
                    totalDebug += counts[1];
                }
            } else if ("apply".equals(op)) {
                byte[] out = patchClass(raw);
                if (out != null) {
                    Path outPath = workDir.resolve("out").resolve(rel);
                    Files.createDirectories(outPath.getParent());
                    Files.write(outPath, out);
                    patched++;
                }
            } else {
                throw new IllegalArgumentException("Unknown op: " + op);
            }
        }

        if ("check".equals(op)) {
            if (pending == 0) {
                System.out.println("CHECK_OK sites=" + totalDebug);
                System.exit(0);
            } else {
                System.out.println("CHECK_PENDING classes=" + pending);
                System.exit(1);
            }
        } else {
            System.out.println("APPLY_DONE patched_classes=" + patched);
        }
    }
}
"""


def resolve_jar(path: Path) -> Path:
    if path.is_dir():
        return path / DEFAULT_JAR_NAME
    return path


def _write_entry(zout: zipfile.ZipFile, zi: zipfile.ZipInfo, data: bytes) -> None:
    low = zi.filename.lower()
    is_jij = low.startswith("meta-inf/jarjar/") and low.endswith(".jar")
    comp = (
        zipfile.ZIP_STORED
        if (zi.is_dir() or is_jij or zi.compress_type == zipfile.ZIP_STORED)
        else zipfile.ZIP_DEFLATED
    )
    out_zi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
    out_zi.compress_type = comp
    out_zi.external_attr = zi.external_attr
    out_zi.create_system = zi.create_system
    out_zi.comment = zi.comment
    out_zi.extra = b""
    if comp == zipfile.ZIP_STORED:
        out_zi.file_size = len(data)
        out_zi.compress_size = len(data)
        out_zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_STORED)
    else:
        zout.writestr(out_zi, data, compress_type=zipfile.ZIP_DEFLATED)


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                if zi.filename in seen:
                    raise RuntimeError(f"Duplicate entry in source JAR {jar_path.name}: {zi.filename}")
                seen.add(zi.filename)
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                _write_entry(zout, zi, data)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten JAR {jar_path.name}")
            bad_jij = [
                i.filename
                for i in zchk.infolist()
                if i.filename.lower().startswith("meta-inf/jarjar/")
                and i.filename.lower().endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
            if bad_jij:
                raise RuntimeError(f"Non-ZIP_STORED JiJ entries in {jar_path.name}: {bad_jij}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def run_asm(jar_path: Path, op: str, asm_dir: str | None) -> tuple[int, dict[str, bytes], str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    sep = ";" if sys.platform == "win32" else ":"

    with tempfile.TemporaryDirectory(prefix="aa_log_spam_") as td:
        wd = Path(td)
        src = wd / "PatchAntiqueAtlasLogSpam26_4.java"
        src.write_text(JAVA_ASM_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            missing = [c for c in TARGET_CLASSES if c not in names]
            if missing:
                raise RuntimeError(f"{jar_path.name}: missing target classes {missing}")
            for rel in TARGET_CLASSES:
                dest = wd / "in" / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

        cmd = [java, "-cp", f"{wd}{sep}{asm_cp}", "PatchAntiqueAtlasLogSpam26_4", op, str(wd), *TARGET_CLASSES]
        res = subprocess.run(cmd, capture_output=True, text=True)
        out_text = (res.stdout + res.stderr).strip()
        replacements: dict[str, bytes] = {}
        if op == "apply":
            if res.returncode != 0:
                raise RuntimeError(f"ASM apply failed (rc={res.returncode}): {out_text}")
            out_root = wd / "out"
            for rel in TARGET_CLASSES:
                p = out_root / rel
                if p.is_file():
                    replacements[rel] = p.read_bytes()
        return res.returncode, replacements, out_text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff all AntiqueAtlas spam sites are DEBUG")
    mode.add_argument("--apply", action="store_true", help="Downgrade AntiqueAtlas INFO spam sites to DEBUG in place")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    ap.add_argument("target", type=Path, help="Path to AntiqueAtlas-Suite-26.4.jar or mods directory")
    ns = ap.parse_args()

    jar_path = resolve_jar(ns.target)
    if not jar_path.is_file():
        print(f"MISSING {jar_path}", file=sys.stderr)
        return 1

    if ns.check:
        rc, _, msg = run_asm(jar_path, "check", ns.asm_dir)
        print(f"CHECK {jar_path.name}: {msg}")
        return 0 if rc == 0 else 1

    _, replacements, msg = run_asm(jar_path, "apply", ns.asm_dir)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}: {msg}")
        return 0
    _rewrite_jar(jar_path, replacements)
    print(f"PATCHED {jar_path.name}: {len(replacements)} classes updated ({msg})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
