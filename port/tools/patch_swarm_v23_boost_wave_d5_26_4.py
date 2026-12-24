#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for /boost Wave D5 (#3179).

Targets 5 disjoint canonical JARs (all paths from client-v4-modlist.txt):
1. AdAstra-Suite-26.4.jar:
   Emits `earth/terrarium/OalgoAdAstraCache.DIRECTIONS` and rewrites all 20 non-<clinit>
   `Direction.values()` callsites across 11 classes.
2. Yungs-Suite-26.4.jar:
   Emits `com/yungnickyoung/OalgoYungsCache.DIRECTIONS` and rewrites non-<clinit>
   `Direction.values()` callsites.
3. The_Undergarden-26.4-0.9.9.jar:
   Emits `quek/undergarden/OalgoUndergardenCache.DIRECTIONS` and rewrites non-<clinit>
   `Direction.values()` callsites.
4. deeperdarker-neoforge-26.4-1.4.1.jar:
   Emits `com/kyanite/OalgoDeeperDarkerCache.DIRECTIONS` and rewrites all 2 non-<clinit>
   `Direction.values()` callsites across 2 classes.
5. mowziesmobs-26.4-1.8.2.jar:
   Emits `com/bobmowzie/OalgoMowzieFast` (`DIRECTIONS` static cache + `ConcurrentHashMap<String, Pattern>`
   `split(String, String)` helper) and rewrites `Direction.values()` + all 3 `String.split` callsites
   in `UmvuthanaGrovePieces$Piece#handleDataMarker`.

Uses OW2 ASM 9.x `ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` (NEVER `COMPUTE_FRAMES`),
preserving all existing StackMapTable frames byte-for-byte.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

TARGETS = {
    "adastra": {
        "jar": Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar"),
        "helper": "earth/terrarium/OalgoAdAstraCache",
        "marker": "earth/terrarium/adastra/AdAstra.class",
        "prefixes": ("earth/terrarium/",),
        "regex_class": "",
    },
    "yungs": {
        "jar": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Yungs-Suite-26.4.jar"),
        "helper": "com/yungnickyoung/OalgoYungsCache",
        "marker": "com/yungnickyoung/minecraft/yungsapi/YungsApiCommon.class",
        "prefixes": ("com/yungnickyoung/",),
        "regex_class": "",
    },
    "undergarden": {
        "jar": Path(r"C:\oalgocraft\_build\missing-mods-staged\The_Undergarden-26.4-0.9.9.jar"),
        "helper": "quek/undergarden/OalgoUndergardenCache",
        "marker": "quek/undergarden/Undergarden.class",
        "prefixes": ("quek/undergarden/",),
        "regex_class": "",
    },
    "deeperdarker": {
        "jar": Path(r"C:\oalgocraft\_build\missing-mods-staged\deeperdarker-neoforge-26.4-1.4.1.jar"),
        "helper": "com/kyanite/OalgoDeeperDarkerCache",
        "marker": "com/kyanite/deeperdarker/DeeperDarker.class",
        "prefixes": ("com/kyanite/",),
        "regex_class": "",
    },
    "mowziesmobs": {
        "jar": Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\mowziesmobs-26.4-1.8.2.jar"),
        "helper": "com/bobmowzie/OalgoMowzieFast",
        "marker": "com/bobmowzie/mowziesmobs/server/world/feature/structure/UmvuthanaGrovePieces$Piece.class",
        "prefixes": ("com/bobmowzie/",),
        "regex_class": "com/bobmowzie/mowziesmobs/server/world/feature/structure/UmvuthanaGrovePieces$Piece",
    },
}

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchWaveD5 {
    private static final String DIR = "net/minecraft/core/Direction";
    private static final String DIR_ARR = "[Lnet/minecraft/core/Direction;";
    private static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    private static final String PAT = "java/util/regex/Pattern";

    private static byte[] buildHelper(String helper, boolean withSplit) {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = helper;
        cn.superName = "java/lang/Object";
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "DIRECTIONS", DIR_ARR, null, null));
        if (withSplit) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                    "PATTERNS", "L" + CHM + ";", null, null));
        }

        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DIR, "values", "()" + DIR_ARR, false));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, helper, "DIRECTIONS", DIR_ARR));
        if (withSplit) {
            clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, CHM));
            clinit.instructions.add(new InsnNode(Opcodes.DUP));
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "()V", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, helper, "PATTERNS", "L" + CHM + ";"));
        }
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        if (withSplit) {
            // public static String[] split(String str, String regex)
            MethodNode sp = new MethodNode(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "split", "(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;", null, null);
            LabelNode havePat = new LabelNode();
            sp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, helper, "PATTERNS", "L" + CHM + ";"));
            sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            sp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            sp.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, PAT));
            sp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            sp.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, havePat));
            sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            sp.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PAT, "compile", "(Ljava/lang/String;)L" + PAT + ";", false));
            sp.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
            sp.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, helper, "PATTERNS", "L" + CHM + ";"));
            sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            sp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
            sp.instructions.add(new InsnNode(Opcodes.POP));
            sp.instructions.add(havePat);
            sp.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{PAT}, 0, null));
            sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            sp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            sp.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAT, "split", "(Ljava/lang/CharSequence;)[Ljava/lang/String;", false));
            sp.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(sp);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String helper = args[1];
        String regexClass = args[2];
        Path inDir = Paths.get(args[3]);
        Path outDir = Paths.get(args[4]);
        Files.createDirectories(outDir);

        boolean withSplit = !regexClass.isEmpty();

        List<Path> classFiles = new ArrayList<>();
        try (var stream = Files.walk(inDir)) {
            stream.filter(p -> p.toString().endsWith(".class")).forEach(classFiles::add);
        }
        classFiles.sort(Comparator.comparing(p -> inDir.relativize(p).toString().replace('\\', '/')));

        int unpatchedDir = 0, patchedDir = 0;
        int unpatchedRx = 0, patchedRx = 0;
        int patchedClasses = 0;
        boolean hasHelper = Files.exists(inDir.resolve(helper + ".class"));

        for (Path p : classFiles) {
            String rel = inDir.relativize(p).toString().replace('\\', '/');
            if (rel.equals(helper + ".class")) continue;
            byte[] bytes = Files.readAllBytes(p);
            ClassReader cr = new ClassReader(bytes);
            ClassNode cn = new ClassNode();
            cr.accept(cn, 0);

            boolean modified = false;
            boolean isRegexTarget = withSplit && cn.name.equals(regexClass);
            for (MethodNode mn : cn.methods) {
                if (mn.instructions == null || mn.name.equals("<clinit>")) continue;
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof MethodInsnNode m
                            && m.getOpcode() == Opcodes.INVOKESTATIC
                            && m.owner.equals(DIR)
                            && m.name.equals("values")
                            && m.desc.equals("()" + DIR_ARR)) {
                        unpatchedDir++;
                        if (mode.equals("--apply")) {
                            FieldInsnNode get = new FieldInsnNode(Opcodes.GETSTATIC, helper, "DIRECTIONS", DIR_ARR);
                            mn.instructions.set(m, get);
                            insn = get;
                            patchedDir++;
                            modified = true;
                        }
                    } else if (insn instanceof FieldInsnNode f
                            && f.getOpcode() == Opcodes.GETSTATIC
                            && f.owner.equals(helper)
                            && f.name.equals("DIRECTIONS")
                            && f.desc.equals(DIR_ARR)) {
                        patchedDir++;
                    } else if (isRegexTarget && insn instanceof MethodInsnNode m
                            && m.getOpcode() == Opcodes.INVOKEVIRTUAL
                            && m.owner.equals("java/lang/String")
                            && m.name.equals("split")
                            && m.desc.equals("(Ljava/lang/String;)[Ljava/lang/String;")) {
                        unpatchedRx++;
                        if (mode.equals("--apply")) {
                            MethodInsnNode call = new MethodInsnNode(
                                    Opcodes.INVOKESTATIC, helper, "split",
                                    "(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;", false);
                            mn.instructions.set(m, call);
                            insn = call;
                            patchedRx++;
                            modified = true;
                        }
                    } else if (isRegexTarget && insn instanceof MethodInsnNode m
                            && m.getOpcode() == Opcodes.INVOKESTATIC
                            && m.owner.equals(helper)
                            && m.name.equals("split")
                            && m.desc.equals("(Ljava/lang/String;Ljava/lang/String;)[Ljava/lang/String;")) {
                        patchedRx++;
                    }
                }
            }

            if (mode.equals("--apply") && modified) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Path dst = outDir.resolve(rel);
                Files.createDirectories(dst.getParent());
                Files.write(dst, cw.toByteArray());
                patchedClasses++;
            }
        }

        int totalUnpatched = unpatchedDir + unpatchedRx;
        int totalPatched = patchedDir + patchedRx;

        if (mode.equals("--check")) {
            if (hasHelper && totalUnpatched == 0 && totalPatched > 0) {
                System.out.println("ALREADY_PATCHED (dir=" + patchedDir + ", rx=" + patchedRx + ")");
                System.exit(0);
            }
            if (totalUnpatched > 0) {
                System.out.println("NEEDS_PATCH (unpatched_dir=" + unpatchedDir + ", unpatched_rx=" + unpatchedRx + ", has_helper=" + hasHelper + ")");
                System.exit(1);
            }
            System.err.println("UNEXPECTED: no targets found");
            System.exit(2);
        }

        if (mode.equals("--apply")) {
            if (hasHelper && totalUnpatched == 0 && totalPatched > 0) {
                System.out.println("NOOP_ALREADY_PATCHED (dir=" + patchedDir + ", rx=" + patchedRx + ")");
                System.exit(0);
            }
            if (totalUnpatched == 0 && !hasHelper) {
                System.err.println("UNEXPECTED: no targets found");
                System.exit(2);
            }
            Path helperDst = outDir.resolve(helper + ".class");
            Files.createDirectories(helperDst.getParent());
            Files.write(helperDst, buildHelper(helper, withSplit));
            System.out.println("PATCHED (classes=" + patchedClasses + ", dir=" + patchedDir + ", rx=" + patchedRx + ")");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_asm_cp() -> str:
    candidates = [
        Path(r"C:\oalgocraft\_qa_museum\srv_after_v5_test\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
    ]
    for base in candidates:
        if not base.is_dir():
            continue
        jars = sorted(base.rglob("asm*.jar"))
        asm_core = [str(j) for j in jars if j.name.startswith(("asm-9.", "asm-tree-9."))]
        if len(asm_core) >= 2:
            return os.pathsep.join(asm_core)
    raise RuntimeError("Could not locate OW2 ASM 9.x jars (asm + asm-tree)")


def rewrite_jar(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    written = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for zi in zin.infolist():
            if zi.filename in updates:
                nzi = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(nzi, updates[zi.filename])
                written.add(zi.filename)
            else:
                data = zin.read(zi.filename)
                nzi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                nzi.compress_type = (
                    zipfile.ZIP_STORED
                    if (zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"))
                    else zi.compress_type
                )
                nzi.external_attr = zi.external_attr
                zout.writestr(nzi, data)
        for name in sorted(updates.keys()):
            if name not in written:
                nzi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(nzi, updates[name])
    os.replace(tmp_jar, jar_path)


def run_target(target_key: str, jar_path: Path, mode: str) -> int:
    cfg = TARGETS[target_key]
    if not jar_path.is_file():
        print(f"ERROR [{target_key}]: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if cfg["marker"] not in names:
            print(f"ERROR [{target_key}]: {cfg['marker']} not found in {jar_path}", file=sys.stderr)
            return 2

        prefixes = cfg["prefixes"]
        with tempfile.TemporaryDirectory(prefix=f"waved5_{target_key}_") as td:
            td_path = Path(td)
            in_dir = td_path / "in"
            out_dir = td_path / "out"
            in_dir.mkdir()
            for name in sorted(names):
                if name.endswith(".class") and not name.startswith("META-INF/") and name.startswith(prefixes):
                    dst = in_dir / name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(zf.read(name))

            java_src = td_path / "PatchWaveD5.java"
            java_src.write_text(JAVA_HELPER, encoding="utf-8")
            cp = find_asm_cp()

            c = subprocess.run(["javac", "-cp", cp, str(java_src)], capture_output=True, text=True)
            if c.returncode != 0:
                print(c.stderr, file=sys.stderr)
                return 2

            r = subprocess.run(
                [
                    "java", "-cp", f"{td_path}{os.pathsep}{cp}",
                    "PatchWaveD5", mode, cfg["helper"], cfg["regex_class"], str(in_dir), str(out_dir),
                ],
                capture_output=True,
                text=True,
            )
            if r.stdout:
                print(f"[{target_key}] {r.stdout.strip()}")
            if r.stderr:
                print(f"[{target_key}] {r.stderr.strip()}", file=sys.stderr)
            if r.returncode != 0 or mode == "--check":
                return r.returncode

            updates: dict[str, bytes] = {}
            for p in sorted(out_dir.rglob("*.class")):
                rel = p.relative_to(out_dir).as_posix()
                updates[rel] = p.read_bytes()

    if updates:
        rewrite_jar(jar_path, updates)
        print(f"[{target_key}] WROTE {len(updates)} entries -> {jar_path}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    ap.add_argument("--target", choices=["all", *TARGETS.keys()], default="all")
    ap.add_argument("--jar", type=Path, default=None, help="Override JAR path (single target only)")
    args = ap.parse_args()

    mode = "--apply" if args.apply else "--check"
    if args.jar is not None:
        if args.target == "all":
            print("ERROR: --jar requires a single --target", file=sys.stderr)
            return 2
        return run_target(args.target, args.jar, mode)

    keys = list(TARGETS.keys()) if args.target == "all" else [args.target]
    worst = 0
    for k in keys:
        rc = run_target(k, TARGETS[k]["jar"], mode)
        if rc != 0:
            worst = max(worst, rc)
    return worst


if __name__ == "__main__":
    sys.exit(main())
