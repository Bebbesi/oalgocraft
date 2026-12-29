#!/usr/bin/env python3
"""Deterministic, idempotent ASM 9 + PNG patcher for Aether-Suite-26.4.jar
Phyg & FlyingCow broken models, wings, baby scaling, and 64x64 textures.

Applies five MC 26.4 / NeoForge 26.4 fixes inside Aether-Suite-26.4.jar:
  1. PhygRenderer & FlyingCowRenderer.extractRenderState:
     Replaces the broken unbounded `wingAngle += 0.03f/0.35f` increment with
     bounded sinusoidal wing flapping and smooth wingFold interpolation using
     `isEntityOnGround() && (onGround() || getDeltaMovement().y() > -0.08D)`,
     clamping `state.wingFold` to `[-1.0F, 1.0F]` while preserving `isSaddled`
     and Phyg's `isKingPhygieBoo`.
  2. PhygRenderer & FlyingCowRenderer.scale:
     Adds `protected void scale(LivingEntityRenderState, PoseStack)` applying
     `poseStack.scale(0.5F, 0.5F, 0.5F)` when `state.isBaby` is true.
  3. QuadrupedWingsLayer.submit:
     Replaces `GETFIELD WingedAnimalRenderState.isBaby:Z` with `POP; ICONST_0`
     to disable obsolete 1.21.1 baby double-scaling (keeps MC 26.4
     `RenderTypes.entityCutout` untouched).
  4. QuadrupedWingsModel.setupAnim:
     Clamps `state.wingFold` to `[-1.0F, 1.0F]` right before `f2d; Math.acos`
     to prevent `NaN` wing rotations.
  5. Pads 6 mob/saddle PNGs from 64x32 -> 64x64 RGBA (preserving top 0..31
     pixel-for-pixel and padding 32..63 transparent), and populates CowModel's
     `texOffs(1, 33)` 6x3x1 3D snout UV on both `flying_cow.png` textures
     dynamically from `(7..12, 11..13)`. Keeps `phyg_wings.png` and
     `flying_cow_wings.png` untouched at 64x32.

ASM invariants:
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`
    or `EXPAND_FRAMES`), explicit verified `StackMapTable` frames.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and strips signature files.
  - Atomic replacement + ZIP integrity verification.
"""
from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

MARKER_NAME = "oalgo$aetherWingedMobFix26_4"
MARKER_BYTES = MARKER_NAME.encode("ascii")

TARGET_CLASSES = (
    "com/aetherteam/aether/client/renderer/entity/PhygRenderer.class",
    "com/aetherteam/aether/client/renderer/entity/FlyingCowRenderer.class",
    "com/aetherteam/aether/client/renderer/entity/layers/QuadrupedWingsLayer.class",
    "com/aetherteam/aether/client/renderer/entity/model/QuadrupedWingsModel.class",
)

PAD_ONLY_PNGS = (
    "assets/aether/textures/entity/mobs/phyg/phyg.png",
    "packs/classic_base/assets/aether/textures/entity/mobs/phyg/phyg.png",
    "assets/aether/textures/entity/mobs/flying_cow/flying_cow_saddle.png",
    "packs/classic_base/assets/aether/textures/entity/mobs/flying_cow/flying_cow_saddle.png",
)

FLYING_COW_PNGS = (
    "assets/aether/textures/entity/mobs/flying_cow/flying_cow.png",
    "packs/classic_base/assets/aether/textures/entity/mobs/flying_cow/flying_cow.png",
)

ALL_TARGET_PNGS = PAD_ONLY_PNGS + FLYING_COW_PNGS

WING_PNGS = (
    "assets/aether/textures/entity/mobs/phyg/phyg_wings.png",
    "assets/aether/textures/entity/mobs/flying_cow/flying_cow_wings.png",
)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAetherPhygFlyingCow {
    static final String MARKER = "oalgo$aetherWingedMobFix26_4";

    static final String PHYG_RENDERER = "com/aetherteam/aether/client/renderer/entity/PhygRenderer";
    static final String COW_RENDERER = "com/aetherteam/aether/client/renderer/entity/FlyingCowRenderer";
    static final String WINGS_LAYER = "com/aetherteam/aether/client/renderer/entity/layers/QuadrupedWingsLayer";
    static final String WINGS_MODEL = "com/aetherteam/aether/client/renderer/entity/model/QuadrupedWingsModel";

    static final String PHYG_ENTITY = "com/aetherteam/aether/entity/passive/Phyg";
    static final String COW_ENTITY = "com/aetherteam/aether/entity/passive/FlyingCow";
    static final String MOUNTABLE_ANIMAL = "com/aetherteam/aether/entity/passive/MountableAnimal";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String MINECRAFT = "net/minecraft/client/Minecraft";
    static final String MOB_RENDERER = "net/minecraft/client/renderer/entity/MobRenderer";
    static final String ENTITY_STATE = "net/minecraft/client/renderer/entity/state/EntityRenderState";
    static final String LIVING_STATE = "net/minecraft/client/renderer/entity/state/LivingEntityRenderState";
    static final String WINGED_STATE = "com/aetherteam/aether/client/renderer/entity/state/AetherEntityRenderStates$WingedAnimalRenderState";
    static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    static final String COMPONENT = "net/minecraft/network/chat/Component";

    static final String SCALE_DESC = "(L" + LIVING_STATE + ";L" + POSE_STACK + ";)V";

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasMarker(cn)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)
            ));
        }
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    static void patchRenderer(ClassNode cn, String owner, String entityType, boolean isPhyg) {
        String extractDesc = "(L" + entityType + ";L" + WINGED_STATE + ";F)V";
        MethodNode m = reqMethod(cn, "extractRenderState", extractDesc);

        InsnList insns = new InsnList();
        LabelNode lGrounded = new LabelNode();
        LabelNode lAirborne = new LabelNode();
        LabelNode lHaveAim = new LabelNode();
        LabelNode lAfterIf = new LabelNode();

        // super.extractRenderState(entity, state, partialTick);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.FLOAD, 3));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            MOB_RENDERER,
            "extractRenderState",
            "(Lnet/minecraft/world/entity/LivingEntity;L" + LIVING_STATE + ";F)V",
            false
        ));

        // if (!Minecraft.getInstance().isPaused()) {
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MINECRAFT, "isPaused", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lAfterIf));

        // boolean grounded = entity.isEntityOnGround() && (entity.onGround() || entity.getDeltaMovement().y() > -0.08D);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUNTABLE_ANIMAL, "isEntityOnGround", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lAirborne));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "onGround", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lGrounded));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getDeltaMovement", "()L" + VEC3 + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VEC3, "y", "()D", false));
        insns.add(new LdcInsnNode(Double.valueOf(-0.08D)));
        insns.add(new InsnNode(Opcodes.DCMPL));
        insns.add(new JumpInsnNode(Opcodes.IFLE, lAirborne));

        // float aimingForFold = grounded ? 0.1F : 1.0F;
        insns.add(lGrounded);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new LdcInsnNode(Float.valueOf(0.1F)));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lHaveAim));

        insns.add(lAirborne);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(Opcodes.FCONST_1));

        insns.add(lHaveAim);
        insns.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[] { Opcodes.FLOAT }));
        insns.add(new VarInsnNode(Opcodes.FSTORE, 4));

        // entity.setWingAngle(entity.getWingFold() * (float) Math.sin((double) (state.ageInTicks / 15.9F)));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "getWingFold", "()F", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, ENTITY_STATE, "ageInTicks", "F"));
        insns.add(new LdcInsnNode(Float.valueOf(15.9F)));
        insns.add(new InsnNode(Opcodes.FDIV));
        insns.add(new InsnNode(Opcodes.F2D));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "sin", "(D)D", false));
        insns.add(new InsnNode(Opcodes.D2F));
        insns.add(new InsnNode(Opcodes.FMUL));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "setWingAngle", "(F)V", false));

        // entity.setWingFold(entity.getWingFold() + ((aimingForFold - entity.getWingFold()) / 37.5F));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "getWingFold", "()F", false));
        insns.add(new VarInsnNode(Opcodes.FLOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "getWingFold", "()F", false));
        insns.add(new InsnNode(Opcodes.FSUB));
        insns.add(new LdcInsnNode(Float.valueOf(37.5F)));
        insns.add(new InsnNode(Opcodes.FDIV));
        insns.add(new InsnNode(Opcodes.FADD));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "setWingFold", "(F)V", false));

        insns.add(lAfterIf);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            4, new Object[] { owner, entityType, WINGED_STATE, Opcodes.FLOAT },
            0, new Object[0]
        ));

        // state.wingFold = Math.min(1.0F, Math.max(-1.0F, entity.getWingFold()));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.FCONST_1));
        insns.add(new LdcInsnNode(Float.valueOf(-1.0F)));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "getWingFold", "()F", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, WINGED_STATE, "wingFold", "F"));

        // state.wingAngle = entity.getWingAngle();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "getWingAngle", "()F", false));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, WINGED_STATE, "wingAngle", "F"));

        // state.isSaddled = entity.isSaddled();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "isSaddled", "()Z", false));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, WINGED_STATE, "isSaddled", "Z"));

        if (isPhyg) {
            // state.isKingPhygieBoo = entity.hasCustomName() && entity.getName().getString().equals("KingPhygieBoo");
            LabelNode lNotKing = new LabelNode();
            LabelNode lSetKing = new LabelNode();
            insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "hasCustomName", "()Z", false));
            insns.add(new JumpInsnNode(Opcodes.IFEQ, lNotKing));
            insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, entityType, "getName", "()L" + COMPONENT + ";", false));
            insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COMPONENT, "getString", "()Ljava/lang/String;", true));
            insns.add(new LdcInsnNode("KingPhygieBoo"));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            insns.add(new JumpInsnNode(Opcodes.IFEQ, lNotKing));
            insns.add(new InsnNode(Opcodes.ICONST_1));
            insns.add(new JumpInsnNode(Opcodes.GOTO, lSetKing));

            insns.add(lNotKing);
            insns.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[] { WINGED_STATE }));
            insns.add(new InsnNode(Opcodes.ICONST_0));

            insns.add(lSetKing);
            insns.add(new FrameNode(
                Opcodes.F_FULL,
                4, new Object[] { owner, entityType, WINGED_STATE, Opcodes.FLOAT },
                2, new Object[] { WINGED_STATE, Opcodes.INTEGER }
            ));
            insns.add(new FieldInsnNode(Opcodes.PUTFIELD, WINGED_STATE, "isKingPhygieBoo", "Z"));
        }

        insns.add(new InsnNode(Opcodes.RETURN));

        m.instructions.clear();
        m.instructions.add(insns);
        if (m.localVariables != null) {
            m.localVariables.clear();
        }
        if (m.tryCatchBlocks != null) {
            m.tryCatchBlocks.clear();
        }

        // Patch (2): add protected void scale(LivingEntityRenderState, PoseStack) if absent
        if (!hasMethod(cn, "scale", SCALE_DESC)) {
            MethodNode scaleMethod = new MethodNode(Opcodes.ACC_PROTECTED, "scale", SCALE_DESC, null, null);
            LabelNode lDone = new LabelNode();
            scaleMethod.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            scaleMethod.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, LIVING_STATE, "isBaby", "Z"));
            scaleMethod.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            scaleMethod.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            scaleMethod.instructions.add(new LdcInsnNode(Float.valueOf(0.5F)));
            scaleMethod.instructions.add(new LdcInsnNode(Float.valueOf(0.5F)));
            scaleMethod.instructions.add(new LdcInsnNode(Float.valueOf(0.5F)));
            scaleMethod.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "scale", "(FFF)V", false));
            scaleMethod.instructions.add(lDone);
            scaleMethod.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
            scaleMethod.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(scaleMethod);
        }

        addMarker(cn);
    }

    static void patchWingsLayer(ClassNode cn) {
        String submitDesc =
            "(L" + POSE_STACK + ";Lnet/minecraft/client/renderer/SubmitNodeCollector;IL"
            + WINGED_STATE + ";FF)V";
        MethodNode m = reqMethod(cn, "submit", submitDesc);

        int replaced = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn instanceof FieldInsnNode f
                && f.getOpcode() == Opcodes.GETFIELD
                && WINGED_STATE.equals(f.owner)
                && "isBaby".equals(f.name)
                && "Z".equals(f.desc)) {
                m.instructions.insertBefore(f, new InsnNode(Opcodes.POP));
                m.instructions.insertBefore(f, new InsnNode(Opcodes.ICONST_0));
                m.instructions.remove(f);
                replaced++;
            }
            insn = next;
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 isBaby GETFIELD in QuadrupedWingsLayer.submit, found " + replaced);
        }
        addMarker(cn);
    }

    static void patchWingsModel(ClassNode cn) {
        String setupDesc = "(L" + WINGED_STATE + ";)V";
        MethodNode m = reqMethod(cn, "setupAnim", setupDesc);

        int patched = 0;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode f
                && f.getOpcode() == Opcodes.GETFIELD
                && WINGED_STATE.equals(f.owner)
                && "wingFold".equals(f.name)
                && "F".equals(f.desc)) {
                AbstractInsnNode next = f.getNext();
                while (next != null && next.getOpcode() < 0) {
                    next = next.getNext();
                }
                if (next != null && next.getOpcode() == Opcodes.F2D) {
                    InsnList clamp = new InsnList();
                    clamp.add(new LdcInsnNode(Float.valueOf(-1.0F)));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false));
                    clamp.add(new InsnNode(Opcodes.FCONST_1));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false));
                    m.instructions.insert(f, clamp);
                    patched++;
                    break;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 wingFold->F2D in QuadrupedWingsModel.setupAnim, found " + patched);
        }
        addMarker(cn);
    }

    static void verifyBytecode(byte[] classBytes) throws Exception {
        ClassReader cr = new ClassReader(classBytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), 0);
        for (MethodNode m : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, m);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Usage: PatchAetherPhygFlyingCow <kind> <in.class> <out.class>");
        }
        String kind = args[0];
        byte[] input = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!hasMarker(cn)) {
            switch (kind) {
                case "phyg" -> patchRenderer(cn, PHYG_RENDERER, PHYG_ENTITY, true);
                case "cow" -> patchRenderer(cn, COW_RENDERER, COW_ENTITY, false);
                case "layer" -> patchWingsLayer(cn);
                case "model" -> patchWingsModel(cn);
                default -> throw new IllegalArgumentException("Unknown patch kind: " + kind);
            }
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytecode(out);
        Files.write(Path.of(args[2]), out);
    }
}
"""


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_rgba_png(raw: bytes) -> tuple[int, int, bytearray]:
    """Decode an 8-bit RGBA (color type 6) PNG using stdlib only."""
    if len(raw) < 33 or raw[:8] != PNG_SIGNATURE:
        raise ValueError("Invalid PNG signature")
    pos = 8
    width = height = 0
    idats: list[bytes] = []
    saw_ihdr = False
    while pos + 12 <= len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        cdata = raw[pos + 8 : pos + 8 + length]
        crc_expected = struct.unpack(">I", raw[pos + 8 + length : pos + 12 + length])[0]
        crc_actual = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
        if crc_actual != crc_expected:
            raise ValueError(f"Corrupt PNG chunk CRC: {ctype!r}")
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, comp, filt, interlace = struct.unpack(">IIBBBBB", cdata)
            if (bit_depth, color_type, comp, filt, interlace) != (8, 6, 0, 0, 0):
                raise ValueError(
                    f"Unsupported PNG IHDR: bd={bit_depth} ct={color_type} "
                    f"cm={comp} fm={filt} il={interlace}"
                )
            saw_ihdr = True
        elif ctype == b"IDAT":
            idats.append(cdata)
        elif ctype == b"IEND":
            break
    if not saw_ihdr or not idats:
        raise ValueError("Missing IHDR or IDAT in PNG")

    bpp = 4
    stride = width * bpp
    decompressed = zlib.decompress(b"".join(idats))
    expected_len = height * (1 + stride)
    if len(decompressed) != expected_len:
        raise ValueError(f"Unexpected decompressed PNG size: {len(decompressed)} != {expected_len}")

    pixels = bytearray(width * height * bpp)
    prev = bytearray(stride)
    for y in range(height):
        row_start = y * (1 + stride)
        ftype = decompressed[row_start]
        src = decompressed[row_start + 1 : row_start + 1 + stride]
        cur = bytearray(stride)
        if ftype == 0:
            cur[:] = src
        elif ftype == 1:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src[i] + left) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                cur[i] = (src[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                up = prev[i]
                up_left = prev[i - bpp] if i >= bpp else 0
                cur[i] = (src[i] + _paeth(left, up, up_left)) & 0xFF
        else:
            raise ValueError(f"Unsupported PNG filter type: {ftype}")
        pixels[y * stride : (y + 1) * stride] = cur
        prev = cur
    return width, height, pixels


def encode_rgba_png(width: int, height: int, pixels: bytes | bytearray) -> bytes:
    """Deterministically encode an 8-bit RGBA PNG using stdlib only."""
    stride = width * 4
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # filter type 0 (None)
        rows.extend(pixels[y * stride : (y + 1) * stride])

    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    return PNG_SIGNATURE + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def build_expected_64x64_pixels(width: int, height: int, pixels: bytearray, is_flying_cow: bool) -> bytearray:
    if width != 64 or height not in (32, 64):
        raise ValueError(f"Expected 64x32 or 64x64 PNG, got {width}x{height}")

    out = bytearray(64 * 64 * 4)
    # Preserve top 64x32 rows pixel-for-pixel; rows 32..63 default to transparent (0,0,0,0)
    top_bytes = 64 * 32 * 4
    out[:top_bytes] = pixels[:top_bytes]

    if is_flying_cow:
        def get_px(x: int, y: int) -> bytes:
            off = (y * 64 + x) * 4
            return bytes(out[off : off + 4])

        def set_px(x: int, y: int, rgba: bytes) -> None:
            off = (y * 64 + x) * 4
            out[off : off + 4] = rgba

        # CowModel texOffs(1, 33) 6x3x1 3D snout UV populated from snout pixels (7..12, 11..13)
        # Front (2..7, 34..36) = (7..12, 11..13)
        for dx in range(6):
            for dy in range(3):
                set_px(2 + dx, 34 + dy, get_px(7 + dx, 11 + dy))
        # Top (2..7, 33) = (7..12, 11)
        for dx in range(6):
            set_px(2 + dx, 33, get_px(7 + dx, 11))
        # Bottom (8..13, 33) = (7..12, 13)
        for dx in range(6):
            set_px(8 + dx, 33, get_px(7 + dx, 13))
        # Right (1, 34..36) = (7, 11..13)
        for dy in range(3):
            set_px(1, 34 + dy, get_px(7, 11 + dy))
        # Left (8, 34..36) = (12, 11..13)
        for dy in range(3):
            set_px(8, 34 + dy, get_px(12, 11 + dy))
        # Back (9..14, 34..36) = filled with (9, 13)
        back_px = get_px(9, 13)
        for dx in range(6):
            for dy in range(3):
                set_px(9 + dx, 34 + dy, back_px)

    return out


def check_png_patched(raw: bytes, is_flying_cow: bool) -> bool:
    width, height, pixels = decode_rgba_png(raw)
    if (width, height) != (64, 64):
        return False
    expected = build_expected_64x64_pixels(width, height, pixels, is_flying_cow)
    return pixels == expected


def patch_png_bytes(raw: bytes, is_flying_cow: bool) -> bytes:
    width, height, pixels = decode_rgba_png(raw)
    expected = build_expected_64x64_pixels(width, height, pixels, is_flying_cow)
    return encode_rgba_png(64, 64, expected)


def inspect_jar(jar_path: Path) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls in TARGET_CLASSES:
            if cls not in names:
                raise ValueError(f"Missing target class: {cls}")
            if MARKER_BYTES not in zf.read(cls):
                reasons.append(f"class:{cls}")

        for png in ALL_TARGET_PNGS:
            if png not in names:
                raise ValueError(f"Missing target PNG: {png}")
            is_cow = png in FLYING_COW_PNGS
            if not check_png_patched(zf.read(png), is_cow):
                reasons.append(f"png:{png}")

        for wing_png in WING_PNGS:
            if wing_png not in names:
                raise ValueError(f"Missing wing PNG: {wing_png}")
            w, h, _ = decode_rgba_png(zf.read(wing_png))
            if (w, h) != (64, 32):
                raise ValueError(f"Wing PNG {wing_png} must remain 64x32, found {w}x{h}")

    return len(reasons) == 0, reasons


def transform_classes(raw_map: dict[str, bytes], asm_dir: str | None) -> dict[str, bytes]:
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    kinds = {
        TARGET_CLASSES[0]: "phyg",
        TARGET_CLASSES[1]: "cow",
        TARGET_CLASSES[2]: "layer",
        TARGET_CLASSES[3]: "model",
    }

    out_map: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="oalgo_aether_winged_") as td:
        tdir = Path(td)
        src = tdir / "PatchAetherPhygFlyingCow.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac_exe, "--release", "25", "-cp", asm_cp, str(src)], check=True)

        run_cp = f"{tdir}{os.pathsep}{asm_cp}"
        for idx, (entry, kind) in enumerate(kinds.items()):
            in_file = tdir / f"in_{idx}.class"
            out_file = tdir / f"out_{idx}.class"
            in_file.write_bytes(raw_map[entry])
            subprocess.run(
                [java_exe, "-cp", run_cp, "PatchAetherPhygFlyingCow", kind, str(in_file), str(out_file)],
                check=True,
            )
            out_map[entry] = out_file.read_bytes()
    return out_map


def apply_patch(jar_path: Path, asm_dir: str | None) -> bool:
    patched, _ = inspect_jar(jar_path)
    if patched:
        return False

    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        cls_raw = {cls: zf.read(cls) for cls in TARGET_CLASSES}
        replacements.update(transform_classes(cls_raw, asm_dir))
        for png in ALL_TARGET_PNGS:
            raw = zf.read(png)
            is_cow = png in FLYING_COW_PNGS
            if not check_png_patched(raw, is_cow):
                replacements[png] = patch_png_bytes(raw, is_cow)

    fd, tmp_name = tempfile.mkstemp(
        dir=str(jar_path.parent), prefix=jar_path.stem + ".", suffix=".oalgo_tmp"
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in source JAR: {name}")
                seen.add(name)

                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)

                fn_low = name.lower()
                is_nested_jar = (
                    fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/")
                ) and fn_low.endswith(".jar")
                compress = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or is_nested_jar or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                out_info.compress_type = compress
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b"" if compress == zipfile.ZIP_STORED else info.extra
                zout.writestr(out_info, data, compress_type=compress)

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return True


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent ASM + PNG patcher for Aether Phyg & FlyingCow models/wings/textures."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", help="Verify patch status without modifying JAR (0=patched, 1=unpatched, 2=error)")
    mode.add_argument("--apply", metavar="JAR", help="Apply patch in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 JARs")
    args = parser.parse_args(argv)

    jar_path = Path(args.check or args.apply)
    if not jar_path.is_file():
        print(f"[ERR] JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        if args.check:
            ok, reasons = inspect_jar(jar_path)
            if ok:
                print(f"[OK] Patched: {jar_path} (4/4 classes + 6/6 PNGs verified, 2/2 wing PNGs 64x32)")
                return 0
            print(f"[UNPATCHED] {jar_path}: {len(reasons)} target(s) need patching")
            for r in reasons:
                print(f"  - {r}")
            return 1

        changed = apply_patch(jar_path, args.asm_dir)
        ok, reasons = inspect_jar(jar_path)
        if not ok:
            print(f"[ERR] Post-apply verification failed: {reasons}", file=sys.stderr)
            return 2
        status = "PATCHED" if changed else "ALREADY_PATCHED"
        print(f"[{status}] {jar_path} (sha256={sha256_file(jar_path)})")
        return 0
    except Exception as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
