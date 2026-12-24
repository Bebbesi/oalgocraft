#!/usr/bin/env python3
"""
Idempotent OW2 ASM 9.x performance patcher for /boost Wave B2 (#3132):

1. CC-Suite-26.4.jar (`dan200/computercraft/shared/CommonHooks.onServerStarted`):
   - Eliminates forced `CreativeModeTabs.tryRebuildTabContents(...)` on every
     server/world start (-2,151.9 MB heap alloc, -98 CPU samples in techlab.jfr).
2. ImmersiveEngineering-Suite-26.4.jar
   (`flaxbeard/immersivepetroleum/common/CommonEventHandler.handleLubricatingMachines`):
   - Prepends O(1) `if (LubricatedHandler.lubricatedTiles.isEmpty()) return;`
     before `new HashSet()` + `iterator()` (-27.7 MB/tick-window alloc across
     all 36 dimensions when no machines are lubricated).
3. GlitchCore-Suite-26.4.jar
   (`sereneseasons/season/RandomUpdateHandler.onWorldTick`):
   - Short-circuits immediately after `ServerLevel` cast when
     `level.players().isEmpty() || !ModConfig.seasons.isDimensionWhitelisted(level.dimension())`
     (skips per-tick `SeasonHelper.getSeasonState` / `adjustWeatherFrequency`
     across 35/36 non-whitelisted or empty dimensions).

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + exact explicit
FrameNodes, preserves META-INF/jarjar/*.jar as ZIP_STORED, and validates
testzip() is None.

Usage:
    python port/tools/patch_swarm_v23_boost_wave_b2_26_4.py --check <jar>
    python port/tools/patch_swarm_v23_boost_wave_b2_26_4.py --apply <jar>
    python port/tools/patch_swarm_v23_boost_wave_b2_26_4.py --self-test <jar>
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

CC_ENTRY = "dan200/computercraft/shared/CommonHooks.class"
IP_ENTRY = "flaxbeard/immersivepetroleum/common/CommonEventHandler.class"
SS_ENTRY = "sereneseasons/season/RandomUpdateHandler.class"

JAVA_ASM_TOOL = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class WaveB2Patch {
    private static final String CC_ENTRY = "dan200/computercraft/shared/CommonHooks.class";
    private static final String IP_ENTRY = "flaxbeard/immersivepetroleum/common/CommonEventHandler.class";
    private static final String SS_ENTRY = "sereneseasons/season/RandomUpdateHandler.class";

    // ---- 1. CC-Suite: CommonHooks.onServerStarted(MinecraftServer)V -> no-op RETURN ----
    private static boolean isCcPatched(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("onServerStarted".equals(mn.name) && "(Lnet/minecraft/server/MinecraftServer;)V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi && "tryRebuildTabContents".equals(mi.name)) {
                        return false;
                    }
                }
                return true;
            }
        }
        throw new IllegalStateException("CommonHooks.onServerStarted not found");
    }

    private static byte[] patchCc(byte[] data) {
        if (isCcPatched(data)) return data;
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("onServerStarted".equals(mn.name) && "(Lnet/minecraft/server/MinecraftServer;)V".equals(mn.desc)) {
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                if (mn.localVariables != null) mn.localVariables.clear();
                mn.instructions.add(new InsnNode(Opcodes.RETURN));
                break;
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // ---- 2. IE-Suite: CommonEventHandler.handleLubricatingMachines(Level)V empty fast-exit ----
    private static boolean isIpPatched(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("handleLubricatingMachines".equals(mn.name) && "(Lnet/minecraft/world/level/Level;)V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "java/util/List".equals(mi.owner)
                            && "isEmpty".equals(mi.name)) {
                        return true;
                    }
                }
                return false;
            }
        }
        throw new IllegalStateException("CommonEventHandler.handleLubricatingMachines not found");
    }

    private static byte[] patchIp(byte[] data) {
        if (isIpPatched(data)) return data;
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("handleLubricatingMachines".equals(mn.name) && "(Lnet/minecraft/world/level/Level;)V".equals(mn.desc)) {
                InsnList guard = new InsnList();
                LabelNode lNonEmpty = new LabelNode();
                guard.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "flaxbeard/immersivepetroleum/api/crafting/LubricatedHandler",
                        "lubricatedTiles", "Ljava/util/List;"));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "java/util/List", "isEmpty", "()Z", true));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(lNonEmpty);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insert(guard);
                break;
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // ---- 3. GlitchCore-Suite: RandomUpdateHandler.onWorldTick empty-players / non-whitelisted fast-exit ----
    private static boolean isSsPatched(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("onWorldTick".equals(mn.name) && "(Lglitchcore/event/TickEvent$Level;)V".equals(mn.desc)) {
                for (AbstractInsnNode insn : mn.instructions) {
                    if (insn instanceof MethodInsnNode mi
                            && "net/minecraft/server/level/ServerLevel".equals(mi.owner)
                            && "players".equals(mi.name)) {
                        return true;
                    }
                }
                return false;
            }
        }
        throw new IllegalStateException("RandomUpdateHandler.onWorldTick not found");
    }

    private static byte[] patchSs(byte[] data) {
        if (isSsPatched(data)) return data;
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if ("onWorldTick".equals(mn.name) && "(Lglitchcore/event/TickEvent$Level;)V".equals(mn.desc)) {
                // Find the first `astore 1` (storing ServerLevel) and the early-return target label (before it)
                LabelNode earlyRetLabel = null;
                AbstractInsnNode astore1 = null;
                for (AbstractInsnNode insn : mn.instructions) {
                    if (earlyRetLabel == null && insn.getOpcode() == Opcodes.IF_ACMPNE && insn instanceof JumpInsnNode ji) {
                        earlyRetLabel = ji.label;
                    }
                    if (insn.getOpcode() == Opcodes.ASTORE && insn instanceof VarInsnNode vi && vi.var == 1) {
                        astore1 = insn;
                        break;
                    }
                }
                if (earlyRetLabel == null || astore1 == null) {
                    throw new IllegalStateException("Unexpected RandomUpdateHandler.onWorldTick layout");
                }
                // Insert right after astore 1:
                // if (level.players().isEmpty() || !ModConfig.seasons.isDimensionWhitelisted(level.dimension())) return;
                // Jump straight to earlyRetLabel (which is `return` with locals=[TickEvent$Level]) — zero new FrameNodes needed!
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/server/level/ServerLevel", "players", "()Ljava/util/List;", false));
                guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                        "java/util/List", "isEmpty", "()Z", true));
                guard.add(new JumpInsnNode(Opcodes.IFNE, earlyRetLabel));

                guard.add(new FieldInsnNode(Opcodes.GETSTATIC,
                        "sereneseasons/init/ModConfig", "seasons", "Lsereneseasons/config/SeasonsConfig;"));
                guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/server/level/ServerLevel", "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "sereneseasons/config/SeasonsConfig", "isDimensionWhitelisted",
                        "(Lnet/minecraft/resources/ResourceKey;)Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFEQ, earlyRetLabel));

                mn.instructions.insert(astore1, guard);
                break;
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String jarPath = args[1];
        try (ZipFile zf = new ZipFile(jarPath)) {
            String target = null;
            if (zf.getEntry(CC_ENTRY) != null) target = CC_ENTRY;
            else if (zf.getEntry(IP_ENTRY) != null) target = IP_ENTRY;
            else if (zf.getEntry(SS_ENTRY) != null) target = SS_ENTRY;
            if (target == null) {
                System.err.println("ASM_ERROR: no Wave B2 target class found in " + jarPath);
                System.exit(2);
            }
            byte[] orig = zf.getInputStream(zf.getEntry(target)).readAllBytes();
            if ("check".equals(mode)) {
                boolean ok = target.equals(CC_ENTRY) ? isCcPatched(orig)
                        : target.equals(IP_ENTRY) ? isIpPatched(orig)
                        : isSsPatched(orig);
                System.out.println((ok ? "ASM_PATCHED: " : "ASM_UNPATCHED: ") + target);
                System.exit(ok ? 0 : 1);
            } else if ("emit".equals(mode)) {
                Path outDir = Path.of(args[2]);
                byte[] patched = target.equals(CC_ENTRY) ? patchCc(orig)
                        : target.equals(IP_ENTRY) ? patchIp(orig)
                        : patchSs(orig);
                Path outFile = outDir.resolve(target);
                Files.createDirectories(outFile.getParent());
                Files.write(outFile, patched);
                System.out.println("ASM_EMITTED: " + target);
                System.exit(0);
            } else {
                System.exit(2);
            }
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
    raise FileNotFoundError(f"Unable to locate {tool}")


_ASM_CP_CACHE: str | None = None


def find_asm_classpath() -> str:
    global _ASM_CP_CACHE
    if _ASM_CP_CACHE is not None:
        return _ASM_CP_CACHE
    search_roots = []
    gradle_home = os.environ.get("GRADLE_USER_HOME")
    if gradle_home:
        search_roots.append(os.path.join(gradle_home, "caches", "modules-2", "files-2.1", "org.ow2.asm"))
        search_roots.append(os.path.join(gradle_home, "caches"))
    user_caches = os.path.join(os.path.expanduser("~"), ".gradle", "caches")
    search_roots.append(os.path.join(user_caches, "modules-2", "files-2.1", "org.ow2.asm"))
    search_roots.append(user_caches)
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
        if "asm-9." in found and "asm-tree-9." in found:
            break
    if "asm-9." not in found or "asm-tree-9." not in found:
        raise FileNotFoundError("Unable to locate OW2 ASM 9.x JARs")
    _ASM_CP_CACHE = os.pathsep.join(found.values())
    return _ASM_CP_CACHE


def run_asm_tool(mode: str, jar_path: str, out_dir: str | None = None) -> subprocess.CompletedProcess[str]:
    javac = find_java_bin("javac")
    java = find_java_bin("java")
    asm_cp = find_asm_classpath()

    tool_dir = os.path.join(tempfile.gettempdir(), "oalgo_wave_b2_asm_v1")
    os.makedirs(tool_dir, exist_ok=True)
    src_file = os.path.join(tool_dir, "WaveB2Patch.java")
    cls_file = os.path.join(tool_dir, "WaveB2Patch.class")

    need_compile = not os.path.isfile(cls_file)
    if not need_compile and os.path.isfile(src_file):
        with open(src_file, "r", encoding="utf-8") as f:
            if f.read() != JAVA_ASM_TOOL:
                need_compile = True
    if need_compile:
        with open(src_file, "w", encoding="utf-8", newline="\n") as f:
            f.write(JAVA_ASM_TOOL)
        res = subprocess.run([javac, "-cp", asm_cp, src_file], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")

    cp = f"{tool_dir}{os.pathsep}{asm_cp}"
    cmd = [java, "-cp", cp, "WaveB2Patch", mode, jar_path]
    if out_dir is not None:
        cmd.append(out_dir)
    return subprocess.run(cmd, capture_output=True, text=True)


def check_jar(jar_path: str) -> tuple[bool, str, int]:
    asm_res = run_asm_tool("check", jar_path)
    if asm_res.returncode == 2:
        return False, asm_res.stderr.strip() or asm_res.stdout.strip(), 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        jij_bad = [
            i.filename
            for i in zf.infolist()
            if is_jij_jar(i.filename) and i.compress_type != zipfile.ZIP_STORED
        ]
    if asm_res.returncode == 0 and not jij_bad:
        return True, f"{asm_res.stdout.strip()} (JIJ STORED)", 0
    return False, f"{asm_res.stdout.strip()} jij_bad={len(jij_bad)}", 1


def apply_jar(jar_path: str) -> int:
    ok, detail, rc = check_jar(jar_path)
    if rc == 2:
        print(f"ERROR: {detail}", file=sys.stderr)
        return 2
    if ok:
        print(f"OK (already applied): {jar_path} ({detail})")
        return 0

    with tempfile.TemporaryDirectory(prefix="wave_b2_emit_") as emit_dir:
        emit_res = run_asm_tool("emit", jar_path, emit_dir)
        if emit_res.returncode != 0:
            print(f"ERROR: ASM emit failed: {emit_res.stdout} {emit_res.stderr}", file=sys.stderr)
            return emit_res.returncode

        overrides: dict[str, bytes] = {}
        for entry in (CC_ENTRY, IP_ENTRY, SS_ENTRY):
            p = os.path.join(emit_dir, entry)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    overrides[entry] = f.read()

        with zipfile.ZipFile(jar_path, "r") as zf:
            tmp_fd, tmp_path = tempfile.mkstemp(
                prefix=".wave_b2_", suffix=".jar", dir=os.path.dirname(os.path.abspath(jar_path))
            )
            os.close(tmp_fd)
            try:
                with zipfile.ZipFile(tmp_path, "w") as out_zf:
                    for info in zf.infolist():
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

    ok_after, detail_after, _ = check_jar(jar_path)
    if not ok_after:
        print(f"ERROR: post-apply check failed: {detail_after}", file=sys.stderr)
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
    with tempfile.TemporaryDirectory(prefix="wave_b2_selftest_") as td:
        w1 = os.path.join(td, "j1.jar")
        w2 = os.path.join(td, "j2.jar")
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)

        _, _, rc_before = check_jar(w1)
        rc_a1 = apply_jar(w1)
        ok_after, _, rc_after = check_jar(w1)
        h1 = sha256_file(w1)

        rc_a2 = apply_jar(w1)
        h1_idem = sha256_file(w1)

        rc_b1 = apply_jar(w2)
        h2 = sha256_file(w2)

        with zipfile.ZipFile(w1, "r") as zf:
            tz = zf.testzip()

        neg_jar = os.path.join(td, "neg.jar")
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        rc_neg = apply_jar(neg_jar)

        idem = (rc_a1 == 0 and rc_a2 == 0 and ok_after and rc_after == 0 and h1 == h1_idem)
        det = (rc_b1 == 0 and h1 == h2)
        neg_ok = (rc_neg == 2)
        print(
            f"SELF_TEST ({os.path.basename(jar_path)}): BEFORE={rc_before} APPLY1={rc_a1} "
            f"AFTER={rc_after} APPLY2={rc_a2} IDEM={idem} DET={det} NEG=rc{rc_neg} "
            f"TESTZIP={tz} SHA256={h1}"
        )
        return 0 if (idem and det and neg_ok and tz is None) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="/boost Wave B2 patcher (CC-Suite, IE-Suite, GlitchCore-Suite).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    group.add_argument("--self-test", action="store_true")
    parser.add_argument("jar", help="Target suite JAR")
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
