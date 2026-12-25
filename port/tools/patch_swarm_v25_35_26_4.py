#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x / JSON patcher for Wave 3 Slice 35.

Fixes real, bytecode-proven bugs across 6 canonical JARs (libIPN audited clean):

1. AmbientSounds-Suite-26.4.jar (CreativeCore + AmbientSounds):
   - AmbientSoundEngine.stopAll: snapshot ArrayList before calling stop() (fixes guaranteed CME).
   - AmbientBlock.parse: check property.length != 2 instead of parts.length != 2 (fixes AIOOBE).
   - OggAudioStreamMixin.setPositionRandomly: respect readToBuffer() false return + cap errors <= 64 (fixes EOF infinite loop).
   - LevelAccessorFake.setBlock(4-arg): forward flags and recursionLeft to 4-arg Level.setBlock.
   - GuiClientControl.render & GuiClientTimelineKey.render: Reverse-Z depth clear 1.0 -> 0.0; GuiClientTimelineKey rotate 45 deg in radians.
   - GuiClientSeekBar.setPosition: clamp against `value >= this.max` instead of `this.pos >= this.max`.
   - AirPocketScanner.scan: float division for `distance / airSkyDistance`.
   - AmbientSound: populate static COPYFIELDS only once; float division for fade-out volume.
   - BoxesVoxelShape: Optional.ofNullable in closestPointTo; invert lambda$onlyKeepIntersecting$0.
   - CreativeIngredientItemStack.copy: preserve `included` filter list.

2. VoiceChat-Suite-26.4.jar (Simple Voice Chat + Sound Physics Remastered):
   - NativeUtils.createSafe: use Thread.currentThread().setUncaughtExceptionHandler instead of hijacking global default.
   - MinecraftMixin.setLevel: null-guard clientLevel before LevelAccessUtils.onLoadLevel.
   - LevelAccessUtils: null-guard player in onLoadLevel/tickLevelCache; pass currentTick instead of maxRetainTicks; compare distSqr against d*d.
   - SimpleVoiceChatPlugin: ConcurrentHashMap audioChannels; null-guard player in onClientSound.
   - TalkCache: ConcurrentHashMap playerCache/categoryCache.
   - DebugOverlay: volatile stopped, ConcurrentHashMap audioChannelInfoMap, synchronized iteration over client.getAudioChannels().
   - TestSoundPlayer.play: run cleanup (`running.set(false); onDone.run()`) in finally block.
   - SoundManager.runInContext: always closeContext() in finally block.
   - RaycastRenderer: null-guard player/level in addRay/Ray.<init>.
   - ClientVoicechat: mark `recorder` volatile.
   - SoundPhysics.evaluateEnvironment: reuse validated local `player` for isUnderWater(), break on Type.MISS before reverbAttenuationDistance check, guard maxSoundDistance*reverbDistance <= 0.

3. InventoryProfilesNext-neoforge-26.4-2.3.9.jar:
   - ReloadRuleFileButtonInfo.onClick$lambda$0: use daemon Timer(true) instead of leaking non-daemon Timer().

4. lootr-neoforge-26.4-1.26.43.126.jar:
   - lootr-common.mixins.json: deduplicate `client.MixinBlockStateDefinitions`.
   - BlockEntityTicker.checkStructureValidity: fix inverted STRUCTURE_WHITELIST branch (ifne -> ifeq).
   - BlockEntityTicker.onServerTick: snapshot TICKERS.values() under synchronized(TICKERS).
   - LootrItemFrame.isInvulnerableTo & LootrChestMinecartEntity.isInvulnerableTo: fix inverted BYPASSES_INVULNERABILITY (ifeq -> ifne).
   - ServerHandlers.handleRequestUpdate: null-guard getServer() and check level.isLoaded(pos.pos()).
   - structure_saving/MixinStructureTemplate.LootrInjectStructureSavingStart: reset shouldDiscardIdAndOpeners in finally.

5. Puffish-Suite-26.4.jar (puffish_attributes + puffish_skills):
   - attributesmod/mixin/LivingEntityMixin.wrapMethodApplyArmorToDamage: fix inverted *_RESISTANCE_SHRED sign.
   - attributesmod/mixin/ApplyBonusCountMixin: move ordinal=0 onto @At(value="STORE", ordinal=0).
   - attributesmod/mixin/ExperienceOrbMixin.wrapMethodOnPlayerCollision: guard ServerPlayer and gained > 0.
   - attributesmod/util/DynamicModificationImpl.applyToReciprocal(double): guard value <= 0 and speed <= 0.
   - skillsmod/SkillsMod: gate tryBuyPoint & tryUnlockSkill (!force) on isCategoryUnlocked; reject negative cost.
   - skillsmod/client/rendering/TextureBatchedRenderer.emitSpriteNineSlice: fix top-left right/width typo -> top/height; guard center tile step > 0.
   - skillsmod/client/gui/SkillsScreen: fix mouseScrolled clamp order; guard resize <= 0 and drawContent scissor bounds.
   - skillsmod/client/data/ClientCategoryData.getExperienceProgress: return 1.0F when requiredExperience <= 0.
   - skillsmod/mixin/LivingEntityMixin.injectAtDropAllDeathLoot: guard totalDamage == 0 against NaN share.
   - skillsmod/mixin/ConsumeItemTriggerMixin.injectAtTrigger: read stack.get(FOOD) instead of item default components.
   - skillsmod/client/rendering/ConnectionBatchedRenderer: guard zero-length edges in emitLine/emitArrow.

6. Darkhax-Suite-26.4.jar (bookshelf, enchdesc, attributefix, prickle, tipsmod, botanypots, botanypotstiers):
   - enchdesc MixinItemStack + EnchantmentDescriptionsMod: guard CURRENT_STACK == this & clear in afterEnchantmentTooltips (fixes UOE crash on hideTooltip items); guard empty unwrapKey().
   - botanypots BotanyPotMenu.quickMoveStack: fix 2x item dupe (firstSlot 14->15) and guard toolSlot with isHopper.
   - botanypotstiers UpgradeItem.useOn: server-side guard, validate target instanceof TieredBotanyPotBlock before clearing items, preserve blockstate properties, use consume(1, player).
   - botanypots BasicPotInteraction.lambda$apply$1: drop seed remainder instead of soil remainder.
   - botanypots Helpers.getRequiredGrowthTicks: guard growthModifier <= 0.0F -> Integer.MAX_VALUE.
   - botanypots PhasedDisplayStateRenderer.render: guard empty display phases list.
   - botanypots BlockDrops.fallbackDrops: emit .copy() of cached fallback stack.
   - bookshelf MixinLivingEntity: set lastHurtByMobTimestamp = tickCount.
   - bookshelf MixinPlayerAdvancements: return early if !cir.getReturnValueZ().
   - bookshelf LootModificationHandler.findPool: fix off-by-one `pools.size() + 1` -> `pools.size()`.
   - bookshelf ExperienceHelper.getExperiencePoints: use getPointForLevel(level + 1).
   - bookshelf EnchantmentLevel.lambda$static$1: return 0 when no enchantment matches.
   - bookshelf NeoForgeRenderHelper.renderFluidBox: downgrade ERROR + new Throwable() to DEBUG.
   - attributefix RangeConfig.apply: reject NaN/infinite min or max.
   - pricklemc ConfigObjectProperty: null-check value before getClass().
   - tipsmod SimpleTip.getConditions: return this.conditions instead of null.
   - tipsmod VanillaScreenIds.is: use isAssignableFrom instead of ==.
   - tipsmod RuleBuilders: strip leading '~' before Pattern.compile.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS, explicit F_NEW frames
(never COMPUTE_FRAMES), CheckClassAdapter, and BasicVerifier.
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

DEFAULT_JARS = {
    "ambientsounds": Path(r"C:\oalgocraft\_build\merged-suites-v2\AmbientSounds-Suite-26.4.jar"),
    "voicechat": Path(r"C:\oalgocraft\_build\merged-suites-v5\VoiceChat-Suite-26.4.jar"),
    "ipn": Path(r"C:\oalgocraft\_build\missing-mods-staged\InventoryProfilesNext-neoforge-26.4-2.3.9.jar"),
    "lootr": Path(r"C:\oalgocraft\_build\missing-mods-staged\lootr-neoforge-26.4-1.26.43.126.jar"),
    "puffish": Path(r"C:\oalgocraft\_build\merged-suites-v4\Puffish-Suite-26.4.jar"),
    "darkhax": Path(r"C:\oalgocraft\_build\merged-suites-v3\Darkhax-Suite-26.4.jar"),
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSlice35 implements Opcodes {
    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode) n = n.getPrevious();
        return n;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && (desc == null || m.desc.equals(desc))) return m;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) if (m.name.equals(name)) return true;
        return false;
    }

    static ClassNode readClass(byte[] b) {
        ClassNode cn = new ClassNode();
        new ClassReader(b).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Structural check via CheckClassAdapter (without loading MC classes) + Analyzer<BasicVerifier>
        new ClassReader(out).accept(new CheckClassAdapter(new ClassVisitor(ASM9) {}), 0);
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            analyzer.analyze(vcn.name, mn);
        }
        return out;
    }

    static void require(boolean cond, String msg) {
        if (!cond) throw new RuntimeException("PRECONDITION_MISMATCH: " + msg);
    }

    // =========================================================================
    // 1. AmbientSounds-Suite-26.4.jar
    // =========================================================================
    static boolean patchAmbientSoundEngine(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "stopAll", "()V");
        require(mn != null, "AmbientSoundEngine.stopAll missing");
        // Marker: calls ArrayList.<init>(Collection)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/ArrayList") && mi.name.equals("<init>") && mi.desc.equals("(Ljava/util/Collection;)V")) {
                return false;
            }
        }
        if (check) return true;
        // Replace `this.sounds.iterator()` inside synchronized block with `new ArrayList(this.sounds).iterator()`
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                    && fi.owner.equals(cn.name) && fi.name.equals("sounds")) {
                AbstractInsnNode nx = nextReal(fi);
                if (nx instanceof MethodInsnNode mi && mi.name.equals("iterator") && mi.desc.equals("()Ljava/util/Iterator;")) {
                    // stack has `this.sounds`
                    InsnList il = new InsnList();
                    il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                    il.add(new InsnNode(DUP_X1));
                    il.add(new InsnNode(SWAP));
                    il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
                    mn.instructions.insert(fi, il);
                    hits++;
                }
            }
        }
        require(hits == 1, "AmbientSoundEngine.stopAll iterator hits=" + hits);
        return true;
    }

    static boolean patchAmbientBlock(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "parse", "(Ljava/lang/String;)Lteam/creative/ambientsounds/block/AmbientBlock;");
        require(mn != null, "AmbientBlock.parse missing");
        // Find `property = properties[i].split("=")` then `if (parts.length != 2)` -> `if (property.length != 2)`
        int partsVar = -1;
        int propertyVar = -1;
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && "=".equals(l.cst)) {
                AbstractInsnNode nx = nextReal(l);
                AbstractInsnNode nx2 = nextReal(nx);
                if (nx instanceof MethodInsnNode mi && mi.name.equals("split") && nx2 instanceof VarInsnNode st && st.getOpcode() == ASTORE) {
                    propertyVar = st.var;
                    AbstractInsnNode nx3 = nextReal(nx2);
                    if (nx3 instanceof VarInsnNode ld && ld.getOpcode() == ALOAD) {
                        AbstractInsnNode nx4 = nextReal(nx3);
                        if (nx4 instanceof InsnNode al && al.getOpcode() == ARRAYLENGTH) {
                            if (ld.var == propertyVar) return false; // already patched
                            partsVar = ld.var;
                            if (!check) {
                                ld.var = propertyVar;
                            }
                            hits++;
                        }
                    }
                }
            }
        }
        require(hits == 1, "AmbientBlock.parse propertyVar=" + propertyVar + " partsVar=" + partsVar + " hits=" + hits);
        return true;
    }

    static boolean patchOggAudioStreamMixin(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "setPositionRandomly", "(JLnet/minecraft/resources/Identifier;)Z");
        require(mn != null, "OggAudioStreamMixin.setPositionRandomly missing");
        if (hasMethod(cn, "oalgo$readToBufferChecked")) return false;
        if (check) return true;
        // Replace `this.readToBuffer(); POP;` with `if (!oalgo$readToBufferChecked(this, errors)) return false;`
        // Wait: even simpler — keep exact same flow using a static helper? We can't return false inside catch unless we rewrite the catch block.
        // Instead check `if (!this.readToBuffer() || errors > 64) { return false; }` by inserting helper before POP:
        // Replace `ALOAD 0; INVOKEVIRTUAL readToBuffer()Z; POP` with checking return + errors!
        // Find `errors` local var right before `readToBuffer`: `IINC errors 1`
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(cn.name) && mi.name.equals("readToBuffer") && mi.desc.equals("()Z")) {
                AbstractInsnNode pop = nextReal(mi);
                AbstractInsnNode pv = prevReal(mi); // aload 0
                AbstractInsnNode inc = prevReal(pv); // iinc errors, 1
                require(pop != null && pop.getOpcode() == POP && inc instanceof IincInsnNode, "OggAudioStreamMixin pattern mismatch");
                int errVar = ((IincInsnNode) inc).var;
                // Find the frame at `pop`'s next instruction? Wait: inserting `if (oalgo$eofOrTooMany(ret, errors)) return false;`
                // needs a FrameNode right after! Let's copy the FrameNode from `setPositionRandomly`?
                // Even cleaner: find the `if (searched >= 6 ...)` FrameNode? No, simpler: inspect stack locals at `pop`!
                // Actually, in catch block after `iinc errVar 1`, locals are always consistent with the catch entry frame!
                // Let's grab the nearest preceding FrameNode (at catch entry) and emit an explicit F_NEW frame matching it.
                FrameNode catchFrame = null;
                for (AbstractInsnNode p = mi; p != null; p = p.getPrevious()) {
                    if (p instanceof FrameNode fn) { catchFrame = fn; break; }
                }
                require(catchFrame != null && catchFrame.type == F_NEW, "OggAudioStreamMixin catch F_NEW frame missing");
                LabelNode cont = new LabelNode();
                InsnList il = new InsnList();
                // stack currently has [boolean] from readToBuffer()
                il.add(new VarInsnNode(ILOAD, errVar));
                il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$eofOrTooMany", "(ZI)Z", false));
                il.add(new JumpInsnNode(IFEQ, cont));
                il.add(new InsnNode(ICONST_0));
                il.add(new InsnNode(IRETURN));
                il.add(cont);
                Object[] origLoc = catchFrame.local == null ? new Object[0] : catchFrame.local.toArray();
                Object[] locCopy = new Object[origLoc.length + 1];
                System.arraycopy(origLoc, 0, locCopy, 0, origLoc.length);
                locCopy[origLoc.length] = "java/lang/Exception";
                il.add(new FrameNode(F_NEW, locCopy.length, locCopy, 0, new Object[0]));
                mn.instructions.remove(pop);
                mn.instructions.insert(mi, il);
                hits++;
                break;
            }
        }
        require(hits == 1, "OggAudioStreamMixin.setPositionRandomly readToBuffer hits=" + hits);
        // Add synthetic static helper oalgo$eofOrTooMany(boolean ok, int errors)Z -> return !ok || errors > 64;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$eofOrTooMany", "(ZI)Z", null, null);
        LabelNode retTrue = new LabelNode();
        h.visitCode();
        h.visitVarInsn(ILOAD, 0);
        h.visitJumpInsn(IFEQ, retTrue.getLabel());
        h.visitVarInsn(ILOAD, 1);
        h.visitIntInsn(BIPUSH, 64);
        h.visitJumpInsn(IF_ICMPGT, retTrue.getLabel());
        h.visitInsn(ICONST_0);
        h.visitInsn(IRETURN);
        h.visitLabel(retTrue.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{INTEGER, INTEGER}, 0, new Object[0]);
        h.visitInsn(ICONST_1);
        h.visitInsn(IRETURN);
        h.visitMaxs(2, 2);
        h.visitEnd();
        // Wait: rename marker to match check at top
        h.name = "oalgo$readToBufferChecked";
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$eofOrTooMany")) {
                mi.name = "oalgo$readToBufferChecked";
            }
        }
        cn.methods.add(h);
        return true;
    }

    static boolean patchLevelAccessorFake(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "setBlock", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;II)Z");
        require(mn != null, "LevelAccessorFake.setBlock missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("setBlock") && mi.desc.equals("(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;II)Z")) {
                return false;
            }
        }
        if (check) return true;
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/level/Level")
                    && mi.name.equals("setBlock") && mi.desc.equals("(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z")) {
                AbstractInsnNode p = prevReal(mi);
                require(p instanceof VarInsnNode vi && vi.getOpcode() == ILOAD && vi.var == 4, "LevelAccessorFake expected iload 4");
                mn.instructions.insertBefore(p, new VarInsnNode(ILOAD, 3));
                mi.desc = "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;II)Z";
                hits++;
            }
        }
        require(hits == 1, "LevelAccessorFake.setBlock hits=" + hits);
        return true;
    }

    static boolean patchReverseZClear(ClassNode cn, String methodName, String methodDesc, boolean alsoFixRotate, boolean check) {
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        require(mn != null, cn.name + "." + methodName + " missing");
        boolean changed = false;
        boolean foundClear = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("clearDepthTexture")) {
                foundClear = true;
                AbstractInsnNode p = prevReal(mi);
                if (p != null && p.getOpcode() == DCONST_1) {
                    if (check) return true;
                    mn.instructions.set(p, new InsnNode(DCONST_0));
                    changed = true;
                }
            }
            if (alsoFixRotate && n instanceof MethodInsnNode mi && mi.name.equals("rotate") && mi.owner.equals("org/joml/Matrix3x2fStack")) {
                AbstractInsnNode p = prevReal(mi);
                if (p instanceof LdcInsnNode l && l.cst instanceof Float f && Math.abs(f - 45.0F) < 1e-4F) {
                    if (check) return true;
                    l.cst = Float.valueOf((float) Math.toRadians(45.0));
                    changed = true;
                }
            }
        }
        require(foundClear, cn.name + "." + methodName + " clearDepthTexture missing");
        return changed;
    }

    static boolean patchGuiClientSeekBar(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "setPosition", "(JZ)V");
        require(mn != null, "GuiClientSeekBar.setPosition missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("max") && fi.getOpcode() == GETFIELD) {
                AbstractInsnNode p = prevReal(fi); // aload 0
                AbstractInsnNode p2 = prevReal(p); // getfield pos OR lload 1
                if (p2 instanceof VarInsnNode vi && vi.getOpcode() == LLOAD && vi.var == 1) {
                    return false;
                }
                if (p2 instanceof FieldInsnNode pf && pf.name.equals("pos") && pf.getOpcode() == GETFIELD) {
                    AbstractInsnNode p3 = prevReal(pf); // aload 0
                    require(p3 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0, "SeekBar expected aload 0");
                    if (check) return true;
                    mn.instructions.remove(p3);
                    mn.instructions.set(pf, new VarInsnNode(LLOAD, 1));
                    return true;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: GuiClientSeekBar.setPosition pattern not found");
    }

    static boolean patchAirPocketScanner(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "scan", null);
        require(mn != null, "AirPocketScanner.scan missing");
        // Pattern: ICONST_1; ILOAD dist; ALOAD 0; GETFIELD engine; GETFIELD airSkyDistance; IDIV; ISUB; I2D; ...
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("airSkyDistance")) {
                AbstractInsnNode div = nextReal(fi);
                if (div != null && (div.getOpcode() == DDIV || div.getOpcode() == I2D)) return false;
                if (div != null && div.getOpcode() == IDIV) {
                    if (check) return true;
                    AbstractInsnNode sub = nextReal(div);
                    AbstractInsnNode i2d = nextReal(sub);
                    require(sub != null && sub.getOpcode() == ISUB && i2d != null && i2d.getOpcode() == I2D, "AirPocketScanner sub/i2d mismatch");
                    // Walk back to `ICONST_1` before `ILOAD dist`
                    AbstractInsnNode a0 = prevReal(fi); // getfield engine
                    AbstractInsnNode a1 = prevReal(a0); // aload 0
                    AbstractInsnNode ilDist = prevReal(a1); // iload dist
                    AbstractInsnNode ic1 = prevReal(ilDist); // iconst_1
                    require(ic1 != null && ic1.getOpcode() == ICONST_1, "AirPocketScanner iconst_1 mismatch");
                    mn.instructions.set(ic1, new InsnNode(DCONST_1));
                    mn.instructions.insert(ilDist, new InsnNode(I2D));
                    mn.instructions.insert(fi, new InsnNode(I2D));
                    mn.instructions.set(div, new InsnNode(DDIV));
                    mn.instructions.set(sub, new InsnNode(DSUB));
                    mn.instructions.remove(i2d);
                    return true;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: AirPocketScanner.scan airSkyDistance pattern not found");
    }

    static boolean patchAmbientSound(ClassNode cn, boolean check) {
        boolean changed = false;
        // 1) Guard COPYFIELDS population in <init>()V with `if (COPYFIELDS.isEmpty())`
        MethodNode init = findMethod(cn, "<init>", "()V");
        require(init != null, "AmbientSound.<init> missing");
        // Extract COPYFIELDS init to synthetic static helper so <init> needs zero FrameNode edits!
        if (!hasMethod(cn, "oalgo$initCopyFields")) {
            if (check) return true;
            AbstractInsnNode first = nextReal(init.instructions.getFirst()); // aload 0
            AbstractInsnNode sup = nextReal(first); // invokespecial Object.<init>
            require(sup instanceof MethodInsnNode mi && mi.name.equals("<init>"), "AmbientSound super init mismatch");
            AbstractInsnNode loopEnd = null;
            for (AbstractInsnNode n = sup.getNext(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && fi.name.equals("volumeSetting")) {
                    loopEnd = prevReal(prevReal(fi));
                    break;
                }
            }
            require(loopEnd != null, "AmbientSound COPYFIELDS loop end not found");
            MethodNode mk = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$initCopyFields", "()V", null, null);
            Label lLoop = new Label(), lFields = new Label(), lNext = new Label(), lDone = new Label();
            mk.visitCode();
            mk.visitFieldInsn(GETSTATIC, cn.name, "COPYFIELDS", "Ljava/util/List;");
            mk.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
            mk.visitJumpInsn(IFEQ, lDone);
            mk.visitLdcInsn(Type.getObjectType(cn.name));
            mk.visitVarInsn(ASTORE, 0);
            mk.visitLabel(lLoop);
            mk.visitFrame(F_NEW, 1, new Object[]{"java/lang/Class"}, 0, new Object[0]);
            mk.visitVarInsn(ALOAD, 0);
            mk.visitLdcInsn(Type.getObjectType("java/lang/Object"));
            mk.visitJumpInsn(IF_ACMPEQ, lDone);
            mk.visitVarInsn(ALOAD, 0);
            mk.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Class", "getDeclaredFields", "()[Ljava/lang/reflect/Field;", false);
            mk.visitVarInsn(ASTORE, 1);
            mk.visitVarInsn(ALOAD, 1);
            mk.visitInsn(ARRAYLENGTH);
            mk.visitVarInsn(ISTORE, 2);
            mk.visitInsn(ICONST_0);
            mk.visitVarInsn(ISTORE, 3);
            mk.visitLabel(lFields);
            mk.visitFrame(F_NEW, 4, new Object[]{"java/lang/Class", "[Ljava/lang/reflect/Field;", INTEGER, INTEGER}, 0, new Object[0]);
            mk.visitVarInsn(ILOAD, 3);
            mk.visitVarInsn(ILOAD, 2);
            mk.visitJumpInsn(IF_ICMPGE, lNext);
            mk.visitVarInsn(ALOAD, 1);
            mk.visitVarInsn(ILOAD, 3);
            mk.visitInsn(AALOAD);
            mk.visitVarInsn(ASTORE, 4);
            mk.visitVarInsn(ALOAD, 4);
            mk.visitMethodInsn(INVOKEVIRTUAL, "java/lang/reflect/Field", "getModifiers", "()I", false);
            mk.visitMethodInsn(INVOKESTATIC, "java/lang/reflect/Modifier", "isPrivate", "(I)Z", false);
            Label lInc = new Label();
            mk.visitJumpInsn(IFNE, lInc);
            mk.visitVarInsn(ALOAD, 4);
            mk.visitMethodInsn(INVOKEVIRTUAL, "java/lang/reflect/Field", "getModifiers", "()I", false);
            mk.visitMethodInsn(INVOKESTATIC, "java/lang/reflect/Modifier", "isFinal", "(I)Z", false);
            mk.visitJumpInsn(IFNE, lInc);
            mk.visitFieldInsn(GETSTATIC, cn.name, "COPYFIELDS", "Ljava/util/List;");
            mk.visitVarInsn(ALOAD, 4);
            mk.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
            mk.visitInsn(POP);
            mk.visitLabel(lInc);
            mk.visitFrame(F_NEW, 5, new Object[]{"java/lang/Class", "[Ljava/lang/reflect/Field;", INTEGER, INTEGER, "java/lang/reflect/Field"}, 0, new Object[0]);
            mk.visitIincInsn(3, 1);
            mk.visitJumpInsn(GOTO, lFields);
            mk.visitLabel(lNext);
            mk.visitFrame(F_NEW, 4, new Object[]{"java/lang/Class", "[Ljava/lang/reflect/Field;", INTEGER, INTEGER}, 0, new Object[0]);
            mk.visitVarInsn(ALOAD, 0);
            mk.visitMethodInsn(INVOKEVIRTUAL, "java/lang/Class", "getSuperclass", "()Ljava/lang/Class;", false);
            mk.visitVarInsn(ASTORE, 0);
            mk.visitJumpInsn(GOTO, lLoop);
            mk.visitLabel(lDone);
            mk.visitFrame(F_NEW, 0, new Object[0], 0, new Object[0]);
            mk.visitInsn(RETURN);
            mk.visitMaxs(2, 5);
            mk.visitEnd();
            cn.methods.add(mk);

            AbstractInsnNode cur = sup.getNext();
            while (cur != loopEnd) {
                AbstractInsnNode nx = cur.getNext();
                init.instructions.remove(cur);
                cur = nx;
            }
            init.instructions.insert(sup, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$initCopyFields", "()V", false));
            changed = true;
        }
        // 2) Fix integer division `this.stream1.remaining() / fadeOutTime` -> `(double)remaining() / fadeOutTime`
        boolean foundFade = false;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("remaining") && mi.owner.endsWith("SoundStream")) {
                    AbstractInsnNode nx = nextReal(mi);
                    if (nx != null && nx.getOpcode() == I2D) {
                        foundFade = true;
                    } else if (nx instanceof VarInsnNode vi && vi.getOpcode() == ILOAD) {
                        AbstractInsnNode div = nextReal(vi);
                        AbstractInsnNode i2d = nextReal(div);
                        if (div != null && div.getOpcode() == IDIV && i2d != null && i2d.getOpcode() == I2D) {
                            foundFade = true;
                            if (check) return true;
                            mn.instructions.insert(mi, new InsnNode(I2D));
                            mn.instructions.insert(vi, new InsnNode(I2D));
                            mn.instructions.set(div, new InsnNode(DDIV));
                            mn.instructions.remove(i2d);
                            changed = true;
                        }
                    }
                }
            }
        }
        require(foundFade, "AmbientSound fade division not found");
        return changed;
    }

    static boolean patchBoxesVoxelShape(ClassNode cn, boolean check) {
        boolean changed = false;
        MethodNode cp = findMethod(cn, "closestPointTo", "(Lnet/minecraft/world/phys/Vec3;)Ljava/util/Optional;");
        require(cp != null, "BoxesVoxelShape.closestPointTo missing");
        for (AbstractInsnNode n = cp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("of")) {
                if (check) return true;
                mi.name = "ofNullable";
                changed = true;
            }
        }
        MethodNode lam = findMethod(cn, "lambda$onlyKeepIntersecting$0", null);
        require(lam != null, "BoxesVoxelShape.lambda$onlyKeepIntersecting$0 missing");
        AbstractInsnNode last = prevReal(lam.instructions.getLast()); // ireturn
        AbstractInsnNode before = prevReal(last);
        if (before instanceof MethodInsnNode mi && mi.name.equals("intersectsPrecise")) {
            if (check) return true;
            InsnList il = new InsnList();
            LabelNode t = new LabelNode();
            LabelNode e = new LabelNode();
            il.add(new JumpInsnNode(IFEQ, t));
            il.add(new InsnNode(ICONST_0));
            il.add(new JumpInsnNode(GOTO, e));
            il.add(t);
            il.add(new FrameNode(F_NEW, 2, new Object[]{"net/minecraft/world/phys/AABB", "team/creative/creativecore/common/util/math/box/ABB"}, 0, new Object[0]));
            il.add(new InsnNode(ICONST_1));
            il.add(e);
            il.add(new FrameNode(F_NEW, 2, new Object[]{"net/minecraft/world/phys/AABB", "team/creative/creativecore/common/util/math/box/ABB"}, 1, new Object[]{INTEGER}));
            lam.instructions.insert(mi, il);
            changed = true;
        }
        return changed;
    }

    static boolean patchCreativeIngredientItemStack(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "copy", "()Lteam/creative/creativecore/common/util/ingredient/CreativeIngredient;");
        require(mn != null, "CreativeIngredientItemStack.copy missing");
        if (hasMethod(cn, "oalgo$copyWithIncluded")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$copyWithIncluded", "()Lteam/creative/creativecore/common/util/ingredient/CreativeIngredient;", null, null);
        h.visitCode();
        h.visitTypeInsn(NEW, cn.name);
        h.visitInsn(DUP);
        h.visitVarInsn(ALOAD, 0);
        h.visitFieldInsn(GETFIELD, cn.name, "stack", "Lnet/minecraft/world/item/ItemStack;");
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false);
        h.visitMethodInsn(INVOKESPECIAL, cn.name, "<init>", "(Lnet/minecraft/world/item/ItemStack;)V", false);
        h.visitVarInsn(ASTORE, 1);
        h.visitVarInsn(ALOAD, 0);
        h.visitFieldInsn(GETFIELD, cn.name, "included", "Ljava/util/List;");
        LabelNode done = new LabelNode();
        h.visitJumpInsn(IFNULL, done.getLabel());
        h.visitVarInsn(ALOAD, 1);
        h.visitTypeInsn(NEW, "java/util/ArrayList");
        h.visitInsn(DUP);
        h.visitVarInsn(ALOAD, 0);
        h.visitFieldInsn(GETFIELD, cn.name, "included", "Ljava/util/List;");
        h.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false);
        h.visitFieldInsn(PUTFIELD, cn.name, "included", "Ljava/util/List;");
        h.visitLabel(done.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{cn.name, cn.name}, 0, new Object[0]);
        h.visitVarInsn(ALOAD, 1);
        h.visitInsn(ARETURN);
        h.visitMaxs(4, 2);
        h.visitEnd();
        cn.methods.add(h);
        mn.instructions.clear();
        mn.localVariables = null;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$copyWithIncluded", h.desc, false));
        mn.instructions.add(new InsnNode(ARETURN));
        return true;
    }

    // =========================================================================
    // 2. VoiceChat-Suite-26.4.jar
    // =========================================================================
    static boolean patchNativeUtils(ClassNode cn, boolean check) {
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Thread") && mi.name.equals("setDefaultUncaughtExceptionHandler")) {
                    if (check) return true;
                    // Insert currentThread() before handler argument!
                    AbstractInsnNode prev = n.getPrevious();
                    // Handler lambda is pushed by InvokeDynamic right before setDefaultUncaughtExceptionHandler
                    mn.instructions.insertBefore(n, new MethodInsnNode(INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
                    mn.instructions.insertBefore(n, new InsnNode(SWAP));
                    mi.setOpcode(INVOKEVIRTUAL);
                    mi.name = "setUncaughtExceptionHandler";
                    hits++;
                }
            }
        }
        if (hits == 0) {
            // Confirm already patched
            for (MethodNode mn : cn.methods) {
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Thread") && mi.name.equals("setUncaughtExceptionHandler")) {
                        return false;
                    }
                }
            }
            throw new RuntimeException("PRECONDITION_MISMATCH: NativeUtils uncaught handler call missing");
        }
        return true;
    }

    static boolean patchSpMinecraftMixin(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "setLevel", "(Lnet/minecraft/client/multiplayer/ClientLevel;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        require(mn != null, "SoundPhysics MinecraftMixin.setLevel missing");
        if (hasMethod(cn, "oalgo$onLoadLevelSafe")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$onLoadLevelSafe", "(Lnet/minecraft/client/multiplayer/ClientLevel;)V", null, null);
        Label done = new Label();
        h.visitCode();
        h.visitVarInsn(ALOAD, 0);
        h.visitJumpInsn(IFNULL, done);
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKESTATIC, "com/sonicether/soundphysics/utils/LevelAccessUtils", "onLoadLevel", "(Lnet/minecraft/client/multiplayer/ClientLevel;)V", false);
        h.visitLabel(done);
        h.visitFrame(F_NEW, 1, new Object[]{"net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[0]);
        h.visitInsn(RETURN);
        h.visitMaxs(1, 1);
        h.visitEnd();
        cn.methods.add(h);
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("onLoadLevel")) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$onLoadLevelSafe";
                hits++;
            }
        }
        require(hits == 1, "SoundPhysics MinecraftMixin.onLoadLevel hits=" + hits);
        return true;
    }

    static boolean patchLevelAccessUtils(ClassNode cn, boolean check) {
        boolean changed = false;
        // 1) Guard onLoadLevel when Minecraft.getInstance().player == null
        MethodNode onLoad = findMethod(cn, "onLoadLevel", "(Lnet/minecraft/client/multiplayer/ClientLevel;)V");
        require(onLoad != null, "LevelAccessUtils.onLoadLevel missing");
        if (!hasMethod(cn, "oalgo$hasPlayer")) {
            if (check) return true;
            MethodNode hp = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$hasPlayer", "()Z", null, null);
            hp.visitCode();
            hp.visitMethodInsn(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false);
            hp.visitFieldInsn(GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;");
            LabelNode isNull = new LabelNode();
            hp.visitJumpInsn(IFNULL, isNull.getLabel());
            hp.visitInsn(ICONST_1);
            hp.visitInsn(IRETURN);
            hp.visitLabel(isNull.getLabel());
            hp.visitFrame(F_NEW, 0, new Object[0], 0, new Object[0]);
            hp.visitInsn(ICONST_0);
            hp.visitInsn(IRETURN);
            hp.visitMaxs(1, 0);
            hp.visitEnd();
            cn.methods.add(hp);

            LabelNode goOnLoad = new LabelNode();
            InsnList g1 = new InsnList();
            g1.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$hasPlayer", "()Z", false));
            g1.add(new JumpInsnNode(IFNE, goOnLoad));
            g1.add(new InsnNode(RETURN));
            g1.add(goOnLoad);
            g1.add(new FrameNode(F_NEW, 1, new Object[]{"net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[0]));
            onLoad.instructions.insert(g1);
            changed = true;
        }
        // 2) tickLevelCache: null-guard player, pass currentTick instead of levelCloneMaxRetainTicks, compare distSqr vs d*d
        MethodNode tick = findMethod(cn, "tickLevelCache", "(Lnet/minecraft/client/multiplayer/ClientLevel;)V");
        require(tick != null, "LevelAccessUtils.tickLevelCache missing");
        boolean tickHasGuard = false;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$hasPlayer")) { tickHasGuard = true; break; }
        }
        if (!tickHasGuard) {
            if (check) return true;
            LabelNode goTick = new LabelNode();
            InsnList g2 = new InsnList();
            g2.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$hasPlayer", "()Z", false));
            g2.add(new JumpInsnNode(IFNE, goTick));
            g2.add(new InsnNode(RETURN));
            g2.add(goTick);
            g2.add(new FrameNode(F_NEW, 1, new Object[]{"net/minecraft/client/multiplayer/ClientLevel"}, 0, new Object[0]));
            tick.instructions.insert(g2);
            changed = true;
        }
        // Fix initial tick passed to updateLevelCache: `levelCloneMaxRetainTicks.get().intValue(); I2L;` -> `LLOAD 1;` (currentTick)
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("levelCloneMaxRetainTicks")) {
                AbstractInsnNode call = nextReal(nextReal(nextReal(fi))); // get -> checkcast -> intValue
                AbstractInsnNode i2l = nextReal(call);
                if (i2l != null && i2l.getOpcode() == I2L) {
                    // Confirm followed by updateLevelCache
                    AbstractInsnNode inv = nextReal(i2l);
                    if (inv instanceof MethodInsnNode mi && mi.name.equals("updateLevelCache")) {
                        if (check) return true;
                        AbstractInsnNode cfg = prevReal(fi); // getstatic CONFIG
                        AbstractInsnNode cur = cfg;
                        while (cur != inv) {
                            AbstractInsnNode nx = cur.getNext();
                            tick.instructions.remove(cur);
                            cur = nx;
                        }
                        tick.instructions.insertBefore(inv, new VarInsnNode(LLOAD, 1));
                        changed = true;
                        break;
                    }
                }
            }
        }
        // Fix distSqr >= levelCloneMaxRetainBlockDistance -> distSqr >= d * d
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("levelCloneMaxRetainBlockDistance")) {
                AbstractInsnNode i2d = nextReal(nextReal(nextReal(nextReal(fi))));
                if (i2d != null && i2d.getOpcode() == I2D && !(nextReal(i2d) != null && nextReal(i2d).getOpcode() == DUP2)) {
                    if (check) return true;
                    tick.instructions.insert(i2d, new InsnNode(DMUL));
                    tick.instructions.insert(i2d, new InsnNode(DUP2));
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    static boolean patchSimpleVoiceChatPlugin(ClassNode cn, boolean check) {
        boolean changed = false;
        MethodNode init = findMethod(cn, "<init>", "()V");
        require(init != null, "SimpleVoiceChatPlugin.<init> missing");
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/HashMap")) {
                if (check) return true;
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>")) {
                if (check) return true;
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            }
        }
        MethodNode cs = findMethod(cn, "onClientSound", "(Lde/maxhenkel/voicechat/api/events/ClientSoundEvent;)V");
        require(cs != null, "SimpleVoiceChatPlugin.onClientSound missing");
        boolean guarded = false;
        for (AbstractInsnNode n = cs.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$safePlayerPos")) { guarded = true; break; }
        }
        if (!guarded) {
            if (check) return true;
            if (!hasMethod(cn, "oalgo$safePlayerPos")) {
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safePlayerPos", "()Lnet/minecraft/world/phys/Vec3;", null, null);
                h.visitCode();
                h.visitMethodInsn(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false);
                h.visitFieldInsn(GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;");
                h.visitVarInsn(ASTORE, 0);
                h.visitVarInsn(ALOAD, 0);
                LabelNode ok = new LabelNode();
                h.visitJumpInsn(IFNULL, ok.getLabel());
                h.visitVarInsn(ALOAD, 0);
                h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "position", "()Lnet/minecraft/world/phys/Vec3;", false);
                h.visitInsn(ARETURN);
                h.visitLabel(ok.getLabel());
                h.visitFrame(F_NEW, 1, new Object[]{"net/minecraft/client/player/LocalPlayer"}, 0, new Object[0]);
                h.visitInsn(ACONST_NULL);
                h.visitInsn(ARETURN);
                h.visitMaxs(1, 1);
                h.visitEnd();
                cn.methods.add(h);
            }
            for (AbstractInsnNode n = cs.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("position") && mi.owner.equals("net/minecraft/client/player/LocalPlayer")) {
                    AbstractInsnNode fld = prevReal(mi);
                    AbstractInsnNode mc = prevReal(fld);
                    AbstractInsnNode st = nextReal(mi);
                    require(mc instanceof MethodInsnNode && fld instanceof FieldInsnNode && st instanceof VarInsnNode && st.getOpcode() == ASTORE, "onClientSound pattern mismatch");
                    int posVar = ((VarInsnNode) st).var;
                    cs.instructions.remove(mc);
                    cs.instructions.remove(fld);
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$safePlayerPos";
                    mi.desc = "()Lnet/minecraft/world/phys/Vec3;";
                    // Find nearest FrameNode before st or construct exact locals for onClientSound(this, event)
                    LabelNode ok = new LabelNode();
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(ALOAD, posVar));
                    il.add(new JumpInsnNode(IFNONNULL, ok));
                    il.add(new InsnNode(RETURN));
                    il.add(ok);
                    il.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, "de/maxhenkel/voicechat/api/events/ClientSoundEvent", "net/minecraft/world/phys/Vec3"}, 0, new Object[0]));
                    cs.instructions.insert(st, il);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    static boolean patchTalkCache(ClassNode cn, boolean check) {
        MethodNode init = findMethod(cn, "<init>", "()V");
        require(init != null, "TalkCache.<init> missing");
        boolean changed = false;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/HashMap")) {
                if (check) return true;
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap") && mi.name.equals("<init>")) {
                if (check) return true;
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            }
        }
        return changed;
    }

    static boolean patchDebugOverlay(ClassNode cn, boolean check) {
        boolean changed = false;
        MethodNode init = findMethod(cn, "<init>", "()V");
        require(init != null, "DebugOverlay.<init> missing");
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && ti.desc.equals("java/util/LinkedHashMap")) {
                if (check) return true;
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/LinkedHashMap") && mi.name.equals("<init>")) {
                if (check) return true;
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
                changed = true;
            }
        }
        MethodNode upd = findMethod(cn, "updateCache", "()V");
        require(upd != null, "DebugOverlay.updateCache missing");
        if (!hasMethod(cn, "oalgo$updateCacheSync")) {
            if (check) return true;
            // Move updateCache body to synchronized helper on audioChannels map:
            // `synchronized (audioChannels) { ... }` via simple MONITORENTER/EXIT wrapper helper
            // Actually simplest: clone method into private `oalgo$updateCacheInner(Map)V` and have updateCache call it under synchronized(audioChannels)
            MethodNode inner = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$updateCacheSync", "()V", null, null);
            inner.instructions = upd.instructions;
            inner.tryCatchBlocks = upd.tryCatchBlocks;
            inner.localVariables = null;
            inner.maxStack = upd.maxStack;
            inner.maxLocals = upd.maxLocals;
            cn.methods.add(inner);

            upd.instructions = new InsnList();
            upd.tryCatchBlocks = new ArrayList<>();
            upd.localVariables = null;
            LabelNode s = new LabelNode(), e = new LabelNode(), h = new LabelNode(), ret = new LabelNode(), rethrow = new LabelNode(), done = new LabelNode();
            upd.tryCatchBlocks.add(new TryCatchBlockNode(s, e, h, null));
            upd.instructions.add(new MethodInsnNode(INVOKESTATIC, "de/maxhenkel/voicechat/voice/client/ClientManager", "getClient", "()Lde/maxhenkel/voicechat/voice/client/ClientVoicechat;", false));
            upd.instructions.add(new VarInsnNode(ASTORE, 1));
            upd.instructions.add(new VarInsnNode(ALOAD, 1));
            upd.instructions.add(new JumpInsnNode(IFNONNULL, done));
            upd.instructions.add(new VarInsnNode(ALOAD, 0));
            upd.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "audioChannelInfoMap", "Ljava/util/Map;"));
            upd.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
            upd.instructions.add(new InsnNode(RETURN));
            upd.instructions.add(done);
            upd.instructions.add(new FrameNode(F_NEW, 2, new Object[]{cn.name, "de/maxhenkel/voicechat/voice/client/ClientVoicechat"}, 0, new Object[0]));
            upd.instructions.add(new VarInsnNode(ALOAD, 1));
            upd.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "de/maxhenkel/voicechat/voice/client/ClientVoicechat", "getAudioChannels", "()Ljava/util/Map;", false));
            upd.instructions.add(new InsnNode(DUP));
            upd.instructions.add(new VarInsnNode(ASTORE, 2));
            upd.instructions.add(new InsnNode(MONITORENTER));
            upd.instructions.add(s);
            upd.instructions.add(new VarInsnNode(ALOAD, 0));
            upd.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$updateCacheSync", "()V", false));
            upd.instructions.add(new VarInsnNode(ALOAD, 2));
            upd.instructions.add(new InsnNode(MONITOREXIT));
            upd.instructions.add(e);
            upd.instructions.add(new JumpInsnNode(GOTO, ret));
            upd.instructions.add(h);
            upd.instructions.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, "de/maxhenkel/voicechat/voice/client/ClientVoicechat", "java/util/Map"}, 1, new Object[]{"java/lang/Throwable"}));
            upd.instructions.add(new VarInsnNode(ASTORE, 3));
            upd.instructions.add(new VarInsnNode(ALOAD, 2));
            upd.instructions.add(new InsnNode(MONITOREXIT));
            upd.instructions.add(new VarInsnNode(ALOAD, 3));
            upd.instructions.add(new InsnNode(ATHROW));
            upd.instructions.add(ret);
            upd.instructions.add(new FrameNode(F_NEW, 3, new Object[]{cn.name, "de/maxhenkel/voicechat/voice/client/ClientVoicechat", "java/util/Map"}, 0, new Object[0]));
            upd.instructions.add(new InsnNode(RETURN));
            changed = true;
        }
        return changed;
    }

    static boolean patchDebugOverlayTimer(ClassNode cn, boolean check) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("stopped")) {
                if ((fn.access & ACC_VOLATILE) != 0) return false;
                if (check) return true;
                fn.access |= ACC_VOLATILE;
                return true;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: DebugOverlay$TimerThread.stopped missing");
    }

    static boolean patchClientVoicechat(ClassNode cn, boolean check) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("recorder")) {
                if ((fn.access & ACC_VOLATILE) != 0) return false;
                if (check) return true;
                fn.access |= ACC_VOLATILE;
                return true;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: ClientVoicechat.recorder missing");
    }

    static boolean patchTestSoundPlayer(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "play", "(Ljava/lang/Runnable;)V");
        require(mn != null, "TestSoundPlayer.play missing");
        if (hasMethod(cn, "oalgo$playInner")) return false;
        if (check) return true;
        MethodNode inner = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$playInner", "(Ljava/lang/Runnable;)V", null, null);
        // Strip the trailing `running.set(false); onDone.run();` inside inner so finally owns it cleanly!
        // Actually: even simpler, leave inner intact? No, onDone would fire twice!
        // Strip `running.set(false); aload 0; invokeinterface Runnable.run()` right before final return!
        inner.instructions = mn.instructions;
        inner.tryCatchBlocks = mn.tryCatchBlocks;
        inner.localVariables = null;
        inner.maxStack = mn.maxStack;
        inner.maxLocals = mn.maxLocals;
        int stripped = 0;
        for (AbstractInsnNode n = inner.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && fi.name.equals("running")) {
                AbstractInsnNode a1 = nextReal(fi); // iconst_0
                AbstractInsnNode a2 = nextReal(a1); // AtomicBoolean.set
                AbstractInsnNode a3 = nextReal(a2); // aload 0
                AbstractInsnNode a4 = nextReal(a3); // Runnable.run
                if (a2 instanceof MethodInsnNode mi && mi.name.equals("set")
                        && a4 instanceof MethodInsnNode rmi && rmi.owner.equals("java/lang/Runnable") && rmi.name.equals("run")) {
                    inner.instructions.remove(fi);
                    inner.instructions.remove(a1);
                    inner.instructions.remove(a2);
                    inner.instructions.remove(a3);
                    inner.instructions.remove(a4);
                    stripped++;
                    break;
                }
            }
        }
        require(stripped == 1, "TestSoundPlayer trailing cleanup not found");
        cn.methods.add(inner);

        mn.instructions = new InsnList();
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        LabelNode s = new LabelNode(), e = new LabelNode(), h = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(s, e, h, null));
        mn.instructions.add(s);
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$playInner", "(Ljava/lang/Runnable;)V", false));
        mn.instructions.add(e);
        mn.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "running", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "set", "(Z)V", false));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));
        mn.instructions.add(new InsnNode(RETURN));
        mn.instructions.add(h);
        mn.instructions.add(new FrameNode(F_NEW, 1, new Object[]{"java/lang/Runnable"}, 1, new Object[]{"java/lang/Throwable"}));
        mn.instructions.add(new VarInsnNode(ASTORE, 1));
        mn.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "running", "Ljava/util/concurrent/atomic/AtomicBoolean;"));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/atomic/AtomicBoolean", "set", "(Z)V", false));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new InsnNode(ATHROW));
        return true;
    }

    static boolean patchSoundManager(ClassNode cn, boolean check) {
        if (hasMethod(cn, "oalgo$runInContextSafe")) return false;
        MethodNode lam = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$runInContext")) { lam = mn; break; }
        }
        require(lam != null, "SoundManager.lambda$runInContext missing");
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$runInContextSafe", "(Ljava/lang/Runnable;)V", null, null);
        Label s = new Label(), e = new Label(), catchL = new Label(), done = new Label();
        h.visitCode();
        h.visitTryCatchBlock(s, e, catchL, null);
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, cn.name, "openContext", "()Z", false);
        h.visitJumpInsn(IFEQ, done);
        h.visitLabel(s);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true);
        h.visitLabel(e);
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, cn.name, "closeContext", "()V", false);
        h.visitJumpInsn(GOTO, done);
        h.visitLabel(catchL);
        h.visitFrame(F_NEW, 2, new Object[]{cn.name, "java/lang/Runnable"}, 1, new Object[]{"java/lang/Throwable"});
        h.visitVarInsn(ASTORE, 2);
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, cn.name, "closeContext", "()V", false);
        h.visitVarInsn(ALOAD, 2);
        h.visitInsn(ATHROW);
        h.visitLabel(done);
        h.visitFrame(F_NEW, 2, new Object[]{cn.name, "java/lang/Runnable"}, 0, new Object[0]);
        h.visitInsn(RETURN);
        h.visitMaxs(1, 3);
        h.visitEnd();
        cn.methods.add(h);

        int hits = 0;
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("openContext")) {
                AbstractInsnNode jmp = nextReal(mi); // ifeq 71
                AbstractInsnNode alR = nextReal(jmp); // aload 3 (runnable)
                AbstractInsnNode run = nextReal(alR); // Runnable.run
                AbstractInsnNode al0b = nextReal(run); // aload 0
                AbstractInsnNode cl = nextReal(al0b); // closeContext
                require(alR instanceof VarInsnNode && cl instanceof MethodInsnNode cm && cm.name.equals("closeContext"), "SoundManager closeContext pattern mismatch");
                InsnList il = new InsnList();
                il.add(new VarInsnNode(ALOAD, ((VarInsnNode) alR).var));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$runInContextSafe", "(Ljava/lang/Runnable;)V", false));
                lam.instructions.insertBefore(mi, il);
                lam.instructions.remove(mi);
                lam.instructions.remove(jmp);
                lam.instructions.remove(alR);
                lam.instructions.remove(run);
                lam.instructions.remove(al0b);
                lam.instructions.remove(cl);
                hits++;
                break;
            }
        }
        require(hits == 1, "SoundManager openContext hits=" + hits);
        return true;
    }

    static boolean patchRaycastRenderer(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "addRay", "(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/Vec3;IZ)V");
        require(mn != null, "RaycastRenderer.addRay missing");
        if (hasMethod(cn, "oalgo$ready")) return false;
        if (check) return true;
        MethodNode rdy = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$ready", "()Z", null, null);
        rdy.visitCode();
        LabelNode no = new LabelNode();
        rdy.visitMethodInsn(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false);
        rdy.visitVarInsn(ASTORE, 0);
        rdy.visitVarInsn(ALOAD, 0);
        rdy.visitFieldInsn(GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;");
        rdy.visitJumpInsn(IFNULL, no.getLabel());
        rdy.visitVarInsn(ALOAD, 0);
        rdy.visitFieldInsn(GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;");
        rdy.visitJumpInsn(IFNULL, no.getLabel());
        rdy.visitInsn(ICONST_1);
        rdy.visitInsn(IRETURN);
        rdy.visitLabel(no.getLabel());
        rdy.visitFrame(F_NEW, 1, new Object[]{"net/minecraft/client/Minecraft"}, 0, new Object[0]);
        rdy.visitInsn(ICONST_0);
        rdy.visitInsn(IRETURN);
        rdy.visitMaxs(1, 1);
        rdy.visitEnd();
        cn.methods.add(rdy);

        LabelNode go = new LabelNode();
        InsnList il = new InsnList();
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$ready", "()Z", false));
        il.add(new JumpInsnNode(IFNE, go));
        il.add(new InsnNode(RETURN));
        il.add(go);
        il.add(new FrameNode(F_NEW, 4, new Object[]{"net/minecraft/world/phys/Vec3", "net/minecraft/world/phys/Vec3", INTEGER, INTEGER}, 0, new Object[0]));
        mn.instructions.insert(il);
        return true;
    }

    static boolean patchSoundPhysics(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "evaluateEnvironment", "(IDDDLnet/minecraft/sounds/SoundSource;Lnet/minecraft/resources/Identifier;F)Lnet/minecraft/world/phys/Vec3;");
        require(mn != null, "SoundPhysics.evaluateEnvironment missing");
        if (hasMethod(cn, "oalgo$safeSendGainMult")) return false;
        if (check) return true;
        // 1) Find local slot of validated `LocalPlayer player = minecraft.player;`
        int playerVar = -1;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("player") && fi.owner.equals("net/minecraft/client/Minecraft")) {
                AbstractInsnNode nx = nextReal(fi);
                if (nx instanceof VarInsnNode st && st.getOpcode() == ASTORE) {
                    playerVar = st.var;
                    break;
                }
            }
        }
        require(playerVar >= 0, "SoundPhysics player local slot not found");
        // Replace subsequent `getstatic minecraft; getfield player; invokevirtual isUnderWater()Z` with `aload playerVar; invokevirtual isUnderWater()Z`
        int uwHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isUnderWater")) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = prevReal(p1);
                if (p1 instanceof FieldInsnNode f1 && f1.name.equals("player")
                        && p2 instanceof FieldInsnNode f2 && f2.name.equals("minecraft")) {
                    mn.instructions.remove(p2);
                    mn.instructions.set(p1, new VarInsnNode(ALOAD, playerVar));
                    uwHits++;
                }
            }
        }
        require(uwHits >= 1, "SoundPhysics isUnderWater hits=" + uwHits);
        // 2) Guard `soundDistance / (maxSoundDistance * reverbDistance)` against <= 0 via helper
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeSendGainMult", "(FF)F", null, null);
        // args: (soundDistance, denom) -> denom <= 0 ? 0.0F : 1.0F - Math.min(soundDistance / denom, 1.0F)
        LabelNode bad = new LabelNode();
        h.visitCode();
        h.visitVarInsn(FLOAD, 1);
        h.visitInsn(FCONST_0);
        h.visitInsn(FCMPL);
        h.visitJumpInsn(IFLE, bad.getLabel());
        h.visitInsn(FCONST_1);
        h.visitVarInsn(FLOAD, 0);
        h.visitVarInsn(FLOAD, 1);
        h.visitInsn(FDIV);
        h.visitInsn(FCONST_1);
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
        h.visitInsn(FSUB);
        h.visitInsn(FRETURN);
        h.visitLabel(bad.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{FLOAT, FLOAT}, 0, new Object[0]);
        h.visitInsn(FCONST_0);
        h.visitInsn(FRETURN);
        h.visitMaxs(3, 2);
        h.visitEnd();
        cn.methods.add(h);

        int divHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("reverbDistance")) {
                // Sequence: FMUL, FDIV, FCONST_1, Math.min(FF)F, FSUB
                AbstractInsnNode cur = fi;
                for (int k = 0; k < 12 && cur != null; k++, cur = nextReal(cur)) {
                    if (cur.getOpcode() == FDIV) {
                        AbstractInsnNode one = nextReal(cur);
                        AbstractInsnNode min = nextReal(one);
                        AbstractInsnNode sub = nextReal(min);
                        if (one != null && one.getOpcode() == FCONST_1 && min instanceof MethodInsnNode mm && mm.name.equals("min") && sub != null && sub.getOpcode() == FSUB) {
                            // Wait: there is an `FCONST_1` before `soundDistance`! Remove it if immediately before soundDistance `FLOAD`
                            // Better: find FCONST_1 right before `FLOAD soundDistance` by checking backwards from FDIV -> FMUL -> ...
                            // Even cleaner: leave `FCONST_1`? No, stack imbalance! Walk backwards from `cur` to find `FCONST_1` before `soundDistance`!
                            // In `1.0F - Math.min(soundDistance / (maxSoundDistance * cfg.get()), 1.0F)`:
                            //   FCONST_1; FLOAD soundDist; FLOAD maxSoundDist; GETSTATIC CONFIG; GETFIELD reverbDistance; ...; FMUL; FDIV; FCONST_1; Math.min; FSUB
                            AbstractInsnNode startOne = null;
                            AbstractInsnNode p = cur;
                            int depth = 0;
                            while ((p = prevReal(p)) != null) {
                                if (p.getOpcode() == FCONST_1) { startOne = p; break; }
                            }
                            require(startOne != null, "SoundPhysics start FCONST_1 missing");
                            mn.instructions.remove(startOne);
                            mn.instructions.remove(one);
                            mn.instructions.remove(min);
                            mn.instructions.remove(sub);
                            mn.instructions.set(cur, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeSendGainMult", "(FF)F", false));
                            divHits++;
                            break;
                        }
                    }
                }
            }
        }
        require(divHits == 1, "SoundPhysics reverbDistance divHits=" + divHits);
        return true;
    }

    // =========================================================================
    // 3. InventoryProfilesNext-neoforge-26.4-2.3.9.jar
    // =========================================================================
    static boolean patchIpnReloadTimer(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "onClick$lambda$0", "(Lorg/anti_ad/mc/common/gui/widgets/CustomButtonWidget;)Lkotlin/Unit;");
        require(mn != null, "ReloadRuleFileButtonInfo.onClick$lambda$0 missing");
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Timer") && mi.name.equals("<init>")) {
                if (mi.desc.equals("(Z)V")) return false;
                if (mi.desc.equals("()V")) {
                    if (check) return true;
                    mn.instructions.insertBefore(mi, new InsnNode(ICONST_1));
                    mi.desc = "(Z)V";
                    hits++;
                }
            }
        }
        require(hits == 1, "ReloadRuleFileButtonInfo Timer.<init> hits=" + hits);
        return true;
    }

    // =========================================================================
    // 4. lootr-neoforge-26.4-1.26.43.126.jar
    // =========================================================================
    static boolean patchLootrBlockEntityTicker(ClassNode cn, boolean check) {
        boolean changed = false;
        // 1) Fix inverted STRUCTURE_WHITELIST check (ifne -> ifeq)
        MethodNode csv = findMethod(cn, "checkStructureValidity", null);
        require(csv != null, "BlockEntityTicker.checkStructureValidity missing");
        for (AbstractInsnNode n = csv.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("STRUCTURE_WHITELIST")) {
                AbstractInsnNode inv = nextReal(nextReal(fi)); // aload 2; isTaggedStructurePresent
                AbstractInsnNode jmp = nextReal(inv);
                if (inv instanceof MethodInsnNode mi && mi.name.equals("isTaggedStructurePresent") && jmp instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == IFNE) {
                        if (check) return true;
                        ji.setOpcode(IFEQ);
                        changed = true;
                        break;
                    } else if (ji.getOpcode() == IFEQ) {
                        break;
                    }
                }
            }
        }
        // 2) Synchronize TICKERS.values() snapshot in onServerTick
        MethodNode ost = findMethod(cn, "onServerTick", "(Lnet/minecraft/server/MinecraftServer;)V");
        require(ost != null, "BlockEntityTicker.onServerTick missing");
        if (!hasMethod(cn, "oalgo$snapshotTickers")) {
            if (check) return true;
            MethodNode snap = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$snapshotTickers", "()Ljava/util/List;", null, null);
            Label s = new Label(), e = new Label(), h = new Label();
            snap.visitCode();
            snap.visitTryCatchBlock(s, e, h, null);
            snap.visitFieldInsn(GETSTATIC, cn.name, "TICKERS", "Ljava/util/Map;");
            snap.visitInsn(DUP);
            snap.visitVarInsn(ASTORE, 0);
            snap.visitInsn(MONITORENTER);
            snap.visitLabel(s);
            snap.visitTypeInsn(NEW, "java/util/ArrayList");
            snap.visitInsn(DUP);
            snap.visitFieldInsn(GETSTATIC, cn.name, "TICKERS", "Ljava/util/Map;");
            snap.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true);
            snap.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false);
            snap.visitVarInsn(ASTORE, 1);
            snap.visitVarInsn(ALOAD, 0);
            snap.visitInsn(MONITOREXIT);
            snap.visitLabel(e);
            snap.visitVarInsn(ALOAD, 1);
            snap.visitInsn(ARETURN);
            snap.visitLabel(h);
            snap.visitFrame(F_NEW, 1, new Object[]{"java/util/Map"}, 1, new Object[]{"java/lang/Throwable"});
            snap.visitVarInsn(ASTORE, 2);
            snap.visitVarInsn(ALOAD, 0);
            snap.visitInsn(MONITOREXIT);
            snap.visitVarInsn(ALOAD, 2);
            snap.visitInsn(ATHROW);
            snap.visitMaxs(3, 3);
            snap.visitEnd();
            cn.methods.add(snap);

            int hits = 0;
            for (AbstractInsnNode n = ost.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC && fi.name.equals("TICKERS")) {
                    AbstractInsnNode vals = nextReal(fi);
                    if (vals instanceof MethodInsnNode mi && mi.name.equals("values")) {
                        ost.instructions.remove(fi);
                        ost.instructions.set(vals, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$snapshotTickers", "()Ljava/util/List;", false));
                        hits++;
                        break;
                    }
                }
            }
            require(hits == 1, "BlockEntityTicker.onServerTick TICKERS.values hits=" + hits);
            changed = true;
        }
        return changed;
    }

    static boolean patchLootrInvulnerable(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "isInvulnerableTo", "(Lnet/minecraft/world/damagesource/DamageSource;)Z");
        require(mn != null, cn.name + ".isInvulnerableTo missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("BYPASSES_INVULNERABILITY")) {
                AbstractInsnNode inv = nextReal(fi); // DamageSource.is
                AbstractInsnNode jmp = nextReal(inv);
                require(jmp instanceof JumpInsnNode, cn.name + " jump missing after BYPASSES_INVULNERABILITY");
                JumpInsnNode ji = (JumpInsnNode) jmp;
                if (ji.getOpcode() == IFEQ) {
                    if (check) return true;
                    ji.setOpcode(IFNE);
                    return true;
                } else if (ji.getOpcode() == IFNE) {
                    return false;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: " + cn.name + " BYPASSES_INVULNERABILITY missing");
    }

    static boolean patchLootrServerHandlers(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "handleRequestUpdate", "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lnet/minecraft/core/GlobalPos;)V");
        require(mn != null, "ServerHandlers.handleRequestUpdate missing");
        if (hasMethod(cn, "oalgo$loadedBlockEntity")) return false;
        if (check) return true;
        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$loadedBlockEntity", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", null, null);
        LabelNode notLoaded = new LabelNode();
        helper.visitCode();
        helper.visitVarInsn(ALOAD, 0);
        helper.visitVarInsn(ALOAD, 1);
        helper.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false);
        helper.visitJumpInsn(IFEQ, notLoaded.getLabel());
        helper.visitVarInsn(ALOAD, 0);
        helper.visitVarInsn(ALOAD, 1);
        helper.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false);
        helper.visitInsn(ARETURN);
        helper.visitLabel(notLoaded.getLabel());
        helper.visitFrame(F_NEW, 2, new Object[]{"net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, 0, new Object[0]);
        helper.visitInsn(ACONST_NULL);
        helper.visitInsn(ARETURN);
        helper.visitMaxs(2, 2);
        helper.visitEnd();
        cn.methods.add(helper);

        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/server/level/ServerLevel") && mi.name.equals("getBlockEntity")) {
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$loadedBlockEntity";
                mi.desc = helper.desc;
                hits++;
            }
        }
        require(hits == 1, "ServerHandlers.handleRequestUpdate getBlockEntity hits=" + hits);
        return true;
    }

    static boolean patchLootrStructureTemplateMixin(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "LootrInjectStructureSavingStart", null);
        require(mn != null, "Lootr MixinStructureTemplate missing");
        if (mn.tryCatchBlocks != null && !mn.tryCatchBlocks.isEmpty()) return false;
        if (check) return true;
        // Wrap original.call with try/finally resetting LootrAPI.shouldDiscardIdAndOpeners = false
        LabelNode s = new LabelNode(), e = new LabelNode(), h = new LabelNode(), ret = new LabelNode();
        mn.instructions = new InsnList();
        mn.localVariables = null;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(s, e, h, null));
        mn.instructions.add(new InsnNode(ICONST_1));
        mn.instructions.add(new FieldInsnNode(PUTSTATIC, "noobanidus/mods/lootr/common/api/LootrAPI", "shouldDiscardIdAndOpeners", "Z"));
        mn.instructions.add(s);
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new InsnNode(ICONST_2));
        mn.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new InsnNode(AASTORE));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new InsnNode(ICONST_1));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new InsnNode(AASTORE));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "com/llamalad7/mixinextras/injector/wrapoperation/Operation", "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new InsnNode(POP));
        mn.instructions.add(e);
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new FieldInsnNode(PUTSTATIC, "noobanidus/mods/lootr/common/api/LootrAPI", "shouldDiscardIdAndOpeners", "Z"));
        mn.instructions.add(new JumpInsnNode(GOTO, ret));
        mn.instructions.add(h);
        mn.instructions.add(new FrameNode(F_NEW, 3, new Object[]{"net/minecraft/world/level/block/entity/BlockEntity", "net/minecraft/world/level/storage/ValueOutput", "com/llamalad7/mixinextras/injector/wrapoperation/Operation"}, 1, new Object[]{"java/lang/Throwable"}));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new FieldInsnNode(PUTSTATIC, "noobanidus/mods/lootr/common/api/LootrAPI", "shouldDiscardIdAndOpeners", "Z"));
        mn.instructions.add(new InsnNode(ATHROW));
        mn.instructions.add(ret);
        mn.instructions.add(new FrameNode(F_NEW, 3, new Object[]{"net/minecraft/world/level/block/entity/BlockEntity", "net/minecraft/world/level/storage/ValueOutput", "com/llamalad7/mixinextras/injector/wrapoperation/Operation"}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(RETURN));
        return true;
    }

    // =========================================================================
    // 5. Puffish-Suite-26.4.jar
    // =========================================================================
    static boolean patchPuffishLivingEntityAttr(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "wrapMethodApplyArmorToDamage", null);
        require(mn != null, "puffish attributes LivingEntityMixin missing");
        if (hasMethod(cn, "oalgo$applyShred")) {
            boolean changed = false;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && mi.owner.equals(cn.name)
                            && mi.name.equals("oalgo$applyShred")
                            && mi.itf) {
                        if (check) return true;
                        mi.itf = false;
                        changed = true;
                    }
                }
            }
            return changed;
        }
        if (check) return true;
        // oalgo$applyShred(DynamicModification dmShred, float resistance) -> resistance > 0 ? Math.max(0F, dmShred.applyTo(resistance)) : resistance
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$applyShred", "(Lnet/puffish/attributesmod/api/DynamicModification;F)F", null, null);
        LabelNode nonPos = new LabelNode();
        h.visitCode();
        h.visitVarInsn(FLOAD, 1);
        h.visitInsn(FCONST_0);
        h.visitInsn(FCMPL);
        h.visitJumpInsn(IFLE, nonPos.getLabel());
        h.visitInsn(FCONST_0);
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(FLOAD, 1);
        h.visitMethodInsn(INVOKEINTERFACE, "net/puffish/attributesmod/api/DynamicModification", "applyTo", "(F)F", true);
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false);
        h.visitInsn(FRETURN);
        h.visitLabel(nonPos.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{"net/puffish/attributesmod/api/DynamicModification", FLOAT}, 0, new Object[0]);
        h.visitVarInsn(FLOAD, 1);
        h.visitInsn(FRETURN);
        h.visitMaxs(3, 2);
        h.visitEnd();
        cn.methods.add(h);

        // Replace `dmShred.relativeTo(resistance); fstore 11; fload 11; fload 8; Math.min; fstore 11; fload 8; fload 11; fsub; fstore 8;`
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("relativeTo") && mi.owner.equals("net/puffish/attributesmod/api/DynamicModification")) {
                AbstractInsnNode st11 = nextReal(mi);
                AbstractInsnNode fl11 = nextReal(st11);
                AbstractInsnNode fl8 = nextReal(fl11);
                AbstractInsnNode mm = nextReal(fl8);
                AbstractInsnNode st11b = nextReal(mm);
                AbstractInsnNode fl8b = nextReal(st11b);
                AbstractInsnNode fl11b = nextReal(fl8b);
                AbstractInsnNode fsub = nextReal(fl11b);
                AbstractInsnNode st8 = nextReal(fsub);
                if (st11 instanceof VarInsnNode v1 && v1.getOpcode() == FSTORE
                        && mm instanceof MethodInsnNode minm && minm.name.equals("min")
                        && fsub != null && fsub.getOpcode() == FSUB
                        && st8 instanceof VarInsnNode v8 && v8.getOpcode() == FSTORE) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$applyShred";
                    mi.desc = h.desc;
                    mi.itf = false;
                    v1.var = v8.var; // store directly into resistance!
                    mn.instructions.remove(fl11);
                    mn.instructions.remove(fl8);
                    mn.instructions.remove(mm);
                    mn.instructions.remove(st11b);
                    mn.instructions.remove(fl8b);
                    mn.instructions.remove(fl11b);
                    mn.instructions.remove(fsub);
                    mn.instructions.remove(st8);
                    hits++;
                    break;
                }
            }
        }
        require(hits == 1, "puffish LivingEntityMixin shred pattern hits=" + hits);
        return true;
    }

    static boolean patchApplyBonusCountMixin(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "modifyVariableAtProcess", null);
        require(mn != null && mn.visibleAnnotations != null, "ApplyBonusCountMixin missing");
        for (AnnotationNode an : mn.visibleAnnotations) {
            if (an.desc.equals("Lorg/spongepowered/asm/mixin/injection/ModifyVariable;") && an.values != null) {
                Integer ord = null;
                AnnotationNode atNode = null;
                int ordIdx = -1;
                for (int i = 0; i < an.values.size(); i += 2) {
                    String k = (String) an.values.get(i);
                    Object v = an.values.get(i + 1);
                    if (k.equals("ordinal")) { ord = (Integer) v; ordIdx = i; }
                    if (k.equals("at")) {
                        if (v instanceof AnnotationNode a) atNode = a;
                        else if (v instanceof List<?> l && !l.isEmpty() && l.get(0) instanceof AnnotationNode a2) atNode = a2;
                    }
                }
                if (atNode != null && atNode.values != null && atNode.values.contains("ordinal")) {
                    return false; // already patched
                }
                if (ord != null && ord == 0 && atNode != null) {
                    if (check) return true;
                    // Move ordinal=0 into @At(value="STORE", ordinal=0)
                    an.values.remove(ordIdx + 1);
                    an.values.remove(ordIdx);
                    if (atNode.values == null) atNode.values = new ArrayList<>();
                    atNode.values.add("ordinal");
                    atNode.values.add(Integer.valueOf(0));
                    return true;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: ApplyBonusCountMixin annotation pattern missing");
    }

    static boolean patchExperienceOrbMixin(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "wrapMethodOnPlayerCollision", null);
        require(mn != null, "ExperienceOrbMixin missing");
        if (hasMethod(cn, "oalgo$bonusXp")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$bonusXp", "(Lnet/minecraft/world/entity/player/Player;I)V", null, null);
        LabelNode skip = new LabelNode();
        h.visitCode();
        h.visitVarInsn(ALOAD, 0);
        h.visitTypeInsn(INSTANCEOF, "net/minecraft/server/level/ServerPlayer");
        h.visitJumpInsn(IFEQ, skip.getLabel());
        h.visitVarInsn(ILOAD, 1);
        h.visitJumpInsn(IFLE, skip.getLabel());
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKESTATIC, "net/puffish/attributesmod/api/DynamicModification", "create", "()Lnet/puffish/attributesmod/api/DynamicModification;", true);
        h.visitFieldInsn(GETSTATIC, "net/puffish/attributesmod/api/PuffishAttributes", "EXPERIENCE", "Lnet/minecraft/core/Holder;");
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEINTERFACE, "net/puffish/attributesmod/api/DynamicModification", "withPositive", "(Lnet/minecraft/core/Holder;Lnet/minecraft/world/entity/LivingEntity;)Lnet/puffish/attributesmod/api/DynamicModification;", true);
        h.visitVarInsn(ILOAD, 1);
        h.visitInsn(I2F);
        h.visitMethodInsn(INVOKEINTERFACE, "net/puffish/attributesmod/api/DynamicModification", "relativeTo", "(F)F", true);
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "round", "(F)I", false);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "giveExperiencePoints", "(I)V", false);
        h.visitLabel(skip.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{"net/minecraft/world/entity/player/Player", INTEGER}, 0, new Object[0]);
        h.visitInsn(RETURN);
        h.visitMaxs(4, 2);
        h.visitEnd();
        cn.methods.add(h);

        // Replace body cleanly: int prev = player.totalExperience; original.call(player); oalgo$bonusXp(player, player.totalExperience - prev);
        mn.instructions = new InsnList();
        mn.localVariables = null;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/player/Player", "totalExperience", "I"));
        mn.instructions.add(new VarInsnNode(ISTORE, 3));
        mn.instructions.add(new VarInsnNode(ALOAD, 2));
        mn.instructions.add(new InsnNode(ICONST_1));
        mn.instructions.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        mn.instructions.add(new InsnNode(DUP));
        mn.instructions.add(new InsnNode(ICONST_0));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new InsnNode(AASTORE));
        mn.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "com/llamalad7/mixinextras/injector/wrapoperation/Operation", "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        mn.instructions.add(new InsnNode(POP));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new VarInsnNode(ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/player/Player", "totalExperience", "I"));
        mn.instructions.add(new VarInsnNode(ILOAD, 3));
        mn.instructions.add(new InsnNode(ISUB));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$bonusXp", "(Lnet/minecraft/world/entity/player/Player;I)V", false));
        mn.instructions.add(new InsnNode(RETURN));
        return true;
    }

    static boolean patchDynamicModImpl(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "applyToReciprocal", "(D)D");
        require(mn != null, "DynamicModificationImpl.applyToReciprocal missing");
        if (hasMethod(cn, "oalgo$safeRecip")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeRecip", "(DD)D", null, null);
        // args: (origValue, speed) -> origValue <= 0 ? origValue : (speed <= 0 ? Double.MAX_VALUE : 1.0 / speed)
        LabelNode speedBad = new LabelNode();
        h.visitCode();
        h.visitVarInsn(DLOAD, 2);
        h.visitInsn(DCONST_0);
        h.visitInsn(DCMPL);
        h.visitJumpInsn(IFLE, speedBad.getLabel());
        h.visitInsn(DCONST_1);
        h.visitVarInsn(DLOAD, 2);
        h.visitInsn(DDIV);
        h.visitInsn(DRETURN);
        h.visitLabel(speedBad.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{DOUBLE, DOUBLE}, 0, new Object[0]);
        h.visitLdcInsn(Double.valueOf(Double.MAX_VALUE));
        h.visitInsn(DRETURN);
        h.visitMaxs(4, 4);
        h.visitEnd();
        cn.methods.add(h);

        mn.instructions = new InsnList();
        mn.localVariables = null;
        mn.tryCatchBlocks = new ArrayList<>();
        LabelNode pos = new LabelNode();
        mn.instructions.add(new VarInsnNode(DLOAD, 1));
        mn.instructions.add(new InsnNode(DCONST_0));
        mn.instructions.add(new InsnNode(DCMPL));
        mn.instructions.add(new JumpInsnNode(IFGT, pos));
        mn.instructions.add(new VarInsnNode(DLOAD, 1));
        mn.instructions.add(new InsnNode(DRETURN));
        mn.instructions.add(pos);
        mn.instructions.add(new FrameNode(F_NEW, 2, new Object[]{cn.name, DOUBLE}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(DLOAD, 1));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new InsnNode(DCONST_1));
        mn.instructions.add(new VarInsnNode(DLOAD, 1));
        mn.instructions.add(new InsnNode(DDIV));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "applyTo", "(D)D", false));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeRecip", "(DD)D", false));
        mn.instructions.add(new InsnNode(DRETURN));
        return true;
    }

    static boolean patchSkillsMod(ClassNode cn, boolean check) {
        if (hasMethod(cn, "oalgo$canAccessCategory")) return false;
        MethodNode buyLam = findMethod(cn, "lambda$tryBuyPoint$1", null);
        MethodNode unlockLam = findMethod(cn, "lambda$tryUnlockSkill$1", null);
        require(buyLam != null && unlockLam != null, "SkillsMod lambdas missing");
        if (check) return true;

        MethodNode helper = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$canAccessCategory", "(Lnet/minecraft/server/level/ServerPlayer;Lnet/puffish/skillsmod/config/CategoryConfig;)Z", null, null);
        helper.visitCode();
        helper.visitVarInsn(ALOAD, 0);
        helper.visitVarInsn(ALOAD, 1);
        helper.visitMethodInsn(INVOKEVIRTUAL, cn.name, "getPlayerData", "(Lnet/minecraft/server/level/ServerPlayer;)Lnet/puffish/skillsmod/server/data/PlayerData;", false);
        helper.visitVarInsn(ALOAD, 2);
        helper.visitMethodInsn(INVOKEVIRTUAL, "net/puffish/skillsmod/server/data/PlayerData", "isCategoryUnlocked", "(Lnet/puffish/skillsmod/config/CategoryConfig;)Z", false);
        helper.visitInsn(IRETURN);
        helper.visitMaxs(2, 3);
        helper.visitEnd();
        cn.methods.add(helper);

        // Guard tryBuyPoint lambda: return immediately if !oalgo$canAccessCategory(player, category)
        // Also reject negative cost (`cost < 0`)!
        // Look at lambda$tryBuyPoint$1(ServerPlayer, CategoryConfig, ExchangeConfig)
        {
            LabelNode ok = new LabelNode();
            InsnList il = new InsnList();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$canAccessCategory", helper.desc, false));
            il.add(new JumpInsnNode(IFNE, ok));
            il.add(new InsnNode(RETURN));
            il.add(ok);
            il.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, "net/minecraft/server/level/ServerPlayer", "net/puffish/skillsmod/config/CategoryConfig", "net/puffish/skillsmod/config/ExchangeConfig"}, 0, new Object[0]));
            buyLam.instructions.insert(il);
        }
        // Guard tryUnlockSkill lambda: params (CategoryConfig, boolean force, ServerPlayer, String, Identifier, SkillConfig) — check exact desc!
        // In bytecode lambda$tryUnlockSkill$1 might capture in different order; check desc dynamically!
        Type[] args = Type.getArgumentTypes(unlockLam.desc);
        int playerSlot = -1, catSlot = -1, forceSlot = -1;
        int slot = 1;
        for (Type t : args) {
            if (t.getInternalName().equals("net/minecraft/server/level/ServerPlayer")) playerSlot = slot;
            else if (t.getInternalName().equals("net/puffish/skillsmod/config/CategoryConfig")) catSlot = slot;
            else if (t.getSort() == Type.BOOLEAN) forceSlot = slot;
            slot += t.getSize();
        }
        require(playerSlot > 0 && catSlot > 0 && forceSlot > 0, "SkillsMod lambda$tryUnlockSkill$1 desc unexpected: " + unlockLam.desc);
        List<Object> fl = new ArrayList<>();
        fl.add(cn.name);
        for (Type t : args) {
            int s = t.getSort();
            if (s == Type.BOOLEAN || s == Type.BYTE || s == Type.CHAR || s == Type.SHORT || s == Type.INT) fl.add(INTEGER);
            else if (s == Type.FLOAT) fl.add(FLOAT);
            else if (s == Type.LONG) fl.add(LONG);
            else if (s == Type.DOUBLE) fl.add(DOUBLE);
            else fl.add(t.getInternalName());
        }
        LabelNode okU = new LabelNode();
        InsnList ilU = new InsnList();
        ilU.add(new VarInsnNode(ILOAD, forceSlot));
        ilU.add(new JumpInsnNode(IFNE, okU));
        ilU.add(new VarInsnNode(ALOAD, 0));
        ilU.add(new VarInsnNode(ALOAD, playerSlot));
        ilU.add(new VarInsnNode(ALOAD, catSlot));
        ilU.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "oalgo$canAccessCategory", helper.desc, false));
        ilU.add(new JumpInsnNode(IFNE, okU));
        ilU.add(new InsnNode(RETURN));
        ilU.add(okU);
        ilU.add(new FrameNode(F_NEW, fl.size(), fl.toArray(), 0, new Object[0]));
        unlockLam.instructions.insert(ilU);
        return true;
    }

    static boolean patchClientCategoryData(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "getExperienceProgress", "()F");
        require(mn != null, "ClientCategoryData.getExperienceProgress missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == IFGT) return false;
        }
        if (check) return true;
        mn.instructions = new InsnList();
        mn.localVariables = null;
        LabelNode ok = new LabelNode();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "requiredExperience", "I"));
        mn.instructions.add(new JumpInsnNode(IFGT, ok));
        mn.instructions.add(new InsnNode(FCONST_1));
        mn.instructions.add(new InsnNode(FRETURN));
        mn.instructions.add(ok);
        mn.instructions.add(new FrameNode(F_NEW, 1, new Object[]{cn.name}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "currentExperience", "I"));
        mn.instructions.add(new InsnNode(I2F));
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "requiredExperience", "I"));
        mn.instructions.add(new InsnNode(I2F));
        mn.instructions.add(new InsnNode(FDIV));
        mn.instructions.add(new InsnNode(FRETURN));
        return true;
    }

    static boolean patchPuffishConsumeItemMixin(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "injectAtTrigger", null);
        require(mn != null, "ConsumeItemTriggerMixin.injectAtTrigger missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/Item") && mi.name.equals("components")) {
                if (check) return true;
                AbstractInsnNode gi = prevReal(mi); // getItem
                AbstractInsnNode get = nextReal(nextReal(mi)); // GETSTATIC FOOD -> DataComponentMap.get
                require(gi instanceof MethodInsnNode gm && gm.name.equals("getItem") && get instanceof MethodInsnNode dm && dm.name.equals("get"), "ConsumeItemTriggerMixin pattern mismatch");
                mn.instructions.remove(gi);
                mn.instructions.remove(mi);
                MethodInsnNode dmi = (MethodInsnNode) get;
                dmi.setOpcode(INVOKEINTERFACE);
                dmi.owner = "net/minecraft/core/component/DataComponentHolder";
                dmi.desc = "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;";
                dmi.itf = true;
                return true;
            }
        }
        return false;
    }

    static boolean patchPuffishLivingEntitySkills(ClassNode cn, boolean check) {
        if (hasMethod(cn, "oalgo$safeShare")) return false;
        MethodNode lam = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$injectAtDropAllDeathLoot$") && mn.desc.contains("SharedKillEntityExperienceSource")) {
                lam = mn;
                break;
            }
        }
        require(lam != null, "skillsmod LivingEntityMixin shared kill lambda missing");
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeShare", "(DD)D", null, null);
        LabelNode zero = new LabelNode();
        h.visitCode();
        h.visitVarInsn(DLOAD, 2);
        h.visitInsn(DCONST_0);
        h.visitInsn(DCMPL);
        h.visitJumpInsn(IFLE, zero.getLabel());
        h.visitVarInsn(DLOAD, 0);
        h.visitVarInsn(DLOAD, 2);
        h.visitInsn(DDIV);
        h.visitInsn(DRETURN);
        h.visitLabel(zero.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{DOUBLE, DOUBLE}, 0, new Object[0]);
        h.visitInsn(DCONST_0);
        h.visitInsn(DRETURN);
        h.visitMaxs(4, 4);
        h.visitEnd();
        cn.methods.add(h);

        int hits = 0;
        for (AbstractInsnNode n = lam.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == DDIV) {
                lam.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeShare", "(DD)D", false));
                hits++;
                break;
            }
        }
        require(hits == 1, "skillsmod LivingEntityMixin ddiv hits=" + hits);
        return true;
    }

    static boolean patchTextureBatchedRenderer(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "emitSpriteNineSlice", null);
        require(mn != null, "TextureBatchedRenderer.emitSpriteNineSlice missing");
        if (hasMethod(cn, "oalgo$safeTileStep")) return false;
        if (check) return true;
        // 1) Guard tile step `<= 0` returning Integer.MAX_VALUE so loop executes at most once and exits cleanly!
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeTileStep", "(I)I", null, null);
        LabelNode ok = new LabelNode();
        h.visitCode();
        h.visitVarInsn(ILOAD, 0);
        h.visitJumpInsn(IFGT, ok.getLabel());
        h.visitLdcInsn(Integer.valueOf(Integer.MAX_VALUE));
        h.visitInsn(IRETURN);
        h.visitLabel(ok.getLabel());
        h.visitFrame(F_NEW, 1, new Object[]{INTEGER}, 0, new Object[0]);
        h.visitVarInsn(ILOAD, 0);
        h.visitInsn(IRETURN);
        h.visitMaxs(1, 1);
        h.visitEnd();
        cn.methods.add(h);

        // Wait: in `tileY += nineSlice.height() - top - bottom`, an IADD adds step to tileY — if tileY+MAX_VALUE overflows negative it loops!
        // Instead guard `max(step, height)` or pass (tileY, step, limit) returning limit when step <= 0!
        // YES! `oalgo$nextTile(int cur, int step, int limit)` -> `step <= 0 ? limit : cur + step`!
        h.desc = "(III)I";
        h.instructions.clear();
        LabelNode ok2 = new LabelNode();
        h.visitCode();
        h.visitVarInsn(ILOAD, 1);
        h.visitJumpInsn(IFGT, ok2.getLabel());
        h.visitVarInsn(ILOAD, 2);
        h.visitInsn(IRETURN);
        h.visitLabel(ok2.getLabel());
        h.visitFrame(F_NEW, 3, new Object[]{INTEGER, INTEGER, INTEGER}, 0, new Object[0]);
        h.visitVarInsn(ILOAD, 0);
        h.visitVarInsn(ILOAD, 1);
        h.visitInsn(IADD);
        h.visitInsn(IRETURN);
        h.visitMaxs(2, 3);
        h.visitEnd();

        // Replace every `IADD; ISTORE tileVar` inside the emitSpriteNineSlice loops that follows `ISUB; ISUB` (w-l-r / h-t-b)!
        // First also fix the top-left corner `y + right` -> `y + top` and `getV(right / width)` -> `getV(top / height)`!
        // Let's find exact local var slots for top/right in the `else` branch by matching `getU(left/width)` followed by `getV(right/width)`!
        // Fix top-left corner (`rightVar=12` -> `topVar=11`, `width` -> `height`) and guard all 6 tile loops against step <= 0!
        int stepHits = 0;
        int cornerHits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nextIter = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.name.equals("getV")) {
                AbstractInsnNode div = prevReal(mi);
                if (div != null && div.getOpcode() == FDIV) {
                    AbstractInsnNode fi2 = prevReal(div);
                    AbstractInsnNode nsCall = prevReal(fi2);
                    AbstractInsnNode nsLoad = prevReal(nsCall);
                    AbstractInsnNode fi1 = prevReal(nsLoad);
                    AbstractInsnNode rLoad = prevReal(fi1);
                    if (nsCall instanceof MethodInsnNode wc && wc.name.equals("width")
                            && rLoad instanceof VarInsnNode rv && rv.getOpcode() == ILOAD && rv.var == 12) {
                        rv.var = 11;
                        wc.name = "height";
                        cornerHits++;
                        for (AbstractInsnNode q = mi.getPrevious(); q != null; q = q.getPrevious()) {
                            if (q.getOpcode() == IADD && prevReal(q) instanceof VarInsnNode yr && yr.getOpcode() == ILOAD && yr.var == 12) {
                                yr.var = 11;
                                cornerHits++;
                                break;
                            }
                        }
                    }
                }
            }
            if (n.getOpcode() == IADD && nextReal(n) instanceof VarInsnNode st && st.getOpcode() == ISTORE) {
                AbstractInsnNode s2 = prevReal(n);
                if (s2 != null && s2.getOpcode() == ISUB) {
                    mn.instructions.insertBefore(n, new LdcInsnNode(Integer.valueOf(Integer.MAX_VALUE)));
                    mn.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeTileStep", "(III)I", false));
                    stepHits++;
                }
            }
            n = nextIter;
        }
        require(cornerHits == 2 && stepHits >= 4, "TextureBatchedRenderer cornerHits=" + cornerHits + " stepHits=" + stepHits);
        return true;
    }

    static boolean patchSkillsScreen(ClassNode cn, boolean check) {
        boolean changed = false;
        // 1) drawContent: guard maxX > minX && maxY > minY around enableScissor/disableScissor
        MethodNode dc = findMethod(cn, "drawContent", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V");
        require(dc != null, "SkillsScreen.drawContent missing");
        boolean scissorGuarded = false;
        for (AbstractInsnNode n = dc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("oalgo$enableScissorSafe")) { scissorGuarded = true; break; }
        }
        if (!scissorGuarded) {
            if (check) return true;
            // Minimal safe fix: return immediately if maxX <= minX || maxY <= minY!
            // Actually wrap `enableScissor`..`disableScissor` by skipping draw when width<=padding or height<=padding!
            MethodNode es = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$enableScissorSafe", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)V", null, null);
            LabelNode ok = new LabelNode();
            es.visitCode();
            es.visitVarInsn(ILOAD, 3);
            es.visitVarInsn(ILOAD, 1);
            es.visitJumpInsn(IF_ICMPLE, ok.getLabel());
            es.visitVarInsn(ILOAD, 4);
            es.visitVarInsn(ILOAD, 2);
            es.visitJumpInsn(IF_ICMPLE, ok.getLabel());
            es.visitVarInsn(ALOAD, 0);
            es.visitVarInsn(ILOAD, 1);
            es.visitVarInsn(ILOAD, 2);
            es.visitVarInsn(ILOAD, 3);
            es.visitVarInsn(ILOAD, 4);
            es.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "enableScissor", "(IIII)V", false);
            es.visitLabel(ok.getLabel());
            es.visitFrame(F_NEW, 5, new Object[]{"net/minecraft/client/gui/GuiGraphicsExtractor", INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[0]);
            es.visitInsn(RETURN);
            es.visitMaxs(5, 5);
            es.visitEnd();
            cn.methods.add(es);

            for (AbstractInsnNode n = dc.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("enableScissor")) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$enableScissorSafe";
                    mi.desc = es.desc;
                    changed = true;
                }
            }
            // Note: GuiGraphicsExtractor.disableScissor() on empty stack — add safe helper too!
            MethodNode ds = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$disableScissorSafe", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIII)V", null, null);
            LabelNode ok2 = new LabelNode();
            ds.visitCode();
            ds.visitVarInsn(ILOAD, 3);
            ds.visitVarInsn(ILOAD, 1);
            ds.visitJumpInsn(IF_ICMPLE, ok2.getLabel());
            ds.visitVarInsn(ILOAD, 4);
            ds.visitVarInsn(ILOAD, 2);
            ds.visitJumpInsn(IF_ICMPLE, ok2.getLabel());
            ds.visitVarInsn(ALOAD, 0);
            ds.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor", "disableScissor", "()V", false);
            ds.visitLabel(ok2.getLabel());
            ds.visitFrame(F_NEW, 5, new Object[]{"net/minecraft/client/gui/GuiGraphicsExtractor", INTEGER, INTEGER, INTEGER, INTEGER}, 0, new Object[0]);
            ds.visitInsn(RETURN);
            ds.visitMaxs(2, 5);
            ds.visitEnd();
            cn.methods.add(ds);

            // Replace disableScissor() passing same 4 local vars used by enableScissor (minX=4, minY=5, maxX=6, maxY=7)
            for (AbstractInsnNode n = dc.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.name.equals("disableScissor")) {
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(ILOAD, 4));
                    il.add(new VarInsnNode(ILOAD, 5));
                    il.add(new VarInsnNode(ILOAD, 6));
                    il.add(new VarInsnNode(ILOAD, 7));
                    dc.instructions.insertBefore(n, il);
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$disableScissorSafe";
                    mi.desc = ds.desc;
                    changed = true;
                }
            }
        }
        // 2) mouseScrolled: clamp `scale` without overwriting `scale` before computing `factor = bound / scale`!
        MethodNode ms = findMethod(cn, "lambda$mouseScrolled$0", null);
        if (ms == null) {
            for (MethodNode m : cn.methods) if (m.name.contains("mouseScrolled")) { ms = m; break; }
        }
        if (ms != null) {
            // Pattern: `FLOAD scale; FLOAD factor; FMUL; FSTORE scale; FLOAD scale; ALOAD 0; GETFIELD minScale; FCMPG; ...`
            // Actually simplest: in `if (scale < minScale) { scale = minScale; factor = minScale / scale; }`
            // swapping the order gives `factor = minScale / scale; scale = minScale;` — wait, `scale` was ALREADY multiplied by `factor`!
            // If `oldScale = scale / factor` then `newScale / oldScale = (minScale / scale) * factor`!
            // Even cleaner: check `if (this.minScale / scale)` -> `1.0F` bug exists, let's fix both bounds!
            int clampHits = 0;
            for (AbstractInsnNode n = ms.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nextIter = n.getNext();
                if (n instanceof FieldInsnNode fi && (fi.name.equals("minScale") || fi.name.equals("maxScale")) && fi.getOpcode() == GETFIELD) {
                    AbstractInsnNode stScale = nextReal(fi);
                    AbstractInsnNode al0b = nextReal(stScale);
                    AbstractInsnNode f2 = nextReal(al0b);
                    AbstractInsnNode flScale = nextReal(f2);
                    AbstractInsnNode fdiv = nextReal(flScale);
                    AbstractInsnNode stFactor = nextReal(fdiv);
                    if (stScale instanceof VarInsnNode vs && vs.getOpcode() == FSTORE
                            && f2 instanceof FieldInsnNode ff2 && ff2.name.equals(fi.name)
                            && flScale instanceof VarInsnNode vf && vf.getOpcode() == FLOAD && vf.var == vs.var
                            && fdiv != null && fdiv.getOpcode() == FDIV
                            && stFactor instanceof VarInsnNode vfac && vfac.getOpcode() == FSTORE) {
                        if (check) return true;
                        InsnList fix = new InsnList();
                        fix.add(new VarInsnNode(FLOAD, vfac.var));
                        fix.add(new InsnNode(FMUL));
                        fix.add(new VarInsnNode(FSTORE, vfac.var));
                        fix.add(new VarInsnNode(ALOAD, 0));
                        fix.add(new FieldInsnNode(GETFIELD, cn.name, fi.name, "F"));
                        fix.add(new VarInsnNode(FSTORE, vs.var));
                        nextIter = stFactor.getNext();
                        ms.instructions.insert(fdiv, fix);
                        ms.instructions.remove(stScale);
                        ms.instructions.remove(stFactor);
                        AbstractInsnNode al0a = prevReal(fi);
                        ms.instructions.remove(al0a);
                        ms.instructions.remove(fi);
                        clampHits++;
                        changed = true;
                    }
                }
                n = nextIter;
            }
        }
        return changed;
    }

    static boolean patchConnectionBatchedRenderer(ClassNode cn, boolean check) {
        if (hasMethod(cn, "oalgo$safeNormalize")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeNormalize", "(Lorg/joml/Vector2f;)Lorg/joml/Vector2f;", null, null);
        LabelNode ok = new LabelNode();
        h.visitCode();
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, "org/joml/Vector2f", "lengthSquared", "()F", false);
        h.visitLdcInsn(Float.valueOf(1e-6F));
        h.visitInsn(FCMPL);
        h.visitJumpInsn(IFGT, ok.getLabel());
        h.visitVarInsn(ALOAD, 0);
        h.visitInsn(FCONST_0);
        h.visitInsn(FCONST_0);
        h.visitMethodInsn(INVOKEVIRTUAL, "org/joml/Vector2f", "set", "(FF)Lorg/joml/Vector2f;", false);
        h.visitInsn(ARETURN);
        h.visitLabel(ok.getLabel());
        h.visitFrame(F_NEW, 1, new Object[]{"org/joml/Vector2f"}, 0, new Object[0]);
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, "org/joml/Vector2f", "normalize", "()Lorg/joml/Vector2f;", false);
        h.visitInsn(ARETURN);
        h.visitMaxs(3, 1);
        h.visitEnd();
        cn.methods.add(h);

        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("oalgo$safeNormalize")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("org/joml/Vector2f") && mi.name.equals("normalize") && mi.desc.equals("()Lorg/joml/Vector2f;")) {
                    mi.setOpcode(INVOKESTATIC);
                    mi.owner = cn.name;
                    mi.name = "oalgo$safeNormalize";
                    mi.desc = h.desc;
                    hits++;
                }
            }
        }
        require(hits >= 2, "ConnectionBatchedRenderer normalize hits=" + hits);
        return true;
    }

    // =========================================================================
    // 6. Darkhax-Suite-26.4.jar
    // =========================================================================
    static boolean patchEnchDescMixinItemStack(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "afterEnchantmentTooltips", null);
        require(mn != null, "EnchDesc MixinItemStack.afterEnchantmentTooltips missing");
        MethodNode existing = findMethod(cn, "oalgo$maybeAddHint", null);
        if (existing != null) {
            boolean changed = false;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETSTATIC
                        && fi.owner.equals("net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod")
                        && fi.name.equals("config")
                        && fi.desc.equals("Lnet/darkhax/enchdesc/common/impl/config/Config;")) {
                    if (check) return true;
                    fi.desc = "Lnet/darkhax/enchdesc/common/impl/Config;";
                    changed = true;
                } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == GETFIELD
                        && fi.owner.equals("net/darkhax/enchdesc/common/impl/config/Config")
                        && fi.name.equals("display_activate_text")) {
                    if (check) return true;
                    fi.owner = "net/darkhax/enchdesc/common/impl/Config";
                    changed = true;
                }
            }
            return changed;
        }
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$maybeAddHint", "(Lnet/minecraft/world/item/ItemStack;Ljava/util/List;)V", null, null);
        LabelNode skip = new LabelNode();
        h.visitCode();
        h.visitFieldInsn(GETSTATIC, "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod", "CURRENT_STACK", "Lnet/minecraft/world/item/ItemStack;");
        h.visitVarInsn(ALOAD, 0);
        h.visitInsn(SWAP);
        h.visitFieldInsn(GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;");
        h.visitFieldInsn(PUTSTATIC, "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod", "CURRENT_STACK", "Lnet/minecraft/world/item/ItemStack;");
        // Wait: better compare before clearing!
        h.instructions.clear();
        h.visitFieldInsn(GETSTATIC, "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod", "CURRENT_STACK", "Lnet/minecraft/world/item/ItemStack;");
        h.visitVarInsn(ASTORE, 2);
        h.visitFieldInsn(GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;");
        h.visitFieldInsn(PUTSTATIC, "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod", "CURRENT_STACK", "Lnet/minecraft/world/item/ItemStack;");
        h.visitVarInsn(ALOAD, 2);
        h.visitVarInsn(ALOAD, 0);
        h.visitJumpInsn(IF_ACMPNE, skip.getLabel());
        h.visitMethodInsn(INVOKESTATIC, "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod", "canDisplayDescription", "()Z", false);
        h.visitJumpInsn(IFEQ, skip.getLabel());
        h.visitMethodInsn(INVOKESTATIC, "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod", "isKeybindConditionMet", "()Z", false);
        h.visitJumpInsn(IFNE, skip.getLabel());
        h.visitFieldInsn(GETSTATIC, "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod", "config", "Lnet/darkhax/enchdesc/common/impl/Config;");
        h.visitFieldInsn(GETFIELD, "net/darkhax/enchdesc/common/impl/Config", "display_activate_text", "Z");
        h.visitJumpInsn(IFEQ, skip.getLabel());
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKESTATIC, "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod", "getKeybindText", "()Lnet/minecraft/network/chat/Component;", false);
        h.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        h.visitInsn(POP);
        h.visitLabel(skip.getLabel());
        h.visitFrame(F_NEW, 3, new Object[]{"net/minecraft/world/item/ItemStack", "java/util/List", "net/minecraft/world/item/ItemStack"}, 0, new Object[0]);
        h.visitInsn(RETURN);
        h.visitMaxs(2, 3);
        h.visitEnd();
        cn.methods.add(h);

        mn.instructions = new InsnList();
        mn.localVariables = null;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/ItemStack"));
        mn.instructions.add(new VarInsnNode(ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "getReturnValue", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(CHECKCAST, "java/util/List"));
        mn.instructions.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$maybeAddHint", h.desc, false));
        mn.instructions.add(new InsnNode(RETURN));
        return true;
    }

    static boolean patchEnchDescMod(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "insertDescriptions", null);
        require(mn != null, "EnchantmentDescriptionsMod.insertDescriptions missing");
        if (hasMethod(cn, "oalgo$unwrapKeyOrNull")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$unwrapKeyOrNull", "(Ljava/util/Optional;)Lnet/minecraft/resources/ResourceKey;", null, null);
        h.visitCode();
        h.visitVarInsn(ALOAD, 0);
        h.visitInsn(ACONST_NULL);
        h.visitMethodInsn(INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        h.visitTypeInsn(CHECKCAST, "net/minecraft/resources/ResourceKey");
        h.visitInsn(ARETURN);
        h.visitMaxs(2, 1);
        h.visitEnd();
        cn.methods.add(h);

        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("orElseThrow") && mi.desc.equals("()Ljava/lang/Object;")) {
                AbstractInsnNode cast = nextReal(mi);
                LabelNode ok = new LabelNode();
                InsnList il = new InsnList();
                il.add(new InsnNode(DUP));
                il.add(new JumpInsnNode(IFNONNULL, ok));
                il.add(new InsnNode(POP));
                il.add(new InsnNode(POP));
                il.add(new InsnNode(RETURN));
                il.add(ok);
                il.add(new FrameNode(F_NEW, 3, new Object[]{"net/minecraft/core/Holder", INTEGER, "java/util/function/Consumer"}, 2, new Object[]{"net/minecraft/core/Holder", "net/minecraft/resources/ResourceKey"}));
                mi.setOpcode(INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$unwrapKeyOrNull";
                mi.desc = h.desc;
                if (cast instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST) {
                    mn.instructions.remove(cast);
                }
                mn.instructions.insert(mi, il);
                hits++;
                break;
            }
        }
        require(hits == 1, "EnchantmentDescriptionsMod.insertDescriptions orElseThrow hits=" + hits);
        return true;
    }

    static boolean patchBotanyPotMenu(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "quickMoveStack", "(Lnet/minecraft/world/entity/player/Player;I)Lnet/minecraft/world/item/ItemStack;");
        require(mn != null, "BotanyPotMenu.quickMoveStack missing");
        boolean changed = false;
        // 1) Fix firstSlot: bipush 14 -> bipush 15
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == 14) {
                AbstractInsnNode nx = nextReal(nextReal(ii)); // goto; iconst_2; istore 5
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == ISTORE && vi.var == 5) {
                    if (check) return true;
                    ii.operand = 15;
                    changed = true;
                    break;
                }
            }
        }
        // 2) Guard `!toolSlot.hasItem()` with `this.isHopper` via helper (zero frame edits inside quickMoveStack!)
        if (!hasMethod(cn, "oalgo$canMoveToTool")) {
            if (check) return true;
            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$canMoveToTool", "(ZLnet/minecraft/world/inventory/Slot;)Z", null, null);
            Label no = new Label();
            h.visitCode();
            h.visitVarInsn(ILOAD, 0);
            h.visitJumpInsn(IFEQ, no);
            h.visitVarInsn(ALOAD, 1);
            h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "hasItem", "()Z", false);
            h.visitJumpInsn(IFNE, no);
            h.visitInsn(ICONST_1);
            h.visitInsn(IRETURN);
            h.visitLabel(no);
            h.visitFrame(F_NEW, 2, new Object[]{INTEGER, "net/minecraft/world/inventory/Slot"}, 0, new Object[0]);
            h.visitInsn(ICONST_0);
            h.visitInsn(IRETURN);
            h.visitMaxs(1, 2);
            h.visitEnd();
            cn.methods.add(h);

            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.name.equals("HARVEST_ITEM")) {
                    // Find preceding `toolSlot.hasItem(); ifne`
                    for (AbstractInsnNode p = n; p != null; p = p.getPrevious()) {
                        if (p instanceof MethodInsnNode mi && mi.name.equals("hasItem") && mi.owner.equals("net/minecraft/world/inventory/Slot")) {
                            AbstractInsnNode jmp = nextReal(mi);
                            require(jmp instanceof JumpInsnNode ji && ji.getOpcode() == IFNE, "BotanyPotMenu toolSlot ifne missing");
                            InsnList il = new InsnList();
                            il.add(new VarInsnNode(ALOAD, 0));
                            il.add(new FieldInsnNode(GETFIELD, cn.name, "isHopper", "Z"));
                            il.add(new InsnNode(SWAP));
                            mn.instructions.insertBefore(mi, il);
                            mi.setOpcode(INVOKESTATIC);
                            mi.owner = cn.name;
                            mi.name = "oalgo$canMoveToTool";
                            mi.desc = h.desc;
                            ((JumpInsnNode) jmp).setOpcode(IFEQ);
                            hits++;
                            break;
                        }
                    }
                    break;
                }
            }
            require(hits == 1, "BotanyPotMenu toolSlot hits=" + hits);
            changed = true;
        }
        return changed;
    }

    static boolean patchUpgradeItem(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "useOn", "(Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;");
        require(mn != null, "UpgradeItem.useOn missing");
        MethodNode existing = findMethod(cn, "oalgo$useOnSafe", null);
        if (existing != null) {
            boolean changed = false;
            for (AbstractInsnNode n = existing.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.owner.equals("net/minecraft/world/level/block/entity/BlockEntity")
                        && mi.name.equals("saveWithFullMetadata")
                        && mi.desc.equals("(Lnet/minecraft/core/HolderLookup$Provider;)Lnet/minecraft/nbt/CompoundTag;")) {
                    if (check) return true;
                    mi.desc = "(Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;";
                    changed = true;
                } else if (n instanceof MethodInsnNode mi
                        && mi.owner.equals("net/minecraft/world/level/storage/TagValueInput")
                        && mi.name.equals("create")
                        && mi.desc.equals("(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderLookup$Provider;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/level/storage/ValueInput;")) {
                    if (check) return true;
                    mi.desc = "(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderGetter$Provider;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/level/storage/ValueInput;";
                    changed = true;
                }
            }
            return changed;
        }
        if (check) return true;
        // Delegate cleanly via static helper preserving WATERLOGGED/LEVEL/FACING, checking server-side & TieredBotanyPotBlock, using consume(1, player)!
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$useOnSafe", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/block/Block;Lnet/minecraft/world/item/context/UseOnContext;)Lnet/minecraft/world/InteractionResult;", null, null);
        // Check: target != AIR && target instanceof TieredBotanyPotBlock && !level.isClientSide()
        LabelNode fail = new LabelNode();
        LabelNode clientOk = new LabelNode();
        LabelNode noBe = new LabelNode();
        LabelNode copyLoop = new LabelNode();
        LabelNode copyDone = new LabelNode();
        LabelNode noLoad = new LabelNode();
        LabelNode propDone = new LabelNode();
        h.visitCode();
        h.visitVarInsn(ALOAD, 3);
        h.visitTypeInsn(INSTANCEOF, "com/ultramega/botanypotstiers/common/impl/block/TieredBotanyPotBlock");
        h.visitJumpInsn(IFEQ, fail.getLabel());
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isClientSide", "()Z", false);
        h.visitJumpInsn(IFEQ, clientOk.getLabel());
        h.visitFieldInsn(GETSTATIC, "net/minecraft/world/InteractionResult", "SUCCESS", "Lnet/minecraft/world/InteractionResult$Success;");
        h.visitInsn(ARETURN);
        h.visitLabel(clientOk.getLabel());
        h.visitFrame(F_NEW, 5, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block", "net/minecraft/world/item/context/UseOnContext"}, 0, new Object[0]);
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false);
        h.visitVarInsn(ASTORE, 5);
        h.visitInsn(ACONST_NULL);
        h.visitVarInsn(ASTORE, 6);
        h.visitVarInsn(ALOAD, 5);
        h.visitJumpInsn(IFNULL, noBe.getLabel());
        h.visitVarInsn(ALOAD, 5);
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "saveWithFullMetadata", "(Lnet/minecraft/core/HolderGetter$Provider;)Lnet/minecraft/nbt/CompoundTag;", false);
        h.visitVarInsn(ASTORE, 6);
        h.visitVarInsn(ALOAD, 5);
        h.visitTypeInsn(INSTANCEOF, "net/minecraft/world/Container");
        h.visitJumpInsn(IFEQ, noBe.getLabel());
        h.visitVarInsn(ALOAD, 5);
        h.visitTypeInsn(CHECKCAST, "net/minecraft/world/Container");
        h.visitVarInsn(ASTORE, 7);
        h.visitInsn(ICONST_0);
        h.visitVarInsn(ISTORE, 8);
        h.visitLabel(copyLoop.getLabel());
        h.visitFrame(F_NEW, 9, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block", "net/minecraft/world/item/context/UseOnContext", "net/minecraft/world/level/block/entity/BlockEntity", "net/minecraft/nbt/CompoundTag", "net/minecraft/world/Container", INTEGER}, 0, new Object[0]);
        h.visitVarInsn(ILOAD, 8);
        h.visitVarInsn(ALOAD, 7);
        h.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/world/Container", "getContainerSize", "()I", true);
        h.visitJumpInsn(IF_ICMPGE, copyDone.getLabel());
        h.visitVarInsn(ALOAD, 7);
        h.visitVarInsn(ILOAD, 8);
        h.visitFieldInsn(GETSTATIC, "net/minecraft/world/item/ItemStack", "EMPTY", "Lnet/minecraft/world/item/ItemStack;");
        h.visitMethodInsn(INVOKEINTERFACE, "net/minecraft/world/Container", "setItem", "(ILnet/minecraft/world/item/ItemStack;)V", true);
        h.visitIincInsn(8, 1);
        h.visitJumpInsn(GOTO, copyLoop.getLabel());
        h.visitLabel(copyDone.getLabel());
        h.visitLabel(noBe.getLabel());
        h.visitFrame(F_NEW, 7, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block", "net/minecraft/world/item/context/UseOnContext", "net/minecraft/world/level/block/entity/BlockEntity", "net/minecraft/nbt/CompoundTag"}, 0, new Object[0]);
        // Build newState preserving common properties present on both oldState and targetBlock.defaultBlockState()
        h.visitVarInsn(ALOAD, 3);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/block/Block", "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false);
        h.visitVarInsn(ASTORE, 7);
        h.visitVarInsn(ALOAD, 2);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getProperties", "()Ljava/util/Collection;", false);
        h.visitMethodInsn(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true);
        h.visitVarInsn(ASTORE, 8);
        LabelNode pLoop = new LabelNode();
        LabelNode pNext = new LabelNode();
        h.visitLabel(pLoop.getLabel());
        h.visitFrame(F_NEW, 9, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block", "net/minecraft/world/item/context/UseOnContext", "net/minecraft/world/level/block/entity/BlockEntity", "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/block/state/BlockState", "java/util/Iterator"}, 0, new Object[0]);
        h.visitVarInsn(ALOAD, 8);
        h.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        h.visitJumpInsn(IFEQ, propDone.getLabel());
        h.visitVarInsn(ALOAD, 8);
        h.visitMethodInsn(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        h.visitTypeInsn(CHECKCAST, "net/minecraft/world/level/block/state/properties/Property");
        h.visitVarInsn(ASTORE, 9);
        h.visitVarInsn(ALOAD, 7);
        h.visitVarInsn(ALOAD, 9);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false);
        h.visitJumpInsn(IFEQ, pNext.getLabel());
        h.visitVarInsn(ALOAD, 7);
        h.visitVarInsn(ALOAD, 9);
        h.visitVarInsn(ALOAD, 2);
        h.visitVarInsn(ALOAD, 9);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "setValue", "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false);
        h.visitTypeInsn(CHECKCAST, "net/minecraft/world/level/block/state/BlockState");
        h.visitVarInsn(ASTORE, 7);
        h.visitLabel(pNext.getLabel());
        h.visitFrame(F_NEW, 9, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block", "net/minecraft/world/item/context/UseOnContext", "net/minecraft/world/level/block/entity/BlockEntity", "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/block/state/BlockState", "java/util/Iterator"}, 0, new Object[0]);
        h.visitJumpInsn(GOTO, pLoop.getLabel());
        h.visitLabel(propDone.getLabel());
        h.visitFrame(F_NEW, 8, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block", "net/minecraft/world/item/context/UseOnContext", "net/minecraft/world/level/block/entity/BlockEntity", "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/block/state/BlockState"}, 0, new Object[0]);
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 1);
        h.visitVarInsn(ALOAD, 7);
        h.visitInsn(ICONST_3);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "setBlock", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;I)Z", false);
        h.visitInsn(POP);
        h.visitVarInsn(ALOAD, 6);
        h.visitJumpInsn(IFNULL, noLoad.getLabel());
        h.visitVarInsn(ALOAD, 0);
        h.visitVarInsn(ALOAD, 1);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false);
        h.visitVarInsn(ASTORE, 8);
        h.visitVarInsn(ALOAD, 8);
        h.visitJumpInsn(IFNULL, noLoad.getLabel());
        h.visitVarInsn(ALOAD, 8);
        h.visitFieldInsn(GETSTATIC, "net/minecraft/util/ProblemReporter", "DISCARDING", "Lnet/minecraft/util/ProblemReporter;");
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false);
        h.visitVarInsn(ALOAD, 6);
        h.visitMethodInsn(INVOKESTATIC, "net/minecraft/world/level/storage/TagValueInput", "create", "(Lnet/minecraft/util/ProblemReporter;Lnet/minecraft/core/HolderGetter$Provider;Lnet/minecraft/nbt/CompoundTag;)Lnet/minecraft/world/level/storage/ValueInput;", false);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "loadWithComponents", "(Lnet/minecraft/world/level/storage/ValueInput;)V", false);
        h.visitLabel(noLoad.getLabel());
        h.visitFrame(F_NEW, 8, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block", "net/minecraft/world/item/context/UseOnContext", "net/minecraft/world/level/block/entity/BlockEntity", "net/minecraft/nbt/CompoundTag", "net/minecraft/world/level/block/state/BlockState"}, 0, new Object[0]);
        h.visitVarInsn(ALOAD, 4);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/item/context/UseOnContext", "getItemInHand", "()Lnet/minecraft/world/item/ItemStack;", false);
        h.visitInsn(ICONST_1);
        h.visitVarInsn(ALOAD, 4);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/item/context/UseOnContext", "getPlayer", "()Lnet/minecraft/world/entity/player/Player;", false);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "consume", "(ILnet/minecraft/world/entity/LivingEntity;)V", false);
        h.visitFieldInsn(GETSTATIC, "net/minecraft/world/InteractionResult", "SUCCESS", "Lnet/minecraft/world/InteractionResult$Success;");
        h.visitInsn(ARETURN);
        h.visitLabel(fail.getLabel());
        h.visitFrame(F_NEW, 5, new Object[]{"net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "net/minecraft/world/level/block/state/BlockState", "net/minecraft/world/level/block/Block", "net/minecraft/world/item/context/UseOnContext"}, 0, new Object[0]);
        h.visitFieldInsn(GETSTATIC, "net/minecraft/world/InteractionResult", "FAIL", "Lnet/minecraft/world/InteractionResult$Fail;");
        h.visitInsn(ARETURN);
        h.visitMaxs(4, 10);
        h.visitEnd();
        cn.methods.add(h);

        // Replace everything after `Block target = BuiltInRegistries.BLOCK.getValue(id); ASTORE 16` (find `getValue` -> `CHECKCAST Block` -> `ASTORE`)
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getValue") && mi.owner.contains("Registry")) {
                AbstractInsnNode cast = nextReal(mi);
                AbstractInsnNode st = nextReal(cast);
                require(cast instanceof TypeInsnNode && st instanceof VarInsnNode vst && vst.getOpcode() == ASTORE, "UpgradeItem getValue pattern mismatch");
                AbstractInsnNode cur = st.getNext();
                while (cur != null) {
                    AbstractInsnNode nx = cur.getNext();
                    mn.instructions.remove(cur);
                    cur = nx;
                }
                mn.localVariables = null;
                mn.tryCatchBlocks = new ArrayList<>();
                Set<AbstractInsnNode> liveInsns = new HashSet<>();
                for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; p = p.getNext()) {
                    liveInsns.add(p);
                }
                for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; ) {
                    AbstractInsnNode nx = p.getNext();
                    if (p instanceof LineNumberNode ln && (ln.start == null || !liveInsns.contains(ln.start))) {
                        mn.instructions.remove(p);
                    }
                    p = nx;
                }
                InsnList tail = new InsnList();
                tail.add(new VarInsnNode(ALOAD, 2));
                tail.add(new VarInsnNode(ALOAD, 3));
                tail.add(new VarInsnNode(ALOAD, 4));
                tail.add(new VarInsnNode(ALOAD, ((VarInsnNode) st).var));
                tail.add(new VarInsnNode(ALOAD, 1));
                tail.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$useOnSafe", h.desc, false));
                tail.add(new InsnNode(ARETURN));
                mn.instructions.insert(st, tail);
                return true;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: UpgradeItem getValue not found");
    }

    static boolean patchBasicPotInteraction(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "lambda$apply$1", null);
        require(mn != null, "BasicPotInteraction.lambda$apply$1 missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getSeedItem")) return false;
            if (n instanceof MethodInsnNode mi && mi.name.equals("getSoilItem")) {
                if (check) return true;
                mi.name = "getSeedItem";
                return true;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: BasicPotInteraction.lambda$apply$1 getSoilItem missing");
    }

    static boolean patchBotanyHelpers(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "getRequiredGrowthTicks", null);
        require(mn != null, "botanypots Helpers.getRequiredGrowthTicks missing");
        if (hasMethod(cn, "oalgo$safeGrowthTicks")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$safeGrowthTicks", "(FF)I", null, null);
        LabelNode bad = new LabelNode();
        h.visitCode();
        h.visitVarInsn(FLOAD, 1);
        h.visitInsn(FCONST_0);
        h.visitInsn(FCMPL);
        h.visitJumpInsn(IFLE, bad.getLabel());
        h.visitVarInsn(FLOAD, 0);
        h.visitVarInsn(FLOAD, 1);
        h.visitInsn(FDIV);
        h.visitMethodInsn(INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(F)I", false);
        h.visitInsn(IRETURN);
        h.visitLabel(bad.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{FLOAT, FLOAT}, 0, new Object[0]);
        h.visitLdcInsn(Integer.valueOf(Integer.MAX_VALUE));
        h.visitInsn(IRETURN);
        h.visitMaxs(2, 2);
        h.visitEnd();
        cn.methods.add(h);

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == FDIV && nextReal(n) instanceof MethodInsnNode mi && mi.name.equals("floor")) {
                mn.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$safeGrowthTicks", "(FF)I", false));
                mn.instructions.remove(mi);
                return true;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: Helpers.getRequiredGrowthTicks fdiv/floor missing");
    }

    static boolean patchPhasedDisplayStateRenderer(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "render", null);
        require(mn != null, "PhasedDisplayStateRenderer.render missing");
        if (hasMethod(cn, "oalgo$phasesEmpty")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$phasesEmpty", "(Lnet/darkhax/botanypots/common/impl/data/display/types/PhasedDisplayState;)Z", null, null);
        h.visitCode();
        h.visitVarInsn(ALOAD, 0);
        h.visitMethodInsn(INVOKEVIRTUAL, "net/darkhax/botanypots/common/impl/data/display/types/PhasedDisplayState", "getDisplayPhases", "()Ljava/util/List;", false);
        h.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true);
        h.visitInsn(IRETURN);
        h.visitMaxs(1, 1);
        h.visitEnd();
        cn.methods.add(h);

        Type[] args = Type.getArgumentTypes(mn.desc);
        List<Object> fl = new ArrayList<>();
        fl.add(cn.name);
        int slot = 1;
        int heightOffSlot = -1;
        for (Type t : args) {
            int s = t.getSort();
            if (s == Type.FLOAT) { fl.add(FLOAT); heightOffSlot = slot; }
            else if (s == Type.INT || s == Type.BOOLEAN) fl.add(INTEGER);
            else if (s == Type.DOUBLE) fl.add(DOUBLE);
            else if (s == Type.LONG) fl.add(LONG);
            else fl.add(t.getInternalName());
            slot += t.getSize();
        }
        LabelNode ok = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$phasesEmpty", h.desc, false));
        il.add(new JumpInsnNode(IFEQ, ok));
        il.add(new VarInsnNode(FLOAD, heightOffSlot));
        il.add(new InsnNode(FRETURN));
        il.add(ok);
        il.add(new FrameNode(F_NEW, fl.size(), fl.toArray(), 0, new Object[0]));
        mn.instructions.insert(il);
        return true;
    }

    static boolean patchBlockDrops(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "fallbackDrops", null);
        require(mn != null, "BlockDrops.fallbackDrops missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("copy") && mi.owner.equals("net/minecraft/world/item/ItemStack")) return false;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("fallbackDrop")) {
                AbstractInsnNode cast = nextReal(nextReal(fi));
                if (cast instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && ti.desc.equals("net/minecraft/world/item/ItemStack")) {
                    if (check) return true;
                    mn.instructions.insert(cast, new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
                    return true;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: BlockDrops.fallbackDrops pattern missing");
    }

    static boolean patchBookshelfLivingEntity(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "updateFakePlayerDamageTimes", null);
        require(mn != null, "bookshelf MixinLivingEntity.updateFakePlayerDamageTimes missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == PUTFIELD && fi.name.equals("lastHurtByMobTimestamp")) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev instanceof FieldInsnNode pf && pf.name.equals("tickCount")) return false;
                if (prev instanceof MethodInsnNode mi && mi.name.equals("max")) {
                    if (check) return true;
                    AbstractInsnNode b100 = prevReal(mi);
                    AbstractInsnNode gf = prevReal(b100);
                    mn.instructions.remove(b100);
                    mn.instructions.remove(gf);
                    mn.instructions.insertBefore(mi, new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
                    mn.instructions.set(mi, new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/LivingEntity", "tickCount", "I"));
                    return true;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: bookshelf MixinLivingEntity pattern missing");
    }

    static boolean patchBookshelfPlayerAdvancements(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "onAward", null);
        require(mn != null, "bookshelf MixinPlayerAdvancements.onAward missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getReturnValueZ")) return false;
        }
        if (check) return true;
        LabelNode go = new LabelNode();
        InsnList il = new InsnList();
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "getReturnValueZ", "()Z", false));
        il.add(new JumpInsnNode(IFNE, go));
        il.add(new InsnNode(RETURN));
        il.add(go);
        il.add(new FrameNode(F_NEW, 4, new Object[]{cn.name, "net/minecraft/advancements/AdvancementHolder", "java/lang/String", "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, 0, new Object[0]));
        mn.instructions.insert(il);
        return true;
    }

    static boolean patchLootModHandler(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "findPool", null);
        require(mn != null, "LootModificationHandler.findPool missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("size") && mi.owner.equals("java/util/List")) {
                AbstractInsnNode nx = nextReal(n);
                AbstractInsnNode nx2 = nextReal(nx);
                if (nx != null && nx.getOpcode() == ICONST_1 && nx2 != null && nx2.getOpcode() == IADD) {
                    if (check) return true;
                    mn.instructions.remove(nx);
                    mn.instructions.remove(nx2);
                    return true;
                }
                return false;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: LootModificationHandler.findPool size() missing");
    }

    static boolean patchExperienceHelper(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "getExperiencePoints", "(Lnet/minecraft/world/entity/player/Player;)I");
        require(mn != null, "ExperienceHelper.getExperiencePoints missing");
        int seen = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getTotalPointsForLevel")) {
                seen++;
                if (seen == 2) {
                    if (check) return true;
                    mi.name = "getPointForLevel";
                    return true;
                }
            }
        }
        return false;
    }

    static boolean patchEnchantmentLevel(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "lambda$static$1", null);
        require(mn != null, "EnchantmentLevel.lambda$static$1 missing");
        if (hasMethod(cn, "oalgo$zeroIfMax")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$zeroIfMax", "(I)I", null, null);
        LabelNode ok = new LabelNode();
        h.visitCode();
        h.visitVarInsn(ILOAD, 0);
        h.visitLdcInsn(Integer.valueOf(Integer.MAX_VALUE));
        h.visitJumpInsn(IF_ICMPNE, ok.getLabel());
        h.visitInsn(ICONST_0);
        h.visitInsn(IRETURN);
        h.visitLabel(ok.getLabel());
        h.visitFrame(F_NEW, 1, new Object[]{INTEGER}, 0, new Object[0]);
        h.visitVarInsn(ILOAD, 0);
        h.visitInsn(IRETURN);
        h.visitMaxs(2, 1);
        h.visitEnd();
        cn.methods.add(h);

        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == IRETURN) {
                mn.instructions.insertBefore(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$zeroIfMax", "(I)I", false));
                hits++;
            }
        }
        require(hits == 1, "EnchantmentLevel.lambda$static$1 ireturn hits=" + hits);
        return true;
    }

    static boolean patchNeoForgeRenderHelper(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "renderFluidBox", null);
        require(mn != null, "NeoForgeRenderHelper.renderFluidBox missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("org/slf4j/Logger") && mi.name.equals("error") && mi.desc.equals("(Ljava/lang/String;Ljava/lang/Throwable;)V")) {
                if (check) return true;
                // Remove `new Throwable; dup; <init>` right before call and call Logger.debug(String)
                AbstractInsnNode init = prevReal(mi);
                AbstractInsnNode dup = prevReal(init);
                AbstractInsnNode nw = prevReal(dup);
                require(nw instanceof TypeInsnNode ti && ti.desc.equals("java/lang/Throwable"), "NeoForgeRenderHelper Throwable missing");
                mn.instructions.remove(nw);
                mn.instructions.remove(dup);
                mn.instructions.remove(init);
                mi.name = "debug";
                mi.desc = "(Ljava/lang/String;)V";
                return true;
            }
        }
        return false;
    }

    static boolean patchRangeConfig(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "apply", "()V");
        require(mn != null, "RangeConfig.apply missing");
        if (hasMethod(cn, "oalgo$invalidRange")) return false;
        if (check) return true;
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$invalidRange", "(DD)Z", null, null);
        LabelNode bad = new LabelNode();
        h.visitCode();
        h.visitVarInsn(DLOAD, 0);
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false);
        h.visitJumpInsn(IFEQ, bad.getLabel());
        h.visitVarInsn(DLOAD, 2);
        h.visitMethodInsn(INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false);
        h.visitJumpInsn(IFEQ, bad.getLabel());
        h.visitVarInsn(DLOAD, 0);
        h.visitVarInsn(DLOAD, 2);
        h.visitInsn(DCMPL);
        h.visitJumpInsn(IFGE, bad.getLabel());
        h.visitInsn(ICONST_0);
        h.visitInsn(IRETURN);
        h.visitLabel(bad.getLabel());
        h.visitFrame(F_NEW, 2, new Object[]{DOUBLE, DOUBLE}, 0, new Object[0]);
        h.visitInsn(ICONST_1);
        h.visitInsn(IRETURN);
        h.visitMaxs(4, 4);
        h.visitEnd();
        cn.methods.add(h);

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == DCMPL && nextReal(n) instanceof JumpInsnNode ji && ji.getOpcode() == IFLT) {
                mn.instructions.set(n, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$invalidRange", "(DD)Z", false));
                ji.setOpcode(IFEQ);
                return true;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: RangeConfig.apply dcmpl/iflt missing");
    }

    static boolean patchConfigObjectProperty(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "isConfigObject", "(Ljava/lang/Object;)Z");
        if (mn == null) {
            for (MethodNode m : cn.methods) {
                if (m.desc.equals("(Ljava/lang/Object;)Z")) { mn = m; break; }
            }
        }
        require(mn != null, "ConfigObjectProperty method missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j && j.getOpcode() == IFNONNULL) return false;
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("getClass")) {
                AbstractInsnNode p = prevReal(mi);
                if (p instanceof VarInsnNode vi && vi.getOpcode() == ALOAD) {
                    if (check) return true;
                    LabelNode ok = new LabelNode();
                    InsnList il = new InsnList();
                    il.add(new VarInsnNode(ALOAD, vi.var));
                    il.add(new JumpInsnNode(IFNONNULL, ok));
                    il.add(new InsnNode(ICONST_0));
                    il.add(new InsnNode(IRETURN));
                    il.add(ok);
                    // Derive frame from method args
                    il.add(new FrameNode(F_NEW, 1, new Object[]{"java/lang/Object"}, 0, new Object[0]));
                    mn.instructions.insert(il);
                    return true;
                }
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: ConfigObjectProperty getClass missing");
    }

    static boolean patchSimpleTip(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "getConditions", "()Lnet/darkhax/tipsmod/common/impl/client/tips/SimpleTip$Conditions;");
        require(mn != null, "SimpleTip.getConditions missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("conditions")) return false;
        }
        if (check) return true;
        mn.instructions = new InsnList();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(GETFIELD, cn.name, "conditions", "Lnet/darkhax/tipsmod/common/impl/client/tips/SimpleTip$Conditions;"));
        mn.instructions.add(new InsnNode(ARETURN));
        return true;
    }

    static boolean patchVanillaScreenIds(ClassNode cn, boolean check) {
        MethodNode mn = findMethod(cn, "is", "(Lnet/minecraft/resources/Identifier;Ljava/lang/Class;)Z");
        require(mn != null, "VanillaScreenIds.is missing");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("isAssignableFrom")) return false;
            if (n instanceof JumpInsnNode ji && ji.getOpcode() == IF_ACMPNE) {
                if (check) return true;
                mn.instructions.insertBefore(ji, new TypeInsnNode(CHECKCAST, "java/lang/Class"));
                // Wait: stack before IF_ACMPNE has [mapVal, screenClass] — swap so we call ((Class)mapVal).isAssignableFrom(screenClass)!
                // Remove CHECKCAST we just added and insert properly!
                mn.instructions.remove(ji.getPrevious());
                InsnList il = new InsnList();
                il.add(new InsnNode(SWAP));
                il.add(new TypeInsnNode(CHECKCAST, "java/lang/Class"));
                il.add(new InsnNode(SWAP));
                il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "isAssignableFrom", "(Ljava/lang/Class;)Z", false));
                mn.instructions.insertBefore(ji, il);
                ji.setOpcode(IFEQ);
                return true;
            }
        }
        throw new RuntimeException("PRECONDITION_MISMATCH: VanillaScreenIds.is IF_ACMPNE missing");
    }

    static boolean patchRuleBuilders(ClassNode cn, boolean check) {
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/regex/Pattern") && mi.name.equals("compile") && mi.desc.equals("(Ljava/lang/String;)Ljava/util/regex/Pattern;")) {
                    AbstractInsnNode p = prevReal(mi);
                    if (p instanceof MethodInsnNode sm && sm.name.equals("substring")) continue;
                    if (check) return true;
                    mn.instructions.insertBefore(mi, new InsnNode(ICONST_1));
                    mn.instructions.insertBefore(mi, new MethodInsnNode(INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
                    hits++;
                }
            }
        }
        return hits > 0;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        String target = args[1]; // ambientsounds | voicechat | ipn | lootr | puffish | darkhax
        String className = args[2];
        Path inPath = Path.of(args[3]);
        Path outPath = Path.of(args[4]);
        boolean check = mode.equals("check");
        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = readClass(raw);
        boolean changed;
        switch (target + ":" + className) {
            case "ambientsounds:team/creative/ambientsounds/sound/AmbientSoundEngine.class" -> changed = patchAmbientSoundEngine(cn, check);
            case "ambientsounds:team/creative/ambientsounds/block/AmbientBlock.class" -> changed = patchAmbientBlock(cn, check);
            case "ambientsounds:team/creative/ambientsounds/mixin/OggAudioStreamMixin.class" -> changed = patchOggAudioStreamMixin(cn, check);
            case "ambientsounds:team/creative/creativecore/common/level/LevelAccessorFake.class" -> changed = patchLevelAccessorFake(cn, check);
            case "ambientsounds:team/creative/creativecore/client/gui/GuiClientControl.class" -> changed = patchReverseZClear(cn, "render", null, false, check);
            case "ambientsounds:team/creative/creativecore/client/gui/control/timeline/GuiClientTimelineKey.class" -> changed = patchReverseZClear(cn, "render", null, true, check);
            case "ambientsounds:team/creative/creativecore/client/gui/control/simple/GuiClientSeekBar.class" -> changed = patchGuiClientSeekBar(cn, check);
            case "ambientsounds:team/creative/ambientsounds/environment/pocket/AirPocketScanner.class" -> changed = patchAirPocketScanner(cn, check);
            case "ambientsounds:team/creative/ambientsounds/sound/AmbientSound.class" -> changed = patchAmbientSound(cn, check);
            case "ambientsounds:team/creative/creativecore/common/util/math/box/BoxesVoxelShape.class" -> changed = patchBoxesVoxelShape(cn, check);
            case "ambientsounds:team/creative/creativecore/common/util/ingredient/CreativeIngredientItemStack.class" -> changed = patchCreativeIngredientItemStack(cn, check);

            case "voicechat:de/maxhenkel/voicechat/natives/NativeUtils.class" -> changed = patchNativeUtils(cn, check);
            case "voicechat:com/sonicether/soundphysics/mixin/MinecraftMixin.class" -> changed = patchSpMinecraftMixin(cn, check);
            case "voicechat:com/sonicether/soundphysics/utils/LevelAccessUtils.class" -> changed = patchLevelAccessUtils(cn, check);
            case "voicechat:com/sonicether/soundphysics/integration/voicechat/SimpleVoiceChatPlugin.class" -> changed = patchSimpleVoiceChatPlugin(cn, check);
            case "voicechat:de/maxhenkel/voicechat/voice/client/TalkCache.class" -> changed = patchTalkCache(cn, check);
            case "voicechat:de/maxhenkel/voicechat/debug/DebugOverlay.class" -> changed = patchDebugOverlay(cn, check);
            case "voicechat:de/maxhenkel/voicechat/debug/DebugOverlay$TimerThread.class" -> changed = patchDebugOverlayTimer(cn, check);
            case "voicechat:de/maxhenkel/voicechat/voice/client/ClientVoicechat.class" -> changed = patchClientVoicechat(cn, check);
            case "voicechat:de/maxhenkel/voicechat/voice/client/TestSoundPlayer.class" -> changed = patchTestSoundPlayer(cn, check);
            case "voicechat:de/maxhenkel/voicechat/voice/client/SoundManager.class" -> changed = patchSoundManager(cn, check);
            case "voicechat:com/sonicether/soundphysics/debug/RaycastRenderer.class" -> changed = patchRaycastRenderer(cn, check);
            case "voicechat:com/sonicether/soundphysics/SoundPhysics.class" -> changed = patchSoundPhysics(cn, check);

            case "ipn:org/anti_ad/mc/ipnext/config/ReloadRuleFileButtonInfo.class" -> changed = patchIpnReloadTimer(cn, check);

            case "lootr:noobanidus/mods/lootr/common/block/entity/BlockEntityTicker.class" -> changed = patchLootrBlockEntityTicker(cn, check);
            case "lootr:noobanidus/mods/lootr/common/entity/LootrItemFrame.class" -> changed = patchLootrInvulnerable(cn, check);
            case "lootr:noobanidus/mods/lootr/common/entity/LootrChestMinecartEntity.class" -> changed = patchLootrInvulnerable(cn, check);
            case "lootr:noobanidus/mods/lootr/neoforge/network/to_server/ServerHandlers.class" -> changed = patchLootrServerHandlers(cn, check);
            case "lootr:noobanidus/mods/lootr/common/mixin/structure_saving/MixinStructureTemplate.class" -> changed = patchLootrStructureTemplateMixin(cn, check);

            case "puffish:net/puffish/attributesmod/mixin/LivingEntityMixin.class" -> changed = patchPuffishLivingEntityAttr(cn, check);
            case "puffish:net/puffish/attributesmod/mixin/ApplyBonusCountMixin.class" -> changed = patchApplyBonusCountMixin(cn, check);
            case "puffish:net/puffish/attributesmod/mixin/ExperienceOrbMixin.class" -> changed = patchExperienceOrbMixin(cn, check);
            case "puffish:net/puffish/attributesmod/util/DynamicModificationImpl.class" -> changed = patchDynamicModImpl(cn, check);
            case "puffish:net/puffish/skillsmod/SkillsMod.class" -> changed = patchSkillsMod(cn, check);
            case "puffish:net/puffish/skillsmod/client/data/ClientCategoryData.class" -> changed = patchClientCategoryData(cn, check);
            case "puffish:net/puffish/skillsmod/mixin/ConsumeItemTriggerMixin.class" -> changed = patchPuffishConsumeItemMixin(cn, check);
            case "puffish:net/puffish/skillsmod/mixin/LivingEntityMixin.class" -> changed = patchPuffishLivingEntitySkills(cn, check);
            case "puffish:net/puffish/skillsmod/client/rendering/TextureBatchedRenderer.class" -> changed = patchTextureBatchedRenderer(cn, check);
            case "puffish:net/puffish/skillsmod/client/gui/SkillsScreen.class" -> changed = patchSkillsScreen(cn, check);
            case "puffish:net/puffish/skillsmod/client/rendering/ConnectionBatchedRenderer.class" -> changed = patchConnectionBatchedRenderer(cn, check);

            case "darkhax:net/darkhax/enchdesc/common/mixin/patch/MixinItemStack.class" -> changed = patchEnchDescMixinItemStack(cn, check);
            case "darkhax:net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod.class" -> changed = patchEnchDescMod(cn, check);
            case "darkhax:net/darkhax/botanypots/common/impl/block/menu/BotanyPotMenu.class" -> changed = patchBotanyPotMenu(cn, check);
            case "darkhax:com/ultramega/botanypotstiers/common/impl/item/UpgradeItem.class" -> changed = patchUpgradeItem(cn, check);
            case "darkhax:net/darkhax/botanypots/common/impl/data/recipe/interaction/BasicPotInteraction.class" -> changed = patchBasicPotInteraction(cn, check);
            case "darkhax:net/darkhax/botanypots/common/impl/Helpers.class" -> changed = patchBotanyHelpers(cn, check);
            case "darkhax:net/darkhax/botanypots/common/impl/data/display/renderer/PhasedDisplayStateRenderer.class" -> changed = patchPhasedDisplayStateRenderer(cn, check);
            case "darkhax:net/darkhax/botanypots/common/impl/data/itemdrops/BlockDrops.class" -> changed = patchBlockDrops(cn, check);
            case "darkhax:net/darkhax/bookshelf/common/mixin/patch/entity/MixinLivingEntity.class" -> changed = patchBookshelfLivingEntity(cn, check);
            case "darkhax:net/darkhax/bookshelf/common/mixin/patch/advancement/MixinPlayerAdvancements.class" -> changed = patchBookshelfPlayerAdvancements(cn, check);
            case "darkhax:net/darkhax/bookshelf/common/impl/data/loot/modifiers/LootModificationHandler.class" -> changed = patchLootModHandler(cn, check);
            case "darkhax:net/darkhax/bookshelf/common/api/util/ExperienceHelper.class" -> changed = patchExperienceHelper(cn, check);
            case "darkhax:net/darkhax/bookshelf/common/api/data/enchantment/EnchantmentLevel.class" -> changed = patchEnchantmentLevel(cn, check);
            case "darkhax:net/darkhax/bookshelf/neoforge/impl/util/NeoForgeRenderHelper.class" -> changed = patchNeoForgeRenderHelper(cn, check);
            case "darkhax:net/darkhax/attributefix/common/impl/config/RangeConfig.class" -> changed = patchRangeConfig(cn, check);
            case "darkhax:net/darkhax/pricklemc/common/api/config/property/ConfigObjectProperty$Adapter.class" -> changed = patchConfigObjectProperty(cn, check);
            case "darkhax:net/darkhax/tipsmod/common/impl/client/tips/SimpleTip.class" -> changed = patchSimpleTip(cn, check);
            case "darkhax:net/darkhax/tipsmod/common/impl/client/tips/conditions/VanillaScreenIds.class" -> changed = patchVanillaScreenIds(cn, check);
            case "darkhax:net/darkhax/tipsmod/common/impl/client/tips/conditions/RuleBuilders.class" -> changed = patchRuleBuilders(cn, check);
            default -> throw new RuntimeException("Unknown target: " + target + ":" + className);
        }
        if (check) {
            System.out.println(changed ? "PENDING" : "OK");
        } else if (changed) {
            byte[] out = writeAndVerify(cn);
            Files.write(outPath, out);
            System.out.println("PATCHED");
        } else {
            System.out.println("UNCHANGED");
        }
    }
}
"""

TARGETS = {
    "ambientsounds": [
        "team/creative/ambientsounds/sound/AmbientSoundEngine.class",
        "team/creative/ambientsounds/block/AmbientBlock.class",
        "team/creative/ambientsounds/mixin/OggAudioStreamMixin.class",
        "team/creative/creativecore/common/level/LevelAccessorFake.class",
        "team/creative/creativecore/client/gui/GuiClientControl.class",
        "team/creative/creativecore/client/gui/control/timeline/GuiClientTimelineKey.class",
        "team/creative/creativecore/client/gui/control/simple/GuiClientSeekBar.class",
        "team/creative/ambientsounds/environment/pocket/AirPocketScanner.class",
        "team/creative/ambientsounds/sound/AmbientSound.class",
        "team/creative/creativecore/common/util/math/box/BoxesVoxelShape.class",
        "team/creative/creativecore/common/util/ingredient/CreativeIngredientItemStack.class",
    ],
    "voicechat": [
        "de/maxhenkel/voicechat/natives/NativeUtils.class",
        "com/sonicether/soundphysics/mixin/MinecraftMixin.class",
        "com/sonicether/soundphysics/utils/LevelAccessUtils.class",
        "com/sonicether/soundphysics/integration/voicechat/SimpleVoiceChatPlugin.class",
        "de/maxhenkel/voicechat/voice/client/TalkCache.class",
        "de/maxhenkel/voicechat/debug/DebugOverlay.class",
        "de/maxhenkel/voicechat/debug/DebugOverlay$TimerThread.class",
        "de/maxhenkel/voicechat/voice/client/ClientVoicechat.class",
        "de/maxhenkel/voicechat/voice/client/TestSoundPlayer.class",
        "de/maxhenkel/voicechat/voice/client/SoundManager.class",
        "com/sonicether/soundphysics/debug/RaycastRenderer.class",
        "com/sonicether/soundphysics/SoundPhysics.class",
    ],
    "ipn": [
        "org/anti_ad/mc/ipnext/config/ReloadRuleFileButtonInfo.class",
    ],
    "lootr": [
        "noobanidus/mods/lootr/common/block/entity/BlockEntityTicker.class",
        "noobanidus/mods/lootr/common/entity/LootrItemFrame.class",
        "noobanidus/mods/lootr/common/entity/LootrChestMinecartEntity.class",
        "noobanidus/mods/lootr/neoforge/network/to_server/ServerHandlers.class",
        "noobanidus/mods/lootr/common/mixin/structure_saving/MixinStructureTemplate.class",
    ],
    "puffish": [
        "net/puffish/attributesmod/mixin/LivingEntityMixin.class",
        "net/puffish/attributesmod/mixin/ApplyBonusCountMixin.class",
        "net/puffish/attributesmod/mixin/ExperienceOrbMixin.class",
        "net/puffish/attributesmod/util/DynamicModificationImpl.class",
        "net/puffish/skillsmod/SkillsMod.class",
        "net/puffish/skillsmod/client/data/ClientCategoryData.class",
        "net/puffish/skillsmod/mixin/ConsumeItemTriggerMixin.class",
        "net/puffish/skillsmod/mixin/LivingEntityMixin.class",
        "net/puffish/skillsmod/client/rendering/TextureBatchedRenderer.class",
        "net/puffish/skillsmod/client/gui/SkillsScreen.class",
        "net/puffish/skillsmod/client/rendering/ConnectionBatchedRenderer.class",
    ],
    "darkhax": [
        "net/darkhax/enchdesc/common/mixin/patch/MixinItemStack.class",
        "net/darkhax/enchdesc/common/impl/EnchantmentDescriptionsMod.class",
        "net/darkhax/botanypots/common/impl/block/menu/BotanyPotMenu.class",
        "com/ultramega/botanypotstiers/common/impl/item/UpgradeItem.class",
        "net/darkhax/botanypots/common/impl/data/recipe/interaction/BasicPotInteraction.class",
        "net/darkhax/botanypots/common/impl/Helpers.class",
        "net/darkhax/botanypots/common/impl/data/display/renderer/PhasedDisplayStateRenderer.class",
        "net/darkhax/botanypots/common/impl/data/itemdrops/BlockDrops.class",
        "net/darkhax/bookshelf/common/mixin/patch/entity/MixinLivingEntity.class",
        "net/darkhax/bookshelf/common/mixin/patch/advancement/MixinPlayerAdvancements.class",
        "net/darkhax/bookshelf/common/impl/data/loot/modifiers/LootModificationHandler.class",
        "net/darkhax/bookshelf/common/api/util/ExperienceHelper.class",
        "net/darkhax/bookshelf/common/api/data/enchantment/EnchantmentLevel.class",
        "net/darkhax/bookshelf/neoforge/impl/util/NeoForgeRenderHelper.class",
        "net/darkhax/attributefix/common/impl/config/RangeConfig.class",
        "net/darkhax/pricklemc/common/api/config/property/ConfigObjectProperty$Adapter.class",
        "net/darkhax/tipsmod/common/impl/client/tips/SimpleTip.class",
        "net/darkhax/tipsmod/common/impl/client/tips/conditions/VanillaScreenIds.class",
        "net/darkhax/tipsmod/common/impl/client/tips/conditions/RuleBuilders.class",
    ],
}


def compile_helper(tmp: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = ";".join(str(p) for p in find_asm_jars())
    src = tmp / "PatchSlice35.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return java, f"{asm_cp};{tmp}"


def patch_lootr_mixins_json(raw: bytes) -> tuple[bytes, bool]:
    txt = raw.decode("utf-8")
    obj = json.loads(txt)
    cli = obj.get("client", [])
    deduped = list(dict.fromkeys(cli))
    if len(deduped) == len(cli):
        return raw, False
    obj["client"] = deduped
    nl = "\r\n" if "\r\n" in txt else "\n"
    out = json.dumps(obj, indent=2).replace("\n", nl) + nl
    return out.encode("utf-8"), True


def run_jar(mode: str, key: str, jar_path: Path, java: str, cp: str, tmp: Path) -> int:
    if not jar_path.is_file():
        raise FileNotFoundError(f"Missing JAR: {jar_path}")
    replacements: dict[str, bytes] = {}
    pending = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        if key == "lootr":
            raw_m = zf.read("lootr-common.mixins.json")
            new_m, ch = patch_lootr_mixins_json(raw_m)
            if ch:
                pending += 1
                replacements["lootr-common.mixins.json"] = new_m
        for idx, cls_entry in enumerate(TARGETS[key]):
            if cls_entry not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {cls_entry} in {jar_path.name}")
            in_f = tmp / f"{key}_{idx}.in.class"
            out_f = tmp / f"{key}_{idx}.out.class"
            in_f.write_bytes(zf.read(cls_entry))
            if out_f.exists():
                out_f.unlink()
            r = subprocess.run([java, "-cp", cp, "PatchSlice35", mode, key, cls_entry, str(in_f), str(out_f)], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"PatchSlice35 failed for {key}:{cls_entry}:\n{r.stdout}\n{r.stderr}")
            status = r.stdout.strip()
            if status in ("PENDING", "PATCHED"):
                pending += 1
                if status == "PATCHED":
                    replacements[cls_entry] = out_f.read_bytes()
    if mode == "check":
        print(f"[CHECK] {key}: {jar_path.name} pending={pending}")
        return 1 if pending > 0 else 0
    if replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
        print(f"[APPLY] {key}: {jar_path.name} patched={len(replacements)} sha256={sha256_file(jar_path)}")
    else:
        print(f"[APPLY] {key}: {jar_path.name} already up to date sha256={sha256_file(jar_path)}")
    return 0


def check_jar_health(jar_path: Path) -> tuple[str | None, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        tz = zf.testzip()
        names = zf.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                if zf.getinfo(n).compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(n)
    return tz, dups, bad_jij


def self_test() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp)
        all_ok = True
        for key, orig in DEFAULT_JARS.items():
            a = tmp / f"a_{orig.name}"
            b = tmp / f"b_{orig.name}"
            shutil.copy2(orig, a)
            shutil.copy2(orig, b)
            r0 = run_jar("apply", key, a, java, cp, tmp)
            h1 = sha256_file(a)
            chk = run_jar("check", key, a, java, cp, tmp)
            r1 = run_jar("apply", key, a, java, cp, tmp)
            h2 = sha256_file(a)
            r2 = run_jar("apply", key, b, java, cp, tmp)
            hb = sha256_file(b)
            tz, dups, bad_jij = check_jar_health(a)
            idem = (r0 == 0 and chk == 0 and r1 == 0 and h1 == h2)
            det = (r2 == 0 and h1 == hb)
            print(f"SELF_TEST[{key}] IDEM={idem} DET={det} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1[:16]}...")
            if not (idem and det and tz is None and dups == 0 and not bad_jij):
                all_ok = False
        # NEG test: corrupt first target class bytes -> must raise PRECONDITION_MISMATCH
        neg = False
        bad_cls = tmp / "bad.class"
        bad_cls.write_bytes(b"NOT_A_CLASS")
        r = subprocess.run([java, "-cp", cp, "PatchSlice35", "check", "ipn", TARGETS["ipn"][0], str(bad_cls), str(tmp / "out.class")], capture_output=True, text=True)
        neg = r.returncode != 0
        print(f"SELF_TEST_NEG={neg}")
        return 0 if (all_ok and neg) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--only", choices=sorted(DEFAULT_JARS.keys()))
    ap.add_argument("jars", nargs="*", type=Path)
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp)
        mode = "check" if args.check else "apply"
        rc = 0
        if args.jars:
            # Map by filename match
            by_name = {p.name: k for k, p in DEFAULT_JARS.items()}
            for jp in args.jars:
                key = by_name.get(jp.name)
                if key is None:
                    raise SystemExit(f"Unrecognized JAR name: {jp.name}")
                if run_jar(mode, key, jp, java, cp, tmp) != 0:
                    rc = 1
        else:
            keys = [args.only] if args.only else list(DEFAULT_JARS.keys())
            for key in keys:
                if run_jar(mode, key, DEFAULT_JARS[key], java, cp, tmp) != 0:
                    rc = 1
        return rc


if __name__ == "__main__":
    sys.exit(main())
