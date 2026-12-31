#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TaCZ-Suite-26.4.jar (3D TaCZ shell casings + guaranteed despawn).

Fixes two issues in `com/victoriomods/taczballisticbreaching/`:
  1. `ShellCasingEntity.getRenderStack()` falls back to `Items.GOLD_NUGGET` (rifle/pistol)
     and `Items.RED_DYE` (shotgun) so fired guns drop vanilla gold nuggets on the ground
     instead of real 3D brass/shotgun shell casings.
     Fix:
       - Adds `com/victoriomods/taczballisticbreaching/OalgoShellCasingRenderHelper` (compiled
         `--release 21`, major 65, BSM=0) which resolves the real 3D TaCZ `BedrockAmmoModel`
         + LabPBR shell texture via `TimelessAPI.getClientAmmoIndex(ammoId)` (with built-in
         TaCZ fallbacks `tacz:12g` / `tacz:9mm` / `tacz:762x39`) and renders it centered flush
         on the ground via `SubmitNodeMultiBufferSource` + `RenderTypes.entityCutout`.
       - Adds `oalgo$ammoId` and `oalgo$casingTypeId` fields to `ShellCasingRenderer$State`,
         populates them in `ShellCasingRenderer.extractRenderState`, and delegates
         `ShellCasingRenderer.submit` to `OalgoShellCasingRenderHelper.renderRealTaczShell(...)`
         (falling back to the original item render only if no TaCZ shell model exists).
  2. `BallisticBlockConfig.PERSISTENT_SETTLED_CASINGS` defaults to `true`, causing
     `ShellCasingEntity.tick()` to skip `discard()` forever once casings settle on the ground.
     Fix:
       - Flips `BallisticBlockConfig`'s `persistentSettledCasings` default from `true` to `false`.
       - Replaces the `ifne` skip after `PERSISTENT_SETTLED_CASINGS.get().booleanValue()` in
         `ShellCasingEntity.tick()` with `POP`, so casings always `discard()` cleanly once
         `tickCount > CASING_LIFETIME`.

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY on existing classes.
  - Explicit `FrameNode`s on any added branch; verifies `CheckClassAdapter(..., true)`,
    `BasicVerifier`, `major <= 69`, and zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`,
    strips `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP integrity, and replaces atomically.

Usage:
  python port/tools/patch_tacz_shell_casing_26_4.py --check <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_tacz_shell_casing_26_4.py --apply <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_tacz_shell_casing_26_4.py --self-test [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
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
    verify_zip_integrity,
)

TARGET_JAR = "TaCZ-Suite-26.4.jar"
MARKER_FIELD = "oalgo$taczShellCasingV1"
MARKER_BYTES = MARKER_FIELD.encode("ascii")

HELPER_ENTRY = "com/victoriomods/taczballisticbreaching/OalgoShellCasingRenderHelper.class"
STATE_ENTRY = "com/victoriomods/taczballisticbreaching/ShellCasingRenderer$State.class"
RENDERER_ENTRY = "com/victoriomods/taczballisticbreaching/ShellCasingRenderer.class"
ENTITY_ENTRY = "com/victoriomods/taczballisticbreaching/ShellCasingEntity.class"
CONFIG_ENTRY = "com/victoriomods/taczballisticbreaching/BallisticBlockConfig.class"

REQUIRED_EXISTING = (STATE_ENTRY, RENDERER_ENTRY, ENTITY_ENTRY, CONFIG_ENTRY)

STUB_FILES: dict[str, str] = {
    "net/minecraft/resources/Identifier.java": """
package net.minecraft.resources;
public final class Identifier {
    public static Identifier fromNamespaceAndPath(String ns, String path) { return null; }
}
""",
    "net/minecraft/world/item/ItemDisplayContext.java": """
package net.minecraft.world.item;
public final class ItemDisplayContext {
    public static final ItemDisplayContext GROUND;
    static { GROUND = null; }
}
""",
    "net/minecraft/client/renderer/rendertype/RenderType.java": """
package net.minecraft.client.renderer.rendertype;
public abstract class RenderType {}
""",
    "net/minecraft/client/renderer/rendertype/RenderTypes.java": """
package net.minecraft.client.renderer.rendertype;
import net.minecraft.resources.Identifier;
public final class RenderTypes {
    public static RenderType entityCutout(Identifier tex) { return null; }
}
""",
    "net/minecraft/client/renderer/texture/OverlayTexture.java": """
package net.minecraft.client.renderer.texture;
public final class OverlayTexture {
    public static final int NO_OVERLAY;
    static { NO_OVERLAY = 0; }
}
""",
    "net/minecraft/client/renderer/SubmitNodeCollector.java": """
package net.minecraft.client.renderer;
public interface SubmitNodeCollector {}
""",
    "org/joml/Quaternionfc.java": """
package org.joml;
public interface Quaternionfc {}
""",
    "org/joml/Quaternionf.java": """
package org.joml;
public final class Quaternionf implements Quaternionfc {}
""",
    "com/mojang/math/Axis.java": """
package com.mojang.math;
import org.joml.Quaternionf;
public interface Axis {
    Axis XP = deg -> null;
    Axis YP = deg -> null;
    Axis ZP = deg -> null;
    Quaternionf rotationDegrees(float deg);
}
""",
    "com/mojang/blaze3d/vertex/PoseStack.java": """
package com.mojang.blaze3d.vertex;
import org.joml.Quaternionfc;
public class PoseStack {
    public void pushPose() {}
    public void popPose() {}
    public void translate(double x, double y, double z) {}
    public void scale(float x, float y, float z) {}
    public void rotate(Quaternionfc q) {}
}
""",
    "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource.java": """
package com.github.mcmodderanchor.simplebedrockmodel.v1.client.renderer;
public interface MultiBufferSource {}
""",
    "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/SubmitNodeMultiBufferSource.java": """
package com.github.mcmodderanchor.simplebedrockmodel.v1.client.renderer;
import net.minecraft.client.renderer.SubmitNodeCollector;
public class SubmitNodeMultiBufferSource implements MultiBufferSource {
    public SubmitNodeMultiBufferSource(SubmitNodeCollector collector) {}
}
""",
    "com/tacz/guns/client/model/BedrockAmmoModel.java": """
package com.tacz.guns.client.model;
import com.github.mcmodderanchor.simplebedrockmodel.v1.client.renderer.MultiBufferSource;
import com.mojang.blaze3d.vertex.PoseStack;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.world.item.ItemDisplayContext;
public class BedrockAmmoModel {
    public void render(PoseStack ps, ItemDisplayContext ctx, RenderType rt, int light, int overlay, MultiBufferSource buf) {}
}
""",
    "com/tacz/guns/client/resource/index/ClientAmmoIndex.java": """
package com.tacz.guns.client.resource.index;
import com.tacz.guns.client.model.BedrockAmmoModel;
import net.minecraft.resources.Identifier;
public class ClientAmmoIndex {
    public BedrockAmmoModel getShellModel() { return null; }
    public Identifier getShellTextureLocation() { return null; }
}
""",
    "com/tacz/guns/api/TimelessAPI.java": """
package com.tacz.guns.api;
import com.tacz.guns.client.resource.index.ClientAmmoIndex;
import net.minecraft.resources.Identifier;
import java.util.Optional;
public final class TimelessAPI {
    public static Optional<ClientAmmoIndex> getClientAmmoIndex(Identifier ammoId) { return Optional.empty(); }
}
""",
}

HELPER_JAVA_SRC = r"""
package com.victoriomods.taczballisticbreaching;

import com.github.mcmodderanchor.simplebedrockmodel.v1.client.renderer.SubmitNodeMultiBufferSource;
import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.math.Axis;
import com.tacz.guns.api.TimelessAPI;
import com.tacz.guns.client.model.BedrockAmmoModel;
import com.tacz.guns.client.resource.index.ClientAmmoIndex;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.renderer.texture.OverlayTexture;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemDisplayContext;

import java.util.Optional;

public final class OalgoShellCasingRenderHelper {
    private static final boolean oalgo$taczShellCasingV1 = true;

    private static final Identifier DEFAULT_RIFLE = Identifier.fromNamespaceAndPath("tacz", "762x39");
    private static final Identifier DEFAULT_PISTOL = Identifier.fromNamespaceAndPath("tacz", "9mm");
    private static final Identifier DEFAULT_SHOTGUN = Identifier.fromNamespaceAndPath("tacz", "12g");

    private OalgoShellCasingRenderHelper() {
    }

    private static ClientAmmoIndex resolveIndex(Identifier ammoId, int casingTypeId) {
        ClientAmmoIndex idx = lookup(ammoId);
        if (idx != null && idx.getShellModel() != null && idx.getShellTextureLocation() != null) {
            return idx;
        }
        Identifier fallbackId = casingTypeId == 2
                ? DEFAULT_SHOTGUN
                : (casingTypeId == 1 ? DEFAULT_PISTOL : DEFAULT_RIFLE);
        idx = lookup(fallbackId);
        if (idx != null && idx.getShellModel() != null && idx.getShellTextureLocation() != null) {
            return idx;
        }
        return null;
    }

    private static ClientAmmoIndex lookup(Identifier id) {
        if (id == null) {
            return null;
        }
        Optional<ClientAmmoIndex> opt = TimelessAPI.getClientAmmoIndex(id);
        return opt != null && opt.isPresent() ? opt.get() : null;
    }

    public static boolean renderRealTaczShell(
            Identifier ammoId,
            int casingTypeId,
            float yRot,
            float xRot,
            float roll,
            int lightCoords,
            PoseStack poseStack,
            SubmitNodeCollector collector
    ) {
        if (poseStack == null || collector == null) {
            return false;
        }
        ClientAmmoIndex idx;
        try {
            idx = resolveIndex(ammoId, casingTypeId);
        } catch (Throwable ignored) {
            return false;
        }
        if (idx == null) {
            return false;
        }
        BedrockAmmoModel model = idx.getShellModel();
        Identifier texture = idx.getShellTextureLocation();
        if (model == null || texture == null) {
            return false;
        }
        poseStack.pushPose();
        try {
            poseStack.translate(0.0, 0.025, 0.0);
            poseStack.rotate(Axis.YP.rotationDegrees(yRot));
            poseStack.rotate(Axis.XP.rotationDegrees(xRot));
            poseStack.rotate(Axis.ZP.rotationDegrees(roll));
            float scale = casingTypeId == 2 ? 0.85f : 0.90f;
            poseStack.scale(scale, scale, scale);
            poseStack.translate(0.0, 1.5, 0.0);
            poseStack.scale(-1.0f, -1.0f, 1.0f);
            model.render(
                    poseStack,
                    ItemDisplayContext.GROUND,
                    RenderTypes.entityCutout(texture),
                    lightCoords,
                    OverlayTexture.NO_OVERLAY,
                    new SubmitNodeMultiBufferSource(collector)
            );
            return true;
        } catch (Throwable ignored) {
            return false;
        } finally {
            poseStack.popPose();
        }
    }
}
"""

PATCHER_JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchTaczShellCasing {
    static final String MARKER = "oalgo$taczShellCasingV1";
    static final String PKG = "com/victoriomods/taczballisticbreaching/";
    static final String HELPER = PKG + "OalgoShellCasingRenderHelper";
    static final String STATE = PKG + "ShellCasingRenderer$State";
    static final String RENDERER = PKG + "ShellCasingRenderer";
    static final String ENTITY = PKG + "ShellCasingEntity";
    static final String CASING_TYPE = PKG + "CasingType";
    static final String CONFIG = PKG + "BallisticBlockConfig";
    static final String ENTITY_RENDERER = "net/minecraft/client/renderer/entity/EntityRenderer";
    static final String ID_DESC = "Lnet/minecraft/resources/Identifier;";
    static final String POSE_DESC = "Lcom/mojang/blaze3d/vertex/PoseStack;";
    static final String COLLECTOR_DESC = "Lnet/minecraft/client/renderer/SubmitNodeCollector;";
    static final String CAM_DESC = "Lnet/minecraft/client/renderer/state/level/CameraRenderState;";
    static final String ERS_DESC = "Lnet/minecraft/client/renderer/entity/state/EntityRenderState;";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (!hasField(cn, MARKER)) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)
            ));
        }
    }

    static void verify(byte[] bytes) {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major > 69: " + major);
        }
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(vn, 0);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + vn.name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + vn.name + ": " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n != null ? n.getNext() : null;
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static byte[] patchState(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER) && hasField(cn, "oalgo$ammoId") && hasField(cn, "oalgo$casingTypeId")) {
            return null;
        }
        if (!hasField(cn, "oalgo$ammoId")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC, "oalgo$ammoId", ID_DESC, null, null));
        }
        if (!hasField(cn, "oalgo$casingTypeId")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PUBLIC, "oalgo$casingTypeId", "I", null, null));
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    static byte[] patchRenderer(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) {
            return null;
        }

        // 1. extractRenderState(ShellCasingEntity, State, float)
        String extractDesc = "(L" + ENTITY + ";L" + STATE + ";F)V";
        MethodNode extract = null;
        for (MethodNode m : cn.methods) {
            if ("extractRenderState".equals(m.name) && extractDesc.equals(m.desc)) {
                extract = m;
                break;
            }
        }
        if (extract == null) {
            throw new IllegalStateException("Missing ShellCasingRenderer.extractRenderState" + extractDesc);
        }
        AbstractInsnNode retInsn = null;
        for (AbstractInsnNode n = extract.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                retInsn = n;
                break;
            }
        }
        if (retInsn == null) {
            throw new IllegalStateException("Missing RETURN in extractRenderState");
        }
        InsnList extraExtract = new InsnList();
        extraExtract.add(new VarInsnNode(Opcodes.ALOAD, 2));
        extraExtract.add(new VarInsnNode(Opcodes.ALOAD, 1));
        extraExtract.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getAmmoId", "()" + ID_DESC, false));
        extraExtract.add(new FieldInsnNode(Opcodes.PUTFIELD, STATE, "oalgo$ammoId", ID_DESC));
        extraExtract.add(new VarInsnNode(Opcodes.ALOAD, 2));
        extraExtract.add(new VarInsnNode(Opcodes.ALOAD, 1));
        extraExtract.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ENTITY, "getCasingType", "()L" + CASING_TYPE + ";", false));
        extraExtract.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CASING_TYPE, "id", "()I", false));
        extraExtract.add(new FieldInsnNode(Opcodes.PUTFIELD, STATE, "oalgo$casingTypeId", "I"));
        extract.instructions.insertBefore(retInsn, extraExtract);

        // 2. submit(State, PoseStack, SubmitNodeCollector, CameraRenderState)
        String submitDesc = "(L" + STATE + ";" + POSE_DESC + COLLECTOR_DESC + CAM_DESC + ")V";
        MethodNode submit = null;
        for (MethodNode m : cn.methods) {
            if ("submit".equals(m.name) && submitDesc.equals(m.desc)) {
                submit = m;
                break;
            }
        }
        if (submit == null) {
            throw new IllegalStateException("Missing ShellCasingRenderer.submit" + submitDesc);
        }
        LabelNode fallback = new LabelNode();
        InsnList head = new InsnList();
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, STATE, "oalgo$ammoId", ID_DESC));
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, STATE, "oalgo$casingTypeId", "I"));
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, STATE, "yRot", "F"));
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, STATE, "xRot", "F"));
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, STATE, "roll", "F"));
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new FieldInsnNode(Opcodes.GETFIELD, STATE, "lightCoords", "I"));
        head.add(new VarInsnNode(Opcodes.ALOAD, 2));
        head.add(new VarInsnNode(Opcodes.ALOAD, 3));
        head.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, HELPER, "renderRealTaczShell",
            "(" + ID_DESC + "IFFF" + "I" + POSE_DESC + COLLECTOR_DESC + ")Z", false
        ));
        head.add(new JumpInsnNode(Opcodes.IFEQ, fallback));
        head.add(new VarInsnNode(Opcodes.ALOAD, 0));
        head.add(new VarInsnNode(Opcodes.ALOAD, 1));
        head.add(new VarInsnNode(Opcodes.ALOAD, 2));
        head.add(new VarInsnNode(Opcodes.ALOAD, 3));
        head.add(new VarInsnNode(Opcodes.ALOAD, 4));
        head.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL, ENTITY_RENDERER, "submit",
            "(" + ERS_DESC + POSE_DESC + COLLECTOR_DESC + CAM_DESC + ")V", false
        ));
        head.add(new InsnNode(Opcodes.RETURN));
        head.add(fallback);
        head.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        submit.instructions.insert(head);

        addMarker(cn);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    static byte[] patchEntity(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) {
            return null;
        }
        MethodNode tick = null;
        for (MethodNode m : cn.methods) {
            if ("tick".equals(m.name) && "()V".equals(m.desc)) {
                tick = m;
                break;
            }
        }
        if (tick == null) {
            throw new IllegalStateException("Missing ShellCasingEntity.tick()V");
        }
        int patched = 0;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && CONFIG.equals(fi.owner)
                    && "PERSISTENT_SETTLED_CASINGS".equals(fi.name)) {
                AbstractInsnNode cur = nextReal(fi);
                // Walk up to 6 insns to find booleanValue()Z followed by IFNE
                for (int step = 0; step < 6 && cur != null; step++) {
                    if (cur instanceof MethodInsnNode mi
                            && "booleanValue".equals(mi.name)
                            && "()Z".equals(mi.desc)) {
                        AbstractInsnNode branch = nextReal(mi);
                        if (branch instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                            tick.instructions.set(ji, new InsnNode(Opcodes.POP));
                            patched++;
                            break;
                        }
                    }
                    cur = nextReal(cur);
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 PERSISTENT_SETTLED_CASINGS IFNE site in ShellCasingEntity.tick, found " + patched);
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    static byte[] patchConfig(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) {
            return null;
        }
        MethodNode clinit = null;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name) && "()V".equals(m.desc)) {
                clinit = m;
                break;
            }
        }
        if (clinit == null) {
            throw new IllegalStateException("Missing BallisticBlockConfig.<clinit>");
        }
        int patched = 0;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "persistentSettledCasings".equals(ldc.cst)) {
                AbstractInsnNode val = nextReal(ldc);
                AbstractInsnNode defCall = nextReal(val);
                if (val != null
                        && (val.getOpcode() == Opcodes.ICONST_1 || val.getOpcode() == Opcodes.ICONST_0)
                        && defCall instanceof MethodInsnNode mi
                        && "define".equals(mi.name)
                        && "(Ljava/lang/String;Z)Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;".equals(mi.desc)) {
                    clinit.instructions.set(val, new InsnNode(Opcodes.ICONST_0));
                    patched++;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 persistentSettledCasings define site in BallisticBlockConfig.<clinit>, found " + patched);
        }
        addMarker(cn);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);
        byte[] out = switch (mode) {
            case "state" -> patchState(raw);
            case "renderer" -> patchRenderer(raw);
            case "entity" -> patchEntity(raw);
            case "config" -> patchConfig(raw);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
        if (out == null) {
            System.out.println("ALREADY_PATCHED " + mode);
            System.exit(10);
        }
        Files.write(outPath, out);
        System.out.println("PATCHED " + mode + " " + raw.length + "->" + out.length);
    }
}
"""


def _is_jij_entry(name: str) -> bool:
    low = name.lower()
    return (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar")


def resolve_jar(target: Path | None, mods_dir: Path | None) -> Path:
    if target is not None:
        if target.is_file():
            return target
        if target.is_dir():
            return target / TARGET_JAR
    if mods_dir is not None:
        return mods_dir / TARGET_JAR
    return Path(TARGET_JAR)


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in REQUIRED_EXISTING:
            if req not in names:
                raise FileNotFoundError(f"Missing {req} in {jar_path}")
        if HELPER_ENTRY not in names:
            return False
        if MARKER_BYTES not in zf.read(HELPER_ENTRY):
            return False
        return all(MARKER_BYTES in zf.read(e) for e in REQUIRED_EXISTING)


def _compile_helper(tdir: Path, javac: str) -> bytes:
    stubs_dir = tdir / "stubs"
    out_stubs = tdir / "out_stubs"
    out_helper = tdir / "out_helper"
    out_stubs.mkdir(parents=True, exist_ok=True)
    out_helper.mkdir(parents=True, exist_ok=True)

    stub_paths: list[str] = []
    for rel, src in STUB_FILES.items():
        p = stubs_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(src.lstrip(), encoding="utf-8")
        stub_paths.append(str(p))

    c1 = subprocess.run(
        [javac, "--release", "21", "-g:none", "-d", str(out_stubs)] + stub_paths,
        capture_output=True, text=True,
    )
    if c1.returncode != 0:
        raise RuntimeError(f"javac stubs failed:\n{c1.stdout}\n{c1.stderr}")

    helper_src = tdir / "OalgoShellCasingRenderHelper.java"
    helper_src.write_text(HELPER_JAVA_SRC.lstrip(), encoding="utf-8")
    c2 = subprocess.run(
        [javac, "--release", "21", "-g:none", "-cp", str(out_stubs), "-d", str(out_helper), str(helper_src)],
        capture_output=True, text=True,
    )
    if c2.returncode != 0:
        raise RuntimeError(f"javac helper failed:\n{c2.stdout}\n{c2.stderr}")

    cls_path = out_helper / HELPER_ENTRY
    if not cls_path.is_file():
        raise FileNotFoundError(f"Compiled helper missing: {cls_path}")
    return cls_path.read_bytes()


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo.tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                seen.add(name)
                if name in additions:
                    data = additions[name]
                elif name in replacements:
                    data = replacements[name]
                else:
                    data = zin.read(name)
                oi = zipfile.ZipInfo(name, date_time=info.date_time)
                oi.external_attr = info.external_attr
                oi.internal_attr = info.internal_attr
                oi.create_system = info.create_system
                oi.comment = info.comment
                oi.extra = info.extra
                oi.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED or _is_jij_entry(name))
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(oi, data)
            for name in sorted(additions):
                if name in seen:
                    continue
                oi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                oi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(oi, additions[name])
                seen.add(name)
        with zipfile.ZipFile(tmp_jar, "r") as zchk:
            out_names = zchk.namelist()
            if len(out_names) != len(set(out_names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink(missing_ok=True)


def apply_jar(jar_path: Path, asm_dir: str | None) -> int:
    if check_jar(jar_path):
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}

    with tempfile.TemporaryDirectory(prefix="patch_tacz_shell_") as td:
        tdir = Path(td)
        helper_bytes = _compile_helper(tdir, javac)
        additions[HELPER_ENTRY] = helper_bytes

        patcher_src = tdir / "PatchTaczShellCasing.java"
        patcher_src.write_text(PATCHER_JAVA_SRC.lstrip(), encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(patcher_src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac patcher failed:\n{c.stdout}\n{c.stderr}")

        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
        targets = [
            ("state", STATE_ENTRY),
            ("renderer", RENDERER_ENTRY),
            ("entity", ENTITY_ENTRY),
            ("config", CONFIG_ENTRY),
        ]
        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for mode, entry in targets:
                if entry not in names:
                    raise FileNotFoundError(f"Missing {entry} in {jar_path}")
                in_p = tdir / f"in_{mode}.class"
                out_p = tdir / f"out_{mode}.class"
                in_p.write_bytes(zin.read(entry))
                r = subprocess.run(
                    [java, "-XX:AOTMode=off", "-cp", cp, "PatchTaczShellCasing", mode, str(in_p), str(out_p)],
                    capture_output=True, text=True,
                )
                if r.returncode == 10:
                    print(r.stdout.strip())
                    continue
                if r.returncode != 0:
                    raise RuntimeError(f"ASM patch failed for {entry}:\n{r.stdout}\n{r.stderr}")
                replacements[entry] = out_p.read_bytes()
                print(r.stdout.strip())

    _rewrite_jar(jar_path, replacements, additions)
    print(f"APPLIED: {jar_path} (patched={len(replacements)}, added={len(additions)})")
    return 0


def self_test(asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    gen_src = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
public final class GenSynthShellCasing {
    static final String PKG = "com/victoriomods/taczballisticbreaching/";
    static final String STATE = PKG + "ShellCasingRenderer$State";
    static final String RENDERER = PKG + "ShellCasingRenderer";
    static final String ENTITY = PKG + "ShellCasingEntity";
    static final String CONFIG = PKG + "BallisticBlockConfig";
    static final String ERS = "net/minecraft/client/renderer/entity/state/EntityRenderState";
    static final String ER = "net/minecraft/client/renderer/entity/EntityRenderer";

    static void emitState(Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC, STATE, null, ERS, null);
        cw.visitField(Opcodes.ACC_PUBLIC, "yRot", "F", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PUBLIC, "xRot", "F", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PUBLIC, "roll", "F", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PUBLIC, "lightCoords", "I", null, null).visitEnd();
        cw.visitEnd();
        Files.write(out, cw.toByteArray());
    }

    static void emitRenderer(Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC, RENDERER, null, ER, null);
        MethodVisitor m1 = cw.visitMethod(Opcodes.ACC_PUBLIC, "extractRenderState",
            "(L" + ENTITY + ";L" + STATE + ";F)V", null, null);
        m1.visitCode();
        m1.visitInsn(Opcodes.RETURN);
        m1.visitMaxs(0, 0);
        m1.visitEnd();

        MethodVisitor m2 = cw.visitMethod(Opcodes.ACC_PUBLIC, "submit",
            "(L" + STATE + ";Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;Lnet/minecraft/client/renderer/state/level/CameraRenderState;)V",
            null, null);
        m2.visitCode();
        m2.visitInsn(Opcodes.RETURN);
        m2.visitMaxs(0, 0);
        m2.visitEnd();
        cw.visitEnd();
        Files.write(out, cw.toByteArray());
    }

    static void emitEntity(Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC, ENTITY, null, "net/minecraft/world/entity/Entity", null);
        MethodVisitor m = cw.visitMethod(Opcodes.ACC_PUBLIC, "tick", "()V", null, null);
        m.visitCode();
        Label lDiscard = new Label();
        Label lAfter = new Label();
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitFieldInsn(Opcodes.GETFIELD, ENTITY, "settled", "Z");
        m.visitJumpInsn(Opcodes.IFEQ, lDiscard);
        m.visitFieldInsn(Opcodes.GETSTATIC, CONFIG, "PERSISTENT_SETTLED_CASINGS", "Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$BooleanValue", "get", "()Ljava/lang/Object;", false);
        m.visitTypeInsn(Opcodes.CHECKCAST, "java/lang/Boolean");
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false);
        m.visitJumpInsn(Opcodes.IFNE, lAfter);
        m.visitLabel(lDiscard);
        m.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ENTITY, "discard", "()V", false);
        m.visitInsn(Opcodes.RETURN);
        m.visitLabel(lAfter);
        m.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
        m.visitInsn(Opcodes.RETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cw.visitEnd();
        Files.write(out, cw.toByteArray());
    }

    static void emitConfig(Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC, CONFIG, null, "java/lang/Object", null);
        MethodVisitor m = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        m.visitCode();
        m.visitInsn(Opcodes.ACONST_NULL);
        m.visitLdcInsn("persistentSettledCasings");
        m.visitInsn(Opcodes.ICONST_1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/common/ModConfigSpec$Builder",
            "define", "(Ljava/lang/String;Z)Lnet/neoforged/neoforge/common/ModConfigSpec$BooleanValue;", false);
        m.visitInsn(Opcodes.POP);
        m.visitInsn(Opcodes.RETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cw.visitEnd();
        Files.write(out, cw.toByteArray());
    }

    public static void main(String[] args) throws Exception {
        emitState(Path.of(args[0]));
        emitRenderer(Path.of(args[1]));
        emitEntity(Path.of(args[2]));
        emitConfig(Path.of(args[3]));
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="tacz_shell_selftest_") as td:
        tdir = Path(td)
        (tdir / "GenSynthShellCasing.java").write_text(gen_src.lstrip(), encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(tdir / "GenSynthShellCasing.java")], capture_output=True, text=True)
        assert c.returncode == 0, f"javac synth failed:\n{c.stdout}\n{c.stderr}"
        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
        p_state, p_ren, p_ent, p_cfg = tdir / "s.class", tdir / "r.class", tdir / "e.class", tdir / "c.class"
        g = subprocess.run([java, "-XX:AOTMode=off", "-cp", cp, "GenSynthShellCasing", str(p_state), str(p_ren), str(p_ent), str(p_cfg)], capture_output=True, text=True)
        assert g.returncode == 0, f"synth gen failed:\n{g.stdout}\n{g.stderr}"

        def make_jar(p: Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as z:
                for name, fpath in [(STATE_ENTRY, p_state), (RENDERER_ENTRY, p_ren), (ENTITY_ENTRY, p_ent), (CONFIG_ENTRY, p_cfg)]:
                    z.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), fpath.read_bytes())
                jij = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=(2026, 1, 1, 0, 0, 0))
                jij.compress_type = zipfile.ZIP_STORED
                z.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)
                sig = zipfile.ZipInfo("META-INF/DUMMY.SF", date_time=(2026, 1, 1, 0, 0, 0))
                z.writestr(sig, b"Signature-Version: 1.0\n")

        j1, j2 = tdir / "a.jar", tdir / "b.jar"
        make_jar(j1)
        make_jar(j2)

        assert not check_jar(j1), "unpatched jar must report pending"
        assert apply_jar(j1, asm_dir) == 0, "apply failed"
        assert check_jar(j1), "patched jar must report patched"
        h1 = hashlib.sha256(j1.read_bytes()).hexdigest()

        assert apply_jar(j1, asm_dir) == 0, "idempotent apply failed"
        assert hashlib.sha256(j1.read_bytes()).hexdigest() == h1, "patch must be idempotent"

        assert apply_jar(j2, asm_dir) == 0, "second apply failed"
        assert hashlib.sha256(j2.read_bytes()).hexdigest() == h1, "patch must be deterministic"

        with zipfile.ZipFile(j1, "r") as z:
            assert HELPER_ENTRY in z.namelist(), "helper class must be added"
            assert "META-INF/DUMMY.SF" not in z.namelist(), "signature file must be stripped"
            assert z.getinfo("META-INF/jarjar/dummy.jar").compress_type == zipfile.ZIP_STORED, "JiJ must be ZIP_STORED"

    print(f"SELF_TEST_PASS IDEM=True DET=True SIG_STRIP=True JIJ_STORED=True sha256={h1}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Patch TaCZ ballistic breaching shell casings to render real 3D TaCZ shells and always despawn.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    g.add_argument("--apply", action="store_true", help="Apply patch atomically")
    g.add_argument("--self-test", action="store_true", help="Run synthetic idempotency & determinism self-test")
    ap.add_argument("--mods", type=Path, default=None, help="Mods directory containing TaCZ-Suite-26.4.jar")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("target", nargs="?", type=Path, default=None, help="Optional JAR or directory path")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test(args.asm_dir)

    jar_path = resolve_jar(args.target, args.mods)
    if not jar_path.is_file():
        sys.stderr.write(f"Jar not found: {jar_path}\n")
        return 2
    try:
        if args.check:
            ok = check_jar(jar_path)
            print(("PATCHED: " if ok else "PENDING: ") + str(jar_path))
            return 0 if ok else 1
        return apply_jar(jar_path, args.asm_dir)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
