#!/usr/bin/env python3
"""Swarm Slice A follow-up (MC 26.4 / NeoForge 26.4.0.32-beta) misc patcher & verifier.

Deterministic, idempotent --apply / --check script covering 5 disjoint jars:

Bytecode fixes (OW2 ASM 9.x, ClassWriter.COMPUTE_MAXS):
  1. player-animation-lib-neoforge-26.4-2.0.2+mc26.4-neoforge.jar:
     - dev/kosmx/playerAnim/mixin/BipedEntityModelMixin:
       Removes the incomplete duplicate IMutableModel.playerAnimator$setAnimation
       method and its unread @Unique playerAnimator$animation field (plus its 6-insn
       initializer in <init>), and rewrites the two invokevirtual calls inside
       applyArmorAnimation to invokeinterface IMutableModel.playerAnimator$setAnimation.
       BipedEntityModelMixin omits playerAnimator$getAnimation() upstream; PointBlank's
       priority-900 HumanoidModelPlayerAnimatorMixin (always present in this pack)
       supplies both setAnimation and getAnimation backed by a single field, so
       TaCZ's PlayerAnimatorModelState and PointBlank share consistent animation
       state with zero "Method overwrite conflict" warning.
  2. alexsmobs-2.2.3-neoforge+26.4.jar:
     - com/github/alexthe666/alexsmobs/entity/ai/SealAIDiveForItems.getItemStacks:
       Passes LootContextParams.ORIGIN = seal.position() alongside THIS_ENTITY and
       switches LootContextParamSets.PIGLIN_BARTER -> LootContextParamSets.GIFT so
       it matches seal_reward.json (see below).

Resource / JSON fixes:
  2b. alexsmobs-2.2.3-neoforge+26.4.jar:
     - data/alexsmobs/loot_table/gameplay/seal_reward.json:
       Changes "type" from "minecraft:barter" (which only provides this_entity) to
       "minecraft:gift" (origin + this_entity), resolving the VanillaRegistries
       warning on embedded minecraft:gameplay/fishing/junk entry 12 (bamboo
       location_check requires origin) and letting seals find bamboo in jungles.
     - 7 MaterialBaker item model warnings (all referencing existing alexsmobs
       textures, zero invented art):
         * blood_gun_empty.json            -> textures.particle = alexsmobs:item/blood_sprayer_empty
         * fancy_item.json                 -> textures.particle = alexsmobs:item/animal_dictionary
         * effect_item.json                -> textures.particle = alexsmobs:item/animal_dictionary
         * tab_icon.json                   -> textures.particle = alexsmobs:item/animal_dictionary
         * skelewag_sword_blocking.json    -> textures.particle = alexsmobs:item/skelewag_sword
         * shield_of_the_deep_blocking.json-> textures.particle = alexsmobs:item/shield_of_the_deep_3d
         * stink_ray_hand_base.json        -> textures.texture  = alexsmobs:item/stink_ray_model,
                                              textures.particle = #texture (children still override texture)
  3. alexscaves-2.0.4.jar:
     - 4 MaterialBaker warnings (block + item variants of heart_of_iron and quarry):
       Replaces unresolved "#missing" face textures with "#0" in
       assets/alexscaves/models/block/{heart_of_iron,quarry}.json (4 + 8 faces).
  4. McJty-Suite-26.4.jar:
     - assets/rftoolsutility/models/block/tank.json:
       Adds textures.particle = rftoolsutility:block/tank0 (matching tank_inventory.json).
     - assets/rftoolsutility/models/item/storage_control_module.json:
       Redirects missing rftoolsutility:item/modules/storagecontrolmoduleitem to
       existing rftoolsutility:item/modules/inventorymoduleitem (no invented art).
  5. ntgl-26.4-3.1.8.jar:
     - Copies existing 128x128 assets/ntgl/textures/weapons/fatman/mini_nuke.png to
       assets/ntgl/textures/item/mini_nuke.png (keeping the original intact) and
       updates assets/ntgl/models/item/mini_nuke.json ("0", "particle") to
       ntgl:item/mini_nuke so it stitches onto minecraft:textures/atlas/items.png.
     - Updates assets/ntgl/models/item/silencer.json ("1", "particle") from missing
       ntgl:item/silencer to existing vanilla minecraft:block/gray_concrete
       (no silencer.png exists in ntgl; avoids inventing art).

Packaging safety:
  - Preserves ZipEntry compression method (including STORED + size + CRC32 on any
    STORED nested .jar entries) and only rewrites a jar when bytes actually change.
  - Strips META-INF/*.SF, *.RSA, *.DSA, *.EC signature entries and manifest digests
    if any are present.

Usage:
  python port/tools/patch_swarm_misc_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_misc_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any

from jar_tools import is_signature_entry

PA_JAR = "player-animation-lib-neoforge-26.4-2.0.2+mc26.4-neoforge.jar"
AM_JAR = "alexsmobs-2.2.3-neoforge+26.4.jar"
AC_JAR = "alexscaves-2.0.4.jar"
MCJTY_JAR = "McJty-Suite-26.4.jar"
NTGL_JAR = "ntgl-26.4-3.1.8.jar"

TARGET_JARS = (PA_JAR, AM_JAR, AC_JAR, MCJTY_JAR, NTGL_JAR)
TARGET_SET = set(TARGET_JARS)
ASM_TARGET_SET = {PA_JAR, AM_JAR}

AM_PARTICLE_FIXES: dict[str, dict[str, str]] = {
    "assets/alexsmobs/models/item/blood_gun_empty.json": {
        "particle": "alexsmobs:item/blood_sprayer_empty",
    },
    "assets/alexsmobs/models/item/fancy_item.json": {
        "particle": "alexsmobs:item/animal_dictionary",
    },
    "assets/alexsmobs/models/item/effect_item.json": {
        "particle": "alexsmobs:item/animal_dictionary",
    },
    "assets/alexsmobs/models/item/tab_icon.json": {
        "particle": "alexsmobs:item/animal_dictionary",
    },
    "assets/alexsmobs/models/item/skelewag_sword_blocking.json": {
        "particle": "alexsmobs:item/skelewag_sword",
    },
    "assets/alexsmobs/models/item/shield_of_the_deep_blocking.json": {
        "particle": "alexsmobs:item/shield_of_the_deep_3d",
    },
    "assets/alexsmobs/models/item/stink_ray_hand_base.json": {
        "texture": "alexsmobs:item/stink_ray_model",
        "particle": "#texture",
    },
}

AC_MISSING_FACE_MODELS = (
    "assets/alexscaves/models/block/heart_of_iron.json",
    "assets/alexscaves/models/block/quarry.json",
)

MCJTY_TANK = "assets/rftoolsutility/models/block/tank.json"
MCJTY_TANK_PARTICLE = "rftoolsutility:block/tank0"
MCJTY_SCM = "assets/rftoolsutility/models/item/storage_control_module.json"
MCJTY_SCM_OLD = "rftoolsutility:item/modules/storagecontrolmoduleitem"
MCJTY_SCM_NEW = "rftoolsutility:item/modules/inventorymoduleitem"

NTGL_MINI_NUKE_SRC = "assets/ntgl/textures/weapons/fatman/mini_nuke.png"
NTGL_MINI_NUKE_DST = "assets/ntgl/textures/item/mini_nuke.png"
NTGL_MINI_NUKE_MODEL = "assets/ntgl/models/item/mini_nuke.json"
NTGL_MINI_NUKE_NEW = "ntgl:item/mini_nuke"
NTGL_MINI_NUKE_OLDS = {"ntgl:weapons/fatman/mini_nuke", "ntgl:guns/fatman/mini_nuke"}
NTGL_SILENCER_MODEL = "assets/ntgl/models/item/silencer.json"
NTGL_SILENCER_OLD = "ntgl:item/silencer"
NTGL_SILENCER_NEW = "minecraft:block/gray_concrete"

AM_SEAL_LOOT = "data/alexsmobs/loot_table/gameplay/seal_reward.json"

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmMiscPatcher {
    private static final String PA_JAR = "player-animation-lib-neoforge-26.4-2.0.2+mc26.4-neoforge.jar";
    private static final String AM_JAR = "alexsmobs-2.2.3-neoforge+26.4.jar";

    private static final String PA_BIPED = "dev/kosmx/playerAnim/mixin/BipedEntityModelMixin.class";
    private static final String AM_SEAL = "com/github/alexthe666/alexsmobs/entity/ai/SealAIDiveForItems.class";

    private static final String BIPED_OWNER = "dev/kosmx/playerAnim/mixin/BipedEntityModelMixin";
    private static final String IMUTABLE = "dev/kosmx/playerAnim/impl/IMutableModel";
    private static final String SET_ANIM_DESC = "(Ldev/kosmx/playerAnim/core/impl/AnimationProcessor;)V";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmMiscPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;

        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            String jarName = jarPath.getFileName().toString();
            if (PA_JAR.equals(jarName) || AM_JAR.equals(jarName)) {
                problems += processJar(jarPath, jarName, apply);
            }
        }
        if (problems > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, String jarName, boolean apply) throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean hasSignatures = false;
        int problems = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8)) {
            Enumeration<? extends ZipEntry> entries = zf.entries();
            while (entries.hasMoreElements()) {
                if (isSignatureEntry(entries.nextElement().getName())) {
                    hasSignatures = true;
                }
            }
            if (PA_JAR.equals(jarName)) {
                problems += handleEntry(zf, jarName, PA_BIPED, apply, replacements,
                    SwarmMiscPatcher::patchBipedEntityModelMixin);
            } else if (AM_JAR.equals(jarName)) {
                problems += handleEntry(zf, jarName, AM_SEAL, apply, replacements,
                    SwarmMiscPatcher::patchSealAIDiveForItems);
            }
        }

        if (!apply || (replacements.isEmpty() && !hasSignatures)) {
            return problems;
        }

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmmisc.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile(), StandardCharsets.UTF_8);
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp), StandardCharsets.UTF_8)) {
                Enumeration<? extends ZipEntry> entries = zf.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry in = entries.nextElement();
                    String name = in.getName();
                    if (isSignatureEntry(name)) {
                        continue;
                    }
                    byte[] data = replacements.get(name);
                    if (data == null) {
                        data = readEntry(zf, in);
                    }
                    if (hasSignatures && "META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    ZipEntry out = new ZipEntry(name);
                    if (in.getLastModifiedTime() != null) {
                        out.setLastModifiedTime(in.getLastModifiedTime());
                    } else if (in.getTime() != -1L) {
                        out.setTime(in.getTime());
                    }
                    if (in.getComment() != null) {
                        out.setComment(in.getComment());
                    }
                    if (in.getExtra() != null) {
                        out.setExtra(in.getExtra());
                    }
                    if (in.getMethod() == ZipEntry.STORED) {
                        out.setMethod(ZipEntry.STORED);
                        out.setSize(data.length);
                        out.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        out.setCrc(crc.getValue());
                    } else {
                        out.setMethod(ZipEntry.DEFLATED);
                    }
                    zos.putNextEntry(out);
                    if (data.length > 0) {
                        zos.write(data);
                    }
                    zos.closeEntry();
                }
            }
            moveReplace(tmp, jarPath);
            System.out.println("ASM-patched " + jarName + " (" + String.join(", ", replacements.keySet()) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return problems;
    }

    @FunctionalInterface
    private interface BytePatcher {
        byte[] patch(byte[] original) throws IOException;
    }

    private static int handleEntry(
        ZipFile zf,
        String jarName,
        String entryName,
        boolean apply,
        Map<String, byte[]> replacements,
        BytePatcher patcher
    ) throws IOException {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            System.err.println("MISSING_CLASS: " + jarName + " :: " + entryName);
            return 1;
        }
        byte[] orig = readEntry(zf, ze);
        try {
            byte[] updated = patcher.patch(orig);
            if (updated != null) {
                if (apply) {
                    verifyClassStructure(updated, jarName + " :: " + entryName);
                    replacements.put(entryName, updated);
                } else {
                    System.err.println("UNPATCHED_CLASS: " + jarName + " :: " + entryName);
                    return 1;
                }
            } else if (!apply) {
                verifyClassStructure(orig, jarName + " :: " + entryName);
            }
            return 0;
        } catch (RuntimeException ex) {
            System.err.println("PATCH_ERROR: " + jarName + " :: " + entryName + " -> " + ex.getMessage());
            return 1;
        }
    }

    private static void verifyClassStructure(byte[] classBytes, String label) {
        try {
            ClassReader cr = new ClassReader(classBytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    // --- 1. PlayerAnimator BipedEntityModelMixin ---

    private static byte[] patchBipedEntityModelMixin(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        boolean changed = false;

        // 1a. Remove duplicate playerAnimator$setAnimation(AnimationProcessor)V
        MethodNode dupSetter = findMethod(cn, "playerAnimator$setAnimation", SET_ANIM_DESC);
        if (dupSetter != null) {
            cn.methods.remove(dupSetter);
            changed = true;
        }

        // 1b. Remove unread @Unique playerAnimator$animation field
        FieldNode deadField = null;
        for (FieldNode fn : cn.fields) {
            if ("playerAnimator$animation".equals(fn.name)
                    && "Ldev/kosmx/playerAnim/core/impl/AnimationProcessor;".equals(fn.desc)) {
                deadField = fn;
                break;
            }
        }
        if (deadField != null) {
            cn.fields.remove(deadField);
            changed = true;
        }

        // 1c. Remove 6-insn field init in <init> if present
        MethodNode init = findMethod(cn, "<init>", "(Ljava/lang/Void;Lnet/minecraft/client/model/geom/ModelPart;)V");
        if (init == null) {
            throw new IllegalStateException("Missing BipedEntityModelMixin.<init>");
        }
        List<AbstractInsnNode> initOps = realInsns(init.instructions);
        for (int i = 0; i + 5 < initOps.size(); i++) {
            if (isVar(initOps.get(i), Opcodes.ALOAD, 0)
                    && initOps.get(i + 1) instanceof TypeInsnNode t
                    && t.getOpcode() == Opcodes.NEW
                    && "dev/kosmx/playerAnim/impl/animation/AnimationApplier".equals(t.desc)
                    && initOps.get(i + 2).getOpcode() == Opcodes.DUP
                    && initOps.get(i + 3).getOpcode() == Opcodes.ACONST_NULL
                    && initOps.get(i + 4) instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "dev/kosmx/playerAnim/impl/animation/AnimationApplier".equals(mi.owner)
                    && "<init>".equals(mi.name)
                    && "(Ldev/kosmx/playerAnim/api/layered/IAnimation;)V".equals(mi.desc)
                    && initOps.get(i + 5) instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTFIELD
                    && BIPED_OWNER.equals(fi.owner)
                    && "playerAnimator$animation".equals(fi.name)) {
                for (int k = 0; k < 6; k++) {
                    init.instructions.remove(initOps.get(i + k));
                }
                changed = true;
                break;
            }
        }
        // Ensure no remaining references to playerAnimator$animation
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && "playerAnimator$animation".equals(fi.name)) {
                    throw new IllegalStateException("Unexpected remaining field ref in " + mn.name);
                }
            }
        }

        // 1d. Rewrite invokevirtual BipedEntityModelMixin.playerAnimator$setAnimation -> invokeinterface IMutableModel
        MethodNode applyArmor = findMethod(
            cn,
            "applyArmorAnimation",
            "(Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;"
                + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (applyArmor == null) {
            throw new IllegalStateException("Missing BipedEntityModelMixin.applyArmorAnimation");
        }
        int interfaceCalls = 0;
        for (AbstractInsnNode n = applyArmor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "playerAnimator$setAnimation".equals(mi.name)
                    && SET_ANIM_DESC.equals(mi.desc)) {
                if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && BIPED_OWNER.equals(mi.owner)) {
                    mi.setOpcode(Opcodes.INVOKEINTERFACE);
                    mi.owner = IMUTABLE;
                    mi.itf = true;
                    changed = true;
                    interfaceCalls++;
                } else if (mi.getOpcode() == Opcodes.INVOKEINTERFACE && IMUTABLE.equals(mi.owner) && mi.itf) {
                    interfaceCalls++;
                }
            }
        }
        if (interfaceCalls != 2) {
            throw new IllegalStateException("Expected 2 playerAnimator$setAnimation calls, found " + interfaceCalls);
        }

        if (!changed) {
            return null;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- 2. Alex's Mobs SealAIDiveForItems.getItemStacks ---

    private static byte[] patchSealAIDiveForItems(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);

        MethodNode mn = findMethod(
            cn,
            "getItemStacks",
            "(Lcom/github/alexthe666/alexsmobs/entity/EntitySeal;)Ljava/util/List;");
        if (mn == null) {
            throw new IllegalStateException("Missing SealAIDiveForItems.getItemStacks(EntitySeal)");
        }

        List<AbstractInsnNode> ops = realInsns(mn.instructions);
        boolean hasOrigin = false;
        boolean hasGift = false;
        FieldInsnNode barterNode = null;
        for (AbstractInsnNode n : ops) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/world/level/storage/loot/parameters/LootContextParams".equals(fi.owner)
                    && "ORIGIN".equals(fi.name)) {
                hasOrigin = true;
            }
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/world/level/storage/loot/parameters/LootContextParamSets".equals(fi.owner)) {
                if ("GIFT".equals(fi.name)) {
                    hasGift = true;
                } else if ("PIGLIN_BARTER".equals(fi.name)) {
                    barterNode = fi;
                }
            }
        }

        if (hasOrigin && hasGift && barterNode == null) {
            return null;
        }
        if (barterNode == null) {
            throw new IllegalStateException("Could not locate LootContextParamSets.PIGLIN_BARTER in getItemStacks");
        }

        InsnList addOrigin = new InsnList();
        addOrigin.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            "net/minecraft/world/level/storage/loot/parameters/LootContextParams",
            "ORIGIN",
            "Lnet/minecraft/util/context/ContextKey;"));
        addOrigin.add(new VarInsnNode(Opcodes.ALOAD, 0));
        addOrigin.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "com/github/alexthe666/alexsmobs/entity/EntitySeal",
            "position",
            "()Lnet/minecraft/world/phys/Vec3;",
            false));
        addOrigin.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/storage/loot/LootParams$Builder",
            "withParameter",
            "(Lnet/minecraft/util/context/ContextKey;Ljava/lang/Object;)"
                + "Lnet/minecraft/world/level/storage/loot/LootParams$Builder;",
            false));

        if (!hasOrigin) {
            mn.instructions.insertBefore(barterNode, addOrigin);
        }
        barterNode.name = "GIFT";

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // --- Helpers ---

    private static List<AbstractInsnNode> realInsns(InsnList list) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = list.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                out.add(n);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode v && v.getOpcode() == opcode && v.var == var;
    }

    private static boolean isSignatureEntry(String name) {
        if (!name.startsWith("META-INF/")) {
            return false;
        }
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] sections = text.split("\n\n", -1);
        List<String> kept = new ArrayList<>();
        for (int i = 0; i < sections.length; i++) {
            String sec = sections[i];
            if (i == 0) {
                kept.add(sec.replaceAll("^\n+|\n+$", ""));
                continue;
            }
            String[] lines = sec.split("\n", -1);
            List<String> filtered = new ArrayList<>();
            boolean hasName = false;
            for (String ln : lines) {
                if (ln.isEmpty() || DIGEST_LINE.matcher(ln).matches()) {
                    continue;
                }
                if (ln.startsWith("Name:")) {
                    hasName = true;
                }
                filtered.add(ln);
            }
            if (hasName && filtered.size() > 1) {
                kept.add(String.join("\r\n", filtered));
            }
        }
        return (String.join("\r\n\r\n", kept) + "\r\n").getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readEntry(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze);
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[16384];
            int r;
            while ((r = is.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }

    private static void moveReplace(Path src, Path dst) throws IOException {
        try {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException ex) {
            Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    candidates: list[Path] = []
    if explicit_dir:
        candidates.append(Path(explicit_dir))
    repo_root = Path(__file__).resolve().parents[2]
    candidates.append(repo_root / "_client" / "libraries" / "org" / "ow2" / "asm")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(p) for p in base.rglob("*.jar"))
            if jars:
                return jars
    return []


def find_executable(name: str, fallbacks: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for cand in fallbacks:
        if cand.is_file():
            return str(cand)
    return name


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    asm_jars = [j for j in jars if j.name in ASM_TARGET_SET]
    if not asm_jars:
        return 0
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir pointing to libraries/org/ow2/asm.", file=sys.stderr)
        return 2

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    javac_bin = find_executable(
        "javac",
        [Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe")],
    )
    java_bin = find_executable(
        "java",
        [
            Path(local_app_data) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe",
            Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe"),
        ],
    )

    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_misc_") as tmp:
        src = Path(tmp) / "SwarmMiscPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "SwarmMiscPatcher", mode] + [str(j) for j in asm_jars]
        return subprocess.run(cmd).returncode


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for i, sec in enumerate(sections):
        if i == 0:
            kept.append(sec.strip("\n"))
            continue
        lines = [
            ln for ln in sec.splitlines()
            if ln and not re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
        ]
        if any(ln.startswith("Name:") for ln in lines) and len(lines) > 1:
            kept.append("\r\n".join(lines))
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8")


def write_zip_entry(zout: zipfile.ZipFile, info: zipfile.ZipInfo, data: bytes) -> None:
    zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
    zi.compress_type = info.compress_type
    zi.external_attr = info.external_attr
    zi.flag_bits = info.flag_bits & ~0x08
    zi.comment = info.comment
    zi.extra = info.extra
    if zi.compress_type == zipfile.ZIP_STORED:
        zi.file_size = len(data)
        zi.compress_size = len(data)
        zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
    zout.writestr(zi, data, compress_type=zi.compress_type)


def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def replace_missing_faces(obj: dict[str, Any], replacement: str = "#0") -> int:
    count = 0
    for el in obj.get("elements", []):
        if not isinstance(el, dict):
            continue
        faces = el.get("faces")
        if not isinstance(faces, dict):
            continue
        for fd in faces.values():
            if isinstance(fd, dict) and fd.get("texture") == "#missing":
                fd["texture"] = replacement
                count += 1
    return count


def count_missing_faces(obj: dict[str, Any]) -> int:
    count = 0
    for el in obj.get("elements", []):
        if not isinstance(el, dict):
            continue
        faces = el.get("faces")
        if not isinstance(faces, dict):
            continue
        for fd in faces.values():
            if isinstance(fd, dict) and fd.get("texture") == "#missing":
                count += 1
    return count


def patch_resources(jars: list[Path]) -> int:
    modified = 0
    for jp in jars:
        fname = jp.name
        if fname not in (AM_JAR, AC_JAR, MCJTY_JAR, NTGL_JAR):
            continue

        replacements: dict[str, bytes] = {}
        additions: dict[str, tuple[zipfile.ZipInfo, bytes]] = {}
        has_sigs = False
        notes: list[str] = []

        with zipfile.ZipFile(jp, "r") as zin:
            names = set(zin.namelist())
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    has_sigs = True

            if fname == AM_JAR:
                if AM_SEAL_LOOT in names:
                    obj = json.loads(zin.read(AM_SEAL_LOOT).decode("utf-8-sig"))
                    if obj.get("type") != "minecraft:gift":
                        obj["type"] = "minecraft:gift"
                        replacements[AM_SEAL_LOOT] = dump_json(obj)
                        notes.append("seal_reward.json->gift")
                am_models_changed = 0
                for mpath, req_tex in AM_PARTICLE_FIXES.items():
                    if mpath not in names:
                        continue
                    obj = json.loads(zin.read(mpath).decode("utf-8-sig"))
                    tex = obj.get("textures")
                    if not isinstance(tex, dict):
                        tex = {}
                        obj["textures"] = tex
                    changed = False
                    for k, v in req_tex.items():
                        if k not in tex:
                            tex[k] = v
                            changed = True
                    if changed:
                        replacements[mpath] = dump_json(obj)
                        am_models_changed += 1
                if am_models_changed:
                    notes.append(f"{am_models_changed} item model(s)")

            elif fname == AC_JAR:
                total_faces = 0
                for mpath in AC_MISSING_FACE_MODELS:
                    if mpath not in names:
                        continue
                    obj = json.loads(zin.read(mpath).decode("utf-8-sig"))
                    n = replace_missing_faces(obj, "#0")
                    if n > 0:
                        replacements[mpath] = dump_json(obj)
                        total_faces += n
                if total_faces:
                    notes.append(f"{len(replacements)} block model(s), {total_faces} #missing face(s)")

            elif fname == MCJTY_JAR:
                if MCJTY_TANK in names:
                    obj = json.loads(zin.read(MCJTY_TANK).decode("utf-8-sig"))
                    tex = obj.get("textures")
                    if not isinstance(tex, dict):
                        tex = {}
                        obj["textures"] = tex
                    if "particle" not in tex:
                        tex["particle"] = MCJTY_TANK_PARTICLE
                        replacements[MCJTY_TANK] = dump_json(obj)
                        notes.append("tank.json particle")
                if MCJTY_SCM in names:
                    obj = json.loads(zin.read(MCJTY_SCM).decode("utf-8-sig"))
                    tex = obj.get("textures")
                    if isinstance(tex, dict) and tex.get("layer0") == MCJTY_SCM_OLD:
                        tex["layer0"] = MCJTY_SCM_NEW
                        replacements[MCJTY_SCM] = dump_json(obj)
                        notes.append("storage_control_module.json layer0")

            elif fname == NTGL_JAR:
                if NTGL_MINI_NUKE_SRC in names:
                    src_info = zin.getinfo(NTGL_MINI_NUKE_SRC)
                    src_bytes = zin.read(NTGL_MINI_NUKE_SRC)
                    if NTGL_MINI_NUKE_DST not in names or zin.read(NTGL_MINI_NUKE_DST) != src_bytes:
                        if NTGL_MINI_NUKE_DST in names:
                            replacements[NTGL_MINI_NUKE_DST] = src_bytes
                        else:
                            new_info = zipfile.ZipInfo(NTGL_MINI_NUKE_DST, date_time=src_info.date_time)
                            new_info.compress_type = src_info.compress_type
                            new_info.external_attr = src_info.external_attr
                            additions[NTGL_MINI_NUKE_DST] = (new_info, src_bytes)
                        notes.append("copied mini_nuke.png to textures/item/")
                if NTGL_MINI_NUKE_MODEL in names:
                    obj = json.loads(zin.read(NTGL_MINI_NUKE_MODEL).decode("utf-8-sig"))
                    tex = obj.get("textures")
                    if isinstance(tex, dict):
                        changed = False
                        for k in ("0", "particle"):
                            if tex.get(k) in NTGL_MINI_NUKE_OLDS:
                                tex[k] = NTGL_MINI_NUKE_NEW
                                changed = True
                        if changed:
                            replacements[NTGL_MINI_NUKE_MODEL] = dump_json(obj)
                            notes.append("mini_nuke.json -> ntgl:item/mini_nuke")
                if NTGL_SILENCER_MODEL in names:
                    obj = json.loads(zin.read(NTGL_SILENCER_MODEL).decode("utf-8-sig"))
                    tex = obj.get("textures")
                    if isinstance(tex, dict):
                        changed = False
                        for k in ("1", "particle"):
                            if tex.get(k) == NTGL_SILENCER_OLD:
                                tex[k] = NTGL_SILENCER_NEW
                                changed = True
                        if changed:
                            replacements[NTGL_SILENCER_MODEL] = dump_json(obj)
                            notes.append("silencer.json -> minecraft:block/gray_concrete")

        if not replacements and not additions and not has_sigs:
            continue

        tmp = jp.with_name(jp.name + ".swarmmiscres.tmp")
        try:
            with zipfile.ZipFile(jp, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if is_signature_entry(name):
                        continue
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    if has_sigs and name == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                    write_zip_entry(zout, info, data)
                for add_info, add_data in additions.values():
                    write_zip_entry(zout, add_info, add_data)
            os.replace(tmp, jp)
            modified += 1
            print(f"Resource-patched {fname} ({', '.join(notes)})")
        finally:
            tmp.unlink(missing_ok=True)
    return modified


def check_resources(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        fname = jp.name
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {fname} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            infos = zf.infolist()
            names = {i.filename for i in infos}
            for info in infos:
                if is_signature_entry(info.filename):
                    print(f"SIGNATURE_PRESENT: {fname} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    nested_bytes = zf.read(info.filename)
                    try:
                        with zipfile.ZipFile(io.BytesIO(nested_bytes), "r") as nzf:
                            nbad = nzf.testzip()
                            if nbad is not None:
                                print(f"CORRUPT_NESTED_JAR: {fname} :: {info.filename} :: {nbad}", file=sys.stderr)
                                issues += 1
                    except zipfile.BadZipFile as exc:
                        print(f"BAD_NESTED_JAR: {fname} :: {info.filename} -> {exc}", file=sys.stderr)
                        issues += 1

            if fname == AM_JAR:
                if AM_SEAL_LOOT not in names:
                    print(f"MISSING_ENTRY: {fname} :: {AM_SEAL_LOOT}", file=sys.stderr)
                    issues += 1
                else:
                    obj = json.loads(zf.read(AM_SEAL_LOOT).decode("utf-8-sig"))
                    if obj.get("type") != "minecraft:gift":
                        print(f"UNPATCHED_LOOT: {fname} :: {AM_SEAL_LOOT} type={obj.get('type')}", file=sys.stderr)
                        issues += 1
                for mpath, req_tex in AM_PARTICLE_FIXES.items():
                    if mpath not in names:
                        print(f"MISSING_ENTRY: {fname} :: {mpath}", file=sys.stderr)
                        issues += 1
                        continue
                    obj = json.loads(zf.read(mpath).decode("utf-8-sig"))
                    tex = obj.get("textures")
                    if not isinstance(tex, dict) or any(k not in tex for k in req_tex):
                        print(f"UNPATCHED_MODEL: {fname} :: {mpath} textures={tex}", file=sys.stderr)
                        issues += 1

            elif fname == AC_JAR:
                for mpath in AC_MISSING_FACE_MODELS:
                    if mpath not in names:
                        print(f"MISSING_ENTRY: {fname} :: {mpath}", file=sys.stderr)
                        issues += 1
                        continue
                    obj = json.loads(zf.read(mpath).decode("utf-8-sig"))
                    rem = count_missing_faces(obj)
                    if rem > 0:
                        print(f"UNPATCHED_MODEL: {fname} :: {mpath} ({rem} #missing face(s))", file=sys.stderr)
                        issues += 1

            elif fname == MCJTY_JAR:
                if MCJTY_TANK in names:
                    obj = json.loads(zf.read(MCJTY_TANK).decode("utf-8-sig"))
                    tex = obj.get("textures")
                    if not isinstance(tex, dict) or "particle" not in tex:
                        print(f"UNPATCHED_MODEL: {fname} :: {MCJTY_TANK} (missing particle)", file=sys.stderr)
                        issues += 1
                else:
                    print(f"MISSING_ENTRY: {fname} :: {MCJTY_TANK}", file=sys.stderr)
                    issues += 1
                if MCJTY_SCM in names:
                    obj = json.loads(zf.read(MCJTY_SCM).decode("utf-8-sig"))
                    layer0 = (obj.get("textures") or {}).get("layer0")
                    if layer0 == MCJTY_SCM_OLD:
                        print(f"UNPATCHED_MODEL: {fname} :: {MCJTY_SCM} layer0={layer0}", file=sys.stderr)
                        issues += 1
                else:
                    print(f"MISSING_ENTRY: {fname} :: {MCJTY_SCM}", file=sys.stderr)
                    issues += 1

            elif fname == NTGL_JAR:
                if NTGL_MINI_NUKE_SRC not in names or NTGL_MINI_NUKE_DST not in names:
                    print(f"MISSING_ENTRY: {fname} :: {NTGL_MINI_NUKE_DST}", file=sys.stderr)
                    issues += 1
                elif zf.read(NTGL_MINI_NUKE_SRC) != zf.read(NTGL_MINI_NUKE_DST):
                    print(f"MISMATCH_TEXTURE: {fname} :: {NTGL_MINI_NUKE_DST}", file=sys.stderr)
                    issues += 1
                if NTGL_MINI_NUKE_MODEL in names:
                    obj = json.loads(zf.read(NTGL_MINI_NUKE_MODEL).decode("utf-8-sig"))
                    tex = obj.get("textures") or {}
                    if tex.get("0") != NTGL_MINI_NUKE_NEW or tex.get("particle") != NTGL_MINI_NUKE_NEW:
                        print(f"UNPATCHED_MODEL: {fname} :: {NTGL_MINI_NUKE_MODEL} textures={tex}", file=sys.stderr)
                        issues += 1
                else:
                    print(f"MISSING_ENTRY: {fname} :: {NTGL_MINI_NUKE_MODEL}", file=sys.stderr)
                    issues += 1
                if NTGL_SILENCER_MODEL in names:
                    obj = json.loads(zf.read(NTGL_SILENCER_MODEL).decode("utf-8-sig"))
                    tex = obj.get("textures") or {}
                    if tex.get("1") == NTGL_SILENCER_OLD or tex.get("particle") == NTGL_SILENCER_OLD:
                        print(f"UNPATCHED_MODEL: {fname} :: {NTGL_SILENCER_MODEL} textures={tex}", file=sys.stderr)
                        issues += 1
                else:
                    print(f"MISSING_ENTRY: {fname} :: {NTGL_SILENCER_MODEL}", file=sys.stderr)
                    issues += 1
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Slice A follow-up (MC 26.4) misc patcher & verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    if args.apply:
        jars = collect_target_jars(args.apply)
        if not jars:
            print("No target .jar files found.", file=sys.stderr)
            return 1
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        patch_resources(jars)
        print(f"Swarm misc --apply completed on {len(jars)} jar(s).")
        return 0

    jars = collect_target_jars(args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1
    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_res = check_resources(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_res
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
