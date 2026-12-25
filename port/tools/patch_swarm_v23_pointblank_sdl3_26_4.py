#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for PointBlank MC 26.4 SDL3 mouse & key inputs.

Target canonical JAR:
  C:\\oalgocraft\\_build\\missing-mods-staged\\pointblank-neoforge-26.4-2.2.0.jar

MC 26.4 uses SDL3 constants (verified in MouseButtonInfo bytecode & InputConstants):
  - Mouse buttons: 1 = Left, 2 = Middle, 3 = Right (replacing legacy GLFW 0/1/2)
  - Scancodes: LShift=225, RShift=229, LCtrl=224, RCtrl=228, LAlt=226, RAlt=230, Y=28

Fixes (5 classes):
  1. MouseInteractionHandler.<init>: rotatingButton=0->1, translatingButton=1->3.
  2. CraftingScreen.{mouseClicked, mouseReleased}: button == 0 -> button == 1 (LMB scrollbar).
  3. ExtensionPackSelectionList$PackEntry.mouseClicked: button == 0 -> button == 1 (LMB select).
  4. KeyModifierType.{isDown, getActiveModifier}: remap GLFW 340/344/341/345/342/346 -> SDL3.
  5. ClientEventHandler.onClientTick: remap unbound fallback key 89 -> 28 (SDL3 Y).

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\pointblank-neoforge-26.4-2.2.0.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASSES = [
    ("mih", "com/vicmatskiv/pointblank/client/gui/MouseInteractionHandler.class"),
    ("craft", "com/vicmatskiv/pointblank/client/gui/CraftingScreen.class"),
    ("pack_entry", "com/vicmatskiv/pointblank/client/gui/ExtensionPackSelectionList$PackEntry.class"),
    ("kmod", "com/vicmatskiv/pointblank/input/KeyModifierType.class"),
    ("ceh", "com/vicmatskiv/pointblank/client/ClientEventHandler.class"),
]

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchPointBlankSdl3 {
    private static final String MBE = "net/minecraft/client/input/MouseButtonEvent";
    private static final String IC = "com/mojang/blaze3d/platform/InputConstants";
    private static final Map<Integer, Integer> MOD_MAP = Map.of(
        340, 225, 344, 229,
        341, 224, 345, 228,
        342, 226, 346, 230
    );

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        byte[] bytes = Files.readAllBytes(Path.of(args[2]));
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        if ("check".equals(mode)) {
            System.out.println(isPatched(kind, cn) ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (!"patch".equals(mode)) throw new IllegalArgumentException("bad mode: " + mode);
        if (isPatched(kind, cn)) {
            System.out.println("ALREADY");
            return;
        }
        boolean changed = patch(kind, cn);
        if (!changed) throw new IllegalStateException("no changes applied for " + kind);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(Path.of(args[3]), out);
        System.out.println("PATCHED");
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
        cr.accept(new CheckClassAdapter(new ClassNode(), true), 0);
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME || n.getType() == AbstractInsnNode.LABEL)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME || n.getType() == AbstractInsnNode.LABEL)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static boolean isIsKeyDown(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKESTATIC
            && IC.equals(m.owner) && "isKeyDown".equals(m.name) && "(I)Z".equals(m.desc);
    }

    private static boolean isButtonCall(AbstractInsnNode n) {
        return n instanceof MethodInsnNode m && m.getOpcode() == Opcodes.INVOKEVIRTUAL
            && MBE.equals(m.owner) && "button".equals(m.name) && "()I".equals(m.desc);
    }

    private static int intVal(AbstractInsnNode n) {
        if (n == null) return Integer.MIN_VALUE;
        if (n.getOpcode() >= Opcodes.ICONST_M1 && n.getOpcode() <= Opcodes.ICONST_5) return n.getOpcode() - Opcodes.ICONST_0;
        if (n instanceof IntInsnNode ii && (ii.getOpcode() == Opcodes.BIPUSH || ii.getOpcode() == Opcodes.SIPUSH)) return ii.operand;
        return Integer.MIN_VALUE;
    }

    private static boolean isPatched(String kind, ClassNode cn) {
        return switch (kind) {
            case "mih" -> {
                MethodNode mn = findMethod(cn, "<init>", null);
                if (mn == null) yield false;
                boolean rot = false, tr = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTFIELD) {
                        int v = intVal(prevReal(n));
                        if ("rotatingButton".equals(f.name) && v == 1) rot = true;
                        if ("translatingButton".equals(f.name) && v == 3) tr = true;
                    }
                }
                yield rot && tr;
            }
            case "craft" -> isButtonOneCheck(findMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z"), true)
                && isButtonOneCheck(findMethod(cn, "mouseReleased", "(L" + MBE + ";)Z"), false);
            case "pack_entry" -> isButtonOneCheck(findMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z"), false);
            case "kmod" -> isKmodPatched(cn);
            case "ceh" -> {
                MethodNode mn = findMethod(cn, "onClientTick", null);
                if (mn == null) yield false;
                boolean has28 = false, has89 = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (isIsKeyDown(n)) {
                        int v = intVal(prevReal(n));
                        if (v == 28) has28 = true;
                        if (v == 89) has89 = true;
                    }
                }
                yield has28 && !has89;
            }
            default -> throw new IllegalArgumentException("unknown kind: " + kind);
        };
    }

    private static boolean isButtonOneCheck(MethodNode mn, boolean viaLocal) {
        if (mn == null) return false;
        int btnVar = -1;
        if (viaLocal) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isButtonCall(n) && nextReal(n) instanceof VarInsnNode st && st.getOpcode() == Opcodes.ISTORE) {
                    btnVar = st.var;
                    break;
                }
            }
            if (btnVar < 0) return false;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean hit = viaLocal
                ? (n instanceof VarInsnNode ld && ld.getOpcode() == Opcodes.ILOAD && ld.var == btnVar)
                : isButtonCall(n);
            if (hit) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1
                        && n2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPNE) {
                    return true;
                }
            }
        }
        return false;
    }

    private static boolean isKmodPatched(ClassNode cn) {
        int found = 0;
        for (String mname : new String[]{"isDown", "getActiveModifier"}) {
            MethodNode mn = findMethod(cn, mname, null);
            if (mn == null) return false;
            Set<Integer> seen = new HashSet<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isIsKeyDown(n)) {
                    int v = intVal(prevReal(n));
                    if (MOD_MAP.containsKey(v)) return false;
                    if (MOD_MAP.containsValue(v)) seen.add(v);
                }
            }
            if (seen.size() == 6) found++;
        }
        return found == 2;
    }

    private static boolean patch(String kind, ClassNode cn) {
        return switch (kind) {
            case "mih" -> patchMih(cn);
            case "craft" -> {
                boolean a = patchButtonZeroToOne(findMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z"), true);
                boolean b = patchButtonZeroToOne(findMethod(cn, "mouseReleased", "(L" + MBE + ";)Z"), false);
                yield a || b;
            }
            case "pack_entry" -> patchButtonZeroToOne(findMethod(cn, "mouseClicked", "(L" + MBE + ";Z)Z"), false);
            case "kmod" -> patchKmod(cn);
            case "ceh" -> patchCeh(cn);
            default -> throw new IllegalArgumentException("unknown kind: " + kind);
        };
    }

    private static boolean patchMih(ClassNode cn) {
        MethodNode mn = findMethod(cn, "<init>", null);
        if (mn == null) throw new IllegalStateException("missing MouseInteractionHandler.<init>");
        boolean rot = false, tr = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTFIELD) {
                AbstractInsnNode p = prevReal(n);
                if ("rotatingButton".equals(f.name) && intVal(p) == 0) {
                    mn.instructions.set(p, new InsnNode(Opcodes.ICONST_1));
                    rot = true;
                } else if ("translatingButton".equals(f.name) && intVal(p) == 1) {
                    mn.instructions.set(p, new InsnNode(Opcodes.ICONST_3));
                    tr = true;
                }
            }
        }
        if (!rot || !tr) throw new IllegalStateException("expected rotatingButton=0 and translatingButton=1");
        return true;
    }

    private static boolean patchButtonZeroToOne(MethodNode mn, boolean viaLocal) {
        if (mn == null) throw new IllegalStateException("missing mouse handler method");
        if (isButtonOneCheck(mn, viaLocal)) return false;
        int btnVar = -1;
        if (viaLocal) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isButtonCall(n) && nextReal(n) instanceof VarInsnNode st && st.getOpcode() == Opcodes.ISTORE) {
                    btnVar = st.var;
                    break;
                }
            }
            if (btnVar < 0) throw new IllegalStateException("missing button local in " + mn.name);
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean hit = viaLocal
                ? (n instanceof VarInsnNode ld && ld.getOpcode() == Opcodes.ILOAD && ld.var == btnVar)
                : isButtonCall(n);
            if (hit) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insertBefore(j, new InsnNode(Opcodes.ICONST_1));
                    mn.instructions.set(j, new JumpInsnNode(Opcodes.IF_ICMPNE, j.label));
                    return true;
                }
            }
        }
        throw new IllegalStateException("missing button == 0 check in " + mn.name);
    }

    private static boolean patchKmod(ClassNode cn) {
        int count = 0;
        for (String mname : new String[]{"isDown", "getActiveModifier"}) {
            MethodNode mn = findMethod(cn, mname, null);
            if (mn == null) throw new IllegalStateException("missing " + mname);
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isIsKeyDown(n)) {
                    AbstractInsnNode p = prevReal(n);
                    Integer mapped = MOD_MAP.get(intVal(p));
                    if (mapped != null) {
                        mn.instructions.set(p, new IntInsnNode(Opcodes.SIPUSH, mapped));
                        count++;
                    }
                }
            }
        }
        if (count != 12) throw new IllegalStateException("expected 12 modifier keycodes, patched " + count);
        return true;
    }

    private static boolean patchCeh(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onClientTick", null);
        if (mn == null) throw new IllegalStateException("missing ClientEventHandler.onClientTick");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isIsKeyDown(n)) {
                AbstractInsnNode p = prevReal(n);
                if (intVal(p) == 89) {
                    mn.instructions.set(p, new IntInsnNode(Opcodes.BIPUSH, 28));
                    return true;
                }
            }
        }
        throw new IllegalStateException("missing isKeyDown(89) in ClientEventHandler.onClientTick");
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
    src = wd / "PatchPointBlankSdl3.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    r = subprocess.run(["javac", "-cp", asm_cp, str(src)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> str:
    cp = os.pathsep.join([str(wd), asm_cp])
    r = subprocess.run(["java", "-Xverify:all", "-cp", cp, "PatchPointBlankSdl3", *args],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"helper failed ({args}):\n{r.stdout}")
    return r.stdout.strip()


def write_jar_atomic(src_jar: Path, patched_map: dict[str, bytes]) -> None:
    tmp_jar = src_jar.with_suffix(".tmp_pb_sdl3")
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


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[str, list[str]]:
    missing: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in TARGET_CLASSES:
            inp = wd / f"chk_{kind}.class"
            inp.write_bytes(zf.read(entry))
            if run_helper(wd, asm_cp, "check", kind, str(inp)) != "PATCHED":
                missing.append(kind)
    return ("PATCHED" if not missing else f"NEEDS_PATCH({','.join(missing)})"), missing


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[str, int]:
    st, _ = check_jar(jar_path, wd, asm_cp)
    if st == "PATCHED":
        return "ALREADY_PATCHED", 0
    patched_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in TARGET_CLASSES:
            inp = wd / f"in_{kind}.class"
            outp = wd / f"out_{kind}.class"
            inp.write_bytes(zf.read(entry))
            res = run_helper(wd, asm_cp, "patch", kind, str(inp), str(outp))
            if res == "PATCHED":
                patched_map[entry] = outp.read_bytes()
    if patched_map:
        write_jar_atomic(jar_path, patched_map)
    return "PATCHED", len(patched_map)


def verify_javap(jar_path: Path, wd: Path) -> tuple[int, int]:
    javap_bin = Path(r"C:\oalgocraft\_build\jdk25\bin\javap.exe")
    cmd = str(javap_bin) if javap_bin.exists() else "javap"
    paths: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in TARGET_CLASSES:
            p = wd / f"jv_{kind}.class"
            p.write_bytes(zf.read(entry))
            paths.append(str(p))
    res = subprocess.run([cmd, "-p", "-c", "-v", *paths], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace")
    errs = sum(1 for ln in res.stdout.splitlines() if ln.startswith("Error:"))
    return len(paths), errs


def run_self_test(jar_path: Path) -> int:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="pb_sdl3_st_") as td:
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
            run_helper(wd, asm_cp, "check", "mih", str(bad))
        except RuntimeError:
            neg_ok = True
        ncls, jerr = verify_javap(c1, wd)
        with zipfile.ZipFile(c1, "r") as zf:
            tzip = zf.testzip()
            bad_jij = [n for n in zf.namelist()
                       if n.startswith("META-INF/jarjar/") and n.endswith(".jar")
                       and zipfile.ZipFile(zf.open(n), "r").testzip() is not None]
        print(f"SELF_TEST r1={r1} count={cnt1} IDEM={idem} DET={det} NEG={neg_ok} testzip={tzip} bad_jij={len(bad_jij)} javap_classes={ncls} javap_err={jerr} sha256={h1[:16]}")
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
    with tempfile.TemporaryDirectory(prefix="pb_sdl3_run_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.apply:
            res, cnt = apply_jar(jar_path, wd, asm_cp)
            st, _ = check_jar(jar_path, wd, asm_cp)
            print(f"{res} count={cnt} check={st} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
            return 0 if st == "PATCHED" else 1
        st, missing = check_jar(jar_path, wd, asm_cp)
        print(f"{st} missing={missing}")
        return 0 if st == "PATCHED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
