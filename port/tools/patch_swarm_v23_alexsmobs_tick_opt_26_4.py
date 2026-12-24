#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for AlexsMobs ServerEvents tick overhead (#3459 Wave 2B).

Root cause:
- `com.github.alexthe666.alexsmobs.event.ServerEvents` subscribes to BOTH
  `LevelTickEvent$Pre` (`onServerTickPre`) AND `LevelTickEvent$Post` (`onServerTickPost`),
  calling `onLevelTick` twice per dimension per tick (1,440 calls/sec across 36 dims).
- Inside `onLevelTick`, it allocates a capturing lambda on EVERY call for
  `BEACHED_CACHALOT_WHALE_SPAWNER_MAP.computeIfAbsent(sl, k -> new BeachedCachalotWhaleSpawner(sl))`
  and then immediately performs a redundant second `BEACHED_CACHALOT_WHALE_SPAWNER_MAP.get(sl)`.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNode):
1. `onServerTickPre`: no-op immediate `RETURN` (keeps `onServerTickPost` only -> halves calls/sec).
2. `onLevelTick`: replaces `computeIfAbsent(sl, lambda)` + redundant `get(sl)` with a zero-alloc
   `get(sl)` fast-path (only instantiating & `put`ting on first visit per `ServerLevel`).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsMobs-Suite-26.4.jar")
TARGET_CLASS = "com/github/alexthe666/alexsmobs/event/ServerEvents.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchAlexsMobsTickOpt {
    private static final String OWNER = "com/github/alexthe666/alexsmobs/event/ServerEvents";
    private static final String PRE_NAME = "onServerTickPre";
    private static final String PRE_DESC = "(Lnet/neoforged/neoforge/event/tick/LevelTickEvent$Pre;)V";
    private static final String LEVEL_TICK_NAME = "onLevelTick";
    private static final String LEVEL_TICK_DESC = "(Lnet/minecraft/world/level/Level;)V";
    private static final String SPAWNER = "com/github/alexthe666/alexsmobs/world/BeachedCachalotWhaleSpawner";
    private static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    private static final String LEVEL = "net/minecraft/world/level/Level";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode preMethod = null;
        MethodNode levelTick = null;
        for (MethodNode mn : cn.methods) {
            if (PRE_NAME.equals(mn.name) && PRE_DESC.equals(mn.desc)) preMethod = mn;
            if (LEVEL_TICK_NAME.equals(mn.name) && LEVEL_TICK_DESC.equals(mn.desc)) levelTick = mn;
        }
        if (preMethod == null || levelTick == null) {
            System.err.println("MISSING_METHOD pre=" + (preMethod != null) + " levelTick=" + (levelTick != null));
            System.exit(2);
        }

        // Check if onServerTickPre is already a 1-instruction RETURN
        boolean prePatched = true;
        for (AbstractInsnNode insn = preMethod.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() >= 0 && insn.getOpcode() != Opcodes.RETURN) {
                prePatched = false;
                break;
            }
        }

        // Check if onLevelTick still has computeIfAbsent or broken v1 expanded frames (7 locals)
        AbstractInsnNode getStaticStart = null;
        AbstractInsnNode astoreEnd = null;
        boolean hasComputeIfAbsent = false;
        java.util.List<FrameNode> frames = new java.util.ArrayList<>();
        for (AbstractInsnNode insn = levelTick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FrameNode fn) {
                frames.add(fn);
            }
            if (insn instanceof MethodInsnNode mi && "computeIfAbsent".equals(mi.name)) {
                hasComputeIfAbsent = true;
            }
            if (getStaticStart == null && insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && OWNER.equals(fi.owner) && "BEACHED_CACHALOT_WHALE_SPAWNER_MAP".equals(fi.name)) {
                getStaticStart = fi;
            }
            if (getStaticStart != null && astoreEnd == null && insn instanceof VarInsnNode vi
                    && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                astoreEnd = vi;
            }
        }
        boolean framesClean = true;
        for (FrameNode fn : frames) {
            if (fn.local != null && fn.local.size() > 5) {
                framesClean = false;
                break;
            }
        }
        // Also verify frame #3 (4th frame, target of isClientSide/instanceof branch) has exactly 2 locals [OWNER, LEVEL]
        if (!hasComputeIfAbsent && frames.size() == 5) {
            FrameNode f3 = frames.get(3);
            if (f3.local == null || f3.local.size() != 2) {
                framesClean = false;
            }
        }
        boolean levelTickPatched = !hasComputeIfAbsent && framesClean;

        if ("check".equals(mode)) {
            if (prePatched && levelTickPatched) {
                System.out.println("ALREADY_PATCHED " + OWNER + " (frames=v2)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH " + OWNER + " (prePatched=" + prePatched + ", hasCia=" + hasComputeIfAbsent + ", framesClean=" + framesClean + ")");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (prePatched && levelTickPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED " + OWNER);
                System.exit(0);
            }

            if (!prePatched) {
                preMethod.instructions.clear();
                preMethod.tryCatchBlocks.clear();
                preMethod.localVariables = null;
                preMethod.instructions.add(new InsnNode(Opcodes.RETURN));
            }

            if (hasComputeIfAbsent) {
                if (getStaticStart == null || astoreEnd == null) {
                    System.err.println("ANCHOR_NOT_FOUND computeIfAbsent block");
                    System.exit(2);
                }
                LabelNode haveSpawner = new LabelNode();
                InsnList repl = new InsnList();
                repl.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "BEACHED_CACHALOT_WHALE_SPAWNER_MAP", "Ljava/util/Map;"));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                repl.add(new TypeInsnNode(Opcodes.CHECKCAST, SPAWNER));
                repl.add(new VarInsnNode(Opcodes.ASTORE, 3));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                repl.add(new JumpInsnNode(Opcodes.IFNONNULL, haveSpawner));
                repl.add(new TypeInsnNode(Opcodes.NEW, SPAWNER));
                repl.add(new InsnNode(Opcodes.DUP));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SPAWNER, "<init>", "(L" + SERVER_LEVEL + ";)V", false));
                repl.add(new VarInsnNode(Opcodes.ASTORE, 3));
                repl.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "BEACHED_CACHALOT_WHALE_SPAWNER_MAP", "Ljava/util/Map;"));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 2));
                repl.add(new VarInsnNode(Opcodes.ALOAD, 3));
                repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
                repl.add(new InsnNode(Opcodes.POP));
                repl.add(haveSpawner);
                repl.add(new FrameNode(
                        Opcodes.F_NEW,
                        4, new Object[]{OWNER, LEVEL, SERVER_LEVEL, SPAWNER},
                        0, new Object[]{}
                ));

                levelTick.instructions.insertBefore(getStaticStart, repl);
                AbstractInsnNode cur = getStaticStart;
                while (cur != null) {
                    AbstractInsnNode nxt = cur.getNext();
                    levelTick.instructions.remove(cur);
                    if (cur == astoreEnd) break;
                    cur = nxt;
                }
            } else if (!framesClean) {
                // Repair v1-patched class where unexpanded F_APPEND duplicated [ServerLevel, Spawner]
                if (frames.size() != 5) {
                    System.err.println("UNEXPECTED_FRAME_COUNT " + frames.size());
                    System.exit(2);
                }
                String amWorldData = "com/github/alexthe666/alexsmobs/world/AMWorldData";
                frames.get(0).local = new java.util.ArrayList<>(java.util.Arrays.asList(OWNER, LEVEL, SERVER_LEVEL, SPAWNER));
                frames.get(1).local = new java.util.ArrayList<>(java.util.Arrays.asList(OWNER, LEVEL, SERVER_LEVEL, SPAWNER, "java/util/Iterator"));
                frames.get(2).local = new java.util.ArrayList<>(java.util.Arrays.asList(OWNER, LEVEL, SERVER_LEVEL, SPAWNER));
                frames.get(3).local = new java.util.ArrayList<>(java.util.Arrays.asList(OWNER, LEVEL));
                frames.get(4).local = new java.util.ArrayList<>(java.util.Arrays.asList(OWNER, LEVEL, amWorldData));
                for (FrameNode fn : frames) {
                    fn.type = Opcodes.F_NEW;
                    fn.stack = new java.util.ArrayList<>();
                }
            }

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED " + OWNER + " (removed duplicate Pre tick + zero-alloc spawner get, frames=v2)");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchAlexsMobsTickOpt.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr)


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    in_file = td_path / "in.class"
    out_file = td_path / "out.class"
    in_file.write_bytes(cls_bytes)
    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchAlexsMobsTickOpt", mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.stdout or r.stderr:
        print((r.stdout or r.stderr).strip())
    if r.returncode != 0:
        return r.returncode
    if mode == "apply":
        new_bytes = out_file.read_bytes()
        if new_bytes != cls_bytes:
            rewrite_jar(jar_path, TARGET_CLASS, new_bytes)
            print(f"WROTE {TARGET_CLASS} -> {jar_path}")
    return 0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    c1, c2 = td_path / "c1.jar", td_path / "c2.jar"
    shutil.copy2(jar_path, c1)
    shutil.copy2(jar_path, c2)
    if run_mode(c1, "apply", td_path, java, cp) != 0:
        return 2
    h1 = sha256_file(c1)
    if run_mode(c1, "check", td_path, java, cp) != 0:
        return 2
    if run_mode(c1, "apply", td_path, java, cp) != 0 or sha256_file(c1) != h1:
        print("SELF_TEST FAIL: IDEM", file=sys.stderr)
        return 2
    if run_mode(c2, "apply", td_path, java, cp) != 0 or sha256_file(c2) != h1:
        print("SELF_TEST FAIL: DET", file=sys.stderr)
        return 2
    bad_jij = 0
    with zipfile.ZipFile(c1, "r") as z:
        if z.testzip() is not None:
            print("SELF_TEST FAIL: testzip", file=sys.stderr)
            return 2
        for info in z.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij += 1
    if bad_jij != 0:
        print(f"SELF_TEST FAIL: BAD_JIJ={bad_jij}", file=sys.stderr)
        return 2
    neg = td_path / "neg.jar"
    with zipfile.ZipFile(neg, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    if run_mode(neg, "check", td_path, java, cp) != 2:
        print("SELF_TEST FAIL: NEG", file=sys.stderr)
        return 2
    print(f"SELF_TEST PASS: IDEM=True DET=True NEG=True testzip=None BAD_JIJ=0 sha256={h1[:16]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    javac, java = find_jdk_tool("javac"), find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="am_tick_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        return run_mode(args.jar, "apply" if args.apply else "check", td_path, java, cp)


if __name__ == "__main__":
    raise SystemExit(main())
