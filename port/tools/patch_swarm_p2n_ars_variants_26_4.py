#!/usr/bin/env python3
"""Swarm Phase 2n (Goal Wave G2F) Ars Nouveau dyed mob variant patcher for MC 26.4.

Target: MC 26.4 / NeoForge 26.4.0.32-beta (ars_nouveau-26.4-5.14.0.jar).
Deterministic, idempotent --apply / --check patcher using Python stdlib plus
OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter(COMPUTE_MAXS) + explicit
FrameNode + CheckClassAdapter(..., true)) to mirror StarbuncleModel's GeckoLib
DataTicket + addAdditionalStateData + getTextureResource pattern in:
  - DrygmyModel       (an_drygmy_texture;       cyan, orange; default drygmy_brown.png)
  - WixieModel        (an_wixie_texture;        black, green, red, white; default wixie_blue.png)
  - WhirlisprigModel  (an_whirlisprig_texture;  autumn, spring, winter; default whirlisprig_summer.png)

All 12 variant PNGs are already shipped in ars_nouveau-26.4-5.14.0.jar. Both wild
entities (EntityDrygmy, EntityWixie, Whirlisprig) and FamiliarEntity subclasses
are handled via getColor(), lowercased with Locale.ROOT, looked up in a cached
Map.of(...) of whitelisted textures (zero per-frame Identifier allocation, zero
invokedynamic concat), and safely defaulted on null, empty, or unknown colors.
WixieModel's existing HIDE_HAT addAdditionalStateData logic is preserved intact.
Default texture UTF-8 constants stay compatible with patch_swarm_run15_mobs_26_4.py.

Archives are written with ZIP_DEFLATED level 6 preserving existing ZIP_STORED
entries (including all 3 nested Jar-in-Jar archives), verified with testzip()
and full entry (file_size, CRC32, compress_type) checks plus nested-jar
testzip() before retry atomic replacement.

Usage:
  python -B port/tools/patch_swarm_p2n_ars_variants_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python -B port/tools/patch_swarm_p2n_ars_variants_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

ARS_JAR = "ars_nouveau-26.4-5.14.0.jar"
TARGET_JARS = (ARS_JAR,)

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

MODEL_CLASSES = (
    "com/hollingsworth/arsnouveau/client/renderer/entity/DrygmyModel.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/WixieModel.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/WhirlisprigModel.class",
)

REQUIRED_TEXTURES = (
    "assets/ars_nouveau/textures/entity/drygmy_brown.png",
    "assets/ars_nouveau/textures/entity/drygmy_cyan.png",
    "assets/ars_nouveau/textures/entity/drygmy_orange.png",
    "assets/ars_nouveau/textures/entity/wixie_black.png",
    "assets/ars_nouveau/textures/entity/wixie_blue.png",
    "assets/ars_nouveau/textures/entity/wixie_green.png",
    "assets/ars_nouveau/textures/entity/wixie_red.png",
    "assets/ars_nouveau/textures/entity/wixie_white.png",
    "assets/ars_nouveau/textures/entity/whirlisprig_autumn.png",
    "assets/ars_nouveau/textures/entity/whirlisprig_spring.png",
    "assets/ars_nouveau/textures/entity/whirlisprig_summer.png",
    "assets/ars_nouveau/textures/entity/whirlisprig_winter.png",
)

JAVA_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

/**
 * Wires GeckoLib DataTicket + addAdditionalStateData + getTextureResource dyed
 * variant lookup into Ars Nouveau DrygmyModel, WixieModel, and WhirlisprigModel.
 * Prints space-separated status integers: 1 = patched, 0 = already patched.
 */
public final class SwarmP2nArsVariants {
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String IDENTIFIER_DESC = "L" + IDENTIFIER + ";";
    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String GEO_ANIMATABLE = "com/geckolib/animatable/GeoAnimatable";
    private static final String GEO_RENDER_STATE = "com/geckolib/renderer/base/GeoRenderState";
    private static final String DATA_TICKET = "com/geckolib/constant/dataticket/DataTicket";
    private static final String DATA_TICKET_DESC = "L" + DATA_TICKET + ";";
    private static final String DATA_TICKETS = "com/geckolib/constant/DataTickets";
    private static final String ARS_NOUVEAU = "com/hollingsworth/arsnouveau/ArsNouveau";
    private static final String FAMILIAR_ENTITY =
            "com/hollingsworth/arsnouveau/common/entity/familiar/FamiliarEntity";
    private static final String LOCALE = "java/util/Locale";
    private static final String STRING = "java/lang/String";
    private static final String MAP = "java/util/Map";
    private static final String MAP_DESC = "Ljava/util/Map;";

    private static final String PREFIX_DESC = "(Ljava/lang/String;)" + IDENTIFIER_DESC;
    private static final String CREATE_TICKET_DESC =
            "(Ljava/lang/String;Ljava/lang/Class;)" + DATA_TICKET_DESC;
    private static final String ADD_DATA_DESC =
            "(" + DATA_TICKET_DESC + "Ljava/lang/Object;)V";
    private static final String GET_DATA_DESC =
            "(" + DATA_TICKET_DESC + ")Ljava/lang/Object;";
    private static final String ADD_STATE_TYPED_DESC =
            "(L" + LIVING_ENTITY + ";Ljava/lang/Object;L" + GEO_RENDER_STATE + ";)V";
    private static final String ADD_STATE_TYPED_SIG =
            "(TT;Ljava/lang/Object;L" + GEO_RENDER_STATE + ";)V";
    private static final String ADD_STATE_BRIDGE_DESC =
            "(L" + GEO_ANIMATABLE + ";Ljava/lang/Object;L" + GEO_RENDER_STATE + ";)V";
    private static final String GET_TEX_DESC =
            "(L" + GEO_RENDER_STATE + ";)" + IDENTIFIER_DESC;
    private static final String STORE_TEX_NAME = "oalgo$storeTexture";
    private static final String STORE_TEX_DESC =
            "(L" + LIVING_ENTITY + ";L" + GEO_RENDER_STATE + ";)V";

    private static final String TICKET_FIELD = "oalgo$TEXTURE";
    private static final String VARIANTS_FIELD = "oalgo$VARIANTS";
    private static final String DEFAULT_SYNTH_FIELD = "oalgo$DEFAULT";

    private static final class Spec {
        final String owner;
        final String entityClass;
        final String ticketId;
        final String defaultField;
        final boolean createDefaultField;
        final String legacyDefaultPath;
        final String defaultPath;
        final String[][] variants; // [colorKey, texturePath] (non-default only)

        Spec(
                String owner,
                String entityClass,
                String ticketId,
                String defaultField,
                boolean createDefaultField,
                String legacyDefaultPath,
                String defaultPath,
                String[][] variants) {
            this.owner = owner;
            this.entityClass = entityClass;
            this.ticketId = ticketId;
            this.defaultField = defaultField;
            this.createDefaultField = createDefaultField;
            this.legacyDefaultPath = legacyDefaultPath;
            this.defaultPath = defaultPath;
            this.variants = variants;
        }
    }

    private static final List<Spec> SPECS = List.of(
            new Spec(
                    "com/hollingsworth/arsnouveau/client/renderer/entity/DrygmyModel",
                    "com/hollingsworth/arsnouveau/common/entity/EntityDrygmy",
                    "an_drygmy_texture",
                    "WILD_TEXTURE",
                    false,
                    "textures/entity/drygmy.png",
                    "textures/entity/drygmy_brown.png",
                    new String[][] {
                        {"cyan", "textures/entity/drygmy_cyan.png"},
                        {"orange", "textures/entity/drygmy_orange.png"},
                    }),
            new Spec(
                    "com/hollingsworth/arsnouveau/client/renderer/entity/WixieModel",
                    "com/hollingsworth/arsnouveau/common/entity/EntityWixie",
                    "an_wixie_texture",
                    "WILD_TEXTURE",
                    false,
                    "textures/entity/wixie.png",
                    "textures/entity/wixie_blue.png",
                    new String[][] {
                        {"black", "textures/entity/wixie_black.png"},
                        {"green", "textures/entity/wixie_green.png"},
                        {"red", "textures/entity/wixie_red.png"},
                        {"white", "textures/entity/wixie_white.png"},
                    }),
            new Spec(
                    "com/hollingsworth/arsnouveau/client/renderer/entity/WhirlisprigModel",
                    "com/hollingsworth/arsnouveau/common/entity/Whirlisprig",
                    "an_whirlisprig_texture",
                    DEFAULT_SYNTH_FIELD,
                    true,
                    "textures/entity/whirlisprig.png",
                    "textures/entity/whirlisprig_summer.png",
                    new String[][] {
                        {"autumn", "textures/entity/whirlisprig_autumn.png"},
                        {"spring", "textures/entity/whirlisprig_spring.png"},
                        {"winter", "textures/entity/whirlisprig_winter.png"},
                    }));

    private static Spec findSpec(String owner) {
        for (Spec s : SPECS) {
            if (s.owner.equals(owner)) {
                return s;
            }
        }
        throw new IllegalStateException("Unexpected model class: " + owner);
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static String mapOfDesc(int pairs) {
        if (pairs < 1 || pairs > 10) {
            throw new IllegalArgumentException("Unsupported Map.of pair count: " + pairs);
        }
        StringBuilder sb = new StringBuilder("(");
        for (int i = 0; i < pairs * 2; i++) {
            sb.append("Ljava/lang/Object;");
        }
        sb.append(")").append(MAP_DESC);
        return sb.toString();
    }

    private static InsnList buildClinitInit(Spec spec) {
        InsnList insns = new InsnList();
        if (spec.createDefaultField) {
            insns.add(new LdcInsnNode(spec.defaultPath));
            insns.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, ARS_NOUVEAU, "prefix", PREFIX_DESC, false));
            insns.add(new FieldInsnNode(
                    Opcodes.PUTSTATIC, spec.owner, spec.defaultField, IDENTIFIER_DESC));
        }
        insns.add(new LdcInsnNode(spec.ticketId));
        insns.add(new LdcInsnNode(Type.getObjectType(IDENTIFIER)));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, DATA_TICKETS, "create", CREATE_TICKET_DESC, false));
        insns.add(new FieldInsnNode(
                Opcodes.PUTSTATIC, spec.owner, TICKET_FIELD, DATA_TICKET_DESC));

        for (String[] pair : spec.variants) {
            insns.add(new LdcInsnNode(pair[0]));
            insns.add(new LdcInsnNode(pair[1]));
            insns.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, ARS_NOUVEAU, "prefix", PREFIX_DESC, false));
        }
        insns.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, MAP, "of", mapOfDesc(spec.variants.length), true));
        insns.add(new FieldInsnNode(
                Opcodes.PUTSTATIC, spec.owner, VARIANTS_FIELD, MAP_DESC));
        return insns;
    }

    private static MethodNode buildStoreTextureMethod(Spec spec) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                STORE_TEX_NAME,
                STORE_TEX_DESC,
                null,
                null);
        InsnList il = mn.instructions;
        LabelNode lNonNullState = new LabelNode();
        LabelNode lCheckFam = new LabelNode();
        LabelNode lNoColor = new LabelNode();
        LabelNode lGotColor = new LabelNode();
        LabelNode lUseDefault = new LabelNode();
        LabelNode lStore = new LabelNode();

        Object[] baseLocals = new Object[] {LIVING_ENTITY, GEO_RENDER_STATE};
        Object[] withColorLocals = new Object[] {LIVING_ENTITY, GEO_RENDER_STATE, STRING};
        Object[] emptyStack = new Object[] {};

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNullState));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNonNullState);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, emptyStack));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, spec.entityClass));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckFam));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, spec.entityClass));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, spec.entityClass, "getColor", "()Ljava/lang/String;", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lGotColor));

        il.add(lCheckFam);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, emptyStack));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, FAMILIAR_ENTITY));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNoColor));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, FAMILIAR_ENTITY));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, FAMILIAR_ENTITY, "getColor", "()Ljava/lang/String;", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lGotColor));

        il.add(lNoColor);
        il.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, emptyStack));
        il.add(new InsnNode(Opcodes.ACONST_NULL));

        il.add(lGotColor);
        il.add(new FrameNode(
                Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[] {STRING}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lUseDefault));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, spec.owner, VARIANTS_FIELD, MAP_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LOCALE, "ROOT", "Ljava/util/Locale;"));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                STRING,
                "toLowerCase",
                "(Ljava/util/Locale;)Ljava/lang/String;",
                false));
        il.add(new FieldInsnNode(
                Opcodes.GETSTATIC, spec.owner, spec.defaultField, IDENTIFIER_DESC));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                MAP,
                "getOrDefault",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        il.add(new JumpInsnNode(Opcodes.GOTO, lStore));

        il.add(lUseDefault);
        il.add(new FrameNode(
                Opcodes.F_FULL, withColorLocals.length, withColorLocals, 0, emptyStack));
        il.add(new FieldInsnNode(
                Opcodes.GETSTATIC, spec.owner, spec.defaultField, IDENTIFIER_DESC));

        il.add(lStore);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                withColorLocals.length,
                withColorLocals,
                1,
                new Object[] {IDENTIFIER}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, spec.owner, TICKET_FIELD, DATA_TICKET_DESC));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, GEO_RENDER_STATE, "addGeckolibData", ADD_DATA_DESC, true));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static MethodNode buildGetTextureResource(Spec spec) {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC, "getTextureResource", GET_TEX_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lDefault = new LabelNode();
        Object[] locals = new Object[] {spec.owner, GEO_RENDER_STATE};

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, spec.owner, TICKET_FIELD, DATA_TICKET_DESC));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, GEO_RENDER_STATE, "getGeckolibData", GET_DATA_DESC, true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lDefault);
        il.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[] {}));
        il.add(new FieldInsnNode(
                Opcodes.GETSTATIC, spec.owner, spec.defaultField, IDENTIFIER_DESC));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static int patchModel(ClassNode cn) {
        Spec spec = findSpec(cn.name);
        boolean hasTicket = hasField(cn, TICKET_FIELD);
        boolean hasVariants = hasField(cn, VARIANTS_FIELD);
        boolean hasStore = findMethod(cn, STORE_TEX_NAME, STORE_TEX_DESC) != null;
        if (hasTicket && hasVariants && hasStore) {
            return 0;
        }
        if (hasTicket || hasVariants || hasStore) {
            throw new IllegalStateException("Partially patched model class: " + cn.name);
        }

        if (!spec.createDefaultField && !hasField(cn, spec.defaultField)) {
            throw new IllegalStateException(
                    "Missing expected field " + spec.defaultField + " in " + cn.name);
        }

        // Verify expected getTextureResource exists before rewriting.
        int getTexIdx = -1;
        for (int i = 0; i < cn.methods.size(); i++) {
            MethodNode mn = cn.methods.get(i);
            if ("getTextureResource".equals(mn.name) && GET_TEX_DESC.equals(mn.desc)) {
                getTexIdx = i;
                break;
            }
        }
        if (getTexIdx < 0) {
            throw new IllegalStateException("Missing getTextureResource in " + cn.name);
        }

        // Normalize legacy default path if run before patch_swarm_run15_mobs_26_4.py.
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn = mn.instructions.getFirst();
                    insn != null;
                    insn = insn.getNext()) {
                if (insn instanceof LdcInsnNode ldc && spec.legacyDefaultPath.equals(ldc.cst)) {
                    ldc.cst = spec.defaultPath;
                }
            }
        }

        int synthFlags =
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
        if (spec.createDefaultField) {
            cn.fields.add(new FieldNode(
                    synthFlags, spec.defaultField, IDENTIFIER_DESC, null, null));
        }
        cn.fields.add(new FieldNode(
                synthFlags,
                TICKET_FIELD,
                DATA_TICKET_DESC,
                "L" + DATA_TICKET + "<" + IDENTIFIER_DESC + ">;",
                null));
        cn.fields.add(new FieldNode(
                synthFlags,
                VARIANTS_FIELD,
                MAP_DESC,
                "Ljava/util/Map<Ljava/lang/String;" + IDENTIFIER_DESC + ">;",
                null));

        // Update or create <clinit>.
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(buildClinitInit(spec));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            int returns = 0;
            AbstractInsnNode cur = clinit.instructions.getFirst();
            while (cur != null) {
                AbstractInsnNode next = cur.getNext();
                if (cur.getOpcode() == Opcodes.RETURN) {
                    clinit.instructions.insertBefore(cur, buildClinitInit(spec));
                    returns++;
                }
                cur = next;
            }
            if (returns == 0) {
                throw new IllegalStateException("No RETURN found in <clinit> of " + cn.name);
            }
        }

        // Replace getTextureResource.
        cn.methods.set(getTexIdx, buildGetTextureResource(spec));

        // Wire addAdditionalStateData (preserving existing logic such as WixieModel.HIDE_HAT).
        MethodNode addTyped = findMethod(cn, "addAdditionalStateData", ADD_STATE_TYPED_DESC);
        MethodNode addBridge = findMethod(cn, "addAdditionalStateData", ADD_STATE_BRIDGE_DESC);
        if (addTyped != null) {
            int returns = 0;
            AbstractInsnNode cur = addTyped.instructions.getFirst();
            while (cur != null) {
                AbstractInsnNode next = cur.getNext();
                if (cur.getOpcode() == Opcodes.RETURN) {
                    InsnList call = new InsnList();
                    call.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    call.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    call.add(new MethodInsnNode(
                            Opcodes.INVOKESTATIC, spec.owner, STORE_TEX_NAME, STORE_TEX_DESC, false));
                    addTyped.instructions.insertBefore(cur, call);
                    returns++;
                }
                cur = next;
            }
            if (returns == 0) {
                throw new IllegalStateException(
                        "No RETURN found in addAdditionalStateData of " + cn.name);
            }
            if (addBridge == null) {
                throw new IllegalStateException(
                        "Missing bridge addAdditionalStateData in " + cn.name);
            }
        } else {
            if (addBridge != null) {
                throw new IllegalStateException(
                        "Unexpected bridge addAdditionalStateData without typed overload in "
                                + cn.name);
            }
            MethodNode typed = new MethodNode(
                    Opcodes.ACC_PUBLIC,
                    "addAdditionalStateData",
                    ADD_STATE_TYPED_DESC,
                    ADD_STATE_TYPED_SIG,
                    null);
            typed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            typed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            typed.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, spec.owner, STORE_TEX_NAME, STORE_TEX_DESC, false));
            typed.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(typed);

            MethodNode bridge = new MethodNode(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_BRIDGE | Opcodes.ACC_SYNTHETIC,
                    "addAdditionalStateData",
                    ADD_STATE_BRIDGE_DESC,
                    null,
                    null);
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            bridge.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, LIVING_ENTITY));
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            bridge.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            bridge.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL,
                    spec.owner,
                    "addAdditionalStateData",
                    ADD_STATE_TYPED_DESC,
                    false));
            bridge.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(bridge);
        }

        cn.methods.add(buildStoreTextureMethod(spec));
        return 1;
    }

    public static void main(String[] args) throws Exception {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < args.length; i++) {
            Path p = Path.of(args[i]);
            byte[] raw = Files.readAllBytes(p);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            int changed = patchModel(cn);
            if (changed > 0) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(new CheckClassAdapter(cw, true));
                Files.write(p, cw.toByteArray());
            }
            if (i > 0) {
                out.append(' ');
            }
            out.append(changed);
        }
        System.out.println(out);
    }
}
"""


class PatchError(Exception):
    pass


def find_asm_jars(explicit_dir: str | None) -> list[Path]:
    if explicit_dir:
        roots = [Path(explicit_dir)]
    else:
        local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        roots = [local / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"]
    for root in roots:
        if root.is_dir():
            jars = sorted(
                p for p in root.rglob("*.jar") if "-sources" not in p.name and "-javadoc" not in p.name
            )
            if jars:
                return jars
    raise PatchError("No OW2 ASM jars found; pass --asm-dir pointing to libraries/org/ow2/asm")


def find_jdk_java() -> str:
    exe = "java.exe" if os.name == "nt" else "java"
    javac = "javac.exe" if os.name == "nt" else "javac"
    homes: list[Path] = []
    if os.environ.get("JAVA_HOME"):
        homes.append(Path(os.environ["JAVA_HOME"]))
    for var in ("ProgramFiles", "ProgramW6432"):
        val = os.environ.get(var)
        if val:
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[5-9]*"), reverse=True))
            homes.extend(sorted((Path(val) / "Eclipse Adoptium").glob("jdk-2[1-4]*"), reverse=True))
    for home in homes:
        if (home / "bin" / exe).is_file() and (home / "bin" / javac).is_file():
            return str(home / "bin" / exe)
    found = shutil.which("java")
    if not found:
        raise PatchError("No JDK found; set JAVA_HOME to a JDK 21+ installation")
    return found


def run_ars_asm(class_blobs: list[bytes], asm_dir: str | None) -> list[tuple[int, bytes]]:
    asm_jars = find_asm_jars(asm_dir)
    with tempfile.TemporaryDirectory(prefix="swarm_p2n_ars_") as td:
        tmp = Path(td)
        (tmp / "SwarmP2nArsVariants.java").write_text(JAVA_SOURCE, encoding="utf-8", newline="\n")
        cli: list[str] = []
        for idx, blob in enumerate(class_blobs):
            p = tmp / f"{idx}.class"
            p.write_bytes(blob)
            cli.append(p.name)
        cp = os.pathsep.join(str(p.resolve()) for p in asm_jars)
        res = subprocess.run(
            [find_jdk_java(), "-cp", cp, "SwarmP2nArsVariants.java", *cli],
            capture_output=True,
            cwd=tmp,
        )
        if res.returncode != 0:
            raise PatchError(
                "ASM helper failed:\n"
                + res.stdout.decode("utf-8", "replace")
                + res.stderr.decode("utf-8", "replace")
            )
        tokens = res.stdout.decode("utf-8", "replace").split()
        if len(tokens) != len(class_blobs):
            raise PatchError(
                f"ASM helper returned {len(tokens)} statuses for {len(class_blobs)} classes"
            )
        return [(int(tok), (tmp / f"{idx}.class").read_bytes()) for idx, tok in enumerate(tokens)]


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except OSError as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path} after {retries} attempts: {last_exc}")


def plan_jar(jar_path: Path, asm_dir: str | None) -> tuple[dict[str, bytes], list[str]]:
    name = jar_path.name
    replacements: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        if len(names) != len(set(names)):
            raise PatchError(f"Duplicate ZIP entries already present in {name}")
        for entry in names:
            if SIG_RE.match(entry):
                raise PatchError(f"Refusing to modify signed JAR {name} ({entry})")
        name_set = set(names)

        missing_tex = [t for t in REQUIRED_TEXTURES if t not in name_set]
        if missing_tex:
            raise PatchError(f"Missing required variant texture(s) in {name}: {missing_tex}")

        blobs: list[bytes] = []
        for cls in MODEL_CLASSES:
            if cls not in name_set:
                raise PatchError(f"Missing {cls} in {name}")
            blobs.append(zf.read(cls))

        results = run_ars_asm(blobs, asm_dir)
        for cls, (changed, out_bytes) in zip(MODEL_CLASSES, results):
            if changed:
                replacements[cls] = out_bytes
                notes.append(f"wire DataTicket dyed variants in {cls.rsplit('/', 1)[-1]}")

    return replacements, notes


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    expected_meta: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []
    with tempfile.NamedTemporaryFile(
        dir=jar_path.parent, prefix=f".{jar_path.name}.", suffix=".tmp", delete=False
    ) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                ename = info.filename
                if ename in seen:
                    raise PatchError(f"Duplicate entry {ename} in {jar_path.name}")
                seen.add(ename)
                data = replacements.get(ename, zin.read(ename))
                zi = zipfile.ZipInfo(
                    ename, date_time=ENTRY_TIME if ename in replacements else info.date_time
                )
                zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                if ename not in replacements:
                    zi.extra = info.extra
                if zi.compress_type == zipfile.ZIP_DEFLATED:
                    zout.writestr(
                        zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
                    )
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                expected_meta[ename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                if ename.endswith(".jar") and not info.is_dir():
                    nested_jars.append(ename)

        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt entry {bad} after writing {jar_path.name}")
            infos = zchk.infolist()
            if len(infos) != len(expected_meta):
                raise PatchError(
                    f"Entry count mismatch in {jar_path.name}: {len(infos)} vs {len(expected_meta)}"
                )
            for info in infos:
                exp = expected_meta.get(info.filename)
                if exp is None or (info.file_size, info.CRC, info.compress_type) != exp:
                    raise PatchError(f"Metadata mismatch on {jar_path.name}!{info.filename}")
            for nj in nested_jars:
                with zipfile.ZipFile(io.BytesIO(zchk.read(nj)), "r") as nz:
                    nbad = nz.testzip()
                    if nbad is not None:
                        raise PatchError(f"Corrupt nested jar entry {nj}!{nbad} in {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def resolve_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file():
            if p.name in TARGET_JARS:
                found[p.name] = p
        else:
            raise PatchError(f"Path not found: {p}")
    return [found[name] for name in TARGET_JARS if name in found]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2n Ars Nouveau dyed mob variant patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s).")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    try:
        apply_mode = args.apply is not None
        targets = resolve_targets(args.apply if apply_mode else args.check)
        if not targets:
            raise PatchError(f"No matching target jar found (expected {ARS_JAR})")
        pending = 0
        for jar in targets:
            replacements, notes = plan_jar(jar, args.asm_dir)
            if not replacements:
                print(f"OK   {jar.name}")
                continue
            if apply_mode:
                rewrite_jar(jar, replacements)
                print(f"FIX  {jar.name}: {'; '.join(notes)}")
            else:
                pending += 1
                print(f"NEED {jar.name}: {'; '.join(notes)}")
        return 1 if (not apply_mode and pending > 0) else 0
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
