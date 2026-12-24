#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Sodium-Suite-26.4.jar (MC 26.4).

Eliminates EntityRenderer.shouldRender / SodiumWorldRenderer.isEntityVisible
Render-thread hotspot (5.5% / 179 Render samples in 60s JFR):

1. net/caffeinemc/mods/sodium/mixin/features/render/entity/cull/EntityRendererMixin.preShouldRender
   - Adds an early distance check `if (!entity.shouldRender(x, y, z)) return false;`
     at method entry before SodiumWorldRenderer.isEntityVisible(...) and before
     MixinExtras Operation.call(Object[]) boxing. Semantically identical to
     EntityRenderer.shouldRender line 1; skips out-of-range entities with zero
     allocations, zero SynchedEntityData reads, and zero chunk-section lookups.

2. net/caffeinemc/mods/sodium/client/render/SodiumWorldRenderer.isEntityVisible
   - Reorders visibility checks so `volume > 204800.0 || isBoxVisible(...)` runs
     BEFORE `client.shouldEntityAppearGlowing(entity) || entity.shouldShowName()`.
     Both expressions are pure boolean predicates (`A || B == B || A`). Entities
     in visible chunk sections now bypass `LivingEntity.isCurrentlyGlowing` and
     `Entity.isCustomNameVisible` (`SynchedEntityData.getItem`) completely.

Preserves ZIP_STORED on nested Jar-in-Jar entries (NeoForge JarJar requirement)
and preserves all prior Sodium-Suite patchers.

Usage:
  python patch_swarm_v23_perf_sodium_entity_cull_26_4.py --check <jar>
  python patch_swarm_v23_perf_sodium_entity_cull_26_4.py --apply <jar>
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

INNER_JAR = "META-INF/jarjar/net.caffeinemc.sodium-neoforge-0.9.4+mc26.4-mod.jar"
MIXIN_CLASS = "net/caffeinemc/mods/sodium/mixin/features/render/entity/cull/EntityRendererMixin.class"
SWR_CLASS = "net/caffeinemc/mods/sodium/client/render/SodiumWorldRenderer.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchSodiumEntityCull {
    private static final String MIXIN_OWNER =
        "net/caffeinemc/mods/sodium/mixin/features/render/entity/cull/EntityRendererMixin";
    private static final String MIXIN_METHOD = "preShouldRender";
    private static final String MIXIN_DESC =
        "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/client/renderer/culling/Frustum;DDDFLcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Z";

    private static final String SWR_OWNER =
        "net/caffeinemc/mods/sodium/client/render/SodiumWorldRenderer";
    private static final String SWR_METHOD = "isEntityVisible";
    private static final String SWR_DESC =
        "(Lnet/minecraft/client/renderer/entity/EntityRenderer;Lnet/minecraft/world/entity/Entity;F)Z";

    private static boolean isMixinPatched(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                return "net/minecraft/world/entity/Entity".equals(mi.owner)
                    && "shouldRender".equals(mi.name)
                    && "(DDD)Z".equals(mi.desc);
            }
        }
        return false;
    }

    private static boolean isSwrPatched(MethodNode mn) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi) {
                return "net/caffeinemc/mods/sodium/mixin/core/render/world/EntityRendererAccessor".equals(mi.owner)
                    && "sodium$getBoundingBoxForCulling".equals(mi.name);
            }
        }
        return false;
    }

    private static byte[] patchMixin(byte[] data, boolean checkOnly) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!MIXIN_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (MIXIN_METHOD.equals(mn.name) && MIXIN_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method: " + MIXIN_METHOD + MIXIN_DESC);
        }
        if (isMixinPatched(target)) {
            return null;
        }
        if (checkOnly) {
            return new byte[0];
        }

        // Insert before first real instruction:
        //   if (!entity.shouldRender(x, y, z)) return false;
        LabelNode lContinue = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new VarInsnNode(Opcodes.DLOAD, 3));
        pre.add(new VarInsnNode(Opcodes.DLOAD, 5));
        pre.add(new VarInsnNode(Opcodes.DLOAD, 7));
        pre.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/entity/Entity",
            "shouldRender",
            "(DDD)Z",
            false
        ));
        pre.add(new JumpInsnNode(Opcodes.IFNE, lContinue));
        pre.add(new InsnNode(Opcodes.ICONST_0));
        pre.add(new InsnNode(Opcodes.IRETURN));
        pre.add(lContinue);
        pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        target.instructions.insert(pre);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static byte[] patchSwr(byte[] data, boolean checkOnly) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!SWR_OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (SWR_METHOD.equals(mn.name) && SWR_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method: " + SWR_METHOD + SWR_DESC);
        }
        if (isSwrPatched(target)) {
            return null;
        }
        if (checkOnly) {
            return new byte[0];
        }

        // Verify original method references expected fields/methods before rewriting.
        boolean hasUseCulling = false;
        boolean hasIsBoxVisible = false;
        boolean hasGlowing = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && "useEntityCulling".equals(fi.name)) {
                hasUseCulling = true;
            } else if (insn instanceof MethodInsnNode mi && "isBoxVisible".equals(mi.name)) {
                hasIsBoxVisible = true;
            } else if (insn instanceof MethodInsnNode mi && "shouldEntityAppearGlowing".equals(mi.name)) {
                hasGlowing = true;
            }
        }
        if (!hasUseCulling || !hasIsBoxVisible || !hasGlowing) {
            throw new IllegalStateException("Unexpected SodiumWorldRenderer.isEntityVisible body");
        }

        InsnList il = new InsnList();
        LabelNode lCull = new LabelNode();
        LabelNode lCheckBox = new LabelNode();
        LabelNode lCheckGlow = new LabelNode();
        LabelNode lCheckName = new LabelNode();

        // if (!this.useEntityCulling) return true;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SWR_OWNER, "useEntityCulling", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCull));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // AABB box = ((EntityRendererAccessor) renderer).sodium$getBoundingBoxForCulling(entity, tickDelta);
        il.add(lCull);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(
            Opcodes.CHECKCAST,
            "net/caffeinemc/mods/sodium/mixin/core/render/world/EntityRendererAccessor"
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "net/caffeinemc/mods/sodium/mixin/core/render/world/EntityRendererAccessor",
            "sodium$getBoundingBoxForCulling",
            "(Lnet/minecraft/world/entity/Entity;F)Lnet/minecraft/world/phys/AABB;",
            true
        ));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // double vol = (box.maxX - box.minX) * (box.maxY - box.minY) * (box.maxZ - box.minZ);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxX", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minX", "D"));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxY", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minY", "D"));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxZ", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minZ", "D"));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 5));

        // if (vol > 204800.0) return true;
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new LdcInsnNode(Double.valueOf(204800.0d)));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLE, lCheckBox));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // if (this.isBoxVisible(box.minX, box.minY, box.minZ, box.maxX, box.maxY, box.maxZ)) return true;
        il.add(lCheckBox);
        il.add(new FrameNode(
            Opcodes.F_APPEND,
            2,
            new Object[] { "net/minecraft/world/phys/AABB", Opcodes.DOUBLE },
            0,
            null
        ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minX", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minY", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "minZ", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxX", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxY", "D"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/AABB", "maxZ", "D"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SWR_OWNER, "isBoxVisible", "(DDDDDD)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckGlow));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Only for occluded chunk sections: check glowing / custom name
        il.add(lCheckGlow);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SWR_OWNER, "client", "Lnet/minecraft/client/Minecraft;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/Minecraft",
            "shouldEntityAppearGlowing",
            "(Lnet/minecraft/world/entity/Entity;)Z",
            false
        ));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckName));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCheckName);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/entity/Entity",
            "shouldShowName",
            "()Z",
            false
        ));
        il.add(new InsnNode(Opcodes.IRETURN));

        target.instructions.clear();
        target.tryCatchBlocks.clear();
        if (target.localVariables != null) {
            target.localVariables.clear();
        }
        target.instructions.add(il);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path mixinIn = Paths.get(args[1]);
        Path swrIn = Paths.get(args[2]);
        boolean checkOnly = "--check".equals(mode);

        byte[] mixinRes = patchMixin(Files.readAllBytes(mixinIn), checkOnly);
        byte[] swrRes = patchSwr(Files.readAllBytes(swrIn), checkOnly);

        if (checkOnly) {
            if (mixinRes == null && swrRes == null) {
                System.out.println("PATCHED");
                System.exit(0);
            } else {
                System.out.println("UNPATCHED mixin=" + (mixinRes == null) + " swr=" + (swrRes == null));
                System.exit(1);
            }
        } else {
            Path mixinOut = Paths.get(args[3]);
            Path swrOut = Paths.get(args[4]);
            if (mixinRes != null) {
                Files.write(mixinOut, mixinRes);
            }
            if (swrRes != null) {
                Files.write(swrOut, swrRes);
            }
            System.out.println("APPLIED mixin=" + (mixinRes != null) + " swr=" + (swrRes != null));
            System.exit(0);
        }
    }
}
"""


def find_jdk_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    candidates = [
        pathlib.Path(r"C:\oalgocraft\_build\jdk25\bin") / f"{name}{ext}",
    ]
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.insert(0, pathlib.Path(java_home) / "bin" / f"{name}{ext}")
    for c in candidates:
        if c.is_file():
            return str(c)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate JDK tool: {name}")


def find_asm_jars() -> list[str]:
    roots = [
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path(r"C:\oalgocraft\_build\asm"),
    ]
    needed = {}
    for root in roots:
        if not root.exists():
            continue
        for artifact in ("asm", "asm-tree"):
            adir = root / artifact
            if not adir.exists():
                continue
            jars = sorted(
                (p for p in adir.rglob(f"{artifact}-9.*.jar") if not p.name.endswith(("-sources.jar", "-javadoc.jar"))),
                key=lambda p: p.name,
                reverse=True,
            )
            if jars and artifact not in needed:
                needed[artifact] = str(jars[0])
    if len(needed) < 2:
        raise RuntimeError(f"Could not find OW2 ASM 9.x asm + asm-tree jars (found: {needed})")
    return [needed["asm"], needed["asm-tree"]]


def rewrite_zip_deterministic(
    src_bytes: bytes,
    replacements: dict[str, bytes],
    preserve_stored: bool = False,
) -> bytes:
    buf = tempfile.SpooledTemporaryFile()
    with zipfile.ZipFile(
        file=pathlib.Path(src_bytes) if isinstance(src_bytes, (str, pathlib.Path)) else tempfile.SpooledTemporaryFile(),
        mode="r",
    ) if False else zipfile.ZipFile(
        __import__("io").BytesIO(src_bytes), "r"
    ) as zin:
        with zipfile.ZipFile(buf, "w") as zout:
            for info in zin.infolist():
                data = replacements.get(info.filename, zin.read(info.filename))
                new_info = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
                if preserve_stored and info.compress_type == zipfile.ZIP_STORED:
                    new_info.compress_type = zipfile.ZIP_STORED
                elif info.filename.endswith(".jar"):
                    new_info.compress_type = zipfile.ZIP_STORED
                else:
                    new_info.compress_type = zipfile.ZIP_DEFLATED
                new_info.external_attr = info.external_attr
                zout.writestr(new_info, data)
    buf.seek(0)
    return buf.read()


def run_patch(jar_path: pathlib.Path, apply_mode: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        outer_bytes = jar_path.read_bytes()
        with zipfile.ZipFile(__import__("io").BytesIO(outer_bytes), "r") as zouter:
            if INNER_JAR not in zouter.namelist():
                print(f"ERROR: Missing nested {INNER_JAR} in {jar_path}", file=sys.stderr)
                return 2
            inner_bytes = zouter.read(INNER_JAR)
        with zipfile.ZipFile(__import__("io").BytesIO(inner_bytes), "r") as zinner:
            names = set(zinner.namelist())
            if MIXIN_CLASS not in names or SWR_CLASS not in names:
                print(f"ERROR: Missing target classes in {INNER_JAR}", file=sys.stderr)
                return 2
            mixin_bytes = zinner.read(MIXIN_CLASS)
            swr_bytes = zinner.read(SWR_CLASS)
    except zipfile.BadZipFile as exc:
        print(f"ERROR: Invalid zip {jar_path}: {exc}", file=sys.stderr)
        return 2

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    asm_jars = find_asm_jars()
    cp_sep = ";" if os.name == "nt" else ":"

    with tempfile.TemporaryDirectory(prefix="sodium_cull_") as tmpdir:
        tmp = pathlib.Path(tmpdir)
        src_file = tmp / "PatchSodiumEntityCull.java"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        asm_cp = cp_sep.join(asm_jars)
        comp = subprocess.run([javac, "-cp", asm_cp, str(src_file)], capture_output=True, text=True)
        if comp.returncode != 0:
            print(comp.stdout, comp.stderr, file=sys.stderr)
            return 2

        mixin_in = tmp / "mixin_in.class"
        swr_in = tmp / "swr_in.class"
        mixin_out = tmp / "mixin_out.class"
        swr_out = tmp / "swr_out.class"
        mixin_in.write_bytes(mixin_bytes)
        swr_in.write_bytes(swr_bytes)

        run_cp = cp_sep.join([str(tmp)] + asm_jars)
        cmd = [java, "-cp", run_cp, "PatchSodiumEntityCull", "--apply" if apply_mode else "--check", str(mixin_in), str(swr_in)]
        if apply_mode:
            cmd.extend([str(mixin_out), str(swr_out)])
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.stdout.strip():
            print(res.stdout.strip())
        if res.stderr.strip():
            print(res.stderr.strip(), file=sys.stderr)
        if not apply_mode:
            return res.returncode
        if res.returncode != 0:
            return 2

        inner_replacements: dict[str, bytes] = {}
        if mixin_out.is_file():
            inner_replacements[MIXIN_CLASS] = mixin_out.read_bytes()
        if swr_out.is_file():
            inner_replacements[SWR_CLASS] = swr_out.read_bytes()

        if not inner_replacements:
            return 0

        new_inner = rewrite_zip_deterministic(inner_bytes, inner_replacements, preserve_stored=False)
        new_outer = rewrite_zip_deterministic(outer_bytes, {INNER_JAR: new_inner}, preserve_stored=True)
        tmp_jar = jar_path.with_suffix(".jar.tmp")
        tmp_jar.write_bytes(new_outer)
        os.replace(tmp_jar, jar_path)
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Patch Sodium EntityRendererMixin + SodiumWorldRenderer.isEntityVisible.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check if JAR is already patched (rc=0 patched, rc=1 unpatched, rc=2 invalid)")
    group.add_argument("--apply", action="store_true", help="Apply patch idempotently to JAR")
    parser.add_argument("jar", type=pathlib.Path, help="Path to Sodium-Suite-26.4.jar")
    args = parser.parse_args()
    return run_patch(args.jar, apply_mode=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
