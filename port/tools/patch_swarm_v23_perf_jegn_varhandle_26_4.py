#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for JEGN AnimatedGunRenderer$VanillaStateAccess (#3129 Wave B1).

Upgrades per-frame reflection (`Field.get` / `Field.set`, including `Integer` boxing on
`ACTIVE_LAYER_COUNT`) in `AnimatedGunRenderer$VanillaStateAccess` & `AnimatedGunRenderer`
to `static final VarHandle` with zero-boxing primitive/reference static accessors.

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS`, zero StackMapTable changes).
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\jegn-1.8.5+neoforge26.4.jar")
ACCESS_CLASS = "ttv/migami/jeg/client/render/gun/AnimatedGunRenderer$VanillaStateAccess.class"
RENDERER_CLASS = "ttv/migami/jeg/client/render/gun/AnimatedGunRenderer.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchJegnVarHandle {
    private static final String ACCESS = "ttv/migami/jeg/client/render/gun/AnimatedGunRenderer$VanillaStateAccess";
    private static final String RENDERER = "ttv/migami/jeg/client/render/gun/AnimatedGunRenderer";
    private static final String FIELD_OWNER = "java/lang/reflect/Field";
    private static final String FIELD_DESC = "Ljava/lang/reflect/Field;";
    private static final String VH_OWNER = "java/lang/invoke/VarHandle";
    private static final String VH_DESC = "Ljava/lang/invoke/VarHandle;";
    private static final String MH_OWNER = "java/lang/invoke/MethodHandles";
    private static final String LOOKUP_OWNER = "java/lang/invoke/MethodHandles$Lookup";
    private static final String LOOKUP_DESC = "Ljava/lang/invoke/MethodHandles$Lookup;";

    private static final String[] FIELDS = {
        "LAYERS", "ACTIVE_LAYER_COUNT", "SPECIAL_RENDERER", "SPECIAL_ARGUMENT"
    };

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> an = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            an.analyze(cn.name, mn);
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static void addGetter(ClassNode cn, String methodName, String vhField, String retDesc) {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_STATIC, methodName, "(Ljava/lang/Object;)" + retDesc, null, null
        );
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ACCESS, vhField, VH_DESC));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, VH_OWNER, "get", "(Ljava/lang/Object;)" + retDesc, false
        ));
        mn.instructions.add(new InsnNode("I".equals(retDesc) ? Opcodes.IRETURN : Opcodes.ARETURN));
        cn.methods.add(mn);
    }

    private static void addSetter(ClassNode cn, String methodName, String vhField) {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_STATIC, methodName, "(Ljava/lang/Object;Ljava/lang/Object;)V", null, null
        );
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ACCESS, vhField, VH_DESC));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, VH_OWNER, "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false
        ));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mn);
    }

    private static int patchAccess(String mode, byte[] inBytes, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!ACCESS.equals(cn.name)) return 2;

        boolean already = hasField(cn, "VH_ACTIVE_LAYER_COUNT");
        if ("check".equals(mode)) {
            System.out.println(already ? "ACCESS=ALREADY_PATCHED" : "ACCESS=UNPATCHED");
            return already ? 0 : 1;
        }
        if (already) {
            Files.write(outPath, inBytes);
            System.out.println("ACCESS=ALREADY_PATCHED");
            return 0;
        }

        for (String f : FIELDS) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "VH_" + f, VH_DESC, null, null
            ));
        }

        // In <clinit>, right after SPECIAL_ARGUMENT.setAccessible(true) (before GOTO out of try block),
        // initialize all 4 VarHandles via MethodHandles.lookup().unreflectVarHandle(FIELD).
        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name)) { clinit = mn; break; }
        }
        if (clinit == null) return 2;

        AbstractInsnNode insertAfter = null;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min
                    && FIELD_OWNER.equals(min.owner)
                    && "setAccessible".equals(min.name)) {
                insertAfter = n;
            }
        }
        if (insertAfter == null) return 2;

        InsnList initVh = new InsnList();
        for (String f : FIELDS) {
            initVh.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, MH_OWNER, "lookup", "()" + LOOKUP_DESC, false
            ));
            initVh.add(new FieldInsnNode(Opcodes.GETSTATIC, ACCESS, f, FIELD_DESC));
            initVh.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, LOOKUP_OWNER, "unreflectVarHandle",
                "(" + FIELD_DESC + ")" + VH_DESC, false
            ));
            initVh.add(new FieldInsnNode(Opcodes.PUTSTATIC, ACCESS, "VH_" + f, VH_DESC));
        }
        clinit.instructions.insert(insertAfter, initVh);

        addGetter(cn, "getLayers", "VH_LAYERS", "Ljava/lang/Object;");
        addGetter(cn, "getActiveLayerCount", "VH_ACTIVE_LAYER_COUNT", "I");
        addGetter(cn, "getSpecialRenderer", "VH_SPECIAL_RENDERER", "Ljava/lang/Object;");
        addSetter(cn, "setSpecialRenderer", "VH_SPECIAL_RENDERER");
        addGetter(cn, "getSpecialArgument", "VH_SPECIAL_ARGUMENT", "Ljava/lang/Object;");
        addSetter(cn, "setSpecialArgument", "VH_SPECIAL_ARGUMENT");

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("ACCESS=PATCHED");
        return 0;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n.getType() == AbstractInsnNode.LABEL
                || n.getType() == AbstractInsnNode.LINE
                || n.getType() == AbstractInsnNode.FRAME)) {
            n = n.getNext();
        }
        return n;
    }

    private static int patchRenderer(String mode, byte[] inBytes, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!RENDERER.equals(cn.name)) return 2;

        int rawFieldRefs = 0;
        int vhCalls = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fin && ACCESS.equals(fin.owner) && FIELD_DESC.equals(fin.desc)) {
                    rawFieldRefs++;
                } else if (n instanceof MethodInsnNode min && ACCESS.equals(min.owner)) {
                    vhCalls++;
                }
            }
        }

        if ("check".equals(mode)) {
            if (rawFieldRefs == 0 && vhCalls >= 10) {
                System.out.println("RENDERER=ALREADY_PATCHED calls=" + vhCalls);
                return 0;
            }
            if (rawFieldRefs >= 10 && vhCalls == 0) {
                System.out.println("RENDERER=UNPATCHED fieldRefs=" + rawFieldRefs);
                return 1;
            }
            System.err.println("Unexpected RENDERER state rawFieldRefs=" + rawFieldRefs + " vhCalls=" + vhCalls);
            return 2;
        }

        if (rawFieldRefs == 0 && vhCalls >= 10) {
            Files.write(outPath, inBytes);
            System.out.println("RENDERER=ALREADY_PATCHED calls=" + vhCalls);
            return 0;
        }

        int rewritten = 0;
        for (MethodNode mn : cn.methods) {
            List<FieldInsnNode> gets = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETSTATIC
                        && ACCESS.equals(fin.owner) && FIELD_DESC.equals(fin.desc)) {
                    gets.add(fin);
                }
            }
            for (FieldInsnNode fin : gets) {
                // Find the matching Field.get / Field.set call forward in the same basic block
                MethodInsnNode call = null;
                int steps = 0;
                for (AbstractInsnNode cur = fin.getNext(); cur != null && steps < 12; cur = cur.getNext()) {
                    int t = cur.getType();
                    if (t == AbstractInsnNode.LABEL || t == AbstractInsnNode.LINE || t == AbstractInsnNode.FRAME) {
                        continue;
                    }
                    steps++;
                    if (cur instanceof MethodInsnNode min && FIELD_OWNER.equals(min.owner)
                            && ("get".equals(min.name) || "set".equals(min.name))) {
                        call = min;
                        break;
                    }
                }
                if (call == null) {
                    System.err.println("No matching Field.get/set for " + fin.name + " in " + mn.name);
                    return 2;
                }
                boolean isGet = "get".equals(call.name);
                if ("ACTIVE_LAYER_COUNT".equals(fin.name) && isGet) {
                    AbstractInsnNode n1 = nextReal(call.getNext());
                    AbstractInsnNode n2 = n1 != null ? nextReal(n1.getNext()) : null;
                    if (!(n1 instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.CHECKCAST
                            && "java/lang/Integer".equals(tin.desc))
                            || !(n2 instanceof MethodInsnNode unbox && "java/lang/Integer".equals(unbox.owner)
                            && "intValue".equals(unbox.name))) {
                        System.err.println("Expected Integer unbox after ACTIVE_LAYER_COUNT.get");
                        return 2;
                    }
                    mn.instructions.remove(fin);
                    mn.instructions.set(call, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, ACCESS, "getActiveLayerCount", "(Ljava/lang/Object;)I", false
                    ));
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    rewritten++;
                } else {
                    String mName;
                    String mDesc;
                    if ("LAYERS".equals(fin.name) && isGet) {
                        mName = "getLayers"; mDesc = "(Ljava/lang/Object;)Ljava/lang/Object;";
                    } else if ("SPECIAL_RENDERER".equals(fin.name) && isGet) {
                        mName = "getSpecialRenderer"; mDesc = "(Ljava/lang/Object;)Ljava/lang/Object;";
                    } else if ("SPECIAL_RENDERER".equals(fin.name) && !isGet) {
                        mName = "setSpecialRenderer"; mDesc = "(Ljava/lang/Object;Ljava/lang/Object;)V";
                    } else if ("SPECIAL_ARGUMENT".equals(fin.name) && isGet) {
                        mName = "getSpecialArgument"; mDesc = "(Ljava/lang/Object;)Ljava/lang/Object;";
                    } else if ("SPECIAL_ARGUMENT".equals(fin.name) && !isGet) {
                        mName = "setSpecialArgument"; mDesc = "(Ljava/lang/Object;Ljava/lang/Object;)V";
                    } else {
                        System.err.println("Unhandled field op: " + fin.name + "." + call.name);
                        return 2;
                    }
                    mn.instructions.remove(fin);
                    mn.instructions.set(call, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, ACCESS, mName, mDesc, false
                    ));
                    rewritten++;
                }
            }
        }

        if (rewritten < 10) {
            System.err.println("Expected >=10 rewritten Field ops, got " + rewritten);
            return 2;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("RENDERER=PATCHED rewritten=" + rewritten);
        return 0;
    }

    public static void main(String[] args) throws Exception {
        String which = args[0];
        String mode = args[1];
        byte[] inBytes = Files.readAllBytes(Paths.get(args[2]));
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        int rc = "access".equals(which)
                ? patchAccess(mode, inBytes, outPath)
                : patchRenderer(mode, inBytes, outPath);
        System.exit(rc);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}{ext}"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis"):
        cands = sorted(
            p for p in (root / artifact).rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src = td_path / "PatchJegnVarHandle.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")


def rewrite_jar_entries(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zorig, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zorig.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                else:
                    data = zorig.read(info.filename)
                    if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                        ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                        ni.compress_type = zipfile.ZIP_STORED
                        zout.writestr(ni, data)
                    else:
                        zout.writestr(info, data)
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> tuple[int, str]:
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if ACCESS_CLASS not in names or RENDERER_CLASS not in names:
                return 2, f"ERROR: missing JEGN target classes in {jar_path}"
            acc_in = zf.read(ACCESS_CLASS)
            ren_in = zf.read(RENDERER_CLASS)
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    msgs: list[str] = []
    replacements: dict[str, bytes] = {}
    worst = 0
    for which, entry, raw in (("access", ACCESS_CLASS, acc_in), ("renderer", RENDERER_CLASS, ren_in)):
        in_f = td_path / f"{which}_in.class"
        out_f = td_path / f"{which}_out.class"
        in_f.write_bytes(raw)
        if out_f.exists():
            out_f.unlink()
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchJegnVarHandle", which, mode, str(in_f)]
        if mode == "apply":
            cmd.append(str(out_f))
        res = subprocess.run(cmd, capture_output=True, text=True)
        msgs.append((res.stdout or res.stderr).strip())
        if res.returncode == 2:
            return 2, "\n".join(msgs)
        if res.returncode > worst:
            worst = res.returncode
        if mode == "apply":
            new_b = out_f.read_bytes()
            if new_b != raw:
                replacements[entry] = new_b

    if mode == "apply" and replacements:
        rewrite_jar_entries(jar_path, replacements)
        msgs.append(f"WROTE {len(replacements)} classes -> {jar_path}")
    return worst, "\n".join(msgs)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    w1, w2, bad = td_path / "t1.jar", td_path / "t2.jar", td_path / "neg.jar"
    shutil.copy2(jar_path, w1)
    shutil.copy2(jar_path, w2)
    with zipfile.ZipFile(bad, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad, "check", td_path, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"
    rc_before, _ = run_mode(w1, "check", td_path, java, cp)
    assert rc_before in (0, 1), f"BEFORE unexpected rc={rc_before}"
    rc_a1, _ = run_mode(w1, "apply", td_path, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(w1)
    rc_after, msg_after = run_mode(w1, "check", td_path, java, cp)
    assert rc_after == 0 and "ALREADY_PATCHED" in msg_after, f"AFTER failed: {rc_after} {msg_after}"
    rc_a2, _ = run_mode(w1, "apply", td_path, java, cp)
    assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM failed"
    rc_det, _ = run_mode(w2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(w2) == h1, "DET failed"
    with zipfile.ZipFile(w1, "r") as zf:
        assert zf.testzip() is None, "testzip failed"
        bad_jij = [
            i.filename for i in zf.infolist()
            if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        assert not bad_jij, f"JIJ not STORED: {bad_jij}"
    print(
        f"SELF_TEST[jegn] PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
        f"IDEM=True DET=True NEG=rc{rc_neg} testzip=None JIJ_BAD=0 sha256={h1}"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2
    javac, java, cp = find_jdk_tool("javac"), find_jdk_tool("java"), os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="jegn_vh_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        rc, msg = run_mode(args.jar, "apply" if args.apply else "check", td_path, java, cp)
        if msg:
            print(msg)
        return rc


if __name__ == "__main__":
    sys.exit(main())
