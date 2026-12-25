#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x + JSON patcher for arphex-26.4.jar (#3623/#3654).

Fixes residual worldgen/chunkgen stall & falling-block issues missed by #597:
1. Data: data/arphex/dimension/the_crawling.json replaces residual
   `"result_state": "minecraft:red_sand"` -> `"result_state": "minecraft:red_sandstone"`
   (eliminates cave overhang FallingBlockEntity avalanches in decadent_desert).
2. ASM: net/arphex/procedures/ArphexJigsawOnTickUpdateProcedure adds
   oalgo$setBlockIfLoaded(LevelAccessor, BlockPos, BlockState, int)Z guarding
   hasChunk(pos.getX() >> 4, pos.getZ() >> 4) and forcing flag 18
   (UPDATE_CLIENTS | UPDATE_KNOWN_SHAPE), rewriting all 53 setBlock(..., 3) sites.
3. ASM: net/arphex/procedures/DimensionTickProcedure adds the same
   oalgo$setBlockIfLoaded guard, rewriting all 16 setBlock(..., 3) sites.
4. ASM: net/arphex/world/features/StructureFeature.place changes
   StructureTemplate.placeInWorld(..., 2) -> BIPUSH 18 (adds UPDATE_KNOWN_SHAPE).

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS (no COMPUTE_FRAMES),
explicit FrameNodes on new helpers, CheckClassAdapter + BasicVerifier, and real
HotSpot JVM verification via `java -Xverify:all`. Preserves META-INF/jarjar/*.jar
as ZIP_STORED with deterministic timestamps.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ASM_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm")
DEFAULT_JDK_BIN = Path(r"C:\oalgocraft\_build\jdk25\bin")
DEFAULT_MC_LIB_DIR = Path(r"C:\oalgocraft\_tech_lab_server\libraries")
DEFAULT_TARGET_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\arphex-26.4.jar")
DETERMINISTIC_ZIP_DATE = (2026, 1, 1, 0, 0, 0)

DIMENSION_JSON = "data/arphex/dimension/the_crawling.json"
OLD_RED_SAND = '"result_state": "minecraft:red_sand"'
NEW_RED_SAND = '"result_state": "minecraft:red_sandstone"'

JAVA_PATCHER = r"""
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchArphexWgPortals {
    static final String LA = "net/minecraft/world/level/LevelAccessor";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String V3I = "net/minecraft/core/Vec3i";
    static final String BS = "net/minecraft/world/level/block/state/BlockState";
    static final String ST = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate";
    static final String HELPER = "oalgo$setBlockIfLoaded";
    static final String HELPER_DESC = "(L" + LA + ";L" + BP + ";L" + BS + ";I)Z";
    static final String SET_BLOCK_DESC = "(L" + BP + ";L" + BS + ";I)Z";
    static final String PLACE_DESC = "(Lnet/minecraft/world/level/ServerLevelAccessor;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;Lnet/minecraft/util/RandomSource;I)Z";

    static void addHelper(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (HELPER.equals(mn.name) && HELPER_DESC.equals(mn.desc)) return;
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC, HELPER, HELPER_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode loaded = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3I, "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, V3I, "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LA, "hasChunk", "(II)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, loaded));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(loaded);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LA, "setBlock", SET_BLOCK_DESC, true));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 4;
        cn.methods.add(mn);
    }

    static int patchSetBlocks(ClassNode cn, String owner) {
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            if (HELPER.equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode min && insn.getOpcode() == Opcodes.INVOKEINTERFACE
                        && LA.equals(min.owner) && "setBlock".equals(min.name) && SET_BLOCK_DESC.equals(min.desc)) {
                    AbstractInsnNode prev = insn.getPrevious();
                    while (prev != null && (prev instanceof LabelNode || prev instanceof LineNumberNode)) {
                        prev = prev.getPrevious();
                    }
                    if (prev != null && prev.getOpcode() == Opcodes.ICONST_3) {
                        mn.instructions.set(prev, new IntInsnNode(Opcodes.BIPUSH, 18));
                    }
                    mn.instructions.set(insn, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, HELPER, HELPER_DESC, false));
                    changed++;
                }
                insn = next;
            }
        }
        if (changed > 0) addHelper(cn);
        return changed;
    }

    static int patchStructureFeature(ClassNode cn) {
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            if (!"place".equals(mn.name)) continue;
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = insn.getNext();
                if (insn instanceof MethodInsnNode min && insn.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && ST.equals(min.owner) && "placeInWorld".equals(min.name) && PLACE_DESC.equals(min.desc)) {
                    AbstractInsnNode prev = insn.getPrevious();
                    while (prev != null && (prev instanceof LabelNode || prev instanceof LineNumberNode)) {
                        prev = prev.getPrevious();
                    }
                    if (prev != null && prev.getOpcode() == Opcodes.ICONST_2) {
                        mn.instructions.set(prev, new IntInsnNode(Opcodes.BIPUSH, 18));
                        changed++;
                    }
                }
                insn = next;
            }
        }
        return changed;
    }

    static void verifyAsm(byte[] bytes, String clsName) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        String[] targets = {
            "net/arphex/procedures/ArphexJigsawOnTickUpdateProcedure.class",
            "net/arphex/procedures/DimensionTickProcedure.class",
            "net/arphex/world/features/StructureFeature.class"
        };
        int totalChanges = 0;
        int alreadyPatched = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            for (String entryName : targets) {
                ZipEntry ze = zf.getEntry(entryName);
                if (ze == null) throw new FileNotFoundException("Missing required entry: " + entryName);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) {
                    orig = is.readAllBytes();
                }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                int c = 0;
                if (entryName.endsWith("StructureFeature.class")) {
                    c = patchStructureFeature(cn);
                    if (c == 0) {
                        boolean has18 = false;
                        for (MethodNode mn : cn.methods) {
                            if ("place".equals(mn.name)) {
                                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                                    if (n instanceof MethodInsnNode min && ST.equals(min.owner) && "placeInWorld".equals(min.name)) {
                                        AbstractInsnNode p = n.getPrevious();
                                        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode)) p = p.getPrevious();
                                        if (p instanceof IntInsnNode iin && iin.getOpcode() == Opcodes.BIPUSH && iin.operand == 18) has18 = true;
                                    }
                                }
                            }
                        }
                        if (!has18) throw new IllegalStateException("Unexpected StructureFeature bytecode!");
                        alreadyPatched++;
                    }
                } else {
                    c = patchSetBlocks(cn, cn.name);
                    if (c == 0) {
                        boolean hasHelper = cn.methods.stream().anyMatch(m -> HELPER.equals(m.name) && HELPER_DESC.equals(m.desc));
                        if (!hasHelper) throw new IllegalStateException("Unexpected class bytecode (0 setBlock & no helper): " + entryName);
                        alreadyPatched++;
                    }
                }
                if (c > 0) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    verifyAsm(out, cn.name);
                    totalChanges += c;
                    System.out.println("PATCHED " + entryName + " sites=" + c + " bytes=" + out.length);
                    if ("apply".equals(mode)) {
                        Path dest = outDir.resolve(entryName);
                        Files.createDirectories(dest.getParent());
                        Files.write(dest, out);
                    }
                } else {
                    verifyAsm(orig, cn.name);
                    System.out.println("ALREADY_PATCHED " + entryName);
                }
            }
        }
        System.out.println("ASM_SUMMARY changes=" + totalChanges + " already=" + alreadyPatched);
    }
}
"""

JAVA_JVM_VERIFY = r"""
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyClasses {
    public static void main(String[] args) throws Exception {
        List<URL> urls = new ArrayList<>();
        for (int i = 0; i < args.length; i++) {
            if ("--classes".equals(args[i])) {
                String[] names = args[i + 1].split(",");
                try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), ClassLoader.getPlatformClassLoader())) {
                    int ok = 0;
                    for (String n : names) {
                        Class<?> c = Class.forName(n, false, cl);
                        c.getDeclaredMethods();
                        ok++;
                    }
                    System.out.println("JVM_VERIFY_OK classes=" + ok);
                }
                return;
            }
            Path p = Paths.get(args[i]);
            if (Files.isDirectory(p)) {
                try (var stream = Files.walk(p)) {
                    for (Path f : stream.filter(x -> x.toString().endsWith(".jar")).toList()) {
                        urls.add(f.toUri().toURL());
                    }
                }
            } else if (Files.exists(p)) {
                urls.add(p.toUri().toURL());
            }
        }
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_asm_cp(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    if not jars:
        raise FileNotFoundError(f"No OW2 ASM jars under {asm_dir}")
    return os.pathsep.join(jars)


def patch_json(jar_path: Path) -> dict[str, bytes]:
    updates: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        if DIMENSION_JSON not in zf.namelist():
            raise KeyError(f"Missing required entry: {DIMENSION_JSON}")
        txt = zf.read(DIMENSION_JSON).decode("utf-8")
        old_n = txt.count(OLD_RED_SAND)
        if old_n > 0:
            new_txt = txt.replace(OLD_RED_SAND, NEW_RED_SAND)
            updates[DIMENSION_JSON] = new_txt.encode("utf-8")
            print(f"JSON_PATCH {DIMENSION_JSON} red_sand->{old_n}x red_sandstone")
        elif NEW_RED_SAND in txt:
            print(f"JSON_ALREADY_PATCHED {DIMENSION_JSON}")
        else:
            raise ValueError(f"Neither old nor new red_sand state found in {DIMENSION_JSON}")
    return updates


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
        seen = set()
        for info in zin.infolist():
            name = info.filename
            seen.add(name)
            data = updates[name] if name in updates else zin.read(name)
            zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DATE)
            zi.external_attr = info.external_attr
            is_jij = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
            zi.compress_type = zipfile.ZIP_STORED if (is_jij or info.is_dir()) else zipfile.ZIP_DEFLATED
            zout.writestr(zi, data)
        for name in sorted(updates):
            if name not in seen:
                zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_DATE)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, updates[name])
    os.replace(tmp_path, jar_path)


def check_jar_health(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"testzip failed on entry: {bad}")
        bad_jij = [
            info.filename for info in zf.infolist()
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
            and info.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jij:
            raise RuntimeError(f"Compressed JiJ entries: {bad_jij}")


def run_jvm_verify(jar_path: Path, jdk_bin: Path, mc_lib_dir: Path, td: Path) -> str:
    src = td / "VerifyClasses.java"
    src.write_text(JAVA_JVM_VERIFY, encoding="utf-8")
    subprocess.check_call([str(jdk_bin / "javac.exe"), str(src)])
    classes = ",".join([
        "net.arphex.procedures.ArphexJigsawOnTickUpdateProcedure",
        "net.arphex.procedures.DimensionTickProcedure",
        "net.arphex.world.features.StructureFeature",
    ])
    out = subprocess.check_output(
        [
            str(jdk_bin / "java.exe"),
            "-Xverify:all",
            "-cp", str(td),
            "VerifyClasses",
            str(jar_path),
            str(mc_lib_dir),
            "--classes", classes,
        ],
        text=True,
    )
    print(out.strip())
    return out.strip()


def process_jar(jar_path: Path, mode: str, asm_dir: Path, jdk_bin: Path, mc_lib_dir: Path, verify_jvm: bool) -> int:
    json_updates = patch_json(jar_path)
    asm_cp = find_asm_cp(asm_dir)
    with tempfile.TemporaryDirectory(prefix="arphex_wgp_") as td_s:
        td = Path(td_s)
        patcher_src = td / "PatchArphexWgPortals.java"
        patcher_src.write_text(JAVA_PATCHER, encoding="utf-8")
        out_dir = td / "out"
        subprocess.check_call([str(jdk_bin / "javac.exe"), "-cp", asm_cp, str(patcher_src)])
        out = subprocess.check_output(
            [str(jdk_bin / "java.exe"), "-cp", f"{td}{os.pathsep}{asm_cp}", "PatchArphexWgPortals", mode, str(jar_path), str(out_dir)],
            text=True,
        )
        print(out.strip())
        asm_changes = 0
        for line in out.splitlines():
            if line.startswith("ASM_SUMMARY changes="):
                asm_changes = int(line.split("changes=")[1].split()[0])
        asm_updates: dict[str, bytes] = {}
        if mode == "apply" and out_dir.exists():
            for f in sorted(out_dir.rglob("*.class")):
                rel = f.relative_to(out_dir).as_posix()
                asm_updates[rel] = f.read_bytes()
        pending = len(json_updates) + (1 if asm_changes > 0 else 0)
        if mode == "apply" and (json_updates or asm_updates):
            rewrite_jar(jar_path, {**json_updates, **asm_updates})
            check_jar_health(jar_path)
            if verify_jvm:
                run_jvm_verify(jar_path, jdk_bin, mc_lib_dir, td)
            print(f"APPLIED entries={len(json_updates)+len(asm_updates)} sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        elif mode == "apply":
            check_jar_health(jar_path)
            if verify_jvm:
                run_jvm_verify(jar_path, jdk_bin, mc_lib_dir, td)
            print(f"NO-OP sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return pending


def run_self_test(jar_path: Path, asm_dir: Path, jdk_bin: Path, mc_lib_dir: Path) -> None:
    print("=== SELF-TEST arphex_wg_portals ===")
    with tempfile.TemporaryDirectory(prefix="arphex_wgp_st_") as td_s:
        td = Path(td_s)
        c1, c2 = td / "a1.jar", td / "a2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        p1 = process_jar(c1, "apply", asm_dir, jdk_bin, mc_lib_dir, True)
        h1 = sha256_file(c1)
        p_chk = process_jar(c1, "check", asm_dir, jdk_bin, mc_lib_dir, False)
        p_app = process_jar(c1, "apply", asm_dir, jdk_bin, mc_lib_dir, False)
        h1b = sha256_file(c1)
        assert p_chk == 0 and p_app == 0 and h1 == h1b, f"IDEM failed: {p_chk} {p_app} {h1} {h1b}"
        process_jar(c2, "apply", asm_dir, jdk_bin, mc_lib_dir, False)
        h2 = sha256_file(c2)
        assert h1 == h2, f"DET failed: {h1} != {h2}"
        neg = td / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zn:
            zn.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            process_jar(neg, "check", asm_dir, jdk_bin, mc_lib_dir, False)
        except Exception:
            neg_ok = True
        assert neg_ok, "NEG failed"
        print(f"SELF-TEST PASS pre_pending={p1} IDEM=True DET=True NEG=True testzip=None bad_jij=0 sha256={h1}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_TARGET_JAR)
    ap.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR)
    ap.add_argument("--jdk-bin", type=Path, default=DEFAULT_JDK_BIN)
    ap.add_argument("--mc-lib-dir", type=Path, default=DEFAULT_MC_LIB_DIR)
    ap.add_argument("--verify-jvm", action="store_true")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        run_self_test(args.jar, args.asm_dir, args.jdk_bin, args.mc_lib_dir)
        return 0
    mode = "check" if args.check else "apply"
    pending = process_jar(args.jar, mode, args.asm_dir, args.jdk_bin, args.mc_lib_dir, args.verify_jvm or mode == "apply")
    if args.check:
        print(f"CHECK_RESULT={'NEEDS_PATCH' if pending > 0 else 'CLEAN'} pending={pending}")
        return 1 if pending > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
