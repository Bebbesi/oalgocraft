#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for NTGL Reverse-Z pipelines on MC 26.4.

Target canonical JAR:
  C:\\oalgocraft\\_build\\missing-mods-staged\\ntgl-26.4-3.1.8.jar

Fix (1 class):
  - com.nukateam.ntgl.client.render.GunRenderType.<clinit>:
    Flip CompareOp.LESS_THAN_OR_EQUAL -> CompareOp.GREATER_THAN_OR_EQUAL on both
    BULLET_TRAIL_PIPELINE (ntgl:pipeline/projectile_trail) and MUZZLE_FLASH_PIPELINE
    (ntgl:pipeline/muzzle_flash) so tracers & muzzle flashes pass MC 26.4 Reverse-Z depth testing.

OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + CheckClassAdapter +
BasicVerifier). Preserves ZIP_STORED on all nested META-INF/jarjar/*.jar entries.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\ntgl-26.4-3.1.8.jar")
TARGET_ENTRY = "com/nukateam/ntgl/client/render/GunRenderType.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchNtglReverseZ {
    private static final String CMP = "com/mojang/renderpearl/api/pipeline/CompareOp";
    private static final String DSS = "com/mojang/renderpearl/api/pipeline/DepthStencilState";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] bytes = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        if ("check".equals(mode)) {
            System.out.println(isPatched(cn) ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (!"patch".equals(mode)) throw new IllegalArgumentException("bad mode: " + mode);
        if (isPatched(cn)) {
            System.out.println("ALREADY");
            return;
        }
        MethodNode mn = findClinit(cn);
        int flipped = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC
                    && CMP.equals(f.owner) && "LESS_THAN_OR_EQUAL".equals(f.name)) {
                AbstractInsnNode nx = nextReal(n);
                AbstractInsnNode nx2 = nx != null ? nextReal(nx) : null;
                if (nx2 instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESPECIAL
                        && DSS.equals(m.owner) && "<init>".equals(m.name)) {
                    f.name = "GREATER_THAN_OR_EQUAL";
                    flipped++;
                }
            }
        }
        if (flipped != 2) throw new IllegalStateException("expected 2 LESS_THAN_OR_EQUAL flips, got " + flipped);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(Path.of(args[2]), out);
        System.out.println("PATCHED");
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) analyzer.analyze(cn.name, mn);
        cr.accept(new CheckClassAdapter(new ClassNode(), true), 0);
    }

    private static MethodNode findClinit(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("missing <clinit> in GunRenderType");
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME || n.getType() == AbstractInsnNode.LABEL)) {
            n = n.getNext();
        }
        return n;
    }

    private static boolean isPatched(ClassNode cn) {
        MethodNode mn = findClinit(cn);
        int lte = 0, gte = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC && CMP.equals(f.owner)) {
                AbstractInsnNode nx = nextReal(n);
                AbstractInsnNode nx2 = nx != null ? nextReal(nx) : null;
                if (nx2 instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESPECIAL
                        && DSS.equals(m.owner) && "<init>".equals(m.name)) {
                    if ("LESS_THAN_OR_EQUAL".equals(f.name)) lte++;
                    if ("GREATER_THAN_OR_EQUAL".equals(f.name)) gte++;
                }
            }
        }
        return lte == 0 && gte >= 2;
    }
}
"""


def find_asm_cp() -> str:
    roots = [
        Path(r"C:\oalgocraft\tools\asm"),
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path.home() / ".gradle" / "caches",
    ]
    jars: dict[str, Path] = {}
    needed = ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-util-9.")
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            name = p.name
            if not name.endswith(".jar") or "sources" in name or "javadoc" in name:
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in jars:
                    jars[prefix] = p
        if all(k in jars for k in needed):
            break
    missing = [k for k in needed if k not in jars]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars: {missing}")
    return os.pathsep.join(str(p) for p in jars.values())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compile_helper(wd: Path, asm_cp: str) -> None:
    src = wd / "PatchNtglReverseZ.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run(["javac", "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    cp = os.pathsep.join([str(wd), asm_cp])
    r = subprocess.run(["java", "-Xverify:all", "-cp", cp, "PatchNtglReverseZ", *args],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"helper failed ({args}):\n{r.stdout}")
    return r.stdout.strip()


def write_jar_atomic(src_jar: Path, patched_map: dict[str, bytes]) -> None:
    tmp_jar = src_jar.with_suffix(".tmp_ntgl_rz")
    with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        seen: set[str] = set()
        for info in zin.infolist():
            if info.filename in seen:
                continue
            seen.add(info.filename)
            payload = patched_map.get(info.filename, zin.read(info.filename))
            ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if info.filename in patched_map else info.date_time)
            ni.external_attr = info.external_attr
            ni.compress_type = zipfile.ZIP_STORED if (
                info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
            ) else info.compress_type
            zout.writestr(ni, payload)
    with zipfile.ZipFile(tmp_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"testzip failed on {bad}")
        for name in zchk.namelist():
            if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                with zipfile.ZipFile(zchk.open(name), "r") as jz:
                    jbad = jz.testzip()
                    if jbad is not None:
                        tmp_jar.unlink(missing_ok=True)
                        raise RuntimeError(f"nested jar testzip failed on {name}: {jbad}")
    os.replace(tmp_jar, src_jar)


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        inp = wd / "chk.class"
        inp.write_bytes(zf.read(TARGET_ENTRY))
        return run_helper(wd, asm_cp, "check", str(inp))


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[str, int]:
    if check_jar(jar_path, wd, asm_cp) == "PATCHED":
        return "ALREADY_PATCHED", 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        inp, outp = wd / "in.class", wd / "out.class"
        inp.write_bytes(zf.read(TARGET_ENTRY))
        run_helper(wd, asm_cp, "patch", str(inp), str(outp))
    write_jar_atomic(jar_path, {TARGET_ENTRY: outp.read_bytes()})
    return "PATCHED", 1


def verify_javap(jar_path: Path, wd: Path) -> int:
    javap_bin = Path(r"C:\oalgocraft\_build\jdk25\bin\javap.exe")
    cmd = str(javap_bin) if javap_bin.exists() else "javap"
    with zipfile.ZipFile(jar_path, "r") as zf:
        p = wd / "jv.class"
        p.write_bytes(zf.read(TARGET_ENTRY))
    res = subprocess.run([cmd, "-p", "-c", "-v", str(p)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace")
    return sum(1 for ln in res.stdout.splitlines() if ln.startswith("Error:"))


def run_self_test(jar_path: Path) -> int:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="ntgl_rz_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        c1, c2 = wd / "c1.jar", wd / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        r1, cnt1 = apply_jar(c1, wd, asm_cp)
        h1 = sha256_file(c1)
        r2, cnt2 = apply_jar(c1, wd, asm_cp)
        idem = (r2 == "ALREADY_PATCHED" and cnt2 == 0 and h1 == sha256_file(c1))
        apply_jar(c2, wd, asm_cp)
        det = (h1 == sha256_file(c2))
        neg_ok = False
        bad = wd / "bad.class"
        bad.write_bytes(b"\x00\x01\x02\x03")
        try:
            run_helper(wd, asm_cp, "check", str(bad))
        except RuntimeError:
            neg_ok = True
        jerr = verify_javap(c1, wd)
        with zipfile.ZipFile(c1, "r") as zf:
            tzip = zf.testzip()
            bad_jij = [n for n in zf.namelist()
                       if n.startswith("META-INF/jarjar/") and n.endswith(".jar")
                       and zipfile.ZipFile(zf.open(n), "r").testzip() is not None]
        print(f"SELF_TEST r1={r1} count={cnt1} IDEM={idem} DET={det} NEG={neg_ok} testzip={tzip} bad_jij={len(bad_jij)} javap_classes=1 javap_err={jerr} sha256={h1[:16]}")
        return 0 if (idem and det and neg_ok and tzip is None and not bad_jij and jerr == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", default=None)
    ap.add_argument("--jar", dest="jar_opt", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar_path = Path(args.jar_opt or args.jar or str(DEFAULT_JAR))
    if not jar_path.exists():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    if args.self_test:
        return run_self_test(jar_path)
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="ntgl_rz_run_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.apply:
            res, cnt = apply_jar(jar_path, wd, asm_cp)
            st = check_jar(jar_path, wd, asm_cp)
            print(f"{res} count={cnt} check={st} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
            return 0 if st == "PATCHED" else 1
        st = check_jar(jar_path, wd, asm_cp)
        print(st)
        return 0 if st == "PATCHED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
