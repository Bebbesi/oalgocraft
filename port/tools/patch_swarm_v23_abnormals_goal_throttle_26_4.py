#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for Abnormals un-throttled goal scan hotspots (#3584).

Root cause:
- 11 Abnormals `Goal.canUse()` methods execute `Level.getEntitiesOfClass(...)`,
  `Level.getEntities(...)`, and/or `PathNavigation.createPath(...)` every single tick
  with zero cooldown gating whenever inactive across jungles, forests, rivers, and oceans.

Fix (`Abnormals-Suite-26.4.jar`, `merged-suites-v4`):
- Inserts a staggered per-entity tick-throttle guard at the entry of `canUse()Z`:
  `if (((entity.tickCount + entity.getId()) & mask) != 0) return false;`
  - Combat/flee goals (`mask = 3`, 5x/sec, <=0.2s latency, 75% CPU reduction):
    - `ChimpGetScaredGoal`, `DuckAvoidEntityGoal`, `BearAttackPlayerGoal`
  - Passive herd/item goals (`mask = 7`, 2.5x/sec, <=0.4s latency, 87.5% CPU reduction):
    - `ChimpFollowOthersGoal`, `ChimpGrabBananaGoal`, `DucksInARowGoal`,
      `PineconeGolemGrabSaplingGoal`, `SlabbyGrabItemGoal`, `DeerFollowParentGoal`,
      `PikeSwimToItemsGoal`, `SnailEatMooshroomMushroomsGoal`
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Abnormals-Suite-26.4.jar")
MC_MERGED_CANDIDATES = (
    Path(r"C:\oalgocraft\_build\gpucraft-repo\port\mods-src\gpucraft\build\moddev\artifacts\minecraft-patched-26.4.0.32-beta-merged.jar"),
)
NF_UNIVERSAL_CANDIDATES = (
    Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries\net\neoforged\neoforge\26.4.0.32-beta\neoforge-26.4.0.32-beta-universal.jar"),
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

# (internal_class, field_owner, field_name, field_desc, mask)
GOALS = (
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpGetScaredGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpGetScaredGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 3),
    ("com/teamabnormals/environmental/common/entity/ai/goal/duck/DuckAvoidEntityGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/duck/DuckAvoidEntityGoal",
     "mob", "Lnet/minecraft/world/entity/PathfinderMob;", 3),
    ("com/teamabnormals/buzzier_bees/common/entity/ai/goal/BearAttackPlayerGoal",
     "com/teamabnormals/buzzier_bees/common/entity/ai/goal/BearAttackPlayerGoal",
     "mob", "Lnet/minecraft/world/entity/Mob;", 3),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpFollowOthersGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpFollowOthersGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7),
    ("com/teamabnormals/neapolitan/common/entity/goal/ChimpGrabBananaGoal",
     "com/teamabnormals/neapolitan/common/entity/goal/ChimpGrabBananaGoal",
     "chimpanzee", "Lcom/teamabnormals/neapolitan/common/entity/animal/Chimpanzee;", 7),
    ("com/teamabnormals/environmental/common/entity/ai/goal/duck/DucksInARowGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/duck/DucksInARowGoal",
     "duck", "Lcom/teamabnormals/environmental/common/entity/animal/Duck;", 7),
    ("com/teamabnormals/environmental/common/entity/ai/goal/pineconegolem/PineconeGolemGrabSaplingGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/pineconegolem/PineconeGolemGrabSaplingGoal",
     "golem", "Lcom/teamabnormals/environmental/common/entity/animal/PineconeGolem;", 7),
    ("com/teamabnormals/environmental/common/entity/ai/goal/slabfish/SlabbyGrabItemGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/slabfish/SlabbyGrabItemGoal",
     "slabfish", "Lcom/teamabnormals/environmental/common/entity/animal/slabfish/Slabfish;", 7),
    ("com/teamabnormals/environmental/common/entity/ai/goal/deer/DeerFollowParentGoal",
     "com/teamabnormals/environmental/common/entity/ai/goal/deer/DeerFollowParentGoal",
     "animal", "Lcom/teamabnormals/environmental/common/entity/animal/deer/AbstractDeer;", 7),
    ("com/teamabnormals/upgrade_aquatic/common/entity/ai/goal/pike/PikeSwimToItemsGoal",
     "com/teamabnormals/upgrade_aquatic/common/entity/ai/goal/pike/PikeSwimToItemsGoal",
     "pike", "Lcom/teamabnormals/upgrade_aquatic/common/entity/animal/Pike;", 7),
    ("com/teamabnormals/autumnity/common/entity/ai/goal/SnailEatMooshroomMushroomsGoal",
     "com/teamabnormals/autumnity/common/entity/ai/goal/SnailEatMooshroomMushroomsGoal",
     "snail", "Lcom/teamabnormals/autumnity/common/entity/animal/Snail;", 7),
)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAbnormalsGoalThrottle {
    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String expectedCls = args[1];
        String fieldOwner = args[2];
        String fieldName = args[3];
        String fieldDesc = args[4];
        int mask = Integer.parseInt(args[5]);
        Path inPath = Paths.get(args[6]);
        Path outPath = args.length > 7 ? Paths.get(args[7]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!expectedCls.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);

        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if ("canUse".equals(m.name) && "()Z".equals(m.desc)) { mn = m; break; }
        }
        if (mn == null) throw new IllegalStateException("Missing canUse()Z in " + cn.name);

        boolean patched = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && "tickCount".equals(fi.name) && "I".equals(fi.desc)) {
                AbstractInsnNode nx = insn;
                for (int k = 0; k < 8 && nx != null; k++, nx = nx.getNext()) {
                    if (nx.getOpcode() == Opcodes.IAND) { patched = true; break; }
                }
                if (patched) break;
            }
        }

        if ("check".equals(mode)) {
            System.out.println(patched ? "PATCHED" : "UNPATCHED");
            System.exit(patched ? 0 : 1);
        }
        if (patched) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }

        String entityInternal = fieldDesc.substring(1, fieldDesc.length() - 1);
        LabelNode proceed = new LabelNode();
        InsnList inj = new InsnList();

        // if (((this.<field>.tickCount + this.<field>.getId()) & mask) != 0) return false;
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, fieldOwner, fieldName, fieldDesc));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, entityInternal, "tickCount", "I"));
        inj.add(new VarInsnNode(Opcodes.ALOAD, 0));
        inj.add(new FieldInsnNode(Opcodes.GETFIELD, fieldOwner, fieldName, fieldDesc));
        inj.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityInternal, "getId", "()I", false));
        inj.add(new InsnNode(Opcodes.IADD));
        if (mask == 3) inj.add(new InsnNode(Opcodes.ICONST_3));
        else inj.add(new IntInsnNode(Opcodes.BIPUSH, mask));
        inj.add(new InsnNode(Opcodes.IAND));
        inj.add(new JumpInsnNode(Opcodes.IFEQ, proceed));
        inj.add(new InsnNode(Opcodes.ICONST_0));
        inj.add(new InsnNode(Opcodes.IRETURN));
        inj.add(proceed);
        inj.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{expectedCls}, 0, new Object[]{}));

        mn.instructions.insert(inj);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyBytes(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED");
    }

    private static void verifyBytes(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode checked = new ClassNode();
        cr.accept(new CheckClassAdapter(checked, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checked.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            analyzer.analyze(checked.name, mn);
        }
    }
}
"""

JAVA_JVM_CHECK = r"""
import java.io.File;
import java.net.URL;
import java.net.URLClassLoader;
import java.util.ArrayList;
import java.util.List;

public class JvmVerifyLoad {
    public static void main(String[] args) throws Exception {
        List<URL> urls = new ArrayList<>();
        int split = 0;
        for (int i = 0; i < args.length; i++) {
            if ("--".equals(args[i])) { split = i + 1; break; }
            urls.add(new File(args[i]).toURI().toURL());
        }
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), JvmVerifyLoad.class.getClassLoader())) {
            for (int i = split; i < args.length; i++) {
                Class<?> c = Class.forName(args[i], false, cl);
                c.getDeclaredMethods();
            }
        }
        System.out.println("VERIFIED_ALL");
    }
}
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_jdk_tool(name: str) -> str:
    for base in (r"C:\oalgocraft\_build\jdk25", r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot", os.environ.get("JAVA_HOME")):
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
    for artifact in ("asm", "asm-tree", "asm-analysis", "asm-util"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def verify_jar_integrity(jar_path: Path) -> tuple[str | None, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
    return bad, bad_jij


def compile_helpers(tmp: Path, asm_cp: str) -> None:
    javac = find_jdk_tool("javac")
    s1 = tmp / "PatchAbnormalsGoalThrottle.java"
    s2 = tmp / "JvmVerifyLoad.java"
    s1.write_text(JAVA_HELPER, encoding="utf-8")
    s2.write_text(JAVA_JVM_CHECK, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, str(s1), str(s2)], check=True)


def run_helper(
    tmp: Path, asm_cp: str, mode: str, spec: tuple[str, str, str, str, int],
    inp: Path, outp: Path | None = None
) -> subprocess.CompletedProcess[str]:
    java = find_jdk_tool("java")
    cls, fowner, fname, fdesc, mask = spec
    cmd = [
        java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchAbnormalsGoalThrottle",
        mode, cls, fowner, fname, fdesc, str(mask), str(inp),
    ]
    if outp is not None:
        cmd.append(str(outp))
    return subprocess.run(cmd, capture_output=True, text=True)


def jvm_verify(tmp: Path, jar_path: Path) -> str:
    java = find_jdk_tool("java")
    extra = [str(jar_path)]
    for cand in (*MC_MERGED_CANDIDATES, *NF_UNIVERSAL_CANDIDATES):
        if cand.is_file():
            extra.append(str(cand))
    if len(extra) < 3:
        return "SKIPPED_NO_MC_CP"
    libs_root = Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries")
    if libs_root.is_dir():
        for lib in sorted(libs_root.rglob("*.jar")):
            extra.append(str(lib))
    dot_classes = [spec[0].replace("/", ".") for spec in GOALS]
    cmd = [java, "-Xverify:all", "-cp", str(tmp), "JvmVerifyLoad", *extra, "--", *dot_classes]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"JVM -Xverify:all failed: {res.stdout}\n{res.stderr}")
    return res.stdout.strip()


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in updates:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, updates[info.filename])
                else:
                    ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    ni.compress_type = info.compress_type
                    ni.external_attr = info.external_attr
                    zout.writestr(ni, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def check_jar(jar_path: Path) -> str:
    asm_cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helpers(tmp, asm_cp)
        patched = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            for i, spec in enumerate(GOALS):
                p = tmp / f"g{i}.class"
                p.write_bytes(zf.read(spec[0] + ".class"))
                res = run_helper(tmp, asm_cp, "check", spec, p)
                if res.returncode == 0 and res.stdout.strip() == "PATCHED":
                    patched += 1
        return "PATCHED" if patched == len(GOALS) else f"UNPATCHED ({patched}/{len(GOALS)})"


def apply_jar(jar_path: Path, verify_jvm: bool = True) -> tuple[str, str]:
    asm_cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helpers(tmp, asm_cp)
        updates: dict[str, bytes] = {}
        with zipfile.ZipFile(jar_path, "r") as zf:
            for i, spec in enumerate(GOALS):
                entry = spec[0] + ".class"
                inp = tmp / f"g{i}_in.class"
                outp = tmp / f"g{i}_out.class"
                inp.write_bytes(zf.read(entry))
                res = run_helper(tmp, asm_cp, "patch", spec, inp, outp)
                if res.returncode != 0:
                    raise RuntimeError(f"Patch failed for {entry}: {res.stdout}\n{res.stderr}")
                if not res.stdout.strip().startswith("ALREADY_PATCHED"):
                    updates[entry] = outp.read_bytes()
        if updates:
            rewrite_jar(jar_path, updates)
        jvm_st = jvm_verify(tmp, jar_path) if verify_jvm else "SKIPPED"
        return ("ALREADY_PATCHED" if not updates else "PATCHED"), jvm_st


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1 = tmp / "r1.jar"
        c2 = tmp / "r2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        r1, jvm1 = apply_jar(c1, True)
        h1 = sha256_file(c1)
        r1b, _ = apply_jar(c1, False)
        h1b = sha256_file(c1)
        apply_jar(c2, False)
        h2 = sha256_file(c2)
        chk = check_jar(c1)
        bad, bad_jij = verify_jar_integrity(c1)

        asm_cp = os.pathsep.join(find_asm_jars())
        compile_helpers(tmp, asm_cp)
        neg_cls = tmp / "neg.class"
        with zipfile.ZipFile(c1, "r") as zf:
            neg_cls.write_bytes(zf.read(GOALS[1][0] + ".class"))
        neg_ok = run_helper(tmp, asm_cp, "check", GOALS[0], neg_cls).returncode != 0

        idem = (h1 == h1b) and (r1b == "ALREADY_PATCHED")
        det = h1 == h2
        print(
            f"r1={r1} check={chk} IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={bad} bad_jij={len(bad_jij)} jvm={jvm1} sha={h1[:12]}"
        )
        return 0 if (idem and det and neg_ok and bad is None and not bad_jij and chk == "PATCHED") else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    if args.check:
        st = check_jar(args.jar)
        print(st)
        return 0 if st == "PATCHED" else 1
    if args.apply:
        st, jvm_st = apply_jar(args.jar, True)
        bad, bad_jij = verify_jar_integrity(args.jar)
        if bad is not None or bad_jij:
            raise RuntimeError(f"Integrity failed: testzip={bad}, bad_jij={bad_jij}")
        print(f"{st} jvm={jvm_st} size={args.jar.stat().st_size} sha256={sha256_file(args.jar)}")
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
