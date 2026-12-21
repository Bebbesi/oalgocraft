#!/usr/bin/env python3
"""Idempotent MC 26.4 bytecode patcher for Lithostitched MNBSMixin null guard.

Fixes an upstream NullPointerException in lithostitched-2.0.8+beta1-neoforge-26.4.jar
(dev.worldgen.lithostitched.mixin.common.mnbs.MNBSMixin.lambda$wrapCodec$1):

When any custom dimension defines an inline `minecraft:multi_noise` biome source
(`"biomes": [...]`, e.g. `macabre:the_pit`, `macabre:limbo`, or custom datapack
dimensions), `MNBSMixin.lambda$wrapCodec$1` fetches `overworldPreset` and invokes
`((MNBSPLDuck) overworldPreset.get().value()).lithostitched$getMigrationBiome()`.
When the overworld preset was not deserialized through Lithostitched's extended
codec, `MNBSPLMixin.lithostitched$MigrationBiome` remains uninitialized (`null`),
causing `migrationBiome.isPresent()` to throw NullPointerException.

This patcher composes cleanly atop live patched JARs (preserving PR #200's
EnvironmentAttributeSystemValueSamplerMixin patch and marker), adding:
  1. Null guard (`migrationBiome != null`) before `migrationBiome.isPresent()`.
  2. Empty-list guard (`!rawEntries.isEmpty()`) before `rawEntries.getLast()`.

Usage:
  python port/tools/patch_lithostitched_mnbs_null_26_4.py --check <jar_or_dir> [...]
  python port/tools/patch_lithostitched_mnbs_null_26_4.py --apply <jar_or_dir> [...]
"""
from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import tempfile
import zipfile

TARGET_CLASS = "dev/worldgen/lithostitched/mixin/common/mnbs/MNBSMixin.class"
MARKER = "META-INF/oalgo-lithostitched-mnbs-null-26.4.marker"
MARKER_BYTES = b"oalgo-lithostitched-mnbs-null-26.4=v1\n"
FIXED_DATE_TIME = (2026, 1, 1, 0, 0, 0)

ASM_PATCHER_JAVA = r"""
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

public final class LithoMnbsNullPatcher {
    private static final String MNBSPL_DUCK = "dev/worldgen/lithostitched/impl/duck/mnbs/MNBSPLDuck";
    private static final String GET_MIGRATION = "lithostitched$getMigrationBiome";
    private static final String GET_MIGRATION_DESC = "()Ljava/util/Optional;";
    private static final String TARGET_METHOD = "lambda$wrapCodec$1";
    private static final String TARGET_DESC =
        "(Lnet/minecraft/world/level/biome/MultiNoiseBiomeSource;Lnet/minecraft/core/HolderGetter;)"
        + "Lnet/minecraft/world/level/biome/MultiNoiseBiomeSource;";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static void verifyBytes(byte[] bytes, String label) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "ASM BasicVerifier failed for " + label + "." + mn.name + mn.desc, e
                );
            }
        }
    }

    private static boolean isPatched(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!TARGET_METHOD.equals(mn.name) || !TARGET_DESC.equals(mn.desc)) {
                continue;
            }
            for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                        && MNBSPL_DUCK.equals(mi.owner)
                        && GET_MIGRATION.equals(mi.name)
                        && GET_MIGRATION_DESC.equals(mi.desc)) {
                    AbstractInsnNode store = nextReal(mi.getNext());
                    if (!(store instanceof VarInsnNode st) || st.getOpcode() != Opcodes.ASTORE) {
                        return false;
                    }
                    int migVar = st.var;
                    AbstractInsnNode load1 = nextReal(store.getNext());
                    AbstractInsnNode ifnull = load1 == null ? null : nextReal(load1.getNext());
                    if (!(load1 instanceof VarInsnNode lv1
                            && lv1.getOpcode() == Opcodes.ALOAD
                            && lv1.var == migVar
                            && ifnull instanceof JumpInsnNode jn
                            && jn.getOpcode() == Opcodes.IFNULL)) {
                        return false;
                    }
                    AbstractInsnNode load2 = nextReal(ifnull.getNext());
                    AbstractInsnNode isPres = load2 == null ? null : nextReal(load2.getNext());
                    AbstractInsnNode ifeq = isPres == null ? null : nextReal(isPres.getNext());
                    AbstractInsnNode loadRaw = ifeq == null ? null : nextReal(ifeq.getNext());
                    AbstractInsnNode isEmpty = loadRaw == null ? null : nextReal(loadRaw.getNext());
                    AbstractInsnNode ifne = isEmpty == null ? null : nextReal(isEmpty.getNext());
                    return loadRaw instanceof VarInsnNode rlv
                        && rlv.getOpcode() == Opcodes.ALOAD
                        && isEmpty instanceof MethodInsnNode em
                        && em.getOpcode() == Opcodes.INVOKEINTERFACE
                        && "java/util/List".equals(em.owner)
                        && "isEmpty".equals(em.name)
                        && "()Z".equals(em.desc)
                        && ifne instanceof JumpInsnNode jne
                        && jne.getOpcode() == Opcodes.IFNE;
                }
            }
        }
        return false;
    }

    private static byte[] patchMnbsMixin(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, 0);

        if (isPatched(cn)) {
            verifyBytes(src, "MNBSMixin");
            return src;
        }

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("MNBSMixin." + TARGET_METHOD + TARGET_DESC + " not found");
        }

        boolean patchedNull = false;
        boolean patchedEmpty = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && MNBSPL_DUCK.equals(mi.owner)
                    && GET_MIGRATION.equals(mi.name)
                    && GET_MIGRATION_DESC.equals(mi.desc)) {
                AbstractInsnNode store = nextReal(mi.getNext());
                if (!(store instanceof VarInsnNode st) || st.getOpcode() != Opcodes.ASTORE) {
                    throw new IllegalStateException("Expected ASTORE after lithostitched$getMigrationBiome()");
                }
                int migVar = st.var;

                AbstractInsnNode loadMig = nextReal(store.getNext());
                AbstractInsnNode callIsPresent = loadMig == null ? null : nextReal(loadMig.getNext());
                AbstractInsnNode ifeq = callIsPresent == null ? null : nextReal(callIsPresent.getNext());

                if (!(loadMig instanceof VarInsnNode lv) || lv.getOpcode() != Opcodes.ALOAD || lv.var != migVar) {
                    throw new IllegalStateException("Expected ALOAD " + migVar + " before Optional.isPresent()");
                }
                if (!(callIsPresent instanceof MethodInsnNode ip)
                        || ip.getOpcode() != Opcodes.INVOKEVIRTUAL
                        || !"java/util/Optional".equals(ip.owner)
                        || !"isPresent".equals(ip.name)
                        || !"()Z".equals(ip.desc)) {
                    throw new IllegalStateException("Expected Optional.isPresent()Z after ALOAD " + migVar);
                }
                if (!(ifeq instanceof JumpInsnNode jmp) || jmp.getOpcode() != Opcodes.IFEQ) {
                    throw new IllegalStateException("Expected IFEQ after Optional.isPresent()");
                }
                LabelNode retLabel = jmp.label;

                // Insert: if (migrationBiome == null) return mnbs;
                InsnList nullGuard = new InsnList();
                nullGuard.add(new VarInsnNode(Opcodes.ALOAD, migVar));
                nullGuard.add(new JumpInsnNode(Opcodes.IFNULL, retLabel));
                target.instructions.insertBefore(loadMig, nullGuard);
                patchedNull = true;

                // Insert: if (rawEntries.isEmpty()) return mnbs; right before rawEntries.getLast()
                AbstractInsnNode loadRaw = nextReal(jmp.getNext());
                AbstractInsnNode callGetLast = loadRaw == null ? null : nextReal(loadRaw.getNext());
                if (loadRaw instanceof VarInsnNode rlv
                        && rlv.getOpcode() == Opcodes.ALOAD
                        && callGetLast instanceof MethodInsnNode gl
                        && gl.getOpcode() == Opcodes.INVOKEINTERFACE
                        && "java/util/List".equals(gl.owner)
                        && "getLast".equals(gl.name)
                        && "()Ljava/lang/Object;".equals(gl.desc)) {
                    InsnList emptyGuard = new InsnList();
                    emptyGuard.add(new VarInsnNode(Opcodes.ALOAD, rlv.var));
                    emptyGuard.add(new MethodInsnNode(
                        Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true
                    ));
                    emptyGuard.add(new JumpInsnNode(Opcodes.IFNE, retLabel));
                    target.instructions.insertBefore(loadRaw, emptyGuard);
                    patchedEmpty = true;
                }
                break;
            }
        }

        if (!patchedNull || !patchedEmpty) {
            throw new IllegalStateException(
                "Expected MNBSMixin.lambda$wrapCodec$1 pattern not matched "
                + "(patchedNull=" + patchedNull + ", patchedEmpty=" + patchedEmpty + ")"
            );
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, "MNBSMixin");
        return out;
    }

    public static void main(String[] args) throws IOException {
        if (args.length < 2) {
            throw new IllegalArgumentException("Usage: check <in.class> | patch <in.class> <out.class>");
        }
        String mode = args[0];
        if ("check".equals(mode) && args.length == 2) {
            byte[] src = Files.readAllBytes(Path.of(args[1]));
            ClassNode cn = new ClassNode();
            new ClassReader(src).accept(cn, 0);
            System.out.println(isPatched(cn) ? "PATCHED" : "UNPATCHED");
        } else if ("patch".equals(mode) && args.length == 3) {
            byte[] src = Files.readAllBytes(Path.of(args[1]));
            byte[] out = patchMnbsMixin(src);
            Files.write(Path.of(args[2]), out);
        } else {
            throw new IllegalArgumentException("Usage: check <in.class> | patch <in.class> <out.class>");
        }
    }
}
"""


def find_java_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = os.path.join(home, "bin", exe)
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate JDK tool '{name}'; set JAVA_HOME or PATH.")


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    roots: list[pathlib.Path] = []
    if explicit_dir:
        roots.append(pathlib.Path(explicit_dir))
    for env_key in ("OALGO_ASM_DIR", "ASM_DIR"):
        v = os.environ.get(env_key)
        if v:
            roots.append(pathlib.Path(v))
    home = pathlib.Path.home()
    roots.append(home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(home / ".m2" / "repository" / "org" / "ow2" / "asm")

    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, pathlib.Path] = {}
        for jar in sorted(root.rglob("*.jar"), reverse=True):
            nm = jar.name
            if nm.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for art in needed:
                if art not in found and nm.startswith(f"{art}-") and nm[len(art) + 1 : len(art) + 2].isdigit():
                    found[art] = jar
        if len(found) == len(needed):
            return [str(found[a]) for a in needed]
    raise RuntimeError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-analysis, asm-util); "
        "pass --asm-dir or set OALGO_ASM_DIR."
    )


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if idx == 0:
            lines = [
                ln for ln in sec.splitlines()
                if not ln.startswith(("SHA-256-Digest:", "SHA1-Digest:", "SHA-1-Digest:"))
            ]
            kept.append("\n".join(lines))
        else:
            lines = sec.splitlines()
            if any(ln.startswith(("SHA-256-Digest:", "SHA1-Digest:", "SHA-1-Digest:")) for ln in lines):
                continue
            if sec.strip():
                kept.append(sec)
    return ("\r\n\r\n".join(kept).rstrip("\r\n") + "\r\n\r\n").encode("utf-8")


def is_sig_entry(name: str) -> bool:
    up = name.upper()
    return up.startswith("META-INF/") and up.endswith((".SF", ".RSA", ".DSA", ".EC"))


def is_lithostitched_jar(jar_path: pathlib.Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            return TARGET_CLASS in z.namelist()
    except zipfile.BadZipFile:
        return False


def compile_asm_helper(tmpdir: pathlib.Path, asm_jars: list[str]) -> tuple[str, str]:
    java_src = tmpdir / "LithoMnbsNullPatcher.java"
    java_src.write_text(ASM_PATCHER_JAVA, encoding="utf-8")
    cp = os.pathsep.join(asm_jars)
    javac = find_java_tool("javac")
    r = subprocess.run([javac, "-cp", cp, "-d", str(tmpdir), str(java_src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac LithoMnbsNullPatcher failed:\n{r.stderr}")
    return find_java_tool("java"), os.pathsep.join([str(tmpdir)] + asm_jars)


def run_asm_check(java_exe: str, cp: str, tmpdir: pathlib.Path, raw: bytes) -> bool:
    in_p = tmpdir / "MNBSMixin_check.class"
    in_p.write_bytes(raw)
    r = subprocess.run([java_exe, "-cp", cp, "LithoMnbsNullPatcher", "check", str(in_p)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ASM check failed:\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip() == "PATCHED"


def run_asm_patch(java_exe: str, cp: str, tmpdir: pathlib.Path, raw: bytes) -> bytes:
    in_p = tmpdir / "MNBSMixin_in.class"
    out_p = tmpdir / "MNBSMixin_out.class"
    in_p.write_bytes(raw)
    r = subprocess.run(
        [java_exe, "-cp", cp, "LithoMnbsNullPatcher", "patch", str(in_p), str(out_p)],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"ASM patch failed:\n{r.stdout}\n{r.stderr}")
    return out_p.read_bytes()


def check_jar(jar_path: pathlib.Path, asm_ctx: tuple[str, str, pathlib.Path] | None = None) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if TARGET_CLASS not in names:
            return False, f"missing {TARGET_CLASS}"
        if MARKER not in names:
            return False, "missing marker"
        if asm_ctx is not None:
            java_exe, cp, tmpdir = asm_ctx
            if not run_asm_check(java_exe, cp, tmpdir, z.read(TARGET_CLASS)):
                return False, "MNBSMixin.lambda$wrapCodec$1 missing null/empty guard"
        return True, "ALREADY_PATCHED"


def apply_jar(jar_path: pathlib.Path, asm_ctx: tuple[str, str, pathlib.Path]) -> str:
    ok, _ = check_jar(jar_path, asm_ctx)
    if ok:
        return "ALREADY_PATCHED"

    java_exe, cp, tmpdir = asm_ctx
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = zin.infolist()
        patched_cls = run_asm_patch(java_exe, cp, tmpdir, zin.read(TARGET_CLASS))
        had_sigs = any(is_sig_entry(info.filename) for info in entries)
        tmp_out = jar_path.with_name(jar_path.name + ".oalgo_tmp")
        try:
            with zipfile.ZipFile(tmp_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in entries:
                    n = info.filename
                    if is_sig_entry(n) or n == MARKER:
                        continue
                    if n == TARGET_CLASS:
                        data = patched_cls
                    else:
                        data = zin.read(n)
                        if had_sigs and n.upper() == "META-INF/MANIFEST.MF":
                            data = strip_manifest_digests(data)
                    out_info = zipfile.ZipInfo(filename=n, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    if n.endswith("/") or n.lower().endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                m_info = zipfile.ZipInfo(filename=MARKER, date_time=FIXED_DATE_TIME)
                m_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(m_info, MARKER_BYTES)
        except Exception:
            if tmp_out.exists():
                tmp_out.unlink()
            raise

    try:
        with zipfile.ZipFile(tmp_out, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"CRC check failed on {jar_path.name}: {bad}")
        os.replace(tmp_out, jar_path)
    finally:
        if tmp_out.exists():
            tmp_out.unlink()
    return "PATCHED (MNBSMixin.lambda$wrapCodec$1 null + empty guard)"


def collect_targets(paths: list[str]) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for raw in paths:
        p = pathlib.Path(raw)
        if p.is_dir():
            for child in sorted(p.glob("lithostitched-*.jar")):
                if is_lithostitched_jar(child):
                    out.append(child)
        elif p.is_file():
            if not is_lithostitched_jar(p):
                raise SystemExit(f"Unsupported JAR target (missing {TARGET_CLASS}): {p.name}")
            out.append(p)
        else:
            raise SystemExit(f"Path not found: {p}")
    if not out:
        raise SystemExit("No matching lithostitched JARs found.")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("targets", nargs="+", help="Target lithostitched JAR(s) or mods directory")
    a = ap.parse_args()

    targets = collect_targets(a.targets)
    with tempfile.TemporaryDirectory() as td:
        asm_ctx = None
        if a.check:
            all_ok = True
            for jar_p in targets:
                ok, msg = check_jar(jar_p)
                if ok and asm_ctx is None:
                    asm_jars = find_asm_jars(a.asm_dir)
                    java_exe, cp = compile_asm_helper(pathlib.Path(td), asm_jars)
                    asm_ctx = (java_exe, cp, pathlib.Path(td))
                    ok, msg = check_jar(jar_p, asm_ctx)
                elif ok and asm_ctx is not None:
                    ok, msg = check_jar(jar_p, asm_ctx)
                print(f"{'OK' if ok else 'NEEDS_PATCH'}: {jar_p.name} ({msg})")
                if not ok:
                    all_ok = False
            return 0 if all_ok else 1

        asm_jars = find_asm_jars(a.asm_dir)
        java_exe, cp = compile_asm_helper(pathlib.Path(td), asm_jars)
        asm_ctx = (java_exe, cp, pathlib.Path(td))
        for jar_p in targets:
            res = apply_jar(jar_p, asm_ctx)
            print(f"{res}: {jar_p.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
