#!/usr/bin/env python3
"""Swarm Slice D follow-up (#19) patcher & verifier for MC 26.4 / NeoForge 26.4.0.32-beta.

Deterministic, idempotent, Python 3.12-compatible --apply / --check script covering
7 jars:

Bytecode fixes (OW2 ASM 9.x, COMPUTE_MAXS, explicit FrameNodes, CheckClassAdapter):
  1. catnip-neoforge-1.0.99999+mc26.4.jar:
     - NeoForgeCatnipConfigRegistry.lambda$wrapValidator$1: accept any Number when
       expected class is Float.class (converting via floatValue() before running the
       Catnip Validator), fixing NightConfig parsing TOML decimals as Double
       ("catnip-client.toml is not correct. Correcting", plus all Catnip Float configs).
     - NeoForgeCatnipConfigRegistry.lambda$define$2: coerce loaded Number -> Float
       when ConfigValue.defaultValue is Float so callers always receive Float.
  2. malum-26.4-1.8.2.jar:
     - ClientConfig.lambda$static$5: define("scarfOpacity", Double.valueOf(0.4d))
       instead of Float.valueOf(0.4f) ("malum-client.toml is not correct. Correcting").
     - ScarfRenderHandler$ScarfRenderData: widen CHECKCAST Float / Float.floatValue()
       to CHECKCAST Number / Number.floatValue() (sole caller of SCARF_OPACITY).
  3. modelfix-neoforge-26.4-26.4-1.12.jar:
     - ModelFix.init(boolean): replace eager config.forceLoad() with NOPs so NeoForge's
       ConfigTracker loads modelfix-client.toml once during normal client config loading
       (before model baking) instead of warning "Opening a config that was already loaded".
  4. goety-3.2.3.jar:
     - SummonOwnerProvider.getUid(): return Goety.location("summon_owner") instead of
       JadeIds.MC_ANIMAL_OWNER (fixes Jade duplicate provider WARN against vanilla
       AnimalOwnerProvider; matches BlockOwnerProvider -> Goety.location("block_owner")).

Resource, JSON & JiJ fixes:
  5. tacz-neoforge-26.4-1.2.0-hotfix2.jar:
     - Inside JiJ META-INF/jarjar/com.github.mcmodderanchor.simplebedrockmodel-2.6.4-neoforge-mc26.4.jar:
       remove dead "refmap": "simplebedrockmodel.refmap.json" from simplebedrockmodel.mixins.json
       (verified refmap absent and 0 SRG/Intermediary tokens; preserves outer compress_type,
       CRC32, and metadata.json).
  6. goety-3.2.3.jar (does NOT touch vivideru.mixins.json or loot tables):
     - Remove 5 orphaned non-item assets/goety/items/*.json definitions pointing at
       removed scrolls or parent templates (frost_scroll, replication_scroll, scythe,
       template_hammer, template_explosive_fungus; keeps models/item/*.json templates).
     - Add missing "particle" references on wind_staff (#1), template_explosive_fungus
       (#fungus -> fixes snap/berserk/blast_fungus), block/template_dungeon_candlestick
       (#candle -> fixes gold/necrotic_gold_candlestick), haunted_broom_model (#0),
       and block/jade_crystal_lamp (#1). (13 MaterialBaker + 3 TextureSlots$Resolver WARNs.)
     - Copy assets/goety/textures/item/magic_shield.png (16x16) to
       assets/goety/textures/block/magic_shield.png and repoint
       assets/goety/models/item/magic_shield.json layer0 to goety:block/magic_shield
       so standalone block-atlas baking succeeds (1 SimpleModelWrapper WARN).
  7. Quark-26.4-4.1-490.jar (does NOT touch the 35 models patched in #18):
     - models/item/root_item.json: quark:item/root -> quark:block/root (matches root.json).
     - models/block/chain_small.json & chain_small_top.json: block/chain -> block/iron_chain.
     - models/item/pipe.json & encased_pipe.json: add "particle": "#texture".
       (5 MaterialBaker WARNs.)
     - Copy assets/quark/textures/item/holding_totem.png (16x16) to
       assets/quark/textures/block/holding_totem.png and repoint
       assets/quark/models/extra/totem_of_holding.json layer0 to quark:block/holding_totem
       (1 SimpleModelWrapper WARN).
  8. occultism-26.4-neoforge-1.272.1.jar (does NOT touch #18 recipe/book patches):
     - Remove data/apothic_enchanting/data_maps/enchantment/enchantment_info.json
       (optional mod apothic_enchanting is absent; DataMapLoader checks
       RegistryManager.getDataMap before parsing JSON/neoforge:conditions).

Usage:
  python port/tools/patch_swarm_configs_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_configs_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import find_java_tools as find_javac_and_java

TARGET_JARS = (
    "catnip-neoforge-1.0.99999+mc26.4.jar",
    "malum-26.4-1.8.2.jar",
    "modelfix-neoforge-26.4-26.4-1.12.jar",
    "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
    "goety-3.2.3.jar",
    "Quark-26.4-4.1-490.jar",
    "occultism-26.4-neoforge-1.272.1.jar",
)
TARGET_SET = set(TARGET_JARS)

ASM_SET = {
    "catnip-neoforge-1.0.99999+mc26.4.jar",
    "malum-26.4-1.8.2.jar",
    "modelfix-neoforge-26.4-26.4-1.12.jar",
    "goety-3.2.3.jar",
}

TACZ_SBM_JIJ = "META-INF/jarjar/com.github.mcmodderanchor.simplebedrockmodel-2.6.4-neoforge-mc26.4.jar"
TACZ_SBM_MIXINS = "simplebedrockmodel.mixins.json"

GOETY_ORPHAN_ITEMS = {
    "assets/goety/items/frost_scroll.json",
    "assets/goety/items/replication_scroll.json",
    "assets/goety/items/scythe.json",
    "assets/goety/items/template_hammer.json",
    "assets/goety/items/template_explosive_fungus.json",
}
GOETY_PARTICLE_PATCHES = {
    "assets/goety/models/item/wind_staff.json": "#1",
    "assets/goety/models/item/template_explosive_fungus.json": "#fungus",
    "assets/goety/models/block/template_dungeon_candlestick.json": "#candle",
    "assets/goety/models/item/haunted_broom_model.json": "#0",
    "assets/goety/models/block/jade_crystal_lamp.json": "#1",
}
GOETY_SHIELD_ITEM_TEX = "assets/goety/textures/item/magic_shield.png"
GOETY_SHIELD_BLOCK_TEX = "assets/goety/textures/block/magic_shield.png"
GOETY_SHIELD_MODEL = "assets/goety/models/item/magic_shield.json"

QUARK_TOTEM_ITEM_TEX = "assets/quark/textures/item/holding_totem.png"
QUARK_TOTEM_BLOCK_TEX = "assets/quark/textures/block/holding_totem.png"
QUARK_TOTEM_MODEL = "assets/quark/models/extra/totem_of_holding.json"
QUARK_ROOT_ITEM_MODEL = "assets/quark/models/item/root_item.json"
QUARK_CHAIN_MODELS = (
    "assets/quark/models/block/chain_small.json",
    "assets/quark/models/block/chain_small_top.json",
)
QUARK_PIPE_MODELS = (
    "assets/quark/models/item/pipe.json",
    "assets/quark/models/item/encased_pipe.json",
)

OCCULTISM_APOTHIC_DATAMAP = "data/apothic_enchanting/data_maps/enchantment/enchantment_info.json"

JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class SwarmConfigsAsmPatcher {
    private static final String CATNIP_REG =
        "net/createmod/catnip/impl/neoforge/service/NeoForgeCatnipConfigRegistry.class";
    private static final String CATNIP_CV =
        "net/createmod/catnip/api/config/definition/ConfigValue";
    private static final String CATNIP_VAL =
        "net/createmod/catnip/api/config/validator/Validator";
    private static final String NF_CV =
        "net/neoforged/neoforge/common/ModConfigSpec$ConfigValue";

    private static final String MALUM_CFG = "com/sammy/malum/config/ClientConfig.class";
    private static final String MALUM_SCARF =
        "com/sammy/malum/client/scarf/ScarfRenderHandler$ScarfRenderData.class";
    private static final String MODELFIX_MAIN = "net/mehvahdjukaar/modelfix/ModelFix.class";
    private static final String GOETY_OWNER = "com/Polarice3/Goety/compat/jade/SummonOwnerProvider.class";

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: SwarmConfigsAsmPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        int issues = 0;
        for (int i = 1; i < args.length; i++) {
            Path jp = Path.of(args[i]);
            if ("apply".equals(mode)) {
                applyJar(jp);
            } else if ("check".equals(mode)) {
                issues += checkJar(jp);
            } else {
                System.err.println("Unknown mode: " + mode);
                System.exit(2);
            }
        }
        if ("check".equals(mode) && issues > 0) {
            System.exit(1);
        }
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        return cn;
    }

    private static void verify(String label, byte[] bytes) {
        try {
            ClassReader cr = new ClassReader(bytes);
            ClassWriter cw = new ClassWriter(0);
            cr.accept(new CheckClassAdapter(cw, true), 0);
        } catch (Throwable t) {
            throw new IllegalStateException("ASM verification failed for " + label, t);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) {
                return mn;
            }
        }
        return null;
    }

    private static boolean hasNumberFloatValue(MethodNode mn) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/lang/Number".equals(mi.owner)
                    && "floatValue".equals(mi.name)
                    && "()F".equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchCatnip(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode wrap = findMethod(
            cn, "lambda$wrapValidator$1",
            "(Ljava/lang/Class;L" + CATNIP_VAL + ";Ljava/lang/Object;)Z"
        );
        MethodNode sync = findMethod(
            cn, "lambda$define$2",
            "(L" + CATNIP_CV + ";L" + NF_CV + ";)V"
        );
        if (wrap == null || sync == null) {
            throw new IllegalStateException("Missing Catnip config registry lambdas");
        }
        if (hasNumberFloatValue(wrap) && hasNumberFloatValue(sync)) {
            return null;
        }

        // lambda$wrapValidator$1(Class clazz, Validator validator, Object val)
        wrap.instructions.clear();
        wrap.tryCatchBlocks.clear();
        wrap.localVariables = null;
        wrap.visibleLocalVariableAnnotations = null;
        wrap.invisibleLocalVariableAnnotations = null;
        LabelNode checkFloat = new LabelNode();
        LabelNode retFalse = new LabelNode();
        InsnList wi = wrap.instructions;
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        wi.add(new JumpInsnNode(Opcodes.IFEQ, checkFloat));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "cast", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        wi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CATNIP_VAL, "test", "(Ljava/lang/Object;)Ljava/util/Optional;", true));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        wi.add(new InsnNode(Opcodes.IRETURN));
        wi.add(checkFloat);
        wi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new LdcInsnNode(Type.getObjectType("java/lang/Float")));
        wi.add(new JumpInsnNode(Opcodes.IF_ACMPNE, retFalse));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Number"));
        wi.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Number"));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "floatValue", "()F", false));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        wi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CATNIP_VAL, "test", "(Ljava/lang/Object;)Ljava/util/Optional;", true));
        wi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        wi.add(new InsnNode(Opcodes.IRETURN));
        wi.add(retFalse);
        wi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wi.add(new InsnNode(Opcodes.ICONST_0));
        wi.add(new InsnNode(Opcodes.IRETURN));

        // lambda$define$2(catnip.ConfigValue cv, neoforge.ConfigValue fv)
        sync.instructions.clear();
        sync.tryCatchBlocks.clear();
        sync.localVariables = null;
        sync.visibleLocalVariableAnnotations = null;
        sync.invisibleLocalVariableAnnotations = null;
        LabelNode doSet = new LabelNode();
        InsnList si = sync.instructions;
        si.add(new VarInsnNode(Opcodes.ALOAD, 1));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NF_CV, "get", "()Ljava/lang/Object;", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 2));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new FieldInsnNode(Opcodes.GETFIELD, CATNIP_CV, "defaultValue", "Ljava/lang/Object;"));
        si.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Float"));
        si.add(new JumpInsnNode(Opcodes.IFEQ, doSet));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Number"));
        si.add(new JumpInsnNode(Opcodes.IFEQ, doSet));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Number"));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Number", "floatValue", "()F", false));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "valueOf", "(F)Ljava/lang/Float;", false));
        si.add(new VarInsnNode(Opcodes.ASTORE, 2));
        si.add(doSet);
        si.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/Object"}, 0, null));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new VarInsnNode(Opcodes.ALOAD, 2));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CATNIP_CV, "set", "(Ljava/lang/Object;)V", false));
        si.add(new InsnNode(Opcodes.RETURN));

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isCatnipPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode wrap = findMethod(cn, "lambda$wrapValidator$1", null);
        MethodNode sync = findMethod(cn, "lambda$define$2", null);
        return wrap != null && sync != null && hasNumberFloatValue(wrap) && hasNumberFloatValue(sync);
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null) {
            n = n.getPrevious();
            if (n != null && n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null) {
            n = n.getNext();
            if (n != null && n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static byte[] patchMalumConfig(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "lambda$static$5", null);
        if (mn == null) throw new IllegalStateException("Missing Malum ClientConfig.lambda$static$5");
        boolean hasDouble = false;
        boolean mod = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && "java/lang/Double".equals(mi.owner)
                    && "valueOf".equals(mi.name)
                    && "(D)Ljava/lang/Double;".equals(mi.desc)) {
                hasDouble = true;
            }
            if (insn instanceof MethodInsnNode mi
                    && "java/lang/Float".equals(mi.owner)
                    && "valueOf".equals(mi.name)
                    && "(F)Ljava/lang/Float;".equals(mi.desc)
                    && prevReal(mi) instanceof LdcInsnNode ldc
                    && ldc.cst instanceof Float f
                    && Math.abs(f - 0.4f) < 1e-6f) {
                ldc.cst = Double.valueOf(0.4d);
                mi.owner = "java/lang/Double";
                mi.desc = "(D)Ljava/lang/Double;";
                mod = true;
            }
        }
        if (!mod) {
            if (hasDouble) return null;
            throw new IllegalStateException("Failed to locate Float.valueOf(0.4f) in Malum ClientConfig.lambda$static$5");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isMalumConfigPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "lambda$static$5", null);
        if (mn == null) return false;
        boolean hasDouble = false;
        boolean hasFloat = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "valueOf".equals(mi.name)) {
                if ("java/lang/Double".equals(mi.owner)) hasDouble = true;
                if ("java/lang/Float".equals(mi.owner)) hasFloat = true;
            }
        }
        return hasDouble && !hasFloat;
    }

    private static byte[] patchMalumScarf(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        boolean mod = false;
        boolean already = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && "com/sammy/malum/config/ClientConfig".equals(fi.owner)
                        && "SCARF_OPACITY".equals(fi.name)) {
                    AbstractInsnNode n1 = nextReal(fi);
                    AbstractInsnNode n2 = nextReal(n1);
                    AbstractInsnNode n3 = nextReal(n2);
                    if (n2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                            && n3 instanceof MethodInsnNode mi && "floatValue".equals(mi.name)) {
                        if ("java/lang/Float".equals(ti.desc) && "java/lang/Float".equals(mi.owner)) {
                            ti.desc = "java/lang/Number";
                            mi.owner = "java/lang/Number";
                            mod = true;
                        } else if ("java/lang/Number".equals(ti.desc) && "java/lang/Number".equals(mi.owner)) {
                            already = true;
                        }
                    }
                }
            }
        }
        if (!mod) {
            if (already) return null;
            throw new IllegalStateException("Failed to locate SCARF_OPACITY cast in ScarfRenderData");
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isMalumScarfPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        boolean seenNumber = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions.toArray()) {
                if (insn instanceof FieldInsnNode fi
                        && "com/sammy/malum/config/ClientConfig".equals(fi.owner)
                        && "SCARF_OPACITY".equals(fi.name)) {
                    AbstractInsnNode n2 = nextReal(nextReal(fi));
                    if (n2 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST) {
                        if (!"java/lang/Number".equals(ti.desc)) return false;
                        seenNumber = true;
                    }
                }
            }
        }
        return seenNumber;
    }

    private static byte[] patchModelFix(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "init", "(Z)V");
        if (mn == null) throw new IllegalStateException("Missing ModelFix.init(Z)V");
        boolean mod = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/mehvahdjukaar/modelfix/moonlight_configs/ConfigSpec".equals(mi.owner)
                    && "forceLoad".equals(mi.name)
                    && "()V".equals(mi.desc)
                    && prevReal(mi) instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/mehvahdjukaar/modelfix/ModelFix".equals(fi.owner)
                    && "config".equals(fi.name)) {
                mn.instructions.set(fi, new InsnNode(Opcodes.NOP));
                mn.instructions.set(mi, new InsnNode(Opcodes.NOP));
                mod = true;
            }
        }
        if (!mod) return null;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static boolean isModelFixPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "init", "(Z)V");
        if (mn == null) return false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "forceLoad".equals(mi.name)) {
                return false;
            }
        }
        return true;
    }

    private static byte[] patchGoetySummonOwner(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "getUid", "()Lnet/minecraft/resources/Identifier;");
        if (mn == null) throw new IllegalStateException("Missing SummonOwnerProvider.getUid()");
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof LdcInsnNode ldc && "summon_owner".equals(ldc.cst)) {
                return null;
            }
        }
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "snownee/jade/api/JadeIds".equals(fi.owner)
                    && "MC_ANIMAL_OWNER".equals(fi.name)) {
                InsnList rep = new InsnList();
                rep.add(new LdcInsnNode("summon_owner"));
                rep.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC,
                    "com/Polarice3/Goety/Goety",
                    "location",
                    "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;",
                    false
                ));
                mn.instructions.insertBefore(fi, rep);
                mn.instructions.remove(fi);
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                return cw.toByteArray();
            }
        }
        throw new IllegalStateException("Missing JadeIds.MC_ANIMAL_OWNER in SummonOwnerProvider.getUid()");
    }

    private static boolean isGoetySummonOwnerPatched(byte[] bytes) {
        ClassNode cn = readClass(bytes);
        MethodNode mn = findMethod(cn, "getUid", "()Lnet/minecraft/resources/Identifier;");
        if (mn == null) return false;
        boolean hasSummonOwner = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof LdcInsnNode ldc && "summon_owner".equals(ldc.cst)) hasSummonOwner = true;
            if (insn instanceof FieldInsnNode fi && "MC_ANIMAL_OWNER".equals(fi.name)) return false;
        }
        return hasSummonOwner;
    }

    private static void writeEntry(ZipOutputStream zos, ZipEntry src, byte[] bytes) throws IOException {
        ZipEntry out = new ZipEntry(src.getName());
        if (src.getTimeLocal() != null) out.setTimeLocal(src.getTimeLocal());
        else out.setTime(src.getTime());
        if (src.getMethod() == ZipEntry.STORED) {
            out.setMethod(ZipEntry.STORED);
            out.setSize(bytes.length);
            out.setCompressedSize(bytes.length);
            CRC32 crc = new CRC32();
            crc.update(bytes);
            out.setCrc(crc.getValue());
        } else {
            out.setMethod(ZipEntry.DEFLATED);
        }
        zos.putNextEntry(out);
        zos.write(bytes);
        zos.closeEntry();
    }

    private static void applyJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        boolean changed = false;
        Path tmp = jarPath.resolveSibling(fname + ".swarmcfg_asm.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry e = en.nextElement();
                    String name = e.getName();
                    byte[] bytes = zf.getInputStream(e).readAllBytes();
                    byte[] patched = null;
                    if ("catnip-neoforge-1.0.99999+mc26.4.jar".equals(fname) && CATNIP_REG.equals(name)) {
                        patched = patchCatnip(bytes);
                    } else if ("malum-26.4-1.8.2.jar".equals(fname)) {
                        if (MALUM_CFG.equals(name)) patched = patchMalumConfig(bytes);
                        else if (MALUM_SCARF.equals(name)) patched = patchMalumScarf(bytes);
                    } else if ("modelfix-neoforge-26.4-26.4-1.12.jar".equals(fname) && MODELFIX_MAIN.equals(name)) {
                        patched = patchModelFix(bytes);
                    } else if ("goety-3.2.3.jar".equals(fname) && GOETY_OWNER.equals(name)) {
                        patched = patchGoetySummonOwner(bytes);
                    }
                    if (patched != null) {
                        verify(fname + " :: " + name, patched);
                        bytes = patched;
                        changed = true;
                    }
                    writeEntry(zos, e, bytes);
                }
            }
            if (changed) {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                System.out.println("ASM-patched " + fname);
            }
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    @FunctionalInterface
    private interface BytePredicate {
        boolean test(byte[] bytes) throws Exception;
    }

    private static int checkEntry(ZipFile zf, String fname, String entry, BytePredicate pred) throws Exception {
        ZipEntry ze = zf.getEntry(entry);
        if (ze == null) {
            System.out.println("MISSING_CLASS: " + fname + " :: " + entry);
            return 1;
        }
        if (!pred.test(zf.getInputStream(ze).readAllBytes())) {
            System.out.println("UNPATCHED_CLASS: " + fname + " :: " + entry);
            return 1;
        }
        return 0;
    }

    private static int checkJar(Path jarPath) throws Exception {
        String fname = jarPath.getFileName().toString();
        int issues = 0;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            if ("catnip-neoforge-1.0.99999+mc26.4.jar".equals(fname)) {
                issues += checkEntry(zf, fname, CATNIP_REG, SwarmConfigsAsmPatcher::isCatnipPatched);
            } else if ("malum-26.4-1.8.2.jar".equals(fname)) {
                issues += checkEntry(zf, fname, MALUM_CFG, SwarmConfigsAsmPatcher::isMalumConfigPatched);
                issues += checkEntry(zf, fname, MALUM_SCARF, SwarmConfigsAsmPatcher::isMalumScarfPatched);
            } else if ("modelfix-neoforge-26.4-26.4-1.12.jar".equals(fname)) {
                issues += checkEntry(zf, fname, MODELFIX_MAIN, SwarmConfigsAsmPatcher::isModelFixPatched);
            } else if ("goety-3.2.3.jar".equals(fname)) {
                issues += checkEntry(zf, fname, GOETY_OWNER, SwarmConfigsAsmPatcher::isGoetySummonOwnerPatched);
            }
        }
        return issues;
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


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    targets = [j for j in jars if j.name in ASM_SET]
    if not targets:
        return 0
    asm_jars = find_asm_jars(asm_dir)
    if not asm_jars:
        print("ERROR: OW2 ASM jars not found. Pass --asm-dir.", file=sys.stderr)
        return 2
    javac, java = find_javac_and_java()
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarmcfg_asm_") as tmp:
        src = Path(tmp) / "SwarmConfigsAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8")
        res = subprocess.run([javac, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return res.returncode
        return subprocess.run(
            [java, "-cp", cp + os.pathsep + tmp, "SwarmConfigsAsmPatcher", mode] + [str(j) for j in targets]
        ).returncode


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = (p / name).resolve()
                if cand.is_file() and cand not in seen:
                    seen.add(cand)
                    jars.append(cand)
        elif p.is_file() and p.name in TARGET_SET:
            cand = p.resolve()
            if cand not in seen:
                seen.add(cand)
                jars.append(cand)
    return jars


def copy_zipinfo(src: zipfile.ZipInfo, new_name: str | None = None) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(new_name or src.filename, date_time=src.date_time)
    zi.compress_type = src.compress_type
    zi.external_attr = src.external_attr
    return zi


def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def patch_sbm_nested_jar(raw: bytes) -> tuple[bytes, bool]:
    changed = False
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zin, zipfile.ZipFile(
        buf, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        names = set(zin.namelist())
        for info in zin.infolist():
            name = info.filename
            data = zin.read(name)
            if name == TACZ_SBM_MIXINS:
                obj = json.loads(data.decode("utf-8-sig"))
                rf = obj.get("refmap")
                if rf == "simplebedrockmodel.refmap.json" and rf not in names:
                    del obj["refmap"]
                    data = dump_json(obj)
                    changed = True
            zout.writestr(copy_zipinfo(info), data)
    return (buf.getvalue() if changed else raw), changed


def patch_resources(jars: list[Path]) -> int:
    modified = 0
    for jp in jars:
        fname = jp.name
        if fname not in {
            "tacz-neoforge-26.4-1.2.0-hotfix2.jar",
            "goety-3.2.3.jar",
            "Quark-26.4-4.1-490.jar",
            "occultism-26.4-neoforge-1.272.1.jar",
        }:
            continue
        tmp = jp.with_suffix(".jar.swarmcfg_res.tmp")
        changed = False
        try:
            with zipfile.ZipFile(jp, "r") as zin:
                names = set(zin.namelist())
                with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                    for info in zin.infolist():
                        name = info.filename
                        data = zin.read(name)

                        if fname == "tacz-neoforge-26.4-1.2.0-hotfix2.jar" and name == TACZ_SBM_JIJ:
                            new_raw, sub_changed = patch_sbm_nested_jar(data)
                            if sub_changed:
                                data = new_raw
                                changed = True

                        elif fname == "goety-3.2.3.jar":
                            if name in GOETY_ORPHAN_ITEMS:
                                changed = True
                                continue
                            if name in GOETY_PARTICLE_PATCHES:
                                obj = json.loads(data.decode("utf-8-sig"))
                                tex = obj.setdefault("textures", {})
                                if "particle" not in tex:
                                    tex["particle"] = GOETY_PARTICLE_PATCHES[name]
                                    data = dump_json(obj)
                                    changed = True
                            elif name == GOETY_SHIELD_MODEL:
                                obj = json.loads(data.decode("utf-8-sig"))
                                tex = obj.get("textures", {})
                                if tex.get("layer0") == "goety:item/magic_shield":
                                    tex["layer0"] = "goety:block/magic_shield"
                                    data = dump_json(obj)
                                    changed = True

                        elif fname == "Quark-26.4-4.1-490.jar":
                            if name == QUARK_ROOT_ITEM_MODEL:
                                obj = json.loads(data.decode("utf-8-sig"))
                                tex = obj.get("textures", {})
                                if tex.get("layer0") == "quark:item/root":
                                    tex["layer0"] = "quark:block/root"
                                    data = dump_json(obj)
                                    changed = True
                            elif name in QUARK_CHAIN_MODELS:
                                obj = json.loads(data.decode("utf-8-sig"))
                                tex = obj.get("textures", {})
                                did = False
                                for k in ("particle", "all"):
                                    if tex.get(k) == "block/chain":
                                        tex[k] = "block/iron_chain"
                                        did = True
                                if did:
                                    data = dump_json(obj)
                                    changed = True
                            elif name in QUARK_PIPE_MODELS:
                                obj = json.loads(data.decode("utf-8-sig"))
                                tex = obj.setdefault("textures", {})
                                if "particle" not in tex and "texture" in tex:
                                    tex["particle"] = "#texture"
                                    data = dump_json(obj)
                                    changed = True
                            elif name == QUARK_TOTEM_MODEL:
                                obj = json.loads(data.decode("utf-8-sig"))
                                tex = obj.get("textures", {})
                                if tex.get("layer0") == "quark:item/holding_totem":
                                    tex["layer0"] = "quark:block/holding_totem"
                                    data = dump_json(obj)
                                    changed = True

                        elif fname == "occultism-26.4-neoforge-1.272.1.jar" and name == OCCULTISM_APOTHIC_DATAMAP:
                            changed = True
                            continue

                        zout.writestr(copy_zipinfo(info), data)

                    if fname == "goety-3.2.3.jar" and GOETY_SHIELD_BLOCK_TEX not in names:
                        src_info = zin.getinfo(GOETY_SHIELD_ITEM_TEX)
                        zout.writestr(copy_zipinfo(src_info, GOETY_SHIELD_BLOCK_TEX), zin.read(GOETY_SHIELD_ITEM_TEX))
                        changed = True

                    elif fname == "Quark-26.4-4.1-490.jar" and QUARK_TOTEM_BLOCK_TEX not in names:
                        src_info = zin.getinfo(QUARK_TOTEM_ITEM_TEX)
                        zout.writestr(copy_zipinfo(src_info, QUARK_TOTEM_BLOCK_TEX), zin.read(QUARK_TOTEM_ITEM_TEX))
                        changed = True

            if changed:
                os.replace(tmp, jp)
                modified += 1
                print(f"Resource-patched {fname}")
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
                print(f"CORRUPT_ZIP: {fname} :: {bad}")
                issues += 1
                continue
            names = set(zf.namelist())
            if fname == "tacz-neoforge-26.4-1.2.0-hotfix2.jar":
                with zipfile.ZipFile(io.BytesIO(zf.read(TACZ_SBM_JIJ)), "r") as nz:
                    if nz.testzip() is not None:
                        print(f"CORRUPT_JIJ: {fname} :: {TACZ_SBM_JIJ}")
                        issues += 1
                    obj = json.loads(nz.read(TACZ_SBM_MIXINS).decode("utf-8-sig"))
                    if "refmap" in obj:
                        print(f"DEAD_REFMAP: {fname} :: {TACZ_SBM_MIXINS}")
                        issues += 1
            elif fname == "goety-3.2.3.jar":
                for p in sorted(GOETY_ORPHAN_ITEMS & names):
                    print(f"ORPHAN_ITEM: {fname} :: {p}")
                    issues += 1
                for p, exp in GOETY_PARTICLE_PATCHES.items():
                    obj = json.loads(zf.read(p).decode("utf-8-sig"))
                    if "particle" not in obj.get("textures", {}):
                        print(f"MISSING_PARTICLE: {fname} :: {p}")
                        issues += 1
                if GOETY_SHIELD_BLOCK_TEX not in names:
                    print(f"MISSING_TEX: {fname} :: {GOETY_SHIELD_BLOCK_TEX}")
                    issues += 1
                ms = json.loads(zf.read(GOETY_SHIELD_MODEL).decode("utf-8-sig"))
                if ms.get("textures", {}).get("layer0") != "goety:block/magic_shield":
                    print(f"UNPATCHED_MODEL: {fname} :: {GOETY_SHIELD_MODEL}")
                    issues += 1
            elif fname == "Quark-26.4-4.1-490.jar":
                ri = json.loads(zf.read(QUARK_ROOT_ITEM_MODEL).decode("utf-8-sig"))
                if ri.get("textures", {}).get("layer0") != "quark:block/root":
                    print(f"UNPATCHED_MODEL: {fname} :: {QUARK_ROOT_ITEM_MODEL}")
                    issues += 1
                for p in QUARK_CHAIN_MODELS:
                    obj = json.loads(zf.read(p).decode("utf-8-sig"))
                    tex = obj.get("textures", {})
                    if tex.get("particle") != "block/iron_chain" or tex.get("all") != "block/iron_chain":
                        print(f"UNPATCHED_CHAIN: {fname} :: {p}")
                        issues += 1
                for p in QUARK_PIPE_MODELS:
                    obj = json.loads(zf.read(p).decode("utf-8-sig"))
                    if "particle" not in obj.get("textures", {}):
                        print(f"MISSING_PARTICLE: {fname} :: {p}")
                        issues += 1
                if QUARK_TOTEM_BLOCK_TEX not in names:
                    print(f"MISSING_TEX: {fname} :: {QUARK_TOTEM_BLOCK_TEX}")
                    issues += 1
                tm = json.loads(zf.read(QUARK_TOTEM_MODEL).decode("utf-8-sig"))
                if tm.get("textures", {}).get("layer0") != "quark:block/holding_totem":
                    print(f"UNPATCHED_MODEL: {fname} :: {QUARK_TOTEM_MODEL}")
                    issues += 1
            elif fname == "occultism-26.4-neoforge-1.272.1.jar":
                if OCCULTISM_APOTHIC_DATAMAP in names:
                    print(f"STALE_DATAMAP: {fname} :: {OCCULTISM_APOTHIC_DATAMAP}")
                    issues += 1
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Swarm Slice D follow-up (#19) patcher & verifier.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No follow-up target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        patch_resources(jars)
        print(f"Follow-up --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_res = check_resources(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_res
    print(f"Checked {len(jars)} follow-up jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
