#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x shadow-pass BlockEntity culling patcher.

Targets two client JARs (zero cross-mod hard dependencies; 100% commutative with
`patch_opt_render_sodium_iris_quark_26_4.py` and `patch_tacz_gunsmith_cull_26_4.py`):

1. `iris-neoforge-1.12.5+mc26.4.1.jar`:
   - Adds `net/irisshaders/iris/shadows/OalgoShadowBeCullHelper` (compiled with
     `javac --release 21`, major <= 69) and delegates
     `ShadowRenderer.renderBlockEntities` to it:
     * Hoists `Minecraft.getInstance()`, `ClientLevel`, `BlockEntityRenderDispatcher`,
       `CameraRenderState`, and `level.dimensionType().hasSkyLight()` outside the loop
       and iterates `blockEntityRenderStates` by index (zero Iterator allocation).
     * Enforces tight shadow-pass distance caps: `32.0` blocks (`1024.0` sq) for
       complex kinetic/Create/TaCZ BE render states (cached via `ClassValue<Boolean>`)
       and `48.0` blocks (`2304.0` sq) for all other BEs.
     * Skips BEs in enclosed indoor/underground spaces (when `hasSkyLight` is true)
       where `level.getBrightness(LightLayer.SKY, pos) == 0` AND
       `level.getBrightness(LightLayer.SKY, pos.above()) == 0` using a reusable
       `BlockPos.MutableBlockPos` (zero per-BE allocation).
   - Adds marker field `private static final boolean oalgo$shadowBeCull26` to
     `ShadowRenderer`.

2. `TaCZ-Suite-26.4.jar`:
   - Adds `com/tacz/guns/client/renderer/block/OalgoGunSmithShadowHelper` which
     caches a bound `MethodHandle` to `IrisApi.getInstance().isRenderingShadowPass()`
     with a safe `false` fallback when Iris is absent.
   - Prepends `if (OalgoGunSmithShadowHelper.isIrisShadowPass()) return;` with an
     explicit `F_SAME` stack map frame to `GunSmithTableRenderer.submit(...)`.
   - Adds marker field `private static final boolean oalgo$gunsmithShadowCull26` to
     `GunSmithTableRenderer` (leaves `shouldRenderOffScreen` / `oalgo$gunsmithCull26`
     untouched).

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY.
  - Verifies every emitted class with `CheckClassAdapter(..., true)`,
    `BasicVerifier`, `major <= 69`, and zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories, stored entries, and
    `META-INF/jarjar/*` / `META-INF/jars/*`; strips `.SF/.RSA/.DSA/.EC` signatures;
    verifies ZIP integrity; replaces atomically.

Usage:
  python port/tools/patch_iris_shadow_be_cull_26_4.py --check <jar...> [--asm-dir <dir>]
  python port/tools/patch_iris_shadow_be_cull_26_4.py --apply <jar...> [--asm-dir <dir>]
  python port/tools/patch_iris_shadow_be_cull_26_4.py --self-test <jar...> [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

IRIS_TARGET_ENTRY = "net/irisshaders/iris/shadows/ShadowRenderer.class"
IRIS_HELPER_PREFIX = "net/irisshaders/iris/shadows/OalgoShadowBeCullHelper"
IRIS_MARKER_FIELD = "oalgo$shadowBeCull26"

TACZ_TARGET_ENTRY = "com/tacz/guns/client/renderer/block/GunSmithTableRenderer.class"
TACZ_HELPER_PREFIX = "com/tacz/guns/client/renderer/block/OalgoGunSmithShadowHelper"
TACZ_MARKER_FIELD = "oalgo$gunsmithShadowCull26"

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

# Minimal compile-time stubs for javac --release 21 (never packaged into JARs).
IRIS_STUB_SOURCES: dict[str, str] = {
    "net/minecraft/core/BlockPos.java": """
package net.minecraft.core;
public class BlockPos {
    public int getX() { return 0; }
    public int getY() { return 0; }
    public int getZ() { return 0; }
    public static class MutableBlockPos extends BlockPos {
        public MutableBlockPos() {}
        public MutableBlockPos set(int x, int y, int z) { return this; }
    }
}
""",
    "net/minecraft/world/phys/Vec3.java": """
package net.minecraft.world.phys;
public class Vec3 {
    public double x() { return 0.0; }
    public double y() { return 0.0; }
    public double z() { return 0.0; }
}
""",
    "net/minecraft/world/level/LightLayer.java": """
package net.minecraft.world.level;
public enum LightLayer {
    SKY,
    BLOCK
}
""",
    "net/minecraft/world/level/dimension/DimensionType.java": """
package net.minecraft.world.level.dimension;
public class DimensionType {
    public boolean hasSkyLight() { return true; }
}
""",
    "net/minecraft/world/level/BlockAndLightGetter.java": """
package net.minecraft.world.level;
import net.minecraft.core.BlockPos;
public interface BlockAndLightGetter {
    default int getBrightness(LightLayer layer, BlockPos pos) { return 0; }
}
""",
    "net/minecraft/client/renderer/block/BlockAndTintGetter.java": """
package net.minecraft.client.renderer.block;
import net.minecraft.world.level.BlockAndLightGetter;
public interface BlockAndTintGetter extends BlockAndLightGetter {}
""",
    "net/minecraft/world/level/Level.java": """
package net.minecraft.world.level;
import net.minecraft.world.level.dimension.DimensionType;
public abstract class Level {
    public DimensionType dimensionType() { return null; }
}
""",
    "net/minecraft/client/multiplayer/ClientLevel.java": """
package net.minecraft.client.multiplayer;
import net.minecraft.client.renderer.block.BlockAndTintGetter;
import net.minecraft.world.level.Level;
public class ClientLevel extends Level implements BlockAndTintGetter {}
""",
    "net/minecraft/client/Camera.java": """
package net.minecraft.client;
import net.minecraft.world.phys.Vec3;
public class Camera {
    public Vec3 position() { return null; }
}
""",
    "com/mojang/blaze3d/vertex/PoseStack.java": """
package com.mojang.blaze3d.vertex;
public class PoseStack {
    public void pushPose() {}
    public void translate(double x, double y, double z) {}
    public void popPose() {}
}
""",
    "net/minecraft/client/renderer/SubmitNodeCollector.java": """
package net.minecraft.client.renderer;
public interface SubmitNodeCollector {}
""",
    "net/minecraft/client/renderer/SubmitNodeStorage.java": """
package net.minecraft.client.renderer;
public class SubmitNodeStorage implements SubmitNodeCollector {}
""",
    "net/minecraft/client/renderer/state/level/CameraRenderState.java": """
package net.minecraft.client.renderer.state.level;
public class CameraRenderState {}
""",
    "net/minecraft/client/renderer/blockentity/state/BlockEntityRenderState.java": """
package net.minecraft.client.renderer.blockentity.state;
import net.minecraft.core.BlockPos;
public class BlockEntityRenderState {
    public BlockPos blockPos;
}
""",
    "net/minecraft/client/renderer/state/level/LevelRenderState.java": """
package net.minecraft.client.renderer.state.level;
import java.util.List;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
public class LevelRenderState {
    public List<BlockEntityRenderState> blockEntityRenderStates;
    public CameraRenderState cameraRenderState;
}
""",
    "net/minecraft/client/renderer/blockentity/BlockEntityRenderDispatcher.java": """
package net.minecraft.client.renderer.blockentity;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
public class BlockEntityRenderDispatcher {
    public <S extends BlockEntityRenderState> void submit(
        S state, PoseStack poseStack, SubmitNodeCollector collector, CameraRenderState cameraState
    ) {}
}
""",
    "net/minecraft/client/Minecraft.java": """
package net.minecraft.client;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderDispatcher;
public class Minecraft {
    public ClientLevel level;
    public static Minecraft getInstance() { return null; }
    public BlockEntityRenderDispatcher getBlockEntityRenderDispatcher() { return null; }
}
""",
}

IRIS_HELPER_SOURCE = r"""
package net.irisshaders.iris.shadows;

import com.mojang.blaze3d.vertex.PoseStack;
import java.util.List;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.SubmitNodeStorage;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderDispatcher;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import net.minecraft.client.renderer.state.level.LevelRenderState;
import net.minecraft.core.BlockPos;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.dimension.DimensionType;
import net.minecraft.world.phys.Vec3;

public final class OalgoShadowBeCullHelper {
    private static final double MAX_SHADOW_BE_DIST_SQ = 48.0 * 48.0;
    private static final double COMPLEX_SHADOW_BE_DIST_SQ = 32.0 * 32.0;

    private static final ClassValue<Boolean> COMPLEX_BE_STATE = new ClassValue<Boolean>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            String name = type.getName();
            return name.startsWith("com.simibubi.create.")
                || name.startsWith("com.zurrtum.create.")
                || name.startsWith("net.createmod.")
                || name.startsWith("com.railwayteam.railways.")
                || name.startsWith("com.drmangotea.tfmg.")
                || name.startsWith("com.tacz.")
                || name.contains("Kinetic")
                || name.contains("GunSmithTable");
        }
    };

    private OalgoShadowBeCullHelper() {}

    public static int renderBlockEntitiesCulled(
        PoseStack poseStack,
        SubmitNodeStorage submitNodeStorage,
        LevelRenderState levelRenderState,
        Camera camera
    ) {
        List<BlockEntityRenderState> states = levelRenderState.blockEntityRenderStates;
        int size = states.size();
        if (size == 0) {
            return 0;
        }

        Vec3 camPos = camera.position();
        double camX = camPos.x();
        double camY = camPos.y();
        double camZ = camPos.z();

        Minecraft mc = Minecraft.getInstance();
        ClientLevel level = mc.level;
        DimensionType dimType = level != null ? level.dimensionType() : null;
        boolean checkSkyLight = dimType != null && dimType.hasSkyLight();
        BlockEntityRenderDispatcher dispatcher = mc.getBlockEntityRenderDispatcher();
        CameraRenderState cameraRenderState = levelRenderState.cameraRenderState;
        BlockPos.MutableBlockPos abovePos = checkSkyLight ? new BlockPos.MutableBlockPos() : null;

        int rendered = 0;
        for (int i = 0; i < size; i++) {
            BlockEntityRenderState state = states.get(i);
            if (state == null) {
                continue;
            }
            BlockPos pos = state.blockPos;
            if (pos == null) {
                continue;
            }

            int px = pos.getX();
            int py = pos.getY();
            int pz = pos.getZ();
            double dx = (double) px - camX;
            double dy = (double) py - camY;
            double dz = (double) pz - camZ;
            double distSq = dx * dx + dy * dy + dz * dz;

            if (distSq > MAX_SHADOW_BE_DIST_SQ) {
                continue;
            }
            if (distSq > COMPLEX_SHADOW_BE_DIST_SQ && COMPLEX_BE_STATE.get(state.getClass())) {
                continue;
            }

            if (checkSkyLight && level.getBrightness(LightLayer.SKY, pos) == 0) {
                abovePos.set(px, py + 1, pz);
                if (level.getBrightness(LightLayer.SKY, abovePos) == 0) {
                    continue;
                }
            }

            poseStack.pushPose();
            poseStack.translate(dx, dy, dz);
            dispatcher.submit(state, poseStack, submitNodeStorage, cameraRenderState);
            poseStack.popPose();
            rendered++;
        }
        return rendered;
    }
}
"""

TACZ_HELPER_SOURCE = r"""
package com.tacz.guns.client.renderer.block;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;

public final class OalgoGunSmithShadowHelper {
    private static final MethodHandle IS_SHADOW_PASS;

    static {
        MethodHandle bound = null;
        try {
            Class<?> apiClass = Class.forName("net.irisshaders.iris.api.v0.IrisApi");
            MethodHandles.Lookup lookup = MethodHandles.publicLookup();
            MethodHandle getInstance = lookup.findStatic(
                apiClass, "getInstance", MethodType.methodType(apiClass)
            );
            Object instance = getInstance.invoke();
            if (instance != null) {
                MethodHandle isShadow = lookup.findVirtual(
                    apiClass, "isRenderingShadowPass", MethodType.methodType(boolean.class)
                );
                bound = isShadow.bindTo(instance);
            }
        } catch (Throwable ignored) {
            bound = null;
        }
        IS_SHADOW_PASS = bound;
    }

    private OalgoGunSmithShadowHelper() {}

    public static boolean isIrisShadowPass() {
        MethodHandle mh = IS_SHADOW_PASS;
        if (mh == null) {
            return false;
        }
        try {
            return (boolean) mh.invokeExact();
        } catch (Throwable ignored) {
            return false;
        }
    }
}
"""

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchShadowBeCull implements Opcodes {
    private static final String IRIS_MARKER = "oalgo$shadowBeCull26";
    private static final String IRIS_HELPER = "net/irisshaders/iris/shadows/OalgoShadowBeCullHelper";
    private static final String IRIS_TARGET_DESC =
        "(Lnet/irisshaders/iris/mixin/LevelRendererAccessor;"
        + "Lcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lnet/minecraft/client/renderer/SubmitNodeStorage;"
        + "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"
        + "Lnet/minecraft/client/Camera;)I";
    private static final String IRIS_HELPER_DESC =
        "(Lcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lnet/minecraft/client/renderer/SubmitNodeStorage;"
        + "Lnet/minecraft/client/renderer/state/level/LevelRenderState;"
        + "Lnet/minecraft/client/Camera;)I";

    private static final String TACZ_MARKER = "oalgo$gunsmithShadowCull26";
    private static final String TACZ_HELPER = "com/tacz/guns/client/renderer/block/OalgoGunSmithShadowHelper";
    private static final String TACZ_SUBMIT_DESC =
        "(Lcom/tacz/guns/client/renderer/block/GunSmithTableRenderer$GunSmithTableRenderState;"
        + "Lcom/mojang/blaze3d/vertex/PoseStack;"
        + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
        + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V";

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static void verifyBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        int major = vcn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + major + " (" + vcn.name + ")");
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field: " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method: " + mn.name + mn.desc);
            }
        }
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode mn : vcn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
        }
    }

    private static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == INVOKESTATIC
                    && owner.equals(m.owner)
                    && name.equals(m.name)
                    && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void patchIris(String mode, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("renderBlockEntities".equals(mn.name) && IRIS_TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing ShadowRenderer.renderBlockEntities" + IRIS_TARGET_DESC);
        }

        boolean markerPresent = hasField(cn, IRIS_MARKER);
        boolean delegated = callsMethod(target, IRIS_HELPER, "renderBlockEntitiesCulled", IRIS_HELPER_DESC);
        if (markerPresent && delegated) {
            System.out.println("STATUS=OK");
            return;
        }
        if ("--check".equals(mode)) {
            System.out.println("STATUS=PENDING");
            return;
        }

        target.instructions.clear();
        target.tryCatchBlocks.clear();
        if (target.localVariables != null) {
            target.localVariables.clear();
        }
        target.instructions.add(new VarInsnNode(ALOAD, 2));
        target.instructions.add(new VarInsnNode(ALOAD, 3));
        target.instructions.add(new VarInsnNode(ALOAD, 4));
        target.instructions.add(new VarInsnNode(ALOAD, 5));
        target.instructions.add(new MethodInsnNode(
            INVOKESTATIC, IRIS_HELPER, "renderBlockEntitiesCulled", IRIS_HELPER_DESC, false
        ));
        target.instructions.add(new InsnNode(IRETURN));

        if (!markerPresent) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL, IRIS_MARKER, "Z", null, Integer.valueOf(1)
            ));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }

    private static void patchTacz(String mode, Path inPath, Path outPath) throws Exception {
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("submit".equals(mn.name) && TACZ_SUBMIT_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing GunSmithTableRenderer.submit" + TACZ_SUBMIT_DESC);
        }

        boolean markerPresent = hasField(cn, TACZ_MARKER);
        boolean guarded = callsMethod(target, TACZ_HELPER, "isIrisShadowPass", "()Z");
        if (markerPresent && guarded) {
            System.out.println("STATUS=OK");
            return;
        }
        if ("--check".equals(mode)) {
            System.out.println("STATUS=PENDING");
            return;
        }

        if (!guarded) {
            LabelNode cont = new LabelNode();
            InsnList prefix = new InsnList();
            prefix.add(new MethodInsnNode(
                INVOKESTATIC, TACZ_HELPER, "isIrisShadowPass", "()Z", false
            ));
            prefix.add(new JumpInsnNode(IFEQ, cont));
            prefix.add(new InsnNode(RETURN));
            prefix.add(cont);
            prefix.add(new FrameNode(F_SAME, 0, null, 0, null));
            target.instructions.insert(prefix);
        }

        if (!markerPresent) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL, TACZ_MARKER, "Z", null, Integer.valueOf(1)
            ));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        if ("verify".equals(kind)) {
            for (int i = 1; i < args.length; i++) {
                verifyBytes(Files.readAllBytes(Path.of(args[i])));
            }
            System.out.println("STATUS=VERIFIED");
            return;
        }
        String mode = args[1];
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        if ("iris".equals(kind)) {
            patchIris(mode, inPath, outPath);
        } else if ("tacz".equals(kind)) {
            patchTacz(mode, inPath, outPath);
        } else {
            throw new IllegalArgumentException("Unknown kind: " + kind);
        }
    }
}
"""

TACZ_SMOKE_TEST_SOURCE = r"""
import com.tacz.guns.client.renderer.block.OalgoGunSmithShadowHelper;

public class SmokeTestTaczHelper {
    public static void main(String[] args) {
        boolean expected = Boolean.parseBoolean(args[0]);
        boolean actual = OalgoGunSmithShadowHelper.isIrisShadowPass();
        if (actual != expected) {
            throw new AssertionError("Expected isIrisShadowPass()=" + expected + " but got " + actual);
        }
        System.out.println("SMOKE_OK=" + actual);
    }
}
"""

MOCK_IRIS_API_SOURCE = r"""
package net.irisshaders.iris.api.v0;

public interface IrisApi {
    IrisApi INSTANCE = new IrisApi() {
        @Override
        public boolean isRenderingShadowPass() {
            return Boolean.getBoolean("oalgo.test.shadowPass");
        }
    };

    static IrisApi getInstance() {
        return INSTANCE;
    }

    boolean isRenderingShadowPass();
}
"""


def detect_jar_kind(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if IRIS_TARGET_ENTRY in names:
        return "iris"
    if TACZ_TARGET_ENTRY in names:
        return "tacz"
    raise ValueError(f"Unrecognized JAR (missing Iris ShadowRenderer and TaCZ GunSmithTableRenderer): {jar_path.name}")


def compile_helpers(kind: str, tmp: Path, javac: str, java: str, asm_cp: str, patcher_dir: Path) -> dict[str, bytes]:
    src_dir = tmp / f"helper_src_{kind}"
    cls_dir = tmp / f"helper_cls_{kind}"
    src_dir.mkdir(parents=True, exist_ok=True)
    cls_dir.mkdir(parents=True, exist_ok=True)

    sources: list[Path] = []
    if kind == "iris":
        for rel, content in IRIS_STUB_SOURCES.items():
            p = src_dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            sources.append(p)
        hp = src_dir / (IRIS_HELPER_PREFIX + ".java")
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(IRIS_HELPER_SOURCE, encoding="utf-8")
        sources.append(hp)
        prefix = IRIS_HELPER_PREFIX
    else:
        hp = src_dir / (TACZ_HELPER_PREFIX + ".java")
        hp.parent.mkdir(parents=True, exist_ok=True)
        hp.write_text(TACZ_HELPER_SOURCE, encoding="utf-8")
        sources.append(hp)
        prefix = TACZ_HELPER_PREFIX

    comp = subprocess.run(
        [javac, "--release", "21", "-d", str(cls_dir), *[str(p) for p in sources]],
        capture_output=True,
        text=True,
    )
    if comp.returncode != 0:
        raise RuntimeError(f"javac helper ({kind}) failed:\n{comp.stdout}\n{comp.stderr}")

    emitted: dict[str, bytes] = {}
    verify_paths: list[str] = []
    for cls_file in sorted(cls_dir.rglob("*.class")):
        rel = cls_file.relative_to(cls_dir).as_posix()
        if rel == f"{prefix}.class" or rel.startswith(f"{prefix}$"):
            emitted[rel] = cls_file.read_bytes()
            verify_paths.append(str(cls_file))

    if not emitted:
        raise RuntimeError(f"No helper classes emitted for {kind}")

    ver = subprocess.run(
        [java, "-cp", f"{patcher_dir}{os.pathsep}{asm_cp}", "PatchShadowBeCull", "verify", *verify_paths],
        capture_output=True,
        text=True,
    )
    if ver.returncode != 0:
        raise RuntimeError(f"helper bytecode verification ({kind}) failed:\n{ver.stdout}\n{ver.stderr}")
    return emitted


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                else:
                    written.add(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if (
                    zi.is_dir()
                    or zi.compress_type == zipfile.ZIP_STORED
                    or zi.filename.startswith("META-INF/jarjar/")
                    or zi.filename.startswith("META-INF/jars/")
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)

            for name in sorted(replacements):
                if name in written:
                    continue
                out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, replacements[name])

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_patcher(mode: str, jar_path: Path, asm_cp: str) -> tuple[str, dict[str, bytes] | None]:
    kind = detect_jar_kind(jar_path)
    target_entry = IRIS_TARGET_ENTRY if kind == "iris" else TACZ_TARGET_ENTRY
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        patcher_dir = tmp / "patcher"
        patcher_dir.mkdir()
        src = patcher_dir / "PatchShadowBeCull.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")

        comp = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(patcher_dir), str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac PatchShadowBeCull failed:\n{comp.stdout}\n{comp.stderr}")

        helpers = compile_helpers(kind, tmp, javac, java, asm_cp, patcher_dir)

        with zipfile.ZipFile(jar_path, "r") as zf:
            raw_target = zf.read(target_entry)
            existing_names = set(zf.namelist())
            helpers_up_to_date = all(
                name in existing_names and zf.read(name) == data
                for name, data in helpers.items()
            )

        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw_target)

        run = subprocess.run(
            [java, "-cp", f"{patcher_dir}{os.pathsep}{asm_cp}", "PatchShadowBeCull", kind, mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if run.returncode != 0:
            raise RuntimeError(f"java PatchShadowBeCull failed:\n{run.stdout}\n{run.stderr}")

        status = ""
        for line in run.stdout.splitlines():
            if line.startswith("STATUS="):
                status = line.split("=", 1)[1].strip()

        if status == "OK" and helpers_up_to_date:
            return "OK", None
        if mode == "--check":
            return "PENDING", None

        replacements: dict[str, bytes] = dict(helpers)
        if status == "PATCHED":
            replacements[target_entry] = out_cls.read_bytes()
        return "PATCHED", replacements


def run_tacz_helper_smoke_test(jar_path: Path) -> None:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        smoke_src = tmp / "SmokeTestTaczHelper.java"
        smoke_src.write_text(TACZ_SMOKE_TEST_SOURCE, encoding="utf-8")
        smoke_cls = tmp / "smoke"
        smoke_cls.mkdir()

        c1 = subprocess.run(
            [javac, "--release", "21", "-cp", str(jar_path), "-d", str(smoke_cls), str(smoke_src)],
            capture_output=True,
            text=True,
        )
        if c1.returncode != 0:
            raise RuntimeError(f"smoke javac failed:\n{c1.stdout}\n{c1.stderr}")

        # Case 1: without IrisApi on classpath -> must return false safely.
        r1 = subprocess.run(
            [java, "-cp", f"{smoke_cls}{os.pathsep}{jar_path}", "SmokeTestTaczHelper", "false"],
            capture_output=True,
            text=True,
        )
        if r1.returncode != 0:
            raise RuntimeError(f"smoke test (no Iris) failed:\n{r1.stdout}\n{r1.stderr}")

        # Case 2: with mock IrisApi on classpath -> must reflect isRenderingShadowPass().
        mock_src = tmp / "net/irisshaders/iris/api/v0/IrisApi.java"
        mock_src.parent.mkdir(parents=True, exist_ok=True)
        mock_src.write_text(MOCK_IRIS_API_SOURCE, encoding="utf-8")
        mock_cls = tmp / "mock"
        mock_cls.mkdir()
        c2 = subprocess.run(
            [javac, "--release", "21", "-d", str(mock_cls), str(mock_src)],
            capture_output=True,
            text=True,
        )
        if c2.returncode != 0:
            raise RuntimeError(f"mock IrisApi javac failed:\n{c2.stdout}\n{c2.stderr}")

        for flag in ("false", "true"):
            r2 = subprocess.run(
                [
                    java,
                    f"-Doalgo.test.shadowPass={flag}",
                    "-cp",
                    f"{smoke_cls}{os.pathsep}{mock_cls}{os.pathsep}{jar_path}",
                    "SmokeTestTaczHelper",
                    flag,
                ],
                capture_output=True,
                text=True,
            )
            if r2.returncode != 0:
                raise RuntimeError(f"smoke test (mock Iris={flag}) failed:\n{r2.stdout}\n{r2.stderr}")


def self_test(jar_path: Path, asm_cp: str) -> bool:
    kind = detect_jar_kind(jar_path)
    with tempfile.TemporaryDirectory() as td:
        a = Path(td) / "a.jar"
        b = Path(td) / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        st1, repl1 = run_patcher("--apply", a, asm_cp)
        if repl1 is not None:
            rewrite_jar(a, repl1)
        h1 = sha256_file(a)

        st_chk, _ = run_patcher("--check", a, asm_cp)
        st2, repl2 = run_patcher("--apply", a, asm_cp)
        idempotent = st_chk == "OK" and st2 == "OK" and repl2 is None and sha256_file(a) == h1

        _, repl_b = run_patcher("--apply", b, asm_cp)
        if repl_b is not None:
            rewrite_jar(b, repl_b)
        deterministic = sha256_file(b) == h1

        smoke = True
        if kind == "tacz":
            run_tacz_helper_smoke_test(a)

        print(
            f"SELF_TEST[{jar_path.name}]: kind={kind} first={st1} "
            f"idempotent={idempotent} deterministic={deterministic} smoke={smoke} sha256={h1}"
        )
        return idempotent and deterministic and smoke


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("jars", nargs="+", type=Path)
    args = parser.parse_args()

    for jar in args.jars:
        if not jar.is_file():
            print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
            return 2

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        if args.self_test:
            ok = all(self_test(jar, asm_cp) for jar in args.jars)
            return 0 if ok else 1

        if args.check:
            pending = False
            for jar in args.jars:
                status, _ = run_patcher("--check", jar, asm_cp)
                print(f"{status}: {jar.name}")
                if status != "OK":
                    pending = True
            return 1 if pending else 0

        for jar in args.jars:
            status, repl = run_patcher("--apply", jar, asm_cp)
            if repl is not None:
                rewrite_jar(jar, repl)
                print(f"PATCHED: {jar.name} sha256={sha256_file(jar)}")
            else:
                print(f"OK (unchanged): {jar.name} sha256={sha256_file(jar)}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
