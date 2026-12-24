#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher preventing JourneyMap minimap from overlapping JEI/container GUIs (#3119/#3120).

Fixes 4K UI overlap where JourneyMap's circular minimap rendered behind JEI's top-right item grid
on Creative/Survival Inventory and container screens:
1. `journeymap/client/properties/CoreProperties.<init>`: changes default of
   `allowMiniMapBehindScreens` (`jm.common.minimap_behind_screens`) from `true` (`ICONST_1`)
   to `false` (`ICONST_0`) for all new/reset configs.
2. `journeymap/client/event/handlers/ScreenEventHandler.allowableDrawScreens(Screen)`: excludes
   `net/minecraft/client/gui/screens/inventory/AbstractContainerScreen` (reusing the existing
   return-false branch target -> zero StackMapTable changes) so existing installs with saved
   `"allowMiniMapBehindScreens": "true"` also never overlap JEI on inventory/machine screens.

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS`). Preserves `ZIP_STORED`
on nested `META-INF/jarjar/*.jar` entries.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\journeymap-neoforge-26.4-6.0.12.jar")
CORE_PROPS_CLASS = "journeymap/client/properties/CoreProperties.class"
SCREEN_HANDLER_CLASS = "journeymap/client/event/handlers/ScreenEventHandler.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchJourneyMapHideBehindScreens {
    private static final String CORE_PROPS = "journeymap/client/properties/CoreProperties";
    private static final String SCREEN_HANDLER = "journeymap/client/event/handlers/ScreenEventHandler";
    private static final String KEY_STR = "jm.common.minimap_behind_screens";
    private static final String FIELD_NAME = "allowMiniMapBehindScreens";
    private static final String CHAT_SCREEN = "net/minecraft/client/gui/screens/ChatScreen";
    private static final String CONTAINER_SCREEN = "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static int handleCoreProps(String mode, byte[] inBytes, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!CORE_PROPS.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            return 2;
        }
        MethodNode init = null;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name) && "()V".equals(mn.desc)) {
                init = mn;
                break;
            }
        }
        if (init == null) {
            System.err.println("Missing CoreProperties.<init>()V");
            return 2;
        }

        AbstractInsnNode targetConst = null;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && KEY_STR.equals(ldc.cst)) {
                AbstractInsnNode c = ldc.getNext();
                if (c != null && (c.getOpcode() == Opcodes.ICONST_0 || c.getOpcode() == Opcodes.ICONST_1)) {
                    AbstractInsnNode call = c.getNext();
                    AbstractInsnNode put = call != null ? call.getNext() : null;
                    if (call instanceof MethodInsnNode min && "<init>".equals(min.name)
                            && put instanceof FieldInsnNode fin && FIELD_NAME.equals(fin.name)) {
                        targetConst = c;
                        break;
                    }
                }
            }
        }
        if (targetConst == null) {
            System.err.println("Could not locate allowMiniMapBehindScreens init sequence");
            return 2;
        }

        boolean already = targetConst.getOpcode() == Opcodes.ICONST_0;
        if ("check".equals(mode)) {
            System.out.println(already ? "CORE_PROPS=ALREADY_PATCHED" : "CORE_PROPS=UNPATCHED");
            return already ? 0 : 1;
        }
        if (already) {
            Files.write(outPath, inBytes);
            System.out.println("CORE_PROPS=ALREADY_PATCHED");
            return 0;
        }
        init.instructions.set(targetConst, new InsnNode(Opcodes.ICONST_0));
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("CORE_PROPS=PATCHED");
        return 0;
    }

    private static int handleScreenHandler(String mode, byte[] inBytes, Path outPath) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, 0);
        if (!SCREEN_HANDLER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            return 2;
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("allowableDrawScreens".equals(mn.name)
                    && "(Lnet/minecraft/client/gui/screens/Screen;)Z".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("Missing ScreenEventHandler.allowableDrawScreens");
            return 2;
        }

        boolean already = false;
        JumpInsnNode chatJump = null;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.INSTANCEOF) {
                if (CONTAINER_SCREEN.equals(tin.desc)) {
                    already = true;
                } else if (CHAT_SCREEN.equals(tin.desc)) {
                    AbstractInsnNode nxt = tin.getNext();
                    if (nxt instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFNE) {
                        chatJump = jin;
                    }
                }
            }
        }
        if (chatJump == null) {
            System.err.println("Could not locate ChatScreen instanceof branch in allowableDrawScreens");
            return 2;
        }

        if ("check".equals(mode)) {
            System.out.println(already ? "SCREEN_HANDLER=ALREADY_PATCHED" : "SCREEN_HANDLER=UNPATCHED");
            return already ? 0 : 1;
        }
        if (already) {
            Files.write(outPath, inBytes);
            System.out.println("SCREEN_HANDLER=ALREADY_PATCHED");
            return 0;
        }

        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, CONTAINER_SCREEN));
        ins.add(new JumpInsnNode(Opcodes.IFNE, chatJump.label));
        target.instructions.insert(chatJump, ins);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyClass(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("SCREEN_HANDLER=PATCHED");
        return 0;
    }

    public static void main(String[] args) throws Exception {
        String which = args[0];
        String mode = args[1];
        Path inPath = Paths.get(args[2]);
        byte[] inBytes = Files.readAllBytes(inPath);
        if ("verify".equals(mode)) {
            verifyClass(inBytes);
            System.out.println("VERIFY_OK");
            System.exit(0);
        }
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        int rc = "core".equals(which)
                ? handleCoreProps(mode, inBytes, outPath)
                : handleScreenHandler(mode, inBytes, outPath);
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
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src = td_path / "PatchJourneyMapHideBehindScreens.java"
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
            if CORE_PROPS_CLASS not in names or SCREEN_HANDLER_CLASS not in names:
                return 2, f"ERROR: missing target JourneyMap class in {jar_path}"
            core_in = zf.read(CORE_PROPS_CLASS)
            scr_in = zf.read(SCREEN_HANDLER_CLASS)
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    msgs: list[str] = []
    replacements: dict[str, bytes] = {}
    worst = 0
    for which, entry, raw in (("core", CORE_PROPS_CLASS, core_in), ("screen", SCREEN_HANDLER_CLASS, scr_in)):
        in_f = td_path / f"{which}_in.class"
        out_f = td_path / f"{which}_out.class"
        in_f.write_bytes(raw)
        if out_f.exists():
            out_f.unlink()
        cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchJourneyMapHideBehindScreens", which, mode, str(in_f)]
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
    w1 = td_path / "t1.jar"
    w2 = td_path / "t2.jar"
    bad = td_path / "neg.jar"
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
    assert rc_a2 == 0 and sha256_file(w1) == h1, "IDEM second apply changed bytes"

    rc_det, _ = run_mode(w2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(w2) == h1, "DET mismatch across independent applies"

    with zipfile.ZipFile(w1, "r") as zf:
        assert zf.testzip() is None, "testzip failed"
        bad_jij = [
            i.filename for i in zf.infolist()
            if i.filename.startswith("META-INF/jarjar/")
            and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        assert not bad_jij, f"JIJ not ZIP_STORED: {bad_jij}"

    print(
        f"SELF_TEST PASS: BEFORE={rc_before} APPLY1={rc_a1} AFTER={rc_after} APPLY2={rc_a2} "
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

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="jm_hide_screens_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        mode = "apply" if args.apply else "check"
        rc, msg = run_mode(args.jar, mode, td_path, java, cp)
        if msg:
            print(msg)
        return rc


if __name__ == "__main__":
    sys.exit(main())
