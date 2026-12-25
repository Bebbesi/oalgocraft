#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for iris-neoforge-1.12.5+mc26.4.1.jar.

Fixes the keybind conflict where pressing `K` triggers `iris.keybind.toggleShaders`
instead of opening `puffish_skills`'s skill tree (`key.puffish_skills.open`).

Root cause:
  In Minecraft 26.4 (SDL3 scancodes), `InputConstants.KEY_K` is `14` and
  `InputConstants.KEY_F8` is `65`.
  `net.irisshaders.iris.Iris#onEarlyInitialize()V` constructs `toggleShadersKeybind`
  with default scancode `14` (`bipush 14`), colliding directly with
  `puffish_skills`'s `OPEN_KEY_BINDING` (also `14`). Because fresh or unmanaged
  profiles do not always carry `config/defaultoptions/keybindings.txt`, Iris's
  built-in default should match the pack override on `F8` (`65`), which is unused
  in vanilla MC 26.4 and across pack mods and exists on ANSI/ISO/TKL layouts.

Fix:
  Replaces `bipush 14` with `bipush 65` in the `new KeyMapping(
  "iris.keybind.toggleShaders", InputConstants.Type.KEYBOARD, 14,
  irisKeybindCategory)` initializer inside `Iris#onEarlyInitialize()V`, and adds
  marker `oalgo$irisToggleShadersReboundToF8()Z`.

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` — never
`COMPUTE_FRAMES` — plus `CheckClassAdapter` and `BasicVerifier`). Preserves nested
JARs (`ZIP_STORED`), entry order, dates, and attributes.

Usage:
  python port/tools/patch_w3_iris_toggle_key_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w3_iris_toggle_key_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w3_iris_toggle_key_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "iris-neoforge-1.12.5+mc26.4.1.jar"
TARGET_CLASS = "net/irisshaders/iris/Iris.class"

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchIrisToggleKey {
    static final String OWNER = "net/irisshaders/iris/Iris";
    static final String METHOD_NAME = "onEarlyInitialize";
    static final String METHOD_DESC = "()V";
    static final String KEY_NAME = "iris.keybind.toggleShaders";
    static final String KEY_MAPPING = "net/minecraft/client/KeyMapping";
    static final String KEY_TYPE = "com/mojang/blaze3d/platform/InputConstants$Type";
    static final String KEY_CATEGORY = "net/minecraft/client/KeyMapping$Category";
    static final String KEY_CTOR_DESC =
        "(Ljava/lang/String;Lcom/mojang/blaze3d/platform/InputConstants$Type;ILnet/minecraft/client/KeyMapping$Category;)V";
    static final String PLATFORM_HELPERS = "net/irisshaders/iris/platform/IrisPlatformHelpers";
    static final String REGISTER_DESC = "(Lnet/minecraft/client/KeyMapping;)Lnet/minecraft/client/KeyMapping;";
    static final String MARKER_NAME = "oalgo$irisToggleShadersReboundToF8";
    static final String MARKER_DESC = "()Z";
    static final int SDL_SCANCODE_K = 14;
    static final int SDL_SCANCODE_F8 = 65;

    static ClassNode readCn(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode ins) {
        AbstractInsnNode cur = ins == null ? null : ins.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    static AbstractInsnNode findToggleShadersKeyPush(ClassNode cn) {
        MethodNode method = findMethod(cn, METHOD_NAME, METHOD_DESC);
        if (method == null) {
            throw new IllegalStateException("Missing " + METHOD_NAME + METHOD_DESC + " in " + cn.name);
        }
        AbstractInsnNode match = null;
        for (AbstractInsnNode ins = method.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (!(ins instanceof LdcInsnNode ldc) || !KEY_NAME.equals(ldc.cst)) continue;
            AbstractInsnNode typeGet = nextReal(ldc);
            AbstractInsnNode keyPush = nextReal(typeGet);
            AbstractInsnNode catGet = nextReal(keyPush);
            AbstractInsnNode ctorCall = nextReal(catGet);
            AbstractInsnNode regCall = nextReal(ctorCall);
            AbstractInsnNode fieldPut = nextReal(regCall);
            if (typeGet == null || keyPush == null || catGet == null
                || ctorCall == null || regCall == null || fieldPut == null) {
                continue;
            }
            if (!(typeGet instanceof FieldInsnNode fiType)
                || fiType.getOpcode() != Opcodes.GETSTATIC
                || !KEY_TYPE.equals(fiType.owner)
                || !"KEYBOARD".equals(fiType.name)
                || !("L" + KEY_TYPE + ";").equals(fiType.desc)) {
                continue;
            }
            if (!(catGet instanceof FieldInsnNode fiCat)
                || fiCat.getOpcode() != Opcodes.GETSTATIC
                || !OWNER.equals(fiCat.owner)
                || !"irisKeybindCategory".equals(fiCat.name)
                || !("L" + KEY_CATEGORY + ";").equals(fiCat.desc)) {
                continue;
            }
            if (!(ctorCall instanceof MethodInsnNode mi)
                || mi.getOpcode() != Opcodes.INVOKESPECIAL
                || !KEY_MAPPING.equals(mi.owner)
                || !"<init>".equals(mi.name)
                || !KEY_CTOR_DESC.equals(mi.desc)) {
                continue;
            }
            if (!(regCall instanceof MethodInsnNode miReg)
                || miReg.getOpcode() != Opcodes.INVOKEINTERFACE
                || !PLATFORM_HELPERS.equals(miReg.owner)
                || !"registerKeyBinding".equals(miReg.name)
                || !REGISTER_DESC.equals(miReg.desc)) {
                continue;
            }
            if (!(fieldPut instanceof FieldInsnNode fiPut)
                || fiPut.getOpcode() != Opcodes.PUTSTATIC
                || !OWNER.equals(fiPut.owner)
                || !"toggleShadersKeybind".equals(fiPut.name)
                || !("L" + KEY_MAPPING + ";").equals(fiPut.desc)) {
                continue;
            }
            if (match != null) {
                throw new IllegalStateException("Multiple toggleShadersKeybind initializers found in " + cn.name);
            }
            match = keyPush;
        }
        if (match == null) {
            throw new IllegalStateException(
                "PRECONDITION_FAIL: toggleShadersKeybind KeyMapping initializer not found in " + cn.name);
        }
        return match;
    }

    static boolean isPatched(ClassNode cn) {
        if (findMethod(cn, MARKER_NAME, MARKER_DESC) == null) return false;
        AbstractInsnNode keyPush = findToggleShadersKeyPush(cn);
        return keyPush instanceof IntInsnNode ii
            && ii.getOpcode() == Opcodes.BIPUSH
            && ii.operand == SDL_SCANCODE_F8;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode checkCn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checkCn, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkCn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(checkCn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "VERIFY_FAIL " + checkCn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static void patchClass(ClassNode cn) {
        MethodNode method = findMethod(cn, METHOD_NAME, METHOD_DESC);
        AbstractInsnNode keyPush = findToggleShadersKeyPush(cn);
        if (!(keyPush instanceof IntInsnNode ii)
            || ii.getOpcode() != Opcodes.BIPUSH
            || ii.operand != SDL_SCANCODE_K) {
            throw new IllegalStateException(
                "PRECONDITION_FAIL: expected bipush " + SDL_SCANCODE_K
                + " for toggleShadersKeybind default key, got opcode=" + keyPush.getOpcode());
        }
        method.instructions.set(keyPush, new IntInsnNode(Opcodes.BIPUSH, SDL_SCANCODE_F8));

        if (findMethod(cn, MARKER_NAME, MARKER_DESC) == null) {
            MethodNode marker = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, MARKER_NAME, MARKER_DESC, null, null);
            marker.instructions.add(new InsnNode(Opcodes.ICONST_1));
            marker.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(marker);
        }
    }

    static byte[] makeStubType() throws Exception {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, KEY_TYPE, null, "java/lang/Object", null);
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "KEYBOARD", "L" + KEY_TYPE + ";", null, null));
        return writeAndVerify(cn);
    }

    static byte[] makeStubCategory() throws Exception {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, KEY_CATEGORY, null, "java/lang/Object", null);
        return writeAndVerify(cn);
    }

    static byte[] makeStubKeyMapping() throws Exception {
        ClassNode cn = new ClassNode();
        cn.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, KEY_MAPPING, null, "java/lang/Object", null);
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL, "name", "Ljava/lang/String;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL, "keyCode", "I", null, null));
        MethodNode ctor = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", KEY_CTOR_DESC, null, null);
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ctor.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, KEY_MAPPING, "name", "Ljava/lang/String;"));
        ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ctor.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ctor.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, KEY_MAPPING, "keyCode", "I"));
        ctor.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ctor);
        return writeAndVerify(cn);
    }

    static byte[] makeStubPlatformHelpers() throws Exception {
        ClassNode cn = new ClassNode();
        cn.visit(
            Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_INTERFACE | Opcodes.ACC_ABSTRACT,
            PLATFORM_HELPERS, null, "java/lang/Object", null);
        cn.methods.add(new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_ABSTRACT, "registerKeyBinding", REGISTER_DESC, null, null));
        return writeAndVerify(cn);
    }

    static void runRuntimeTest(byte[] patchedBytes) throws Exception {
        ClassNode srcCn = readCn(patchedBytes);
        if (!isPatched(srcCn)) throw new AssertionError("Patched class failed isPatched check");
        AbstractInsnNode keyPush = findToggleShadersKeyPush(srcCn);
        AbstractInsnNode typeGet = keyPush.getPrevious();
        while (typeGet != null && typeGet.getOpcode() < 0) typeGet = typeGet.getPrevious();
        AbstractInsnNode ldc = typeGet == null ? null : typeGet.getPrevious();
        while (ldc != null && ldc.getOpcode() < 0) ldc = ldc.getPrevious();
        if (ldc == null) throw new IllegalStateException("Failed to locate ldc for toggleShadersKeybind");
        AbstractInsnNode catGet = nextReal(keyPush);
        AbstractInsnNode ctorCall = nextReal(catGet);

        // Execute the exact patched KeyMapping construction bytecode sequence against minimal stubs.
        ClassNode holder = new ClassNode();
        holder.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, OWNER, null, "java/lang/Object", null);
        holder.fields.add(new FieldNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "irisKeybindCategory", "L" + KEY_CATEGORY + ";", null, null));
        holder.fields.add(new FieldNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "toggleShadersKeybind", "L" + KEY_MAPPING + ";", null, null));
        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "build", "()V", null, null);
        init.instructions.add(new TypeInsnNode(Opcodes.NEW, KEY_MAPPING));
        init.instructions.add(new InsnNode(Opcodes.DUP));
        init.instructions.add(ldc.clone(Collections.emptyMap()));
        init.instructions.add(typeGet.clone(Collections.emptyMap()));
        init.instructions.add(keyPush.clone(Collections.emptyMap()));
        init.instructions.add(catGet.clone(Collections.emptyMap()));
        init.instructions.add(ctorCall.clone(Collections.emptyMap()));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "toggleShadersKeybind", "L" + KEY_MAPPING + ";"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        holder.methods.add(init);

        Map<String, byte[]> defs = new HashMap<>();
        defs.put(KEY_TYPE.replace('/', '.'), makeStubType());
        defs.put(KEY_CATEGORY.replace('/', '.'), makeStubCategory());
        defs.put(KEY_MAPPING.replace('/', '.'), makeStubKeyMapping());
        defs.put(PLATFORM_HELPERS.replace('/', '.'), makeStubPlatformHelpers());
        defs.put(OWNER.replace('/', '.'), writeAndVerify(holder));

        ClassLoader cl = new ClassLoader(null) {
            @Override
            protected Class<?> findClass(String name) throws ClassNotFoundException {
                byte[] b = defs.get(name);
                if (b == null) throw new ClassNotFoundException(name);
                return defineClass(name, b, 0, b.length);
            }
        };
        Class<?> cEntry = cl.loadClass(OWNER.replace('/', '.'));
        cEntry.getMethod("build").invoke(null);
        Object km = cEntry.getField("toggleShadersKeybind").get(null);
        String name = (String) km.getClass().getField("name").get(km);
        int keyCode = km.getClass().getField("keyCode").getInt(km);
        if (!KEY_NAME.equals(name) || keyCode != SDL_SCANCODE_F8) {
            throw new AssertionError(
                "Expected (" + KEY_NAME + ", " + SDL_SCANCODE_F8 + "), got (" + name + ", " + keyCode + ")");
        }
        System.out.println("RT_KEY_TEST=PASS name=" + name + " sdlScancode=" + keyCode);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("--check".equals(mode)) {
            ClassNode cn = readCn(Files.readAllBytes(Path.of(args[1])));
            boolean ok = isPatched(cn);
            System.out.println("Iris=" + (ok ? "PATCHED" : "UNPATCHED"));
            System.exit(ok ? 0 : 1);
        }
        if ("--apply".equals(mode)) {
            Path inPath = Path.of(args[1]);
            Path outPath = Path.of(args[2]);
            byte[] raw = Files.readAllBytes(inPath);
            ClassNode cn = readCn(raw);
            if (isPatched(cn)) {
                Files.write(outPath, raw);
                System.out.println("CHANGED=false");
                return;
            }
            patchClass(cn);
            Files.write(outPath, writeAndVerify(cn));
            System.out.println("CHANGED=true");
            return;
        }
        if ("--rt-test".equals(mode)) {
            runRuntimeTest(Files.readAllBytes(Path.of(args[1])));
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""


def compile_helper(tmp: Path) -> str:
    asm_cp = find_asm_classpath()
    javac, _ = find_java_tools()
    src = tmp / "PatchIrisToggleKey.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return str(tmp) + os.pathsep + asm_cp


def resolve_jar(target: str) -> Path:
    p = Path(target)
    return p / JAR_NAME if p.is_dir() else p


def validate_jar_has_target(jar_path: Path) -> None:
    if not jar_path.is_file():
        raise FileNotFoundError(f"JAR not found: {jar_path}")
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise KeyError(f"Missing target class {TARGET_CLASS} in {jar_path.name}")


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"{info.filename}:not_stored")
                    continue
                data = zf.read(info.filename)
                try:
                    with zipfile.ZipFile(io.BytesIO(data), "r") as nzf:
                        if nzf.testzip() is not None:
                            bad.append(f"{info.filename}:corrupt")
                except zipfile.BadZipFile:
                    bad.append(f"{info.filename}:bad_zip")
    return bad


def check_jar(jar_path: Path, cp: str, java_exe: str, tmp: Path) -> int:
    validate_jar_has_target(jar_path)
    cls_f = tmp / "chk_iris.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        cls_f.write_bytes(zf.read(TARGET_CLASS))
    return subprocess.run([java_exe, "-cp", cp, "PatchIrisToggleKey", "--check", str(cls_f)]).returncode


def apply_jar(jar_path: Path, cp: str, java_exe: str, tmp: Path) -> bool:
    validate_jar_has_target(jar_path)
    in_f = tmp / "in_iris.class"
    out_f = tmp / "out_iris.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        in_f.write_bytes(zf.read(TARGET_CLASS))
    res = subprocess.run(
        [java_exe, "-cp", cp, "PatchIrisToggleKey", "--apply", str(in_f), str(out_f)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
    )
    print(res.stdout.strip())
    if "CHANGED=false" in res.stdout:
        return False
    replacements = {TARGET_CLASS: out_f.read_bytes()}
    with zipfile.ZipFile(jar_path, "r") as zf:
        sigs = [n for n in zf.namelist() if is_signature_entry(n)]
    if sigs:
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
        os.replace(tmp_jar, jar_path)
    else:
        rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    return True


def self_test(src_jar: Path) -> int:
    if not src_jar.is_file():
        print(f"ERROR: JAR not found: {src_jar}", file=sys.stderr)
        return 2
    _, java_exe = find_java_tools()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cp = compile_helper(tmp)
        copy1 = tmp / "copy1.jar"
        copy2 = tmp / "copy2.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(src_jar, copy1)
        shutil.copy2(src_jar, copy2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_pre = check_jar(copy1, cp, java_exe, tmp)
        if rc_pre not in (0, 1):
            return 2
        apply_jar(copy1, cp, java_exe, tmp)
        sha1 = sha256_file(copy1)
        rc_post = check_jar(copy1, cp, java_exe, tmp)
        if rc_post != 0:
            return 2
        changed_again = apply_jar(copy1, cp, java_exe, tmp)
        sha_idem = sha256_file(copy1)
        idem = (not changed_again) and (sha1 == sha_idem)

        apply_jar(copy2, cp, java_exe, tmp)
        sha2 = sha256_file(copy2)
        det = (sha1 == sha2)

        neg_rc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--check", str(neg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ).returncode

        verify_zip_integrity(copy1)
        bad_jij = verify_nested_jars(copy1)

        rt_f = tmp / "rt_iris.class"
        with zipfile.ZipFile(copy1, "r") as zf:
            rt_f.write_bytes(zf.read(TARGET_CLASS))
        rt = subprocess.run(
            [java_exe, "-cp", cp, "PatchIrisToggleKey", "--rt-test", str(rt_f)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        print(rt.stdout.strip())
        print(f"SELF_TEST pre={rc_pre} post={rc_post} IDEM={idem} DET={det} NEG_RC={neg_rc} BAD_JIJ={bad_jij} SHA={sha1}")
        if not (idem and det and neg_rc == 2 and not bad_jij):
            return 2
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", help="Path to iris-neoforge-1.12.5+mc26.4.1.jar (or standalone jar) or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    try:
        if args.self_test:
            return self_test(jar_path)
        validate_jar_has_target(jar_path)
        _, java_exe = find_java_tools()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cp = compile_helper(tmp)
            if args.check:
                return check_jar(jar_path, cp, java_exe, tmp)
            apply_jar(jar_path, cp, java_exe, tmp)
            return 0
    except (FileNotFoundError, KeyError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print(f"ERROR: Java tool failed: {exc}", file=sys.stderr)
        if exc.stdout:
            print(exc.stdout, file=sys.stderr)
        if exc.stderr:
            print(exc.stderr, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
