#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for the PR #304 small-JAR P0/P1 batch.

Targets (6 JARs, 7 classes; ClassWriter.COMPUTE_MAXS + explicit FrameNodes only):
1. ArsNouveau-Suite-26.4.jar (2 classes):
   - com/hollingsworth/arsnouveau/client/renderer/entity/StyledProjectileModel:
     null-guards entity -> resolver -> spell -> particleTimeline -> ProjectileTimeline
     -> trailEffect -> motion -> propertyMap -> ModelProperty in getModelProp and
     getModelRes (returning null / NORMAL_MODEL) while preserving oalgo$safeSelectedModel.
   - com/hollingsworth/arsnouveau/common/block/tile/ScryerPlanariumTile:
     stores StructureTemplate.load(...) return value into this.template in
     lambda$loadAdditional$1 instead of discarding it with POP.
2. Re-Avaritia-neoforge-26.4-1.4.4-release.jar (1 class):
   - committee/nova/mods/avaritia/common/item/misc/NeutronRingSpaces:
     stores StructureTemplate.load(...) return value into local template var in
     place(...) instead of discarding it with POP.
3. Tinkers-Suite-26.4.jar (1 class):
   - slimeknights/mantle/client/book/data/content/ContentStructure:
     clears ACC_FINAL on field template and stores StructureTemplate.load(...)
     return value into this.template in load() instead of discarding it with POP.
4. journeymap-neoforge-26.4-6.0.12.jar (1 class):
   - journeymap/client/ui/waypointmanager/group/GroupSlot:
     adds MC 26.4 GuiEventListener bridges mouseClicked(MouseButtonEvent, Z)Z
     and mouseReleased(MouseButtonEvent)Z delegating to (DDI)Z.
5. libIPN-neoforge-26.4-6.10.0.jar (2 classes):
   - org/anti_ad/mc/common/gui/screen/SpecificBaseScreen & ColorPickerDialog:
     adds MC 26.4 1-arg extractBackground(GuiGraphicsExtractor)V bridges
     delegating to extractBackground(GuiGraphicsExtractor, int, int, float).
6. InventoryProfilesNext-neoforge-26.4-2.3.9.jar (1 class):
   - org/anti_ad/mc/ipnext/gui/DebugScreen:
     adds MC 26.4 1-arg extractBackground(GuiGraphicsExtractor)V bridge
     delegating to extractBackground(GuiGraphicsExtractor, int, int, float).

Exit codes:
  0 = patched (or already patched on --check)
  1 = needs patch (--check only)
  2 = precondition failure / missing target / invalid JAR
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES: dict[str, tuple[str, ...]] = {
    "arsnouveau": (
        "com/hollingsworth/arsnouveau/client/renderer/entity/StyledProjectileModel.class",
        "com/hollingsworth/arsnouveau/common/block/tile/ScryerPlanariumTile.class",
    ),
    "avaritia": (
        "committee/nova/mods/avaritia/common/item/misc/NeutronRingSpaces.class",
    ),
    "tinkers": (
        "slimeknights/mantle/client/book/data/content/ContentStructure.class",
    ),
    "journeymap": (
        "journeymap/client/ui/waypointmanager/group/GroupSlot.class",
    ),
    "libipn": (
        "org/anti_ad/mc/common/gui/screen/SpecificBaseScreen.class",
        "org/anti_ad/mc/common/gui/screen/ColorPickerDialog.class",
    ),
    "ipn": (
        "org/anti_ad/mc/ipnext/gui/DebugScreen.class",
    ),
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21SmallJarsBatchPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String ST = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate";
    static final String ST_DESC = "L" + ST + ";";
    static final String ST_LOAD_DESC = "(Lnet/minecraft/core/HolderGetter;Lnet/minecraft/nbt/CompoundTag;)" + ST_DESC;

    static final String G = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String GD = "L" + G + ";";
    static final String DELTA = "net/minecraft/client/DeltaTracker";
    static final String D_G = "(" + GD + ")V";
    static final String D_GIIF = "(" + GD + "IIF)V";

    static final String MBE = "net/minecraft/client/input/MouseButtonEvent";
    static final String D_MC_26 = "(L" + MBE + ";Z)Z";
    static final String D_MR_26 = "(L" + MBE + ";)Z";
    static final String D_MOUSE_21 = "(DDI)Z";

    static final String SPM = "com/hollingsworth/arsnouveau/client/renderer/entity/StyledProjectileModel";
    static final String EPS = "com/hollingsworth/arsnouveau/common/entity/EntityProjectileSpell";
    static final String SR = "com/hollingsworth/arsnouveau/api/spell/SpellResolver";
    static final String SPELL = "com/hollingsworth/arsnouveau/api/spell/Spell";
    static final String TMAP = "com/hollingsworth/arsnouveau/api/particle/timelines/TimelineMap";
    static final String PTREG = "com/hollingsworth/arsnouveau/api/registry/ParticleTimelineRegistry";
    static final String IPTYPE = "com/hollingsworth/arsnouveau/api/particle/timelines/IParticleTimelineType";
    static final String IPTL = "com/hollingsworth/arsnouveau/api/particle/timelines/IParticleTimeline";
    static final String PTL = "com/hollingsworth/arsnouveau/api/particle/timelines/ProjectileTimeline";
    static final String TED = "com/hollingsworth/arsnouveau/api/particle/timelines/TimelineEntryData";
    static final String PMOT = "com/hollingsworth/arsnouveau/api/particle/configurations/ParticleMotion";
    static final String PMAP = "com/hollingsworth/arsnouveau/api/particle/configurations/properties/PropMap";
    static final String PPREG = "com/hollingsworth/arsnouveau/api/registry/ParticlePropertyRegistry";
    static final String IPROPT = "com/hollingsworth/arsnouveau/api/particle/configurations/properties/IPropertyType";
    static final String BPROP = "com/hollingsworth/arsnouveau/api/particle/configurations/properties/BaseProperty";
    static final String MPROP = "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ModelProperty";
    static final String MMODEL = "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ModelProperty$Model";
    static final String DH = "net/neoforged/neoforge/registries/DeferredHolder";
    static final String ID = "net/minecraft/resources/Identifier";

    static final String SCRYER = "com/hollingsworth/arsnouveau/common/block/tile/ScryerPlanariumTile";
    static final String NEUTRON = "committee/nova/mods/avaritia/common/item/misc/NeutronRingSpaces";
    static final String CONTENT_ST = "slimeknights/mantle/client/book/data/content/ContentStructure";
    static final String GROUP_SLOT = "journeymap/client/ui/waypointmanager/group/GroupSlot";
    static final String SPEC_SCREEN = "org/anti_ad/mc/common/gui/screen/SpecificBaseScreen";
    static final String COLOR_DLG = "org/anti_ad/mc/common/gui/screen/ColorPickerDialog";
    static final String DEBUG_SCR = "org/anti_ad/mc/ipnext/gui/DebugScreen";

    static final String HELPER_MP = "oalgo$safeModelProp";
    static final String HELPER_MP_DESC = "(L" + EPS + ";)L" + MPROP + ";";
    static final String SAFE_SEL = "oalgo$safeSelectedModel";
    static final String SAFE_SEL_DESC = "(L" + MPROP + ";)L" + MMODEL + ";";

    static ClassNode readClass(Path p) throws Exception {
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(ClassNode cn, Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.createDirectories(out.getParent());
        Files.write(out, cw.toByteArray());
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return f;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    static boolean callsStatic(MethodNode m, String owner, String name, String desc) {
        for (AbstractInsnNode insn : m.instructions) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(owner) && mi.name.equals(name) && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 1a) ArsNouveau StyledProjectileModel
    // -------------------------------------------------------------------------
    static int patchStyledProjectileModel(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        Path p = inDir.resolve(SPM + ".class");
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing " + SPM);
            return RC_PRECOND_FAIL;
        }
        ClassNode cn = readClass(p);
        String dProp = "(L" + EPS + ";)L" + MPROP + ";";
        String dRes = "(L" + EPS + ";)L" + ID + ";";
        MethodNode mProp = findMethod(cn, "getModelProp", dProp);
        MethodNode mRes = findMethod(cn, "getModelRes", dRes);
        MethodNode mSafeSel = findMethod(cn, SAFE_SEL, SAFE_SEL_DESC);
        FieldNode fNorm = findField(cn, "NORMAL_MODEL", "L" + ID + ";");
        if (mProp == null || mRes == null || mSafeSel == null || fNorm == null) {
            System.err.println("PRECOND_FAIL: StyledProjectileModel missing expected members");
            return RC_PRECOND_FAIL;
        }

        MethodNode helper = findMethod(cn, HELPER_MP, HELPER_MP_DESC);
        boolean already = helper != null
                && callsStatic(mProp, SPM, HELPER_MP, HELPER_MP_DESC)
                && callsStatic(mRes, SPM, HELPER_MP, HELPER_MP_DESC);
        if (already) return RC_OK;
        if (checkOnly) return RC_NEEDS_PATCH;

        // Build private static oalgo$safeModelProp(EntityProjectileSpell)ModelProperty
        MethodNode mh = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, HELPER_MP, HELPER_MP_DESC, null, null);
        InsnList hi = mh.instructions;
        LabelNode lNull = new LabelNode();

        // if (entity == null) goto lNull
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        // SpellResolver r = entity.resolver(); if (r == null) goto lNull
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EPS, "resolver", "()L" + SR + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        // Spell s = r.spell; if (s == null) goto lNull
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, SR, "spell", "L" + SPELL + ";"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        // TimelineMap tm = s.particleTimeline(); if (tm == null) goto lNull
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPELL, "particleTimeline", "()L" + TMAP + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        // IParticleTimeline tl = tm.get((IParticleTimelineType) PROJECTILE_TIMELINE.get());
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, PTREG, "PROJECTILE_TIMELINE", "L" + DH + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DH, "get", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, IPTYPE));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TMAP, "get", "(L" + IPTYPE + ";)L" + IPTL + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, PTL));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lNull));

        // TimelineEntryData ted = ((ProjectileTimeline) tl).trailEffect; if (ted == null) goto lNull
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, PTL));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, PTL, "trailEffect", "L" + TED + ";"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        // ParticleMotion pm = ted.motion(); if (pm == null) goto lNull
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TED, "motion", "()L" + PMOT + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        // PropMap pmMap = pm.propertyMap; if (pmMap == null) goto lNull
        hi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        hi.add(new FieldInsnNode(Opcodes.GETFIELD, PMOT, "propertyMap", "L" + PMAP + ";"));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lNull));

        // BaseProperty bp = pmMap.get((IPropertyType) MODEL_PROPERTY.get());
        hi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, PPREG, "MODEL_PROPERTY", "L" + DH + ";"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DH, "get", "()Ljava/lang/Object;", false));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, IPROPT));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PMAP, "get", "(L" + IPROPT + ";)L" + BPROP + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 8));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, MPROP));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lNull));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, MPROP));
        hi.add(new InsnNode(Opcodes.ARETURN));

        hi.add(lNull);
        hi.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{EPS}, 0, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ACONST_NULL));
        hi.add(new InsnNode(Opcodes.ARETURN));
        if (helper != null) cn.methods.remove(helper);
        cn.methods.add(mh);

        // Rewrite getModelProp -> return oalgo$safeModelProp(entity);
        mProp.instructions.clear();
        mProp.tryCatchBlocks.clear();
        mProp.localVariables = null;
        mProp.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mProp.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SPM, HELPER_MP, HELPER_MP_DESC, false));
        mProp.instructions.add(new InsnNode(Opcodes.ARETURN));

        // Rewrite getModelRes -> safe null fallback to NORMAL_MODEL
        mRes.instructions.clear();
        mRes.tryCatchBlocks.clear();
        mRes.localVariables = null;
        LabelNode lNorm = new LabelNode();
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mRes.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SPM, HELPER_MP, HELPER_MP_DESC, false));
        mRes.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mRes.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNorm));
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mRes.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SPM, SAFE_SEL, SAFE_SEL_DESC, false));
        mRes.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MMODEL, "resourceLocation", "()L" + ID + ";", false));
        mRes.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mRes.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNorm));
        mRes.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mRes.instructions.add(new InsnNode(Opcodes.ARETURN));
        mRes.instructions.add(lNorm);
        mRes.instructions.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{SPM, EPS}, 0, new Object[]{}));
        mRes.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, SPM, "NORMAL_MODEL", "L" + ID + ";"));
        mRes.instructions.add(new InsnNode(Opcodes.ARETURN));

        writeClass(cn, outDir.resolve(SPM + ".class"));
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // Shared helper: fix discarded StructureTemplate.load(...) stored into this.template
    // -------------------------------------------------------------------------
    static int patchStructureTemplateToField(
            Path inDir, Path outDir, String owner, String methodName, String methodDesc,
            String fieldName, boolean clearFinal, boolean checkOnly
    ) throws Exception {
        Path p = inDir.resolve(owner + ".class");
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing " + owner);
            return RC_PRECOND_FAIL;
        }
        ClassNode cn = readClass(p);
        FieldNode f = findField(cn, fieldName, ST_DESC);
        MethodNode m = findMethod(cn, methodName, methodDesc);
        if (f == null || m == null) {
            System.err.println("PRECOND_FAIL: missing field/method in " + owner);
            return RC_PRECOND_FAIL;
        }

        MethodInsnNode loadInsn = null;
        for (AbstractInsnNode insn : m.instructions) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(ST) && mi.name.equals("load") && mi.desc.equals(ST_LOAD_DESC)) {
                loadInsn = mi;
                break;
            }
        }
        if (loadInsn == null) {
            System.err.println("PRECOND_FAIL: no StructureTemplate.load in " + owner + "." + methodName);
            return RC_PRECOND_FAIL;
        }
        AbstractInsnNode after = nextReal(loadInsn);
        boolean fieldFixed = !clearFinal || (f.access & Opcodes.ACC_FINAL) == 0;
        if (after instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                && fi.owner.equals(owner) && fi.name.equals(fieldName) && fi.desc.equals(ST_DESC)) {
            if (fieldFixed) return RC_OK;
            if (checkOnly) return RC_NEEDS_PATCH;
            f.access &= ~Opcodes.ACC_FINAL;
            writeClass(cn, outDir.resolve(owner + ".class"));
            return RC_OK;
        }
        if (after == null || after.getOpcode() != Opcodes.POP) {
            System.err.println("PRECOND_FAIL: expected POP after StructureTemplate.load in " + owner + "." + methodName);
            return RC_PRECOND_FAIL;
        }

        // Find the preceding ALOAD 0; GETFIELD template; POP right before the load args
        FieldInsnNode deadGet = null;
        AbstractInsnNode deadPop = null;
        AbstractInsnNode scan = prevReal(loadInsn);
        int steps = 0;
        while (scan != null && steps < 8) {
            if (scan.getOpcode() == Opcodes.POP) {
                AbstractInsnNode p1 = prevReal(scan);
                AbstractInsnNode p2 = prevReal(p1);
                if (p1 instanceof FieldInsnNode g && g.getOpcode() == Opcodes.GETFIELD
                        && g.owner.equals(owner) && g.name.equals(fieldName) && g.desc.equals(ST_DESC)
                        && p2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    deadGet = g;
                    deadPop = scan;
                    break;
                }
            }
            scan = prevReal(scan);
            steps++;
        }
        if (deadGet == null || deadPop == null) {
            System.err.println("PRECOND_FAIL: expected ALOAD 0; GETFIELD " + fieldName + "; POP before load in " + owner);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        if (clearFinal) {
            f.access &= ~Opcodes.ACC_FINAL;
        }
        // Removing GETFIELD + POP leaves ALOAD 0 on the stack right under load()'s 2 args!
        m.instructions.remove(deadGet);
        m.instructions.remove(deadPop);
        m.instructions.set(after, new FieldInsnNode(Opcodes.PUTFIELD, owner, fieldName, ST_DESC));
        writeClass(cn, outDir.resolve(owner + ".class"));
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 2) Re-Avaritia NeutronRingSpaces.place
    // -------------------------------------------------------------------------
    static int patchNeutronRingSpaces(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        Path p = inDir.resolve(NEUTRON + ".class");
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing " + NEUTRON);
            return RC_PRECOND_FAIL;
        }
        ClassNode cn = readClass(p);
        String desc = "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/nbt/CompoundTag;)Z";
        MethodNode m = findMethod(cn, "place", desc);
        if (m == null) {
            System.err.println("PRECOND_FAIL: missing NeutronRingSpaces.place");
            return RC_PRECOND_FAIL;
        }
        // Find local var slot storing new StructureTemplate()
        int templateSlot = -1;
        MethodInsnNode loadInsn = null;
        for (AbstractInsnNode insn : m.instructions) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && mi.owner.equals(ST) && mi.name.equals("<init>") && mi.desc.equals("()V")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) {
                    templateSlot = v.var;
                }
            }
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(ST) && mi.name.equals("load") && mi.desc.equals(ST_LOAD_DESC)) {
                loadInsn = mi;
            }
        }
        if (templateSlot < 0 || loadInsn == null) {
            System.err.println("PRECOND_FAIL: NeutronRingSpaces.place missing template slot or load()");
            return RC_PRECOND_FAIL;
        }
        AbstractInsnNode after = nextReal(loadInsn);
        if (after instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == templateSlot) {
            return RC_OK;
        }
        if (after == null || after.getOpcode() != Opcodes.POP) {
            System.err.println("PRECOND_FAIL: expected POP after StructureTemplate.load in NeutronRingSpaces.place");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;
        m.instructions.set(after, new VarInsnNode(Opcodes.ASTORE, templateSlot));
        writeClass(cn, outDir.resolve(NEUTRON + ".class"));
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 4) JourneyMap GroupSlot MC 26.4 GuiEventListener mouse bridges
    // -------------------------------------------------------------------------
    static int patchJourneyMapGroupSlot(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        Path p = inDir.resolve(GROUP_SLOT + ".class");
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing " + GROUP_SLOT);
            return RC_PRECOND_FAIL;
        }
        ClassNode cn = readClass(p);
        if (findMethod(cn, "mouseClicked", D_MOUSE_21) == null || findMethod(cn, "mouseReleased", D_MOUSE_21) == null) {
            System.err.println("PRECOND_FAIL: GroupSlot missing legacy (DDI)Z mouse handlers");
            return RC_PRECOND_FAIL;
        }
        boolean hasMc = findMethod(cn, "mouseClicked", D_MC_26) != null;
        boolean hasMr = findMethod(cn, "mouseReleased", D_MR_26) != null;
        if (hasMc && hasMr) return RC_OK;
        if (checkOnly) return RC_NEEDS_PATCH;

        if (!hasMc) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "mouseClicked", D_MC_26, null, null);
            InsnList i = m.instructions;
            i.add(new VarInsnNode(Opcodes.ALOAD, 0));
            i.add(new VarInsnNode(Opcodes.ALOAD, 1));
            i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "x", "()D", false));
            i.add(new VarInsnNode(Opcodes.ALOAD, 1));
            i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "y", "()D", false));
            i.add(new VarInsnNode(Opcodes.ALOAD, 1));
            i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "button", "()I", false));
            i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GROUP_SLOT, "mouseClicked", D_MOUSE_21, false));
            i.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        if (!hasMr) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "mouseReleased", D_MR_26, null, null);
            InsnList i = m.instructions;
            i.add(new VarInsnNode(Opcodes.ALOAD, 0));
            i.add(new VarInsnNode(Opcodes.ALOAD, 1));
            i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "x", "()D", false));
            i.add(new VarInsnNode(Opcodes.ALOAD, 1));
            i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "y", "()D", false));
            i.add(new VarInsnNode(Opcodes.ALOAD, 1));
            i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MBE, "button", "()I", false));
            i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GROUP_SLOT, "mouseReleased", D_MOUSE_21, false));
            i.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        writeClass(cn, outDir.resolve(GROUP_SLOT + ".class"));
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 5 & 6) libIPN + InventoryProfilesNext 1-arg extractBackground(G)V bridges
    // -------------------------------------------------------------------------
    static int patchExtractBackgroundBridge(Path inDir, Path outDir, String owner, boolean checkOnly) throws Exception {
        Path p = inDir.resolve(owner + ".class");
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing " + owner);
            return RC_PRECOND_FAIL;
        }
        ClassNode cn = readClass(p);
        if (findMethod(cn, "extractBackground", D_GIIF) == null) {
            System.err.println("PRECOND_FAIL: missing 4-arg extractBackground in " + owner);
            return RC_PRECOND_FAIL;
        }
        if (findMethod(cn, "extractBackground", D_G) != null) return RC_OK;
        if (checkOnly) return RC_NEEDS_PATCH;

        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "extractBackground", D_G, null, null);
        InsnList i = m.instructions;
        i.add(new VarInsnNode(Opcodes.ALOAD, 0));
        i.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseX", "()I", false));
        i.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "mouseY", "()I", false));
        i.add(new VarInsnNode(Opcodes.ALOAD, 1));
        i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, G, "deltaTracker", "()L" + DELTA + ";", false));
        i.add(new InsnNode(Opcodes.ICONST_0));
        i.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DELTA, "getGameTimeDeltaPartialTick", "(Z)F", true));
        i.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "extractBackground", D_GIIF, false));
        i.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
        writeClass(cn, outDir.resolve(owner + ".class"));
        return RC_OK;
    }

    static int combine(int a, int b) {
        if (a == RC_PRECOND_FAIL || b == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
        if (a == RC_NEEDS_PATCH || b == RC_NEEDS_PATCH) return RC_NEEDS_PATCH;
        return RC_OK;
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("Usage: V21SmallJarsBatchPatcher <target> <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inDir = Paths.get(args[2]);
        Path outDir = Paths.get(args[3]);
        int rc;
        switch (target) {
            case "arsnouveau": {
                int r1 = patchStyledProjectileModel(inDir, outDir, checkOnly);
                int r2 = patchStructureTemplateToField(
                        inDir, outDir, SCRYER, "lambda$loadAdditional$1",
                        "(Lnet/minecraft/nbt/CompoundTag;)V", "template", false, checkOnly);
                rc = combine(r1, r2);
                break;
            }
            case "avaritia":
                rc = patchNeutronRingSpaces(inDir, outDir, checkOnly);
                break;
            case "tinkers":
                rc = patchStructureTemplateToField(
                        inDir, outDir, CONTENT_ST, "load", "()V", "template", true, checkOnly);
                break;
            case "journeymap":
                rc = patchJourneyMapGroupSlot(inDir, outDir, checkOnly);
                break;
            case "libipn": {
                int r1 = patchExtractBackgroundBridge(inDir, outDir, SPEC_SCREEN, checkOnly);
                int r2 = patchExtractBackgroundBridge(inDir, outDir, COLOR_DLG, checkOnly);
                rc = combine(r1, r2);
                break;
            }
            case "ipn":
                rc = patchExtractBackgroundBridge(inDir, outDir, DEBUG_SCR, checkOnly);
                break;
            default:
                System.err.println("PRECOND_FAIL: unknown target " + target);
                rc = RC_PRECOND_FAIL;
        }
        System.exit(rc);
    }
}
'''


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_java_tool(name: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    candidates = [
        pathlib.Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin") / (name + ext),
        pathlib.Path(os.environ.get("JAVA_HOME", "")) / "bin" / (name + ext),
    ]
    for c in candidates:
        if c.is_file():
            return str(c)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate {name} binary")


def find_asm_classpath(asm_dir: str | None) -> str:
    search_roots = []
    if asm_dir:
        search_roots.append(pathlib.Path(asm_dir))
    env_asm = os.environ.get("OALGO_ASM_DIR")
    if env_asm:
        search_roots.append(pathlib.Path(env_asm))
    search_roots.extend([
        pathlib.Path.home() / ".gradle" / "caches",
        pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
    ])
    needed = ("asm-", "asm-tree-", "asm-commons-", "asm-util-")
    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.is_dir():
            continue
        for jar in sorted(root.rglob("asm*.jar")):
            bn = jar.name
            if "sources" in bn or "javadoc" in bn:
                continue
            for pref in needed:
                if bn.startswith(pref) and bn.endswith(".jar"):
                    ver_part = bn[len(pref):-4]
                    if ver_part.startswith("9."):
                        found[pref] = jar
        if len(found) >= 2 and "asm-" in found and "asm-tree-" in found:
            break
    if "asm-" not in found or "asm-tree-" not in found:
        raise RuntimeError(f"Could not locate OW2 ASM 9.x JARs; found={found}")
    return os.pathsep.join(str(p) for _, p in sorted(found.items()))


def compile_java_patcher(work: pathlib.Path, asm_cp: str) -> pathlib.Path:
    src = work / "V21SmallJarsBatchPatcher.java"
    classes = work / "classes"
    classes.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return classes


def is_signature_file(name: str) -> bool:
    u = name.upper()
    return u.startswith("META-INF/") and (u.endswith(".SF") or u.endswith(".DSA") or u.endswith(".RSA") or u.endswith(".EC"))


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_jar.with_suffix(out_jar.suffix + ".tmp")
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            name = info.filename
            if name.endswith("/") or is_signature_file(name):
                continue
            data = replacements.get(name, zin.read(name))
            # Preserve ZIP_STORED for nested JiJ JARs (required by NeoForge JarInJar)
            comp = zipfile.ZIP_STORED if (name.startswith("META-INF/jarjar/") and name.endswith(".jar")) else info.compress_type
            entries[name] = (data, comp)
    with zipfile.ZipFile(tmp_out, "w") as zout:
        for name in sorted(entries.keys()):
            data, comp = entries[name]
            zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
            zi.compress_type = comp
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data)
    os.replace(tmp_out, out_jar)


def process_target(
    target: str,
    src_jar: pathlib.Path,
    out_jar: pathlib.Path,
    check_only: bool,
    work_root: pathlib.Path,
    classes_dir: pathlib.Path,
    asm_cp: str,
    java_exe: str,
) -> int:
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    in_dir = work_root / f"in_{target}"
    out_dir = work_root / f"out_{target}"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    wanted = set(TARGET_CLASSES[target])
    try:
        with zipfile.ZipFile(src_jar, "r") as zf:
            present = set(zf.namelist())
            for rel in sorted(wanted):
                if rel in present:
                    dest = in_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(rel))
    except zipfile.BadZipFile:
        sys.stderr.write(f"PRECOND_FAIL: invalid ZIP {src_jar}\n")
        return 2

    mode = "check" if check_only else "apply"
    cp = os.pathsep.join([str(classes_dir), asm_cp])
    proc = subprocess.run(
        [java_exe, "-cp", cp, "V21SmallJarsBatchPatcher", target, mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if proc.stdout:
        sys.stdout.write(proc.stdout)
    if proc.stderr:
        sys.stderr.write(proc.stderr)
    if proc.returncode != 0:
        return proc.returncode
    if check_only:
        return 0

    replacements: dict[str, bytes] = {}
    for p in sorted(out_dir.rglob("*.class")):
        rel = p.relative_to(out_dir).as_posix()
        replacements[rel] = p.read_bytes()

    if replacements:
        rewrite_jar_deterministic(src_jar, out_jar, replacements)
        print(f"PATCHED [{target}] {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
    else:
        if out_jar != src_jar:
            out_jar.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_jar, out_jar)
        print(f"ALREADY_PATCHED [{target}] -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Patch PR #304 small-JAR P0/P1 batch across 6 mod JARs.")
    ap.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precond fail)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    for key in TARGET_CLASSES:
        ap.add_argument(f"--{key}-jar", type=pathlib.Path, default=None)
        ap.add_argument(f"--{key}-out", type=pathlib.Path, default=None)
    args = ap.parse_args(argv)

    jobs: list[tuple[str, pathlib.Path, pathlib.Path]] = []
    for key in TARGET_CLASSES:
        src = getattr(args, f"{key}_jar")
        out = getattr(args, f"{key}_out")
        if src is not None:
            jobs.append((key, src, out if out is not None else src))
    if not jobs:
        sys.stderr.write("PRECOND_FAIL: specify at least one --<mod>-jar target\n")
        return 2

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")
    worst_rc = 0
    with tempfile.TemporaryDirectory(prefix="v21_small_jars_batch_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        for target, src, out in jobs:
            rc = process_target(target, src, out, args.check, work, classes_dir, asm_cp, java_exe)
            if rc == 2:
                return 2
            if rc != 0 and worst_rc == 0:
                worst_rc = rc
    return worst_rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
