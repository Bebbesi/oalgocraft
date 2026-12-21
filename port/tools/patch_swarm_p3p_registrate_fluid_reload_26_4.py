#!/usr/bin/env python3
"""p3p: Fix all 103 Registrate Missing FluidModel warnings on F3+T / resource reload (MC 26.4).

Root cause (verified in c:\\e\\latest.log + NeoForge 26.4 ClientHooks.class + Registrate):
  In MC 26.4 / NeoForge 26.4.0.32-beta, ``ClientHooks`` creates a brand-new empty
  ``Map<Fluid, FluidModel>`` and posts ``RegisterFluidModelsEvent`` on EVERY resource reload
  (initial boot AND every ``F3+T`` / pack reload).
  However, Registrate's ``FluidBuilder.registerModel()`` registers its listener through
  ``OneTimeEventReceiver.addModListener(...)``, which sets ``consumed = true`` and calls
  ``unregister(...)`` on the FIRST ``RegisterFluidModelsEvent`` (boot).
  On the second reload (``18:05:54`` in ``c:\\e\\latest.log`` — ALL 103/103 warnings have
  timestamp ``18:05:54``, 0 on initial boot!), every Registrate fluid listener is gone:
    fruitsdelight (56), createdieselgenerators (22), create_dragons_plus (17),
    create (4), createaddition (2), create_enchantment_industry (1), sliceanddice (1).

Fix (single surgical guard in ``OneTimeEventReceiver.accept(Event)``):
  Before the ``consumed.compareAndSet(false, true)`` / ``unregister(...)`` path, if
  ``event instanceof net.neoforged.neoforge.client.event.RegisterFluidModelsEvent``,
  call ``this.listener.accept(event)`` and return WITHOUT consuming or unregistering.
  Uses ONLY existing MC/NeoForge 26.4 types and ``Consumer.accept(Object)`` — zero
  ``FlowingFluid`` method calls, zero new methods, explicit StackMapTable (``COMPUTE_MAXS``).

Usage:
  python -B patch_swarm_p3p_registrate_fluid_reload_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3p_registrate_fluid_reload_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

REGISTRATE_JAR = "Registrate-MC26.4-1.6.0+nknown.jar"
TARGET_CLS = "com/tterrag/registrate/util/OneTimeEventReceiver.class"

DEFAULT_ASM_DIRS = [
    os.environ.get("ASM_DIR", ""),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchP3pRegistrateFluidReload implements Opcodes {
    static final String OWNER = "com/tterrag/registrate/util/OneTimeEventReceiver";
    static final String REG_FLUID_MODELS_EVENT = "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent";
    static final String ACCEPT_DESC = "(Lnet/neoforged/bus/api/Event;)V";

    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        byte[] orig = Files.readAllBytes(p);
        byte[] patched = patch(orig);
        boolean changed = !Arrays.equals(orig, patched);
        if (changed) {
            Files.write(p, patched);
        }
        System.out.println(changed ? "1" : "0");
    }

    static byte[] patch(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode accept = null;
        for (MethodNode mn : cn.methods) {
            if ("accept".equals(mn.name) && ACCEPT_DESC.equals(mn.desc)) {
                accept = mn;
                break;
            }
        }
        if (accept == null) {
            throw new IllegalStateException("OneTimeEventReceiver.accept(Event) not found");
        }

        // Idempotency check: look for instanceof RegisterFluidModelsEvent
        for (AbstractInsnNode insn = accept.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode tin
                    && tin.getOpcode() == INSTANCEOF
                    && REG_FLUID_MODELS_EVENT.equals(tin.desc)) {
                return raw; // already patched
            }
        }

        // Find the first instruction in accept(T) (after any leading Label/LineNumber)
        AbstractInsnNode first = accept.instructions.getFirst();
        while (first != null && (first instanceof LabelNode || first instanceof LineNumberNode)) {
            first = first.getNext();
        }
        if (first == null) {
            throw new IllegalStateException("OneTimeEventReceiver.accept(Event) body is empty");
        }

        // Insert repeatable-event fast path at entry of accept(Event):
        //   if (event instanceof RegisterFluidModelsEvent) {
        //       this.listener.accept(event);
        //       return;
        //   }
        LabelNode continueLabel = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new TypeInsnNode(INSTANCEOF, REG_FLUID_MODELS_EVENT));
        guard.add(new JumpInsnNode(IFEQ, continueLabel));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, OWNER, "listener", "Ljava/util/function/Consumer;"));
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));
        guard.add(new InsnNode(RETURN));
        guard.add(continueLabel);
        guard.add(new FrameNode(F_SAME, 0, null, 0, null));

        accept.instructions.insertBefore(first, guard);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    for base in dirs:
        if not base or not os.path.isdir(base):
            continue
        jars = sorted(str(p) for p in Path(base).rglob("asm*.jar") if p.is_file())
        if any("asm-" in os.path.basename(j) and "tree" not in os.path.basename(j) for j in jars) and any(
            "asm-tree-" in os.path.basename(j) for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"ASM jars (asm + asm-tree) not found; pass --asm-dir or set ASM_DIR (searched {dirs})")


def compile_helper(tmp: Path, asm_cp: str) -> None:
    src = tmp / "PatchP3pRegistrateFluidReload.java"
    src.write_text(ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)


def run_asm(tmp: Path, asm_cp: str, raw: bytes) -> tuple[bytes, bool]:
    cls_file = tmp / "OneTimeEventReceiver.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchP3pRegistrateFluidReload", str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM helper failed:\n{res.stdout}\n{res.stderr}")
    changed = res.stdout.strip() == "1"
    return (cls_file.read_bytes() if changed else raw), changed


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.p3p_tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=ENTRY_TIME)
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
        with zipfile.ZipFile(tmp_jar, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"corrupt zip entry {bad} in {tmp_jar}")
        for attempt in range(5):
            try:
                os.replace(tmp_jar, jar_path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.5)
    finally:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name == REGISTRATE_JAR:
            found.append(p)
        elif p.is_dir():
            cand = p / REGISTRATE_JAR
            if cand.is_file():
                found.append(cand)
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"[p3p] no {REGISTRATE_JAR} found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    pending = False
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helper(tmp, asm_cp)
        for jar_path in targets:
            with zipfile.ZipFile(jar_path, "r") as zf:
                raw = zf.read(TARGET_CLS)
            patched, changed = run_asm(tmp, asm_cp, raw)
            if changed and args.apply:
                rewrite_jar(jar_path, {TARGET_CLS: patched})
            status = "PATCHED" if (changed and args.apply) else ("PENDING" if changed else "OK")
            print(f"[p3p] {jar_path.name} OneTimeEventReceiver RegisterFluidModelsEvent reload fix: {status}")
            pending |= changed

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
