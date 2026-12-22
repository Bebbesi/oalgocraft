#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher fixing Iris MixinParticleCreation
NullPointerException on unregistered ParticleType instances (MC 26.4).

Root cause:
  net/irisshaders/iris/mixin/MixinParticleCreation.lambda$iris$setParticleId$0(ParticleType)
  invokes BuiltInRegistries.PARTICLE_TYPE.getKey(type) and immediately calls
  location.getNamespace() without a null check. When any mod (e.g. visuality 3.0.0
  spawning an unregistered ColorParticleType) triggers ParticleEngine.makeParticle
  while Iris shaders are active, getKey(type) returns null and crashes the client.

Fix:
  Guard `if (location == null) return new NamespacedId("minecraft", "unknown");`
  in lambda$iris$setParticleId$0 so PARTICLE_IDS.computeIfAbsent caches a non-null
  fallback and getParticleIds().applyAsInt(...) safely returns the default (-1).

Strict bytecode precondition guard returns exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)
TARGET_CLASS = "net/irisshaders/iris/mixin/MixinParticleCreation.class"

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;

public final class V21IrisParticleNullPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final class SafeClassWriter extends ClassWriter {
        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }

        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            if (type1.equals(type2)) {
                return type1;
            }
            try {
                return super.getCommonSuperClass(type1, type2);
            } catch (Throwable t) {
                return "java/lang/Object";
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21IrisParticleNullPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        String rel = "net/irisshaders/iris/mixin/MixinParticleCreation.class";
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            System.exit(RC_PRECOND_FAIL);
        }

        byte[] origBytes = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(origBytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);

        String lamDesc = "(Lnet/minecraft/core/particles/ParticleType;)Lnet/irisshaders/iris/shaderpack/materialmap/NamespacedId;";
        MethodNode lam = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("lambda$iris$setParticleId$0") && mn.desc.equals(lamDesc)) {
                lam = mn;
                break;
            }
        }
        if (lam == null) {
            System.err.println("PRECOND_FAIL: MixinParticleCreation missing lambda$iris$setParticleId$0");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasGetKey = false;
        boolean hasGetNamespace = false;
        boolean hasNullGuard = false;
        VarInsnNode storeLoc = null;
        for (AbstractInsnNode insn = lam.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                if (mi.owner.equals("net/minecraft/core/Registry") && mi.name.equals("getKey")) {
                    hasGetKey = true;
                } else if (mi.owner.equals("net/minecraft/resources/Identifier") && mi.name.equals("getNamespace")) {
                    hasGetNamespace = true;
                }
            }
            if (insn instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1 && storeLoc == null) {
                storeLoc = vi;
            }
            if (insn.getOpcode() == Opcodes.IFNONNULL || insn.getOpcode() == Opcodes.IFNULL) {
                hasNullGuard = true;
            }
        }
        if (!hasGetKey || !hasGetNamespace || storeLoc == null) {
            System.err.println("PRECOND_FAIL: MixinParticleCreation lambda anchor mismatch");
            System.exit(RC_PRECOND_FAIL);
        }
        if (hasNullGuard) {
            System.out.println("CLASS_PENDING=0");
            System.exit(RC_OK);
        }
        if (checkOnly) {
            System.out.println("CLASS_PENDING=1");
            System.exit(RC_NEEDS_PATCH);
        }

        // Insert right after astore_1 (location):
        // if (location == null) return new NamespacedId("minecraft", "unknown");
        LabelNode notNull = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, notNull));
        guard.add(new TypeInsnNode(Opcodes.NEW, "net/irisshaders/iris/shaderpack/materialmap/NamespacedId"));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new LdcInsnNode("minecraft"));
        guard.add(new LdcInsnNode("unknown"));
        guard.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                "net/irisshaders/iris/shaderpack/materialmap/NamespacedId",
                "<init>",
                "(Ljava/lang/String;Ljava/lang/String;)V",
                false));
        guard.add(new InsnNode(Opcodes.ARETURN));
        guard.add(notNull);
        lam.instructions.insert(storeLoc, guard);

        ClassWriter cw = new SafeClassWriter(new ClassReader(origBytes), ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        System.out.println("CLASS_PENDING=1");
        System.exit(RC_OK);
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tools() -> tuple[str, str]:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        jh = pathlib.Path(java_home) / "bin"
        exe = ".exe" if os.name == "nt" else ""
        javac = jh / f"javac{exe}"
        java = jh / f"java{exe}"
        if javac.is_file() and java.is_file():
            return str(javac), str(java)
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        raise RuntimeError("javac/java not found; set JAVA_HOME or PATH")
    return javac, java


def collect_asm_cp(asm_dir: pathlib.Path) -> str:
    jars = sorted(asm_dir.rglob("*.jar"))
    asm_jars = [str(p) for p in jars if "asm" in p.name.lower()]
    if not asm_jars:
        raise RuntimeError(f"No OW2 ASM jars found under {asm_dir}")
    return os.pathsep.join(asm_jars)


def compile_java_patcher(tmp_dir: pathlib.Path, asm_cp: str, javac: str) -> None:
    src = tmp_dir / "V21IrisParticleNullPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(jar_path.suffix + ".tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries: list[tuple[str, zipfile.ZipInfo, bytes]] = []
        seen: set[str] = set()
        for zi in zin.infolist():
            name = zi.filename
            if name in seen:
                continue
            seen.add(name)
            data = replacements[name] if name in replacements else zin.read(name)
            entries.append((name, zi, data))
        for name, data in replacements.items():
            if name not in seen:
                zi = zipfile.ZipInfo(name)
                zi.compress_type = zipfile.ZIP_DEFLATED
                entries.append((name, zi, data))
        entries.sort(key=lambda item: item[0])

        with zipfile.ZipFile(tmp_jar, "w") as zout:
            for name, orig_zi, data in entries:
                out_zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
                is_dir = name.endswith("/")
                is_nested_jar = name.startswith("META-INF/jars/") and name.endswith(".jar")
                if is_dir or is_nested_jar or orig_zi.compress_type == zipfile.ZIP_STORED:
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                out_zi.external_attr = orig_zi.external_attr
                zout.writestr(out_zi, data)

    with zipfile.ZipFile(tmp_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"ZIP integrity check failed on {jar_path}: bad entry {bad}")
    os.replace(tmp_jar, jar_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="v1.0.21 Iris MixinParticleCreation Null-Guard Patcher (MC 26.4)")
    ap.add_argument("--asm-dir", type=pathlib.Path, required=True, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("--iris-jar", type=pathlib.Path, required=True, help="Path to iris-neoforge-1.12.5+mc26.4.1.jar")
    ap.add_argument("--check", action="store_true", help="Check only (exit 0=patched, 1=needs patch, 2=precondition mismatch)")
    args = ap.parse_args()

    jar_path = args.iris_jar
    if not jar_path.is_file():
        print(f"[PRECOND_FAIL] missing JAR: {jar_path}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="v21_iris_null_") as td:
        tmp_dir = pathlib.Path(td)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                print(f"[PRECOND_FAIL] {jar_path.name}: missing {TARGET_CLASS}", file=sys.stderr)
                return 2
            dst = in_dir / TARGET_CLASS
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(zf.read(TARGET_CLASS))

        javac, java_exe = find_java_tools()
        asm_cp = collect_asm_cp(args.asm_dir)
        compile_java_patcher(tmp_dir, asm_cp, javac)
        cp = f"{tmp_dir}{os.pathsep}{asm_cp}"

        mode = "check" if args.check else "apply"
        res = subprocess.run(
            [java_exe, "-cp", cp, "V21IrisParticleNullPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode == 2:
            return 2
        if args.check:
            return res.returncode
        if res.returncode != 0:
            print(f"[ERROR] java patcher failed: rc={res.returncode}", file=sys.stderr)
            return 2

        patched = out_dir / TARGET_CLASS
        if patched.is_file():
            rewrite_jar_deterministic(jar_path, {TARGET_CLASS: patched.read_bytes()})
            print(f"[PATCHED] {jar_path.name} (1 class) sha256={sha256_file(jar_path)}")
        else:
            print(f"[OK] {jar_path.name} already patched sha256={sha256_file(jar_path)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
