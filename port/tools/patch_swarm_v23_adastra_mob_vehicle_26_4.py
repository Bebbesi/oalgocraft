#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for AdAstra MC 26.4 mob/vehicle bugs (#3584).

Fixes (AdAstra-Suite-26.4.jar, merged-suites-v4):
1. `earth.terrarium.adastra.common.entities.mob.MartianRaptor`:
   - Defines only stale pre-26.4 `doHurtTarget(Entity)Z`, which MC 26.4 `MeleeAttackGoal`
     never calls. Adds `doHurtTarget(ServerLevel, Entity)Z` setting
     `movementCooldownTicks = 10`, broadcasting entity event `4`, and delegating to
     `super.doHurtTarget(ServerLevel, Entity)`.
2. `earth.terrarium.adastra.common.entities.vehicles.Lander`:
   - Defines only stale pre-26.4 `causeFallDamage(float, float, DamageSource)Z`.
     Adds `causeFallDamage(double, float, DamageSource)Z` delegating to the float overload
     so hard impacts (`fallDistance > 40.0`) trigger `explode()`.
3. `earth.terrarium.adastra.common.entities.vehicles.Vehicle`:
   - Defines only stale pre-26.4 `canBeCollidedWith()Z` returning `true`, while MC 26.4
     `Entity.canBeCollidedWith(Entity)Z` returns `false`. Adds
     `canBeCollidedWith(Entity)Z` returning `true`.
4. `earth.terrarium.adastra.common.entities.vehicles.Rocket`:
   - Fixes NBT key case mismatch: `addAdditionalSaveData` writes `"LaunchTicks"` while
     `readAdditionalSaveData` reads `"launchTicks"`, losing launch countdown ticks on reload.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AdAstra-Suite-26.4.jar")
MC_MERGED_CANDIDATES = (
    Path(r"C:\oalgocraft\_build\gpucraft-repo\port\mods-src\gpucraft\build\moddev\artifacts\minecraft-patched-26.4.0.32-beta-merged.jar"),
)
NF_UNIVERSAL_CANDIDATES = (
    Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries\net\neoforged\neoforge\26.4.0.32-beta\neoforge-26.4.0.32-beta-universal.jar"),
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "earth/terrarium/adastra/common/entities/mob/MartianRaptor.class",
    "earth/terrarium/adastra/common/entities/vehicles/Lander.class",
    "earth/terrarium/adastra/common/entities/vehicles/Vehicle.class",
    "earth/terrarium/adastra/common/entities/vehicles/Rocket.class",
)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAdAstraMobVehicle {
    private static final String RAPTOR = "earth/terrarium/adastra/common/entities/mob/MartianRaptor";
    private static final String MONSTER = "net/minecraft/world/entity/monster/Monster";
    private static final String LANDER = "earth/terrarium/adastra/common/entities/vehicles/Lander";
    private static final String VEHICLE = "earth/terrarium/adastra/common/entities/vehicles/Vehicle";
    private static final String ROCKET = "earth/terrarium/adastra/common/entities/vehicles/Rocket";
    private static final String DO_HURT_DESC = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/entity/Entity;)Z";
    private static final String FALL_OLD_DESC = "(FFLnet/minecraft/world/damagesource/DamageSource;)Z";
    private static final String FALL_NEW_DESC = "(DFLnet/minecraft/world/damagesource/DamageSource;)Z";
    private static final String COLLIDE_NEW_DESC = "(Lnet/minecraft/world/entity/Entity;)Z";
    private static final String READ_TAG_DESC = "(Lnet/minecraft/nbt/CompoundTag;)V";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String target = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean alreadyPatched;
        switch (target) {
            case "raptor" -> alreadyPatched = handleRaptor(cn, mode);
            case "lander" -> alreadyPatched = handleLander(cn, mode);
            case "vehicle" -> alreadyPatched = handleVehicle(cn, mode);
            case "rocket" -> alreadyPatched = handleRocket(cn, mode);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        }

        if ("check".equals(mode)) {
            System.out.println(alreadyPatched ? "PATCHED" : "UNPATCHED");
            System.exit(alreadyPatched ? 0 : 1);
        }
        if (alreadyPatched) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED " + target);
            System.exit(0);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyBytes(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED " + target);
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static boolean handleRaptor(ClassNode cn, String mode) {
        if (!RAPTOR.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
        if (hasMethod(cn, "doHurtTarget", DO_HURT_DESC)) return true;
        if ("check".equals(mode)) return false;

        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "doHurtTarget", DO_HURT_DESC, null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, RAPTOR, "movementCooldownTicks", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RAPTOR, "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "broadcastEntityEvent", "(Lnet/minecraft/world/entity/Entity;B)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MONSTER, "doHurtTarget", DO_HURT_DESC, false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 3;
        mn.maxLocals = 3;
        cn.methods.add(mn);
        return false;
    }

    private static boolean handleLander(ClassNode cn, String mode) {
        if (!LANDER.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
        if (hasMethod(cn, "causeFallDamage", FALL_NEW_DESC)) return true;
        if (!hasMethod(cn, "causeFallDamage", FALL_OLD_DESC)) {
            throw new IllegalStateException("Missing expected Lander.causeFallDamage(FFDamageSource)Z");
        }
        if ("check".equals(mode)) return false;

        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "causeFallDamage", FALL_NEW_DESC, null, null);
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new InsnNode(Opcodes.D2F));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LANDER, "causeFallDamage", FALL_OLD_DESC, false));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 4;
        mn.maxLocals = 5;
        cn.methods.add(mn);
        return false;
    }

    private static boolean handleVehicle(ClassNode cn, String mode) {
        if (!VEHICLE.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
        if (hasMethod(cn, "canBeCollidedWith", COLLIDE_NEW_DESC)) return true;
        if ("check".equals(mode)) return false;

        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "canBeCollidedWith", COLLIDE_NEW_DESC, null, null);
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 1;
        mn.maxLocals = 2;
        cn.methods.add(mn);
        return false;
    }

    private static boolean handleRocket(ClassNode cn, String mode) {
        if (!ROCKET.equals(cn.name)) throw new IllegalStateException("Unexpected class: " + cn.name);
        MethodNode read = null;
        for (MethodNode mn : cn.methods) {
            if ("readAdditionalSaveData".equals(mn.name) && READ_TAG_DESC.equals(mn.desc)) {
                read = mn;
                break;
            }
        }
        if (read == null) throw new IllegalStateException("Missing Rocket.readAdditionalSaveData(CompoundTag)V");
        boolean foundUpper = false;
        boolean foundLower = false;
        for (AbstractInsnNode insn = read.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc) {
                if ("LaunchTicks".equals(ldc.cst)) foundUpper = true;
                if ("launchTicks".equals(ldc.cst)) {
                    foundLower = true;
                    if (!"check".equals(mode)) ldc.cst = "LaunchTicks";
                }
            }
        }
        if (foundUpper && !foundLower) return true;
        if (!foundLower) throw new IllegalStateException("Neither launchTicks nor LaunchTicks found in Rocket.readAdditionalSaveData");
        return false;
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
    src1 = tmp / "PatchAdAstraMobVehicle.java"
    src2 = tmp / "JvmVerifyLoad.java"
    src1.write_text(JAVA_HELPER, encoding="utf-8")
    src2.write_text(JAVA_JVM_CHECK, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, str(src1), str(src2)], check=True)


def run_helper(tmp: Path, asm_cp: str, mode: str, target: str, in_file: Path, out_file: Path | None = None) -> subprocess.CompletedProcess[str]:
    java = find_jdk_tool("java")
    cmd = [java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchAdAstraMobVehicle", mode, target, str(in_file)]
    if out_file is not None:
        cmd.append(str(out_file))
    return subprocess.run(cmd, capture_output=True, text=True)


def jvm_verify(tmp: Path, jar_path: Path) -> str:
    java = find_jdk_tool("java")
    extra = [str(jar_path)]
    jij_dir = tmp / "jij"
    jij_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for i, n in enumerate(zf.namelist()):
            if n.endswith(".jar"):
                out = jij_dir / f"nested_{i}.jar"
                out.write_bytes(zf.read(n))
                extra.append(str(out))
    for cand in (*MC_MERGED_CANDIDATES, *NF_UNIVERSAL_CANDIDATES):
        if cand.is_file():
            extra.append(str(cand))
    if len(extra) < 3:
        return "SKIPPED_NO_MC_CP"
    libs_root = Path(r"C:\oalgocraft\_build\gpucraft-test-server\libraries")
    if libs_root.is_dir():
        for lib in sorted(libs_root.rglob("*.jar")):
            extra.append(str(lib))
    dot_classes = [c[:-6].replace("/", ".") for c in TARGET_CLASSES]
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


TARGET_MAP = (
    ("raptor", TARGET_CLASSES[0]),
    ("lander", TARGET_CLASSES[1]),
    ("vehicle", TARGET_CLASSES[2]),
    ("rocket", TARGET_CLASSES[3]),
)


def check_jar(jar_path: Path) -> str:
    asm_cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helpers(tmp, asm_cp)
        patched = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            for key, entry in TARGET_MAP:
                p = tmp / f"{key}.class"
                p.write_bytes(zf.read(entry))
                res = run_helper(tmp, asm_cp, "check", key, p)
                if res.returncode == 0 and res.stdout.strip() == "PATCHED":
                    patched += 1
        return "PATCHED" if patched == len(TARGET_MAP) else f"UNPATCHED ({patched}/{len(TARGET_MAP)})"


def apply_jar(jar_path: Path, verify_jvm: bool = True) -> tuple[str, str]:
    asm_cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helpers(tmp, asm_cp)
        updates: dict[str, bytes] = {}
        already = 0
        with zipfile.ZipFile(jar_path, "r") as zf:
            for key, entry in TARGET_MAP:
                inp = tmp / f"{key}_in.class"
                outp = tmp / f"{key}_out.class"
                inp.write_bytes(zf.read(entry))
                res = run_helper(tmp, asm_cp, "patch", key, inp, outp)
                if res.returncode != 0:
                    raise RuntimeError(f"Patch failed for {key}: {res.stdout}\n{res.stderr}")
                if res.stdout.strip().startswith("ALREADY_PATCHED"):
                    already += 1
                else:
                    updates[entry] = outp.read_bytes()
        if updates:
            rewrite_jar(jar_path, updates)
        jvm_status = jvm_verify(tmp, jar_path) if verify_jvm else "SKIPPED"
        status = "ALREADY_PATCHED" if not updates else "PATCHED"
        return status, jvm_status


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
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

        # Negative test: corrupt Rocket class entry check fails cleanly
        neg_ok = False
        asm_cp = os.pathsep.join(find_asm_jars())
        compile_helpers(tmp, asm_cp)
        bad_cls = tmp / "bad.class"
        with zipfile.ZipFile(c1, "r") as zf:
            bad_cls.write_bytes(zf.read(TARGET_CLASSES[0]))
        res_neg = run_helper(tmp, asm_cp, "check", "rocket", bad_cls)
        neg_ok = res_neg.returncode != 0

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
