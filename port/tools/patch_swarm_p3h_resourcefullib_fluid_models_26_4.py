#!/usr/bin/env python3
"""p3h: Fix ResourcefulLib missing still-fluid FluidModels & client extensions (Ad Astra 5 fluids).

Root cause (boot-log-analyst #48):
  Client boot logs 5 ``Missing FluidModel`` warnings from NeoForge ``ClientHooks``:
  ``ad_astra:oxygen``, ``ad_astra:hydrogen``, ``ad_astra:oil``, ``ad_astra:fuel``, ``ad_astra:cryo_fuel``.
  Ad Astra registers both a still ``Fluid`` (e.g. ``ad_astra:oxygen``) and a flowing ``Fluid``
  (e.g. ``ad_astra:flowing_oxygen``) backed by the same ResourcefulLib ``FluidData``.
  ``ResourcefulFlowingFluid.<init>`` calls ``this.data.setFluid(() -> this)``; because the flowing
  fluid is constructed second, ``data.fluid().get()`` returns ONLY ``flowing_*``.
  ``ResourcefulLibNeoForgeClient.onRegisterFluidModel`` and ``onRegisterFluidClient`` then register
  only ``data.fluid().get()``, leaving all 5 still fluids without a ``FluidModel`` or
  ``IClientFluidExtensions``.

Fix (ASM patch on ``ResourcefulLibNeoForgeClient.class``, Dist.CLIENT only):
  In both ``onRegisterFluidModel(RegisterFluidModelsEvent)`` and
  ``onRegisterFluidClient(RegisterClientExtensionsEvent)``, after registering ``primary = data.fluid().get()``,
  also look up ``still = BuiltInRegistries.FLUID.getValue(id)`` (the ``FluidData``'s own ``Identifier``).
  When ``still != null && still != Fluids.EMPTY && still != primary``, register ``still`` with the
  same ``FluidModel.Unbaked`` / ``ResourcefulClientFluidExtension`` (avoiding duplicate registration).

Fixes all 5 Ad Astra fluids at their true root cause with zero bytecode changes to ``adastra``!

Usage:
  python -B patch_swarm_p3h_resourcefullib_fluid_models_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3h_resourcefullib_fluid_models_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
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
import zlib
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)
TARGET_JAR = "ResourcefulLib-7.0.0.jar"
TARGET_CLS = "com/teamresourceful/resourcefullib/neoforge/ResourcefulLibNeoForgeClient.class"

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchResourcefulLibFluids implements Opcodes {
    static final String OWNER = "com/teamresourceful/resourcefullib/neoforge/ResourcefulLibNeoForgeClient";
    static final String REG_MODEL_EVENT = "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent";
    static final String REG_EXT_EVENT = "net/neoforged/neoforge/client/extensions/common/RegisterClientExtensionsEvent";
    static final String ICLIENT_FLUID_EXT = "net/neoforged/neoforge/client/extensions/common/IClientFluidExtensions";
    static final String FLUID_MODEL_UNBAKED = "net/minecraft/client/renderer/block/FluidModel$Unbaked";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String FLUIDS = "net/minecraft/world/level/material/Fluids";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String BUILTIN_REG = "net/minecraft/core/registries/BuiltInRegistries";
    static final String DEFAULTED_REG = "net/minecraft/core/DefaultedRegistry";
    static final String REGISTRY = "net/minecraft/core/Registry";
    static final String FLUID_DATA = "com/teamresourceful/resourcefullib/common/fluid/data/FluidData";
    static final String CLIENT_PROPS = "com/teamresourceful/resourcefullib/client/fluid/data/ClientFluidProperties";
    static final String RL_EXT = "com/teamresourceful/resourcefullib/client/fluid/neoforge/ResourcefulClientFluidExtension";

    public static void main(String[] args) throws Exception {
        Path p = Path.of(args[0]);
        byte[] orig = Files.readAllBytes(p);
        byte[] patched = patch(orig);
        boolean changed = !Arrays.equals(orig, patched);
        if (changed) Files.write(p, patched);
        System.out.println(changed ? "1" : "0");
    }

    static byte[] patch(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        for (MethodNode mn : cn.methods) {
            if ("oalgo$registerStillFluidModel".equals(mn.name)) {
                return raw; // already patched
            }
        }

        MethodNode mModel = null;
        MethodNode mClient = null;
        for (MethodNode mn : cn.methods) {
            if ("onRegisterFluidModel".equals(mn.name) && ("(L" + REG_MODEL_EVENT + ";)V").equals(mn.desc)) {
                mModel = mn;
            } else if ("onRegisterFluidClient".equals(mn.name) && ("(L" + REG_EXT_EVENT + ";)V").equals(mn.desc)) {
                mClient = mn;
            }
        }
        if (mModel == null || mClient == null) {
            throw new IllegalStateException("onRegisterFluidModel / onRegisterFluidClient not found");
        }
        if ((mModel.access & ACC_STATIC) == 0 || (mClient.access & ACC_STATIC) == 0) {
            throw new IllegalStateException("target methods must be static");
        }

        // Patch onRegisterFluidModel: replace event.register(fluid, model) with helper(event, id, fluid, model)
        // Local 3 is Identifier id in ResourcefulLibNeoForgeClient.onRegisterFluidModel & onRegisterFluidClient
        int modelReplaced = 0;
        for (AbstractInsnNode insn = mModel.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && REG_MODEL_EVENT.equals(min.owner)
                    && "register".equals(min.name)
                    && ("(L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V").equals(min.desc)) {
                InsnList add = new InsnList();
                add.add(new VarInsnNode(ALOAD, 3)); // Identifier id
                add.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$registerStillFluidModel",
                        "(L" + REG_MODEL_EVENT + ";L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";L" + IDENTIFIER + ";)V", false));
                mModel.instructions.insertBefore(min, add);
                mModel.instructions.remove(min);
                modelReplaced++;
                break;
            }
        }
        if (modelReplaced != 1) {
            throw new IllegalStateException("expected 1 RegisterFluidModelsEvent.register call, found " + modelReplaced);
        }

        // Patch onRegisterFluidClient: replace event.registerFluid(ext, fluids[]) with helper(event, ext, fluids[], id)
        int clientReplaced = 0;
        for (AbstractInsnNode insn = mClient.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min
                    && REG_EXT_EVENT.equals(min.owner)
                    && "registerFluid".equals(min.name)
                    && ("(L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V").equals(min.desc)) {
                InsnList add = new InsnList();
                add.add(new VarInsnNode(ALOAD, 3)); // Identifier id
                add.add(new MethodInsnNode(INVOKESTATIC, OWNER, "oalgo$registerStillFluidExt",
                        "(L" + REG_EXT_EVENT + ";L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";L" + IDENTIFIER + ";)V", false));
                mClient.instructions.insertBefore(min, add);
                mClient.instructions.remove(min);
                clientReplaced++;
                break;
            }
        }
        if (clientReplaced != 1) {
            throw new IllegalStateException("expected 1 RegisterClientExtensionsEvent.registerFluid call, found " + clientReplaced);
        }

        // Helper 1: private static void oalgo$registerStillFluidModel(event, primary, model, id)
        MethodNode h1 = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$registerStillFluidModel",
                "(L" + REG_MODEL_EVENT + ";L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";L" + IDENTIFIER + ";)V", null, null);
        Label h1Done = new Label();
        h1.visitCode();
        h1.visitVarInsn(ALOAD, 0);
        h1.visitVarInsn(ALOAD, 1);
        h1.visitVarInsn(ALOAD, 2);
        h1.visitMethodInsn(INVOKEVIRTUAL, REG_MODEL_EVENT, "register",
                "(L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V", false);
        h1.visitFieldInsn(GETSTATIC, BUILTIN_REG, "FLUID", "L" + DEFAULTED_REG + ";");
        h1.visitVarInsn(ALOAD, 3);
        h1.visitMethodInsn(INVOKEINTERFACE, REGISTRY, "getValue", "(L" + IDENTIFIER + ";)Ljava/lang/Object;", true);
        h1.visitTypeInsn(CHECKCAST, FLUID);
        h1.visitVarInsn(ASTORE, 4);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitJumpInsn(IFNULL, h1Done);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitFieldInsn(GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";");
        h1.visitJumpInsn(IF_ACMPEQ, h1Done);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitVarInsn(ALOAD, 1);
        h1.visitJumpInsn(IF_ACMPEQ, h1Done);
        h1.visitVarInsn(ALOAD, 0);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitVarInsn(ALOAD, 2);
        h1.visitMethodInsn(INVOKEVIRTUAL, REG_MODEL_EVENT, "register",
                "(L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V", false);
        h1.visitLabel(h1Done);
        h1.visitInsn(RETURN);
        h1.visitEnd();
        cn.methods.add(h1);

        // Helper 2: private static void oalgo$registerStillFluidExt(event, ext, fluids, id)
        MethodNode h2 = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$registerStillFluidExt",
                "(L" + REG_EXT_EVENT + ";L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";L" + IDENTIFIER + ";)V", null, null);
        Label h2Done = new Label();
        Label h2RegStill = new Label();
        h2.visitCode();
        h2.visitVarInsn(ALOAD, 0);
        h2.visitVarInsn(ALOAD, 1);
        h2.visitVarInsn(ALOAD, 2);
        h2.visitMethodInsn(INVOKEVIRTUAL, REG_EXT_EVENT, "registerFluid",
                "(L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V", false);
        h2.visitFieldInsn(GETSTATIC, BUILTIN_REG, "FLUID", "L" + DEFAULTED_REG + ";");
        h2.visitVarInsn(ALOAD, 3);
        h2.visitMethodInsn(INVOKEINTERFACE, REGISTRY, "getValue", "(L" + IDENTIFIER + ";)Ljava/lang/Object;", true);
        h2.visitTypeInsn(CHECKCAST, FLUID);
        h2.visitVarInsn(ASTORE, 4);
        h2.visitVarInsn(ALOAD, 4);
        h2.visitJumpInsn(IFNULL, h2Done);
        h2.visitVarInsn(ALOAD, 4);
        h2.visitFieldInsn(GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";");
        h2.visitJumpInsn(IF_ACMPEQ, h2Done);
        h2.visitVarInsn(ALOAD, 2);
        h2.visitInsn(ARRAYLENGTH);
        h2.visitJumpInsn(IFEQ, h2RegStill);
        h2.visitVarInsn(ALOAD, 4);
        h2.visitVarInsn(ALOAD, 2);
        h2.visitInsn(ICONST_0);
        h2.visitInsn(AALOAD);
        h2.visitJumpInsn(IF_ACMPEQ, h2Done);
        h2.visitLabel(h2RegStill);
        h2.visitVarInsn(ALOAD, 0);
        h2.visitVarInsn(ALOAD, 1);
        h2.visitInsn(ICONST_1);
        h2.visitTypeInsn(ANEWARRAY, FLUID);
        h2.visitInsn(DUP);
        h2.visitInsn(ICONST_0);
        h2.visitVarInsn(ALOAD, 4);
        h2.visitInsn(AASTORE);
        h2.visitMethodInsn(INVOKEVIRTUAL, REG_EXT_EVENT, "registerFluid",
                "(L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V", false);
        h2.visitLabel(h2Done);
        h2.visitInsn(RETURN);
        h2.visitEnd();
        cn.methods.add(h2);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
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
    raise RuntimeError(f"ASM jars (asm + asm-tree) not found; pass --asm-dir (searched {dirs})")


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    unfolded = re.sub(r"\n ", "", text).strip("\n")
    sections = [s for s in re.split(r"\n{2,}", unfolded) if s.strip()]
    out_sections: list[str] = []
    for idx, sec in enumerate(sections):
        lines = [l for l in sec.split("\n") if l]
        if idx == 0:
            kept = [l for l in lines if "-Digest" not in l.split(":", 1)[0]]
            out_sections.append("\r\n".join(kept))
        elif not any("-Digest" in l.split(":", 1)[0] for l in lines):
            out_sections.append("\r\n".join(lines))
    return ("\r\n\r\n".join(out_sections) + "\r\n\r\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def write_jar(jar: Path, changes: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".p3h_rl_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()

        def put(zout, zi, data, ctype):
            zi.compress_type = ctype
            if ctype == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=ctype, compresslevel=DEFLATE_LEVEL)
            else:
                zout.writestr(zi, data)
            expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, ctype))

        with zipfile.ZipFile(jar) as zin, zipfile.ZipFile(tmp, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = changes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    if had_sig and info.filename == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                stored = info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                put(zout, zi, data, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp) as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(tmp, jar)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            with zipfile.ZipFile(p) as z:
                if TARGET_CLS in z.namelist():
                    out.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                out.append(cand)
            else:
                for j in sorted(p.glob("*ResourcefulLib*.jar")):
                    with zipfile.ZipFile(j) as z:
                        if TARGET_CLS in z.namelist():
                            out.append(j)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or ResourcefulLib jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No ResourcefulLib jar found in {args.targets}", file=sys.stderr)
        return 2

    rc = 0
    try:
        asm_cp = find_asm_cp(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="p3h_rl_") as td:
            tmp = Path(td)
            src = tmp / "PatchResourcefulLibFluids.java"
            src.write_text(ASM_HELPER, encoding="utf-8")
            subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
            cp = f"{tmp}{os.pathsep}{asm_cp}"

            for jar in jars:
                with zipfile.ZipFile(jar) as z:
                    cfile = tmp / "ResourcefulLibNeoForgeClient.class"
                    cfile.write_bytes(z.read(TARGET_CLS))
                res = subprocess.run(["java", "-cp", cp, "PatchResourcefulLibFluids", str(cfile)],
                                     capture_output=True, text=True, check=True)
                if res.stdout.strip() == "0":
                    print(f"ALREADY_PATCHED: {jar}")
                elif args.check:
                    print(f"UNPATCHED: {jar} (1 class pending)")
                    rc = max(rc, 1)
                else:
                    write_jar(jar, {TARGET_CLS: cfile.read_bytes()})
                    print(f"PATCHED: {jar} (1 class)")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
