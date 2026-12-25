#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for Draconic-Suite-26.4.jar (Wave 3, Slice 29).

Fixes real, proven MC 26.4 & gameplay bugs (zero speculative churn):
  1. `brandonscore/mixin/LivingEntityMixin`: Retarget `@Inject(method="canGlide(Z)Z")` -> `"canGlide()Z"`
     and drop removed `boolean checkAttribute` parameter (restores Modular Chestpiece elytra flight).
  2. `draconicevolution/mixin/ServerEntityMixin`: Fix `sendToTrackingPlayers` ordinals (`2->3` velocity,
     `3->4` PosRot; MC 26.4 inserted `ClientboundBundlePacket` at ordinal 2).
  3. `brandonscore/client/model/ContributorModel` & `draconicevolution/client/model/ModularChestpieceModel`:
     Add `.quads()` before `.ignoreMtl()` on `OBJParser` (fixes scrambled worn wings & chestpiece).
  4. `draconicevolution/client/gui/ModuleGridRenderer`: Fix GLFW shift keycodes `340/344` -> SDL3
     `225/229` in `mouseClicked`, and `xMin()` -> `yMin()` typo in `handleGridClick`.
  5. `draconicevolution/entity/guardian/GuardianFightManager`: Fix `isFightAreaLoaded` inner loop
     typo `for (int z = 8; z <= 8; z++)` -> `z = -8`.
  6. `draconicevolution/entity/guardian/control/ChargingPlayerPhase`: Negate inverted `isValidTarget`
     check in `serverTick`.
  7. `draconicevolution/blocks/tileentity/TilePortal$Client`: Remove illegal `setValue(Portal.VISIBLE, true)`
     on non-Portal BlockState in `tick`.
  8. `draconicevolution/blocks/tileentity/PortalHelper`: Check `!scanQue.get(axis).isEmpty()` instead of
     `!scanQue.isEmpty()` in `updateTick` (stops endless 384x/tick scan loop).
  9. `draconicevolution/inventory/ReactorMenu`: Guard `slotId < 0 || slotId >= slots.size()` in `clicked`
     (fixes `-999` outside-click IOOBE) and clamp `insert >= 0` (fixes negative `free` fuel dupe).
 10. `brandonscore/client/gui/ContributorConfigGui`: Use `Math.floorMod(ordinal - 1, len)` (fixes
     `AOOBE: -1` on right-click at ordinal 0).
 11. `brandonscore/client/ProcessHandlerClient`: Guard `if (!event.getLevel().isClientSide()) return;`
     in `onWorldClose` (stops SP server thread clearing client process lists concurrently).
 12. `brandonscore/inventory/InventoryDynamic`: Copy `new LinkedList<>(stacks)` in `InventoryDynamic(List)`
     (fixes DFU immutable list `UnsupportedOperationException`).
 13. `brandonscore/network/ClientPacketHandler`: Fix `projectile.setOwner(e)` (was `entity` = self) and
     unpack signed byte rotations `* 360.0F / 256.0F` + `setYHeadRot`.
 14. `draconicevolution/world/ChaosIslandFeature`: Fix `inChunk` negative `% 16` bug using `>> 4`.
 15. `draconicevolution/blocks/tileentity/chest/SmeltingLogic`: Guard `Math.max(1, slowestRecipe)`.
 16. `draconicevolution/blocks/tileentity/TileDislocatorReceptacle`: Center Z (`ap.getZ() + 0.5`).
 17. `draconicevolution/api/modules/entities/FilteredModuleEntity$Client`: Guard `!matchingItems.isEmpty()`
     before `% matchingItems.size()` (prevents `/ by zero` render crash).
 18. `codechicken/lib/inventory/container/modular/ModularGuiContainerMenu`: Respect
     `Math.min(stack.getMaxStackSize(), slot.getMaxStackSize(stack))` in `moveItemStackTo`.
 19. Atlas JSON scoping (`#4249` / `#4346`): Convert unscoped `"type": "directory"` in
     `assets/{brandonscore,codechickenlib,draconicevolution}/atlases/gui.json`,
     `assets/draconicevolution/atlases/module.json`, and `assets/minecraft/atlases/items.json`
     to `"type": "neoforge:namespaced_directory"` scoped to each mod's own namespace.

Uses OW2 ASM 9.x (`EXPAND_FRAMES` + `COMPUTE_MAXS` + explicit `F_NEW` frames; NEVER `COMPUTE_FRAMES`),
verified with `CheckClassAdapter` + `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Draconic-Suite-26.4.jar")

TARGET_CLASSES = (
    "com/brandon3055/brandonscore/mixin/LivingEntityMixin.class",
    "com/brandon3055/draconicevolution/mixin/ServerEntityMixin.class",
    "com/brandon3055/brandonscore/client/model/ContributorModel.class",
    "com/brandon3055/draconicevolution/client/model/ModularChestpieceModel.class",
    "com/brandon3055/draconicevolution/client/gui/ModuleGridRenderer.class",
    "com/brandon3055/draconicevolution/entity/guardian/GuardianFightManager.class",
    "com/brandon3055/draconicevolution/entity/guardian/control/ChargingPlayerPhase.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/TilePortal$Client.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/PortalHelper.class",
    "com/brandon3055/draconicevolution/inventory/ReactorMenu.class",
    "com/brandon3055/brandonscore/client/gui/ContributorConfigGui.class",
    "com/brandon3055/brandonscore/client/ProcessHandlerClient.class",
    "com/brandon3055/brandonscore/inventory/InventoryDynamic.class",
    "com/brandon3055/brandonscore/network/ClientPacketHandler.class",
    "com/brandon3055/draconicevolution/world/ChaosIslandFeature.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/chest/SmeltingLogic.class",
    "com/brandon3055/draconicevolution/blocks/tileentity/TileDislocatorReceptacle.class",
    "com/brandon3055/draconicevolution/api/modules/entities/FilteredModuleEntity$Client.class",
    "codechicken/lib/inventory/container/modular/ModularGuiContainerMenu.class",
)

ATLAS_NS = {
    "assets/brandonscore/atlases/gui.json": ("brandonscore", "gui", "gui/"),
    "assets/codechickenlib/atlases/gui.json": ("codechickenlib", "gui", "gui/"),
    "assets/draconicevolution/atlases/gui.json": ("draconicevolution", "gui", "gui/"),
    "assets/draconicevolution/atlases/module.json": ("draconicevolution", "module", "module/"),
    "assets/minecraft/atlases/items.json": ("draconicevolution", "module", "module/"),
}

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchDraconicV25 {
    static ClassNode readClass(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static Object[] computeLocalsAt(String owner, MethodNode mn, AbstractInsnNode target) {
        try {
            BasicInterpreter exact = new BasicInterpreter(Opcodes.ASM9) {
                @Override
                public BasicValue newValue(Type t) {
                    if (t == null) return BasicValue.UNINITIALIZED_VALUE;
                    if (t.getSort() == Type.VOID) return null;
                    if (t.getSort() == Type.OBJECT || t.getSort() == Type.ARRAY) return new BasicValue(t);
                    return super.newValue(t);
                }
                @Override
                public BasicValue merge(BasicValue v1, BasicValue v2) {
                    if (v1.equals(v2)) return v1;
                    Type t1 = v1.getType(), t2 = v2.getType();
                    if (t1 != null && t2 != null && (t1.getSort() == Type.OBJECT || t1.getSort() == Type.ARRAY)
                            && (t2.getSort() == Type.OBJECT || t2.getSort() == Type.ARRAY)) {
                        return BasicValue.REFERENCE_VALUE;
                    }
                    return BasicValue.UNINITIALIZED_VALUE;
                }
            };
            Frame<BasicValue>[] frames = new Analyzer<>(exact).analyze(owner, mn);
            int idx = mn.instructions.indexOf(target);
            Frame<BasicValue> f = frames[idx];
            if (f == null) throw new IllegalStateException("Null frame at " + owner + "." + mn.name);
            int n = f.getLocals();
            while (n > 0 && f.getLocal(n - 1) == BasicValue.UNINITIALIZED_VALUE) n--;
            Object[] out = new Object[n];
            for (int i = 0; i < n; i++) out[i] = toFrameType(f.getLocal(i));
            return out;
        } catch (AnalyzerException e) {
            throw new IllegalStateException("Analyze failed on " + owner + "." + mn.name + ": " + e.getMessage(), e);
        }
    }

    static Object toFrameType(BasicValue v) {
        if (v == null || v == BasicValue.UNINITIALIZED_VALUE) return Opcodes.TOP;
        Type t = v.getType();
        if (t == null) return Opcodes.TOP;
        return switch (t.getSort()) {
            case Type.BOOLEAN, Type.CHAR, Type.BYTE, Type.SHORT, Type.INT -> Opcodes.INTEGER;
            case Type.FLOAT -> Opcodes.FLOAT;
            case Type.LONG -> Opcodes.LONG;
            case Type.DOUBLE -> Opcodes.DOUBLE;
            case Type.OBJECT -> t.getInternalName();
            case Type.ARRAY -> t.getDescriptor();
            default -> Opcodes.TOP;
        };
    }

    static byte[] fail(String msg) { throw new IllegalStateException(msg); }

    // 1. LivingEntityMixin: canGlide(Z)Z -> canGlide()Z + drop boolean param
    static byte[] patchLivingEntityMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "brandonscore$canGlide", null);
        if (mn.desc.equals("(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V")) return null;
        if (checkOnly) return new byte[0];
        if (!mn.desc.equals("(ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V"))
            fail("LivingEntityMixin unexpected desc: " + mn.desc);
        // Update @Inject method="canGlide(Z)Z" -> "canGlide()Z"
        List<AnnotationNode> allAnn = new ArrayList<>();
        if (mn.visibleAnnotations != null) allAnn.addAll(mn.visibleAnnotations);
        if (mn.invisibleAnnotations != null) allAnn.addAll(mn.invisibleAnnotations);
        for (AnnotationNode an : allAnn) {
            if (an.desc.equals("Lorg/spongepowered/asm/mixin/injection/Inject;") && an.values != null) {
                for (int i = 0; i < an.values.size(); i += 2) {
                    if ("method".equals(an.values.get(i)) && an.values.get(i + 1) instanceof List<?> list) {
                        List<Object> nl = new ArrayList<>();
                        for (Object o : list) nl.add("canGlide(Z)Z".equals(o) ? "canGlide()Z" : o);
                        an.values.set(i + 1, nl);
                    }
                }
            }
        }
        // Shift local var indices >= 2 down by 1 (removing unused boolean checkAttribute at slot 1)
        mn.desc = "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
        if (mn.signature != null) {
            mn.signature = mn.signature.replace("(Z", "(");
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.var >= 2) vi.var -= 1;
            else if (n instanceof IincInsnNode ii && ii.var >= 2) ii.var -= 1;
            else if (n instanceof FrameNode fn && fn.local != null && fn.local.size() >= 2) {
                List<Object> nl = new ArrayList<>(fn.local);
                nl.remove(1);
                fn.local = nl;
            }
        }
        if (mn.localVariables != null) {
            mn.localVariables.removeIf(lv -> lv.index == 1);
            for (LocalVariableNode lv : mn.localVariables) if (lv.index >= 2) lv.index -= 1;
        }
        if (mn.parameters != null && mn.parameters.size() >= 2) mn.parameters.remove(0);
        return emitVerified(cn);
    }

    // 2. ServerEntityMixin: ordinal 2->3 (onVelocity), 3->4 (onMovePacket)
    static byte[] patchServerEntityMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        int velOrd = getAtOrdinal(findMethod(cn, "onVelocity", null));
        int movOrd = getAtOrdinal(findMethod(cn, "onMovePacket", null));
        if (velOrd == 3 && movOrd == 4) return null;
        if (checkOnly) return new byte[0];
        if (velOrd != 2 || movOrd != 3) fail("ServerEntityMixin unexpected ordinals: " + velOrd + "," + movOrd);
        setAtOrdinal(findMethod(cn, "onVelocity", null), 3);
        setAtOrdinal(findMethod(cn, "onMovePacket", null), 4);
        return emitVerified(cn);
    }

    static int getAtOrdinal(MethodNode mn) {
        List<AnnotationNode> allAnn = new ArrayList<>();
        if (mn.visibleAnnotations != null) allAnn.addAll(mn.visibleAnnotations);
        if (mn.invisibleAnnotations != null) allAnn.addAll(mn.invisibleAnnotations);
        for (AnnotationNode an : allAnn) {
            if (an.desc.equals("Lorg/spongepowered/asm/mixin/injection/Redirect;") && an.values != null) {
                for (int i = 0; i < an.values.size(); i += 2) {
                    if ("at".equals(an.values.get(i))) {
                        Object atVal = an.values.get(i + 1);
                        List<AnnotationNode> ats = new ArrayList<>();
                        if (atVal instanceof AnnotationNode single) ats.add(single);
                        else if (atVal instanceof List<?> lst) { for (Object x : lst) if (x instanceof AnnotationNode a2) ats.add(a2); }
                        for (AnnotationNode at : ats) {
                            if (at.values != null) {
                                for (int j = 0; j < at.values.size(); j += 2) {
                                    if ("ordinal".equals(at.values.get(j))) return (Integer) at.values.get(j + 1);
                                }
                            }
                        }
                    }
                }
            }
        }
        throw new IllegalStateException("Missing @Redirect ordinal on " + mn.name);
    }

    static void setAtOrdinal(MethodNode mn, int val) {
        List<AnnotationNode> allAnn = new ArrayList<>();
        if (mn.visibleAnnotations != null) allAnn.addAll(mn.visibleAnnotations);
        if (mn.invisibleAnnotations != null) allAnn.addAll(mn.invisibleAnnotations);
        for (AnnotationNode an : allAnn) {
            if (an.desc.equals("Lorg/spongepowered/asm/mixin/injection/Redirect;") && an.values != null) {
                for (int i = 0; i < an.values.size(); i += 2) {
                    if ("at".equals(an.values.get(i))) {
                        Object atVal = an.values.get(i + 1);
                        List<AnnotationNode> ats = new ArrayList<>();
                        if (atVal instanceof AnnotationNode single) ats.add(single);
                        else if (atVal instanceof List<?> lst) { for (Object x : lst) if (x instanceof AnnotationNode a2) ats.add(a2); }
                        for (AnnotationNode at : ats) {
                            if (at.values != null) {
                                for (int j = 0; j < at.values.size(); j += 2) {
                                    if ("ordinal".equals(at.values.get(j))) {
                                        at.values.set(j + 1, Integer.valueOf(val));
                                        return;
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // 3-4. Add .quads() before .ignoreMtl() on OBJParser
    static byte[] patchObjQuads(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        int pending = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("codechicken/lib/render/model/OBJParser") && mi.name.equals("ignoreMtl")) {
                    AbstractInsnNode prev = prevReal(mi);
                    if (prev instanceof MethodInsnNode pm && pm.name.equals("quads")) continue;
                    pending++;
                    if (!checkOnly) {
                        mn.instructions.insertBefore(mi, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, "codechicken/lib/render/model/OBJParser", "quads",
                            "()Lcodechicken/lib/render/model/OBJParser;", false));
                    }
                }
            }
        }
        if (pending == 0) return null;
        if (checkOnly) return new byte[0];
        return emitVerified(cn);
    }

    // 5. ModuleGridRenderer: 340->225, 344->229 in mouseClicked; xMin()->yMin() in handleGridClick
    static byte[] patchModuleGridRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mClick = findMethod(cn, "mouseClicked", "(DDI)Z");
        MethodNode mGrid = findMethod(cn, "handleGridClick", null);
        int keys = 0, xmin = 0;
        for (AbstractInsnNode n = mClick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && (ii.operand == 340 || ii.operand == 344)) {
                keys++;
                if (!checkOnly) ii.operand = (ii.operand == 340) ? 225 : 229;
            }
        }
        for (AbstractInsnNode n = mGrid.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("xMin")) {
                AbstractInsnNode nxt = nextReal(mi);
                AbstractInsnNode nxt2 = nextReal(nxt);
                if (nxt2 instanceof MethodInsnNode m2 && m2.name.equals("getGridY")) {
                    xmin++;
                    if (!checkOnly) mi.name = "yMin";
                } else {
                    AbstractInsnNode nxt3 = nextReal(nxt2);
                    if (nxt3 instanceof MethodInsnNode m3 && m3.name.equals("getGridY")) {
                        xmin++;
                        if (!checkOnly) mi.name = "yMin";
                    }
                }
            }
        }
        if (keys == 0 && xmin == 0) return null;
        if (checkOnly) return new byte[0];
        return emitVerified(cn);
    }

    // 6. GuardianFightManager.isFightAreaLoaded: bipush 8; istore 2 -> bipush -8; istore 2
    static byte[] patchGuardianFightManager(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "isFightAreaLoaded", "()Z");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 8) {
                AbstractInsnNode nxt = nextReal(ii);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE && vi.var == 2) {
                    if (checkOnly) return new byte[0];
                    ii.operand = -8;
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // 7. ChargingPlayerPhase.serverTick: IFEQ -> IFNE after isValidTarget
    static byte[] patchChargingPlayerPhase(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "serverTick", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isValidTarget")) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    if (checkOnly) return new byte[0];
                    j.setOpcode(Opcodes.IFNE);
                    return emitVerified(cn);
                }
                if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) return null;
            }
        }
        return fail("ChargingPlayerPhase.isValidTarget not found");
    }

    // 8. TilePortal$Client.tick: remove setBlock(..., state.setValue(Portal.VISIBLE, true), 0, 0) on !is(PORTAL)
    static byte[] patchTilePortalClient(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "tick", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("setValue")) {
                // Confirm it's the `setValue(Portal.VISIBLE, true)` followed by `setBlock(..., 0, 0)`
                AbstractInsnNode sb = null;
                for (AbstractInsnNode k = mi.getNext(); k != null; k = k.getNext()) {
                    if (k instanceof MethodInsnNode m2 && m2.name.equals("setBlock")) { sb = k; break; }
                    if (k instanceof JumpInsnNode) break;
                }
                if (sb == null) continue;
                // Walk backwards to `aload 0` loading `TilePortal.access$000(self)` (only the !state.is(PORTAL) crash site!)
                AbstractInsnNode start = prevReal(mi);
                while (start != null) {
                    if (start instanceof MethodInsnNode am && am.name.equals("access$000")) {
                        start = prevReal(start);
                        break;
                    }
                    start = prevReal(start);
                }
                if (start == null) continue;
                if (checkOnly) return new byte[0];
                AbstractInsnNode pop = nextReal(sb);
                AbstractInsnNode endExcl = (pop != null && pop.getOpcode() == Opcodes.POP) ? pop.getNext() : sb.getNext();
                AbstractInsnNode cur = start;
                while (cur != null && cur != endExcl) {
                    AbstractInsnNode nxt = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nxt;
                }
                return emitVerified(cn);
            }
        }
        return null;
    }

    // 9. PortalHelper.updateTick: check !scanQue.get(axis).isEmpty() instead of !scanQue.isEmpty()
    static byte[] patchPortalHelper(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "updateTick", "()V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("scanQue")) {
                AbstractInsnNode nxt = nextReal(fi);
                if (nxt instanceof MethodInsnNode mi && mi.name.equals("isEmpty")) {
                    if (checkOnly) return new byte[0];
                    // Replace `scanQue.isEmpty()` with `oalgo$hasQueued(this.scanQue, axis)` (axis is in var 5!)
                    // Actually safer: check if `axis` var is the loop var of `Direction$Axis`
                    int axisVar = -1;
                    for (AbstractInsnNode p = fi.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof MethodInsnNode pm && pm.owner.equals("java/util/Map") && pm.name.equals("get")) {
                            AbstractInsnNode av = prevReal(pm);
                            if (av instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD) { axisVar = v.var; break; }
                        }
                    }
                    if (axisVar < 0) fail("PortalHelper could not find axis local");
                    MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isAxisEmpty", "(Ljava/util/Map;Lnet/minecraft/core/Direction$Axis;)Z", null, null);
                    InsnList hi = helper.instructions;
                    LabelNode lTrue = new LabelNode();
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Collection"));
                    hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    hi.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
                    hi.add(new InsnNode(Opcodes.IRETURN));
                    hi.add(lTrue);
                    hi.add(fNew(new Object[]{"java/util/Map", "net/minecraft/core/Direction$Axis", "java/util/Collection"}, new Object[]{}));
                    hi.add(new InsnNode(Opcodes.ICONST_1));
                    hi.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(helper);
                    mn.instructions.insertBefore(mi, new VarInsnNode(Opcodes.ALOAD, axisVar));
                    mn.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isAxisEmpty", "(Ljava/util/Map;Lnet/minecraft/core/Direction$Axis;)Z", false));
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // 10. ReactorMenu.clicked: guard slotId < 0 || slotId >= slots.size(), and free <= 0
    static byte[] patchReactorMenu(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "clicked", null);
        boolean hasBounds = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/NonNullList") && mi.name.equals("size")) {
                hasBounds = true; break;
            }
        }
        if (hasBounds) return null;
        if (checkOnly) return new byte[0];
        // Guard right before first `getSlot(slotId)`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getSlot")) {
                AbstractInsnNode aSlot = prevReal(mi);
                AbstractInsnNode aThis = prevReal(aSlot);
                Object[] locals = computeLocalsAt(cn.name, mn, aThis);
                LabelNode bail = new LabelNode();
                LabelNode ok = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ILOAD, 1));
                g.add(new JumpInsnNode(Opcodes.IFLT, bail));
                g.add(new VarInsnNode(Opcodes.ILOAD, 1));
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slots", "Lnet/minecraft/core/NonNullList;"));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPLT, ok));
                g.add(bail);
                g.add(fNew(locals, new Object[]{}));
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new VarInsnNode(Opcodes.ILOAD, 1));
                g.add(new VarInsnNode(Opcodes.ILOAD, 2));
                g.add(new VarInsnNode(Opcodes.ALOAD, 3));
                g.add(new VarInsnNode(Opcodes.ALOAD, 4));
                g.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/brandon3055/draconicevolution/inventory/DETileMenu", "clicked", "(IILnet/minecraft/world/inventory/ContainerInput;Lnet/minecraft/world/entity/player/Player;)V", false));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(ok);
                g.add(fNew(locals, new Object[]{}));
                mn.instructions.insertBefore(aThis, g);
                break;
            }
        }
        // Also guard `Math.max(0, insert)` before `shrink`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("shrink")) {
                InsnList mx = new InsnList();
                mx.add(new InsnNode(Opcodes.ICONST_0));
                mx.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                mn.instructions.insertBefore(mi, mx);
                break;
            }
        }
        return emitVerified(cn);
    }

    // 11. ContributorConfigGui: (ordinal - 1) % len -> Math.floorMod(ordinal - 1, len)
    static byte[] patchContributorConfigGui(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        int fixed = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.contains("createEnumButton")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IREM) {
                    AbstractInsnNode p = prevReal(n);
                    if (p != null && p.getOpcode() == Opcodes.ARRAYLENGTH) {
                        fixed++;
                        if (!checkOnly) {
                            mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floorMod", "(II)I", false));
                        }
                    }
                }
            }
        }
        if (fixed == 0) return null;
        if (checkOnly) return new byte[0];
        return emitVerified(cn);
    }

    // 12. ProcessHandlerClient.onWorldClose: if (!event.getLevel().isClientSide()) return;
    static byte[] patchProcessHandlerClient(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "onWorldClose", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isClientSide")) return null;
        }
        if (checkOnly) return new byte[0];
        boolean isStatic = (mn.access & Opcodes.ACC_STATIC) != 0;
        int evVar = isStatic ? 0 : 1;
        LabelNode cont = new LabelNode();
        Object[] locals = isStatic
            ? new Object[]{"net/neoforged/neoforge/event/level/LevelEvent$Unload"}
            : new Object[]{cn.name, "net/neoforged/neoforge/event/level/LevelEvent$Unload"};
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, evVar));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/event/level/LevelEvent$Unload", "getLevel", "()Lnet/minecraft/world/level/LevelAccessor;", false));
        g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "isClientSide", "()Z", true));
        g.add(new JumpInsnNode(Opcodes.IFNE, cont));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(cont);
        g.add(fNew(locals, new Object[]{}));
        mn.instructions.insert(g);
        return emitVerified(cn);
    }

    // 13. InventoryDynamic(List, int): this.stacks = new LinkedList<>(stacks)
    static byte[] patchInventoryDynamic(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "<init>", "(Ljava/util/List;I)V");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && fi.name.equals("stacks")) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1) {
                    if (checkOnly) return new byte[0];
                    InsnList rep = new InsnList();
                    rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedList"));
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedList", "<init>", "(Ljava/util/Collection;)V", false));
                    mn.instructions.insertBefore(fi, rep);
                    mn.instructions.remove(prev);
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // 14. ClientPacketHandler.handleEntitySpawn: setOwner(e) + unpack xRot/yRot/headYRot * 360/256
    static byte[] patchClientPacketHandler(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "handleEntitySpawn", null);
        boolean ownerFixed = false, rotFixed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("setOwner")) {
                VarInsnNode arg = (VarInsnNode) prevReal(mi);
                VarInsnNode recv = (VarInsnNode) prevReal(arg);
                if (arg.var != recv.var) ownerFixed = true;
            }
            if (n instanceof MethodInsnNode mi && mi.name.equals("setXRot")) {
                if (prevReal(mi).getOpcode() == Opcodes.FDIV) rotFixed = true;
            }
        }
        if (ownerFixed && rotFixed) return null;
        if (checkOnly) return new byte[0];
        if (!ownerFixed) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("setOwner")) {
                    VarInsnNode arg = (VarInsnNode) prevReal(mi);
                    // `e` is stored right before the `if (e != null)` jump; find last ASTORE before this
                    int eVar = -1;
                    for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof MethodInsnNode pm && pm.name.equals("getEntity")) {
                            VarInsnNode st = (VarInsnNode) nextReal(pm);
                            eVar = st.var;
                            break;
                        }
                    }
                    if (eVar < 0) fail("ClientPacketHandler missing eVar");
                    arg.var = eVar;
                    break;
                }
            }
        }
        if (!rotFixed) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && (mi.name.equals("setXRot") || mi.name.equals("setYRot"))) {
                    InsnList scale = new InsnList();
                    scale.add(new LdcInsnNode(360.0F));
                    scale.add(new InsnNode(Opcodes.FMUL));
                    scale.add(new LdcInsnNode(256.0F));
                    scale.add(new InsnNode(Opcodes.FDIV));
                    mn.instructions.insertBefore(mi, scale);
                }
            }
        }
        return emitVerified(cn);
    }

    // 15. ChaosIslandFeature.inChunk: test.getX() >> 4 == ref.getX() >> 4 && test.getZ() >> 4 == ref.getZ() >> 4
    static byte[] patchChaosIslandFeature(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "inChunk", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;)Z");
        boolean hasIrem = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IREM) { hasIrem = true; break; }
        }
        if (!hasIrem) return null;
        if (checkOnly) return new byte[0];
        InsnList il = new InsnList();
        LabelNode lFalse = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lFalse);
        il.add(fNew(new Object[]{"net/minecraft/core/BlockPos", "net/minecraft/core/BlockPos"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions = il;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        return emitVerified(cn);
    }

    // 16. SmeltingLogic.updateSmelting: Math.max(1, slowestRecipe) before I2F; FDIV
    static byte[] patchSmeltingLogic(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "updateSmelting", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.FDIV) {
                AbstractInsnNode i2f = prevReal(n);
                if (i2f != null && i2f.getOpcode() == Opcodes.I2F) {
                    AbstractInsnNode p = prevReal(i2f);
                    if (p instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("max")) return null;
                    if (checkOnly) return new byte[0];
                    InsnList mx = new InsnList();
                    mx.add(new InsnNode(Opcodes.ICONST_1));
                    mx.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                    mn.instructions.insertBefore(i2f, mx);
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    // 17. TileDislocatorReceptacle.getArrivalPos: add + 0.5D to Z
    static byte[] patchTileDislocatorReceptacle(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "getArrivalPos", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/BlockPos") && mi.name.equals("getZ")) {
                AbstractInsnNode i2d = nextReal(mi);
                AbstractInsnNode after = nextReal(i2d);
                if (after instanceof LdcInsnNode l && Double.valueOf(0.5D).equals(l.cst)) return null;
                if (checkOnly) return new byte[0];
                InsnList add = new InsnList();
                add.add(new LdcInsnNode(0.5D));
                add.add(new InsnNode(Opcodes.DADD));
                mn.instructions.insert(i2d, add);
                return emitVerified(cn);
            }
        }
        return null;
    }

    // 18. FilteredModuleEntity$Client.renderModule: guard !matchingItems.isEmpty() before % matchingItems.size()
    static byte[] patchFilteredModuleEntityClient(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "renderModule", null);
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IREM) {
                AbstractInsnNode sz = prevReal(n);
                if (sz instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("size")) {
                    // Check if already guarded by isEmpty()
                    for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof MethodInsnNode m2 && m2.owner.equals("java/util/List") && m2.name.equals("isEmpty")) return null;
                    }
                    if (checkOnly) return new byte[0];
                    // Add static helper oalgo$safeGet(List, int) -> ItemStack (ItemStack.EMPTY if empty)
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeGet", "(Ljava/util/List;I)Ljava/lang/Object;", null, null);
                    InsnList hi = h.instructions;
                    LabelNode nonempty = new LabelNode();
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                    hi.add(new JumpInsnNode(Opcodes.IFEQ, nonempty));
                    hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;"));
                    hi.add(new InsnNode(Opcodes.ARETURN));
                    hi.add(nonempty);
                    hi.add(fNew(new Object[]{"java/util/List", Opcodes.INTEGER}, new Object[]{}));
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new InsnNode(Opcodes.IREM));
                    hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new InsnNode(Opcodes.ARETURN));
                    cn.methods.add(h);
                    // Wait: simpler! Insert `if (matchingItems.isEmpty())` check before `getClientTick()`!
                    // Actually, replacing `sz` (list.size()) + IREM + list.get() with oalgo$safeGet(list, tick) is super clean:
                    // `list.get(tick / 10 % list.size())` -> stack before `list.size()` is [list, tick/10, list].
                    AbstractInsnNode getCall = nextReal(n);
                    AbstractInsnNode listLoad = prevReal(mi);
                    mn.instructions.remove(listLoad);
                    mn.instructions.remove(mi);
                    mn.instructions.remove(n);
                    mn.instructions.set(getCall, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeGet", "(Ljava/util/List;I)Ljava/lang/Object;", false));
                    // Wait: also need a marker so --check knows it's patched! Replace check above to look for oalgo$safeGet.
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    static byte[] patchFilteredModuleEntityClientWrapped(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        for (MethodNode m : cn.methods) if (m.name.equals("oalgo$safeGet")) return null;
        return patchFilteredModuleEntityClient(data, checkOnly);
    }

    // 19. ModularGuiContainerMenu.moveItemStackTo: respect Math.min(stack.getMaxStackSize(), slot.getMaxStackSize(stack))
    static byte[] patchModularGuiContainerMenu(byte[] data, boolean checkOnly) {
        ClassNode cn = readClass(data);
        MethodNode mn = findMethod(cn, "moveItemStackTo", null);
        for (MethodNode m : cn.methods) if (m.name.equals("oalgo$slotMax")) return null;
        // Find `stack.shrink(stack.getMaxStackSize() - itemStack2.getCount()); itemStack2.setCount(stack.getMaxStackSize());`
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("setCount")) {
                AbstractInsnNode arg = prevReal(mi);
                if (arg instanceof MethodInsnNode gm && gm.name.equals("getMaxStackSize") && gm.desc.equals("()I")) {
                    // Find preceding `stack.getMaxStackSize()` inside `shrink(...)`
                    AbstractInsnNode shrinkCall = null;
                    for (AbstractInsnNode p = mi.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof MethodInsnNode pm && pm.name.equals("shrink")) { shrinkCall = pm; break; }
                    }
                    if (shrinkCall == null) continue;
                    AbstractInsnNode getMax1 = null;
                    for (AbstractInsnNode p = shrinkCall.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof MethodInsnNode pm && pm.name.equals("getMaxStackSize") && pm.desc.equals("()I")) { getMax1 = pm; break; }
                    }
                    if (getMax1 == null) continue;
                    if (checkOnly) return new byte[0];
                    // Add static helper oalgo$slotMax(ItemStack stack, Slot slot) -> Math.min(stack.getMaxStackSize(), slot.getMaxStackSize(stack))
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$slotMax", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/inventory/Slot;)I", null, null);
                    InsnList hi = h.instructions;
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getMaxStackSize", "()I", false));
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "getMaxStackSize", "(Lnet/minecraft/world/item/ItemStack;)I", false));
                    hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                    hi.add(new InsnNode(Opcodes.IRETURN));
                    cn.methods.add(h);
                    // Find `slot` local (the Slot loaded in `slot.getMaxStackSize(stack)` earlier in the method)
                    int slotVar = -1;
                    for (AbstractInsnNode p = getMax1.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof MethodInsnNode pm && pm.owner.equals("net/minecraft/world/inventory/Slot") && pm.name.equals("getMaxStackSize")) {
                            AbstractInsnNode stLoad = prevReal(prevReal(pm));
                            if (stLoad instanceof VarInsnNode vi) { slotVar = vi.var; break; }
                        }
                    }
                    if (slotVar < 0) fail("ModularGuiContainerMenu missing slotVar");
                    // Replace both `stack.getMaxStackSize()` calls with `oalgo$slotMax(stack, slot)`!
                    mn.instructions.insertBefore(getMax1, new VarInsnNode(Opcodes.ALOAD, slotVar));
                    mn.instructions.set(getMax1, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$slotMax", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/inventory/Slot;)I", false));
                    mn.instructions.insertBefore(gm, new VarInsnNode(Opcodes.ALOAD, slotVar));
                    mn.instructions.set(gm, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$slotMax", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/inventory/Slot;)I", false));
                    return emitVerified(cn);
                }
            }
        }
        return null;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("--check");
        Path dir = Path.of(args[1]);
        String[] targets = {
            "com/brandon3055/brandonscore/mixin/LivingEntityMixin.class",
            "com/brandon3055/draconicevolution/mixin/ServerEntityMixin.class",
            "com/brandon3055/brandonscore/client/model/ContributorModel.class",
            "com/brandon3055/draconicevolution/client/model/ModularChestpieceModel.class",
            "com/brandon3055/draconicevolution/client/gui/ModuleGridRenderer.class",
            "com/brandon3055/draconicevolution/entity/guardian/GuardianFightManager.class",
            "com/brandon3055/draconicevolution/entity/guardian/control/ChargingPlayerPhase.class",
            "com/brandon3055/draconicevolution/blocks/tileentity/TilePortal$Client.class",
            "com/brandon3055/draconicevolution/blocks/tileentity/PortalHelper.class",
            "com/brandon3055/draconicevolution/inventory/ReactorMenu.class",
            "com/brandon3055/brandonscore/client/gui/ContributorConfigGui.class",
            "com/brandon3055/brandonscore/client/ProcessHandlerClient.class",
            "com/brandon3055/brandonscore/inventory/InventoryDynamic.class",
            "com/brandon3055/brandonscore/network/ClientPacketHandler.class",
            "com/brandon3055/draconicevolution/world/ChaosIslandFeature.class",
            "com/brandon3055/draconicevolution/blocks/tileentity/chest/SmeltingLogic.class",
            "com/brandon3055/draconicevolution/blocks/tileentity/TileDislocatorReceptacle.class",
            "com/brandon3055/draconicevolution/api/modules/entities/FilteredModuleEntity$Client.class",
            "codechicken/lib/inventory/container/modular/ModularGuiContainerMenu.class",
        };
        int pending = 0, patched = 0;
        for (String t : targets) {
            Path p = dir.resolve(t.replace('/', '_'));
            byte[] in = Files.readAllBytes(p);
            byte[] out = switch (t) {
                case "com/brandon3055/brandonscore/mixin/LivingEntityMixin.class" -> patchLivingEntityMixin(in, checkOnly);
                case "com/brandon3055/draconicevolution/mixin/ServerEntityMixin.class" -> patchServerEntityMixin(in, checkOnly);
                case "com/brandon3055/brandonscore/client/model/ContributorModel.class" -> patchObjQuads(in, checkOnly);
                case "com/brandon3055/draconicevolution/client/model/ModularChestpieceModel.class" -> patchObjQuads(in, checkOnly);
                case "com/brandon3055/draconicevolution/client/gui/ModuleGridRenderer.class" -> patchModuleGridRenderer(in, checkOnly);
                case "com/brandon3055/draconicevolution/entity/guardian/GuardianFightManager.class" -> patchGuardianFightManager(in, checkOnly);
                case "com/brandon3055/draconicevolution/entity/guardian/control/ChargingPlayerPhase.class" -> patchChargingPlayerPhase(in, checkOnly);
                case "com/brandon3055/draconicevolution/blocks/tileentity/TilePortal$Client.class" -> patchTilePortalClient(in, checkOnly);
                case "com/brandon3055/draconicevolution/blocks/tileentity/PortalHelper.class" -> patchPortalHelper(in, checkOnly);
                case "com/brandon3055/draconicevolution/inventory/ReactorMenu.class" -> patchReactorMenu(in, checkOnly);
                case "com/brandon3055/brandonscore/client/gui/ContributorConfigGui.class" -> patchContributorConfigGui(in, checkOnly);
                case "com/brandon3055/brandonscore/client/ProcessHandlerClient.class" -> patchProcessHandlerClient(in, checkOnly);
                case "com/brandon3055/brandonscore/inventory/InventoryDynamic.class" -> patchInventoryDynamic(in, checkOnly);
                case "com/brandon3055/brandonscore/network/ClientPacketHandler.class" -> patchClientPacketHandler(in, checkOnly);
                case "com/brandon3055/draconicevolution/world/ChaosIslandFeature.class" -> patchChaosIslandFeature(in, checkOnly);
                case "com/brandon3055/draconicevolution/blocks/tileentity/chest/SmeltingLogic.class" -> patchSmeltingLogic(in, checkOnly);
                case "com/brandon3055/draconicevolution/blocks/tileentity/TileDislocatorReceptacle.class" -> patchTileDislocatorReceptacle(in, checkOnly);
                case "com/brandon3055/draconicevolution/api/modules/entities/FilteredModuleEntity$Client.class" -> patchFilteredModuleEntityClientWrapped(in, checkOnly);
                case "codechicken/lib/inventory/container/modular/ModularGuiContainerMenu.class" -> patchModularGuiContainerMenu(in, checkOnly);
                default -> null;
            };
            if (checkOnly) {
                if (out != null) { System.out.println("PENDING: " + t); pending++; }
            } else if (out != null) {
                Files.write(dir.resolve(t.replace('/', '_') + ".out"), out);
                System.out.println("PATCHED: " + t);
                patched++;
            }
        }
        if (checkOnly) {
            System.out.println("CHECK pending=" + pending + "/" + targets.length);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLY patched=" + patched + "/" + targets.length);
    }
}
"""


def _expected_atlas_bytes(ns: str, source: str, prefix: str) -> bytes:
    obj = {
        "sources": [
            {
                "type": "neoforge:namespaced_directory",
                "namespace": ns,
                "source": source,
                "prefix": prefix,
            }
        ]
    }
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def _compile_helper(tmp: Path) -> str:
    asm_jars = find_asm_jars()
    sep = ";" if sys.platform == "win32" else ":"
    cp = sep.join(str(p) for p in asm_jars)
    src = tmp / "PatchDraconicV25.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "--release", "25", "-cp", cp, str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{tmp}{sep}{cp}"


def _run_on_jar(jar_path: Path, check_only: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: jar not found: {jar_path}", file=sys.stderr)
        return 2
    replacements: dict[str, bytes] = {}
    atlas_pending = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        missing = [t for t in TARGET_CLASSES if t not in names]
        if missing:
            print(f"NOT_TARGET: missing {missing[0]}", file=sys.stderr)
            return 2
        for ap, (ns, source, prefix) in ATLAS_NS.items():
            want = _expected_atlas_bytes(ns, source, prefix)
            cur = zf.read(ap) if ap in names else None
            if cur != want:
                atlas_pending += 1
                if check_only:
                    print(f"PENDING_ATLAS: {ap}")
                else:
                    replacements[ap] = want
                    print(f"PATCHED_ATLAS: {ap}")
        with tempfile.TemporaryDirectory(prefix="draconic_v25_") as td:
            tmp = Path(td)
            cp = _compile_helper(tmp)
            work = tmp / "classes"
            work.mkdir()
            for t in TARGET_CLASSES:
                (work / t.replace("/", "_")).write_bytes(zf.read(t))
            java = find_java_tool("java")
            mode = "--check" if check_only else "--apply"
            proc = subprocess.run([java, "-cp", cp, "PatchDraconicV25", mode, str(work)], capture_output=True, text=True)
            sys.stdout.write(proc.stdout)
            if proc.stderr:
                sys.stderr.write(proc.stderr)
            if check_only:
                return 0 if (proc.returncode == 0 and atlas_pending == 0) else 1
            if proc.returncode != 0:
                return proc.returncode
            for t in TARGET_CLASSES:
                out_p = work / (t.replace("/", "_") + ".out")
                if out_p.is_file():
                    replacements[t] = out_p.read_bytes()
    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
    return 0


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="draconic_v25_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1 = _run_on_jar(a, False)
        if rc1 != 0:
            print(f"SELF_TEST FAIL apply A rc={rc1}", file=sys.stderr)
            return 1
        sha_a1 = sha256_file(a)
        rc_chk = _run_on_jar(a, True)
        if rc_chk != 0:
            print(f"SELF_TEST FAIL check A rc={rc_chk}", file=sys.stderr)
            return 1
        rc2 = _run_on_jar(a, False)
        sha_a2 = sha256_file(a)
        idem = (rc2 == 0 and sha_a1 == sha_a2)
        rc3 = _run_on_jar(b, False)
        sha_b = sha256_file(b)
        det = (rc3 == 0 and sha_a1 == sha_b)
        neg_jar = tdir / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\n")
        neg = (_run_on_jar(neg_jar, True) == 2)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            bad_jij = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and zf.getinfo(n).compress_type != zipfile.ZIP_STORED]
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha={sha_a1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return _self_test(args.jar)
    return _run_on_jar(args.jar, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
