#!/usr/bin/env python3
"""
Idempotent MC 26.4 compatibility & safe-model patcher for the OPTIONAL Radiante
RTX client addon (`Gabrieli2806/Radiante`, GPL-3.0).

Patches applied deterministically:
1. Widens `META-INF/neoforge.mods.toml` version ranges from MC `26.4.1` /
   NeoForge `26.4.1.3-beta` to `minecraft = "[26.4,26.5)"` and
   `neoforge = "[26.4.0.32-beta,)"`.
2. Ensures Jar-in-Jar entries (`META-INF/jarjar/*.jar`) are stored uncompressed
   (`ZIP_STORED`) for NeoForge 26.4 JarJar loading.
3. Uses OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` +
   explicit `FrameNode`s) to:
   - Emit `com/g2806/radiante/client/render/OalgoSafeModelHelper.class` with
     `safeCollectParts(BlockStateModel, RandomSource, List)` wrapped in
     `try { ... } catch (Throwable ignored) {}`.
   - Redirect all 2-arg `BlockStateModel.collectParts(RandomSource, List)V`
     callsites in `EmissionTiles`, `BlockLooks` (DH LODs), and `EntityManager`
     so modded `DynamicBlockStateModel` implementations (e.g. RFToolsBuilder
     `ShieldBakedModel`) that reject NeoForge's default `Blocks.AIR` probe
     never crash Frame 1 in-world.

Usage:
    python port/tools/patch_optional_radiante_mc26_4_compat.py --check <radiante.jar>
    python port/tools/patch_optional_radiante_mc26_4_compat.py --apply <radiante.jar>
    python port/tools/patch_optional_radiante_mc26_4_compat.py --self-test <radiante.jar>
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

MODS_TOML = "META-INF/neoforge.mods.toml"
HELPER_ENTRY = "com/g2806/radiante/client/render/OalgoSafeModelHelper.class"
TARGET_CLASSES = (
    "com/g2806/radiante/client/render/EmissionTiles.class",
    "com/g2806/radiante/client/compat/distanthorizons/BlockLooks.class",
    "com/g2806/radiante/client/render/EntityManager.class",
    "com/g2806/radiante/client/render/TextureTracker.class",
)

OLD_NEOFORGE_RANGE = 'versionRange = "[26.4.1.3-beta,)"'
NEW_NEOFORGE_RANGE = 'versionRange = "[26.4.0.32-beta,)"'

OLD_MC_RANGE = 'versionRange = "[26.4.1]"'
NEW_MC_RANGE = 'versionRange = "[26.4,26.5)"'

JAVA_ASM_TOOL = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class RadianteSafeModelPatch {
    private static final String HELPER_INTERNAL = "com/g2806/radiante/client/render/OalgoSafeModelHelper";
    private static final String HELPER_ENTRY = HELPER_INTERNAL + ".class";
    private static final String BSM_OWNER = "net/minecraft/client/renderer/block/dispatch/BlockStateModel";
    private static final String BSM_NAME = "collectParts";
    private static final String BSM_DESC = "(Lnet/minecraft/util/RandomSource;Ljava/util/List;)V";
    private static final String SAFE_NAME = "safeCollectParts";
    private static final String SAFE_DESC =
            "(Lnet/minecraft/client/renderer/block/dispatch/BlockStateModel;Lnet/minecraft/util/RandomSource;Ljava/util/List;)V";
    private static final String BOUNDS_NAME = "isUploadInBounds";
    private static final String BOUNDS_DESC =
            "(Lcom/mojang/renderpearl/api/textures/GpuTexture;IIIII)Z";
    private static final String GPU_TEX_INTERNAL = "com/mojang/renderpearl/api/textures/GpuTexture";
    private static final String TEX_TRACKER_ENTRY = "com/g2806/radiante/client/render/TextureTracker.class";
    private static final String UPLOAD_REGION_NAME = "uploadRegion";
    private static final String UPLOAD_REGION_DESC =
            "(Lcom/mojang/renderpearl/api/textures/GpuTexture;Ljava/nio/ByteBuffer;IIIIIIII)V";

    private static final Set<String> COLLECT_TARGETS = Set.of(
            "com/g2806/radiante/client/render/EmissionTiles.class",
            "com/g2806/radiante/client/compat/distanthorizons/BlockLooks.class",
            "com/g2806/radiante/client/render/EntityManager.class"
    );

    public static byte[] buildHelperBytes() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                HELPER_INTERNAL, null, "java/lang/Object", null);

        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                SAFE_NAME, SAFE_DESC, null, null);
        mv.visitCode();
        Label lNonNull = new Label();
        Label lTryStart = new Label();
        Label lTryEnd = new Label();
        Label lCatch = new Label();
        Label lReturn = new Label();

        mv.visitTryCatchBlock(lTryStart, lTryEnd, lCatch, "java/lang/Throwable");

        // if (model == null) return;
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitJumpInsn(Opcodes.IFNONNULL, lNonNull);
        mv.visitInsn(Opcodes.RETURN);

        // try { model.collectParts(random, parts); }
        mv.visitLabel(lNonNull);
        mv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        mv.visitLabel(lTryStart);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, BSM_OWNER, BSM_NAME, BSM_DESC, true);
        mv.visitLabel(lTryEnd);
        mv.visitJumpInsn(Opcodes.GOTO, lReturn);

        // catch (Throwable ignored) {}
        mv.visitLabel(lCatch);
        mv.visitFrame(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"});
        mv.visitInsn(Opcodes.POP);

        mv.visitLabel(lReturn);
        mv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        // public static boolean isUploadInBounds(GpuTexture tex, int destX, int destY, int width, int height, int mip)
        MethodVisitor bm = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                BOUNDS_NAME, BOUNDS_DESC, null, null);
        bm.visitCode();
        Label lFalse = new Label();
        // if (tex == null || destX < 0 || destY < 0 || width <= 0 || height <= 0 || mip < 0) return false;
        bm.visitVarInsn(Opcodes.ALOAD, 0);
        bm.visitJumpInsn(Opcodes.IFNULL, lFalse);
        bm.visitVarInsn(Opcodes.ILOAD, 1);
        bm.visitJumpInsn(Opcodes.IFLT, lFalse);
        bm.visitVarInsn(Opcodes.ILOAD, 2);
        bm.visitJumpInsn(Opcodes.IFLT, lFalse);
        bm.visitVarInsn(Opcodes.ILOAD, 3);
        bm.visitJumpInsn(Opcodes.IFLE, lFalse);
        bm.visitVarInsn(Opcodes.ILOAD, 4);
        bm.visitJumpInsn(Opcodes.IFLE, lFalse);
        bm.visitVarInsn(Opcodes.ILOAD, 5);
        bm.visitJumpInsn(Opcodes.IFLT, lFalse);
        // if ((long) destX + (long) width > (long) tex.getWidth(mip)) return false;
        bm.visitVarInsn(Opcodes.ILOAD, 1);
        bm.visitInsn(Opcodes.I2L);
        bm.visitVarInsn(Opcodes.ILOAD, 3);
        bm.visitInsn(Opcodes.I2L);
        bm.visitInsn(Opcodes.LADD);
        bm.visitVarInsn(Opcodes.ALOAD, 0);
        bm.visitVarInsn(Opcodes.ILOAD, 5);
        bm.visitMethodInsn(Opcodes.INVOKEINTERFACE, GPU_TEX_INTERNAL, "getWidth", "(I)I", true);
        bm.visitInsn(Opcodes.I2L);
        bm.visitInsn(Opcodes.LCMP);
        bm.visitJumpInsn(Opcodes.IFGT, lFalse);
        // if ((long) destY + (long) height > (long) tex.getHeight(mip)) return false;
        bm.visitVarInsn(Opcodes.ILOAD, 2);
        bm.visitInsn(Opcodes.I2L);
        bm.visitVarInsn(Opcodes.ILOAD, 4);
        bm.visitInsn(Opcodes.I2L);
        bm.visitInsn(Opcodes.LADD);
        bm.visitVarInsn(Opcodes.ALOAD, 0);
        bm.visitVarInsn(Opcodes.ILOAD, 5);
        bm.visitMethodInsn(Opcodes.INVOKEINTERFACE, GPU_TEX_INTERNAL, "getHeight", "(I)I", true);
        bm.visitInsn(Opcodes.I2L);
        bm.visitInsn(Opcodes.LCMP);
        bm.visitJumpInsn(Opcodes.IFGT, lFalse);
        // return true;
        bm.visitInsn(Opcodes.ICONST_1);
        bm.visitInsn(Opcodes.IRETURN);
        // lFalse: return false;
        bm.visitLabel(lFalse);
        bm.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        bm.visitInsn(Opcodes.ICONST_0);
        bm.visitInsn(Opcodes.IRETURN);
        bm.visitMaxs(0, 0);
        bm.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static int countRawCalls(byte[] classBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(classBytes).accept(cn, 0);
        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi
                        && BSM_OWNER.equals(mi.owner)
                        && BSM_NAME.equals(mi.name)
                        && BSM_DESC.equals(mi.desc)) {
                    count++;
                }
            }
        }
        return count;
    }

    private static int countSafeCalls(byte[] classBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(classBytes).accept(cn, 0);
        int count = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi
                        && HELPER_INTERNAL.equals(mi.owner)
                        && SAFE_NAME.equals(mi.name)
                        && SAFE_DESC.equals(mi.desc)) {
                    count++;
                }
            }
        }
        return count;
    }

    private static byte[] patchClass(byte[] classBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(classBytes).accept(cn, 0);
        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi
                        && BSM_OWNER.equals(mi.owner)
                        && BSM_NAME.equals(mi.name)
                        && BSM_DESC.equals(mi.desc)) {
                    mi.setOpcode(Opcodes.INVOKESTATIC);
                    mi.owner = HELPER_INTERNAL;
                    mi.name = SAFE_NAME;
                    mi.desc = SAFE_DESC;
                    mi.itf = false;
                    changed = true;
                }
            }
        }
        if (!changed) {
            return classBytes;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean hasUploadGuard(byte[] classBytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(classBytes).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if (UPLOAD_REGION_NAME.equals(mn.name) && UPLOAD_REGION_DESC.equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && HELPER_INTERNAL.equals(mi.owner)
                            && BOUNDS_NAME.equals(mi.name)
                            && BOUNDS_DESC.equals(mi.desc)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static byte[] patchTextureTracker(byte[] classBytes) {
        if (hasUploadGuard(classBytes)) {
            return classBytes;
        }
        ClassNode cn = new ClassNode();
        new ClassReader(classBytes).accept(cn, 0);
        boolean found = false;
        for (MethodNode mn : cn.methods) {
            if (UPLOAD_REGION_NAME.equals(mn.name) && UPLOAD_REGION_DESC.equals(mn.desc)) {
                InsnList guard = new InsnList();
                LabelNode lProceed = new LabelNode();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                guard.add(new VarInsnNode(Opcodes.ILOAD, 5));
                guard.add(new VarInsnNode(Opcodes.ILOAD, 6));
                guard.add(new VarInsnNode(Opcodes.ILOAD, 7));
                guard.add(new VarInsnNode(Opcodes.ILOAD, 8));
                guard.add(new VarInsnNode(Opcodes.ILOAD, 9));
                guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_INTERNAL, BOUNDS_NAME, BOUNDS_DESC, false));
                guard.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(lProceed);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insert(guard);
                found = true;
                break;
            }
        }
        if (!found) {
            throw new IllegalStateException("TextureTracker.uploadRegion not found");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String jarPath = args[1];
        byte[] expectedHelper = buildHelperBytes();

        if ("check".equals(mode)) {
            try (ZipFile zf = new ZipFile(jarPath)) {
                ZipEntry he = zf.getEntry(HELPER_ENTRY);
                if (he == null) {
                    System.out.println("ASM_UNPATCHED: missing " + HELPER_ENTRY);
                    System.exit(1);
                }
                byte[] existingHelper = zf.getInputStream(he).readAllBytes();
                if (!Arrays.equals(existingHelper, expectedHelper)) {
                    System.out.println("ASM_UNPATCHED: helper bytecode mismatch");
                    System.exit(1);
                }
                int rawTotal = 0;
                int safeTotal = 0;
                for (String t : COLLECT_TARGETS) {
                    ZipEntry te = zf.getEntry(t);
                    if (te == null) {
                        System.out.println("ASM_ERROR: missing target " + t);
                        System.exit(2);
                    }
                    byte[] data = zf.getInputStream(te).readAllBytes();
                    rawTotal += countRawCalls(data);
                    safeTotal += countSafeCalls(data);
                }
                ZipEntry tte = zf.getEntry(TEX_TRACKER_ENTRY);
                if (tte == null) {
                    System.out.println("ASM_ERROR: missing target " + TEX_TRACKER_ENTRY);
                    System.exit(2);
                }
                boolean ttOk = hasUploadGuard(zf.getInputStream(tte).readAllBytes());
                if (rawTotal != 0 || safeTotal != COLLECT_TARGETS.size() || !ttOk) {
                    System.out.println("ASM_UNPATCHED: raw=" + rawTotal + " safe=" + safeTotal + " ttGuard=" + ttOk);
                    System.exit(1);
                }
                System.out.println("ASM_PATCHED: safe=" + safeTotal + " raw=0 ttGuard=true");
                System.exit(0);
            }
        } else if ("emit".equals(mode)) {
            Path outDir = Path.of(args[2]);
            Files.createDirectories(outDir);
            Path helperOut = outDir.resolve(HELPER_ENTRY);
            Files.createDirectories(helperOut.getParent());
            Files.write(helperOut, expectedHelper);

            try (ZipFile zf = new ZipFile(jarPath)) {
                for (String t : COLLECT_TARGETS) {
                    ZipEntry te = zf.getEntry(t);
                    if (te == null) {
                        System.err.println("ASM_ERROR: missing target " + t);
                        System.exit(2);
                    }
                    byte[] orig = zf.getInputStream(te).readAllBytes();
                    byte[] patched = patchClass(orig);
                    Path outFile = outDir.resolve(t);
                    Files.createDirectories(outFile.getParent());
                    Files.write(outFile, patched);
                }
                ZipEntry tte = zf.getEntry(TEX_TRACKER_ENTRY);
                if (tte == null) {
                    System.err.println("ASM_ERROR: missing target " + TEX_TRACKER_ENTRY);
                    System.exit(2);
                }
                byte[] ttPatched = patchTextureTracker(zf.getInputStream(tte).readAllBytes());
                Path ttOut = outDir.resolve(TEX_TRACKER_ENTRY);
                Files.createDirectories(ttOut.getParent());
                Files.write(ttOut, ttPatched);
            }
            System.out.println("ASM_EMITTED_OK");
            System.exit(0);
        } else {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
    }
}
"""


def is_jij_jar(name: str) -> bool:
    return name.startswith("META-INF/jarjar/") and name.endswith(".jar")


def find_java_bin(tool: str) -> str:
    exe = f"{tool}.exe" if os.name == "nt" else tool
    candidates = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(os.path.join(java_home, "bin", exe))
    candidates.append(os.path.join("C:\\oalgocraft\\_build\\jdk25\\bin", exe))
    for c in candidates:
        if os.path.isfile(c):
            return c
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Unable to locate {tool}; set JAVA_HOME")


def find_asm_classpath() -> str:
    search_roots = []
    gradle_home = os.environ.get("GRADLE_USER_HOME")
    if gradle_home:
        search_roots.append(os.path.join(gradle_home, "caches"))
    search_roots.append(os.path.join(os.path.expanduser("~"), ".gradle", "caches"))
    found: dict[str, str] = {}
    for root in search_roots:
        if not os.path.isdir(root):
            continue
        for prefix in ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9."):
            if prefix in found:
                continue
            pattern = os.path.join(root, "**", f"{prefix}*.jar")
            matches = [
                p for p in glob.glob(pattern, recursive=True)
                if not p.endswith("-sources.jar") and not p.endswith("-javadoc.jar")
            ]
            if matches:
                found[prefix] = sorted(matches)[-1]
    if "asm-9." not in found or "asm-tree-9." not in found:
        raise FileNotFoundError("Unable to locate OW2 ASM 9.x JARs in Gradle caches")
    return os.pathsep.join(found.values())


def run_asm_tool(mode: str, jar_path: str, out_dir: str | None = None) -> subprocess.CompletedProcess[str]:
    javac = find_java_bin("javac")
    java = find_java_bin("java")
    asm_cp = find_asm_classpath()

    tool_dir = os.path.join(tempfile.gettempdir(), "oalgo_radiante_asm_tool_v3")
    os.makedirs(tool_dir, exist_ok=True)
    src_file = os.path.join(tool_dir, "RadianteSafeModelPatch.java")
    cls_file = os.path.join(tool_dir, "RadianteSafeModelPatch.class")

    need_compile = not os.path.isfile(cls_file)
    if not need_compile and os.path.isfile(src_file):
        with open(src_file, "r", encoding="utf-8") as f:
            if f.read() != JAVA_ASM_TOOL:
                need_compile = True
    if need_compile:
        with open(src_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(JAVA_ASM_TOOL)
        res = subprocess.run(
            [javac, "-cp", asm_cp, src_file],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")

    cp = f"{tool_dir}{os.pathsep}{asm_cp}"
    cmd = [java, "-cp", cp, "RadianteSafeModelPatch", mode, jar_path]
    if out_dir is not None:
        cmd.append(out_dir)
    return subprocess.run(cmd, capture_output=True, text=True)


def check_jar(jar_path: str) -> tuple[bool, str, int]:
    """Return (already_patched, detail_message, exit_code)."""
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if MODS_TOML not in names:
            return False, f"missing {MODS_TOML}", 2
        toml = zf.read(MODS_TOML).decode("utf-8")
        has_new_nf = NEW_NEOFORGE_RANGE in toml
        has_new_mc = NEW_MC_RANGE in toml
        jij_ok = all(
            info.compress_type == zipfile.ZIP_STORED
            for info in zf.infolist()
            if is_jij_jar(info.filename)
        )

    asm_res = run_asm_tool("check", jar_path)
    if asm_res.returncode == 2:
        return False, asm_res.stdout.strip() or asm_res.stderr.strip(), 2
    asm_ok = asm_res.returncode == 0

    if has_new_nf and has_new_mc and jij_ok and asm_ok:
        return True, "MC 26.4 metadata + JIJ STORED + OalgoSafeModelHelper (3/3 callsites)", 0

    reasons = []
    if not has_new_nf:
        reasons.append("neoforge versionRange needs widening")
    if not has_new_mc:
        reasons.append("minecraft versionRange needs widening")
    if not jij_ok:
        reasons.append("META-INF/jarjar/*.jar not ZIP_STORED")
    if not asm_ok:
        reasons.append(asm_res.stdout.strip() or "ASM safe-model patch needed")
    return False, "; ".join(reasons), 1


def apply_jar(jar_path: str) -> int:
    patched, detail, rc = check_jar(jar_path)
    if rc == 2:
        print(f"ERROR: {detail}", file=sys.stderr)
        return 2
    if patched:
        print(f"OK (already applied): {jar_path} ({detail})")
        return 0

    with tempfile.TemporaryDirectory(prefix="radiante_asm_emit_") as emit_dir:
        emit_res = run_asm_tool("emit", jar_path, emit_dir)
        if emit_res.returncode != 0:
            print(f"ERROR: ASM emit failed: {emit_res.stdout} {emit_res.stderr}", file=sys.stderr)
            return emit_res.returncode

        overrides: dict[str, bytes] = {}
        with open(os.path.join(emit_dir, HELPER_ENTRY), "rb") as f:
            overrides[HELPER_ENTRY] = f.read()
        for target in TARGET_CLASSES:
            with open(os.path.join(emit_dir, target), "rb") as f:
                overrides[target] = f.read()

        with zipfile.ZipFile(jar_path, "r") as zf:
            if MODS_TOML not in zf.namelist():
                print(f"ERROR: {MODS_TOML} not found in {jar_path}", file=sys.stderr)
                return 2
            toml = zf.read(MODS_TOML).decode("utf-8")
            if OLD_NEOFORGE_RANGE not in toml and NEW_NEOFORGE_RANGE not in toml:
                print(f"ERROR: unexpected neoforge versionRange in {MODS_TOML}", file=sys.stderr)
                return 2
            if OLD_MC_RANGE not in toml and NEW_MC_RANGE not in toml:
                print(f"ERROR: unexpected minecraft versionRange in {MODS_TOML}", file=sys.stderr)
                return 2

            new_toml = toml.replace(OLD_NEOFORGE_RANGE, NEW_NEOFORGE_RANGE).replace(
                OLD_MC_RANGE, NEW_MC_RANGE
            )
            overrides[MODS_TOML] = new_toml.encode("utf-8")

            tmp_fd, tmp_path = tempfile.mkstemp(
                prefix=".radiante_patch_", suffix=".jar", dir=os.path.dirname(os.path.abspath(jar_path))
            )
            os.close(tmp_fd)
            try:
                seen_helper = False
                with zipfile.ZipFile(tmp_path, "w") as out_zf:
                    for info in zf.infolist():
                        if info.filename == HELPER_ENTRY:
                            seen_helper = True
                        data = overrides.get(info.filename)
                        if data is None:
                            data = zf.read(info.filename)
                        new_info = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
                        new_info.external_attr = info.external_attr
                        if is_jij_jar(info.filename) or info.filename.endswith("/"):
                            new_info.compress_type = zipfile.ZIP_STORED
                        else:
                            new_info.compress_type = info.compress_type
                        out_zf.writestr(new_info, data)
                    if not seen_helper:
                        h_info = zipfile.ZipInfo(filename=HELPER_ENTRY, date_time=(2026, 1, 1, 0, 0, 0))
                        h_info.compress_type = zipfile.ZIP_DEFLATED
                        out_zf.writestr(h_info, overrides[HELPER_ENTRY])
                with zipfile.ZipFile(tmp_path, "r") as verify_zf:
                    bad = verify_zf.testzip()
                    if bad is not None:
                        raise RuntimeError(f"testzip failed on {bad}")
            except Exception:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
                raise

    try:
        os.replace(tmp_path, jar_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    patched_after, detail_after, _ = check_jar(jar_path)
    if not patched_after:
        print(f"ERROR: post-apply verification failed: {detail_after}", file=sys.stderr)
        return 1
    print(f"APPLIED: {jar_path} ({detail_after})")
    return 0


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def self_test(jar_path: str) -> int:
    with tempfile.TemporaryDirectory(prefix="radiante_selftest_") as td:
        work1 = os.path.join(td, "rad1.jar")
        work2 = os.path.join(td, "rad2.jar")
        shutil.copy2(jar_path, work1)
        shutil.copy2(jar_path, work2)

        _, _, rc_before = check_jar(work1)
        rc_a1 = apply_jar(work1)
        ok_after, _, rc_after = check_jar(work1)
        h1 = sha256_file(work1)

        rc_a2 = apply_jar(work1)
        h1_idem = sha256_file(work1)

        rc_b1 = apply_jar(work2)
        h2 = sha256_file(work2)

        with zipfile.ZipFile(work1, "r") as zf:
            tz = zf.testzip()

        neg_jar = os.path.join(td, "neg.jar")
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = apply_jar(neg_jar)

        idem = (rc_a1 == 0 and rc_a2 == 0 and ok_after and rc_after == 0 and h1 == h1_idem)
        det = (rc_b1 == 0 and h1 == h2)
        neg_ok = (rc_neg == 2)
        print(
            f"SELF_TEST: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
            f"IDEM={idem} DET={det} NEG=rc{rc_neg} TESTZIP={tz} SHA256={h1}"
        )
        return 0 if (idem and det and neg_ok and tz is None) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch optional Radiante JAR for MC 26.4 NeoForge.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check if JAR is already patched (rc=0 if patched, 1 if not)")
    group.add_argument("--apply", action="store_true", help="Idempotently patch JAR in place")
    group.add_argument("--self-test", action="store_true", help="Run BEFORE/APPLY/IDEM/DET/NEG/testzip self-test on a temp copy")
    parser.add_argument("jar", help="Path to Radiante NeoForge JAR")
    args = parser.parse_args()

    if args.check:
        ok, detail, rc = check_jar(args.jar)
        print(f"{'PATCHED' if ok else 'UNPATCHED'}: {args.jar} ({detail})")
        return rc
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
