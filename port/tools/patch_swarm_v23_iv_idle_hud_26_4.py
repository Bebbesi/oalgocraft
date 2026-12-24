#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Immersive Vehicles idle HUD & GUIPackMissing overhead (#2852).

Eliminates Render-thread hotspot measured in 60s active JFR (#2850: 48 Render-thread samples / 1.5%
every frame in `mcinterface261` / `minecrafttransportsimulator`: `InterfaceRender.renderVertices` 24 +
`RenderText$FontData.renderText` 18 + `InterfaceClient.getClientPlayer` 6 even with zero vehicles!):
- Every 100 ticks (`player.tickCount % 100 == 0`), `InterfaceClient` checked
  `!PackParser.arePacksPresent()` and spawned `new GUIPackMissing()` (a blinking red/black "NO PACKS
  INSTALLED" nag popup), which remained in `AGUIBase.activeGUIs` rendering 250+ characters of 3D font
  quads every single frame.
- Even when `AGUIBase.activeGUIs` is empty, `InterfaceEventsEntityRendering.renderMTSGui` and
  `InterfaceRender.renderGUI` still ran every frame allocating `new PoseStack()` and clearing batches.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
1. `mcinterface261/InterfaceClient.class`: replaces the `PackParser.arePacksPresent()` call gating
   `new GUIPackMissing()` with `ICONST_1` so the nag popup does not auto-spawn every 100 ticks.
2. `mcinterface261/InterfaceEventsEntityRendering.class`: adds `if (AGUIBase.activeGUIs.isEmpty()) return;`
   at `bci 0` of `renderMTSGui(GuiGraphicsExtractor, float)` (explicit `F_SAME` frame).
3. `mcinterface261/InterfaceRender.class`: adds
   `if (AGUIBase.activeGUIs.isEmpty()) { pendingGUIRender = false; return; }` at `bci 0` of
   `renderGUI(GuiGraphicsExtractor, int, int, int, int, float, boolean)` (explicit `F_SAME` frame).
Preserves prior PR #484 (`RenderText$FontData`) and `v19` patches untouched.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Immersive-Vehicles-26.4-24.0.0.jar")
CLS_CLIENT = "mcinterface261/InterfaceClient.class"
CLS_EVENTS = "mcinterface261/InterfaceEventsEntityRendering.class"
CLS_RENDER = "mcinterface261/InterfaceRender.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchIvIdleHud {
    private static final String AGUIBASE = "minecrafttransportsimulator/guis/components/AGUIBase";
    private static final String CLQ = "java/util/concurrent/ConcurrentLinkedQueue";
    private static final String PACK_PARSER = "minecrafttransportsimulator/packloading/PackParser";
    private static final String PACK_MISSING = "minecrafttransportsimulator/guis/instances/GUIPackMissing";
    private static final String RENDER_OWNER = "mcinterface261/InterfaceRender";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static void verifyClassBytes(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static boolean hasActiveGuisGuardAtStart(MethodNode mn) {
        AbstractInsnNode n0 = nextReal(mn.instructions.getFirst());
        if (!(n0 instanceof FieldInsnNode fin)
                || fin.getOpcode() != Opcodes.GETSTATIC
                || !AGUIBASE.equals(fin.owner)
                || !"activeGUIs".equals(fin.name)) {
            return false;
        }
        AbstractInsnNode n1 = nextReal(fin.getNext());
        return n1 instanceof MethodInsnNode min
            && min.getOpcode() == Opcodes.INVOKEVIRTUAL
            && CLQ.equals(min.owner)
            && "isEmpty".equals(min.name)
            && "()Z".equals(min.desc);
    }

    private static int checkOrPatchClient(ClassNode cn, boolean apply) {
        int foundUnpatched = 0;
        int foundPatched = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode tin
                        && tin.getOpcode() == Opcodes.NEW
                        && PACK_MISSING.equals(tin.desc)) {
                    // Walk back 2 real insns: expected [INVOKESTATIC PackParser.arePacksPresent | ICONST_1], IFNE
                    AbstractInsnNode prev1 = tin.getPrevious();
                    while (prev1 != null && prev1.getOpcode() < 0) prev1 = prev1.getPrevious();
                    if (prev1 instanceof JumpInsnNode jin && jin.getOpcode() == Opcodes.IFNE) {
                        AbstractInsnNode prev2 = prev1.getPrevious();
                        while (prev2 != null && prev2.getOpcode() < 0) prev2 = prev2.getPrevious();
                        if (prev2 instanceof MethodInsnNode min
                                && min.getOpcode() == Opcodes.INVOKESTATIC
                                && PACK_PARSER.equals(min.owner)
                                && "arePacksPresent".equals(min.name)
                                && "()Z".equals(min.desc)) {
                            foundUnpatched++;
                            if (apply) {
                                mn.instructions.set(prev2, new InsnNode(Opcodes.ICONST_1));
                            }
                        } else if (prev2 != null && prev2.getOpcode() == Opcodes.ICONST_1) {
                            foundPatched++;
                        }
                    }
                }
            }
        }
        if (foundUnpatched == 1 && foundPatched == 0) return 1; // needs patch (or just patched)
        if (foundUnpatched == 0 && foundPatched == 1) return 0; // already patched
        return 2; // unexpected
    }

    private static int checkOrPatchEvents(ClassNode cn, boolean apply) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("renderMTSGui".equals(mn.name)
                    && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;F)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) return 2;
        if (hasActiveGuisGuardAtStart(target)) return 0;
        if (apply) {
            LabelNode lCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, AGUIBASE, "activeGUIs", "L" + CLQ + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLQ, "isEmpty", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lCont);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            target.instructions.insert(guard);
        }
        return 1;
    }

    private static int checkOrPatchRender(ClassNode cn, boolean apply) {
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("renderGUI".equals(mn.name)
                    && "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIIIFZ)V".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) return 2;
        if (hasActiveGuisGuardAtStart(target)) return 0;
        if (apply) {
            LabelNode lCont = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, AGUIBASE, "activeGUIs", "L" + CLQ + ";"));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLQ, "isEmpty", "()Z", false));
            guard.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
            guard.add(new InsnNode(Opcodes.ICONST_0));
            guard.add(new FieldInsnNode(Opcodes.PUTSTATIC, RENDER_OWNER, "pendingGUIRender", "Z"));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lCont);
            guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            target.instructions.insert(guard);
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("verify".equals(mode)) {
            for (int i = 1; i < args.length; i++) {
                verifyClassBytes(Files.readAllBytes(Paths.get(args[i])));
            }
            System.out.println("VERIFY_OK");
            System.exit(0);
        }

        Path inClient = Paths.get(args[1]);
        Path inEvents = Paths.get(args[2]);
        Path inRender = Paths.get(args[3]);

        byte[] rawClient = Files.readAllBytes(inClient);
        byte[] rawEvents = Files.readAllBytes(inEvents);
        byte[] rawRender = Files.readAllBytes(inRender);

        ClassNode cnClient = new ClassNode();
        new ClassReader(rawClient).accept(cnClient, 0);
        ClassNode cnEvents = new ClassNode();
        new ClassReader(rawEvents).accept(cnEvents, 0);
        ClassNode cnRender = new ClassNode();
        new ClassReader(rawRender).accept(cnRender, 0);

        boolean apply = "apply".equals(mode);
        int s1 = checkOrPatchClient(cnClient, apply);
        int s2 = checkOrPatchEvents(cnEvents, apply);
        int s3 = checkOrPatchRender(cnRender, apply);

        if (s1 == 2 || s2 == 2 || s3 == 2) {
            System.err.println("Anchor mismatch: client=" + s1 + " events=" + s2 + " render=" + s3);
            System.exit(2);
        }

        if (!apply) {
            if (s1 == 0 && s2 == 0 && s3 == 0) {
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            } else {
                System.out.println("NEEDS_PATCH");
                System.exit(1);
            }
        }

        Path outClient = Paths.get(args[4]);
        Path outEvents = Paths.get(args[5]);
        Path outRender = Paths.get(args[6]);

        if (s1 == 0 && s2 == 0 && s3 == 0) {
            Files.write(outClient, rawClient);
            Files.write(outEvents, rawEvents);
            Files.write(outRender, rawRender);
            System.out.println("ALREADY_PATCHED");
            System.exit(0);
        }

        byte[] bClient = rawClient;
        if (s1 == 1) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cnClient.accept(cw);
            bClient = cw.toByteArray();
            verifyClassBytes(bClient);
        }
        byte[] bEvents = rawEvents;
        if (s2 == 1) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cnEvents.accept(cw);
            bEvents = cw.toByteArray();
            verifyClassBytes(bEvents);
        }
        byte[] bRender = rawRender;
        if (s3 == 1) {
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cnRender.accept(cw);
            bRender = cw.toByteArray();
            verifyClassBytes(bRender);
        }

        Files.write(outClient, bClient);
        Files.write(outEvents, bEvents);
        Files.write(outRender, bRender);
        System.out.println("PATCHED IV idle HUD (GUIPackMissing suppressed + activeGUIs.isEmpty guards)");
        System.exit(0);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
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
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchIvIdleHud.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
        capture_output=True,
        text=True,
    )
    if c_res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{c_res.stderr}")


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> tuple[int, str]:
    targets = (CLS_CLIENT, CLS_EVENTS, CLS_RENDER)
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            for t in targets:
                if t not in names:
                    return 2, f"ERROR: missing {t}"
            raw = [z.read(t) for t in targets]
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    in_files = [td_path / f"in_{i}.class" for i in range(3)]
    out_files = [td_path / f"out_{i}.class" for i in range(3)]
    for f, b in zip(in_files, raw):
        f.write_bytes(b)
    for f in out_files:
        if f.exists():
            f.unlink()

    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchIvIdleHud", mode, *[str(f) for f in in_files]]
    if mode == "apply":
        cmd.extend(str(f) for f in out_files)
    r_res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (r_res.stdout or r_res.stderr).strip()
    if r_res.returncode != 0:
        return r_res.returncode, msg

    if mode == "apply":
        updates: dict[str, bytes] = {}
        for t, orig_b, of in zip(targets, raw, out_files):
            nb = of.read_bytes()
            if nb != orig_b:
                updates[t] = nb
        if updates:
            rewrite_jar(jar_path, updates)
            msg = f"{msg}\nWROTE {len(updates)} classes -> {jar_path}"
    return 0, msg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    work1 = td_path / "test1.jar"
    work2 = td_path / "test2.jar"
    bad_jar = td_path / "neg.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)
    with zipfile.ZipFile(bad_jar, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad_jar, "check", td_path, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"

    rc_a1, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(work1)

    rc_chk, msg_chk = run_mode(work1, "check", td_path, java, cp)
    assert rc_chk == 0 and "ALREADY_PATCHED" in msg_chk, f"IDEM check failed: {rc_chk} {msg_chk}"

    rc_a2, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a2 == 0 and sha256_file(work1) == h1, "IDEM second apply changed bytes"

    rc_det, _ = run_mode(work2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(work2) == h1, "DET mismatch across independent applies"

    v_files = []
    with zipfile.ZipFile(work1, "r") as zout:
        assert zout.testzip() is None, "JAR testzip failed"
        for i, t in enumerate((CLS_CLIENT, CLS_EVENTS, CLS_RENDER)):
            vf = td_path / f"verify_{i}.class"
            vf.write_bytes(zout.read(t))
            v_files.append(str(vf))

    v_res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchIvIdleHud", "verify", *v_files],
        capture_output=True,
        text=True,
    )
    assert v_res.returncode == 0 and "VERIFY_OK" in v_res.stdout, f"Verify failed: {v_res.stderr}"

    print(f"SELF_TEST PASS: IDEM=OK DET=OK NEG=OK ZIP=OK(testzip=None) VERIFY=OK sha256={h1}")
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

    with tempfile.TemporaryDirectory(prefix="iv_idle_hud_") as td:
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
