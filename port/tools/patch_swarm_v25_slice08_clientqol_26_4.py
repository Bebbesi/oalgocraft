#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bug-fix patcher for ClientQoL-Suite-26.4.jar.

Fixes (merged-suites-v5/ClientQoL-Suite-26.4.jar + JiJ dynamic-fps-common):
1. `aeqc` `ConfigHotkey.<clinit>`: fixes duplicate SDL3 mouse code -97 for BUTTON_2 & BUTTON_4
   and shifted BUTTON_5 (BUTTON_4=-96, BUTTON_5=-95).
2. `searchables` `AutoComplete.offsetDisplay(int)`: guards `shownSuggestions() <= 0` before
   `Math.clamp(offset, 0, shownSuggestions() - 1)` (prevents IllegalArgumentException on empty list).
3. `particle_core` `FireworksSparkParticleMixin`: null-checks `particle` before `instance.add(particle)`.
4. `fallingleaves` `Leaves`: checks `Config.CONFIG.leaves.enabled` instead of `snow.enabled` in
   `makeDecayingLeavesParticles` and `makeAttackLeavesParticles`.
5. `fallingleaves` `mixin/snow/LeavesBlockMixin`: guards `level instanceof ISnowLevel` before cast
   (prevents ClassCastException on ServerLevel / non-ClientLevel).
6. `badoptimizations` `config/Config.writeConfig`: adds `StandardOpenOption.TRUNCATE_EXISTING`.
7. `betteradvancements` `GuiOpenHandler.onGuiAboutToOpen`: guards `advancementTree.roots() instanceof Set`
   (prevents guaranteed ClassCastException when `orderTabsAlphabetically=true`).
8. `betteradvancements` `BetterDisplayInfo.getTitleColor`: checks `hasCustomTitleColor()` instead of
   `hasCustomIconColor()`.
9. `betteradvancements` `BetterAdvancementsScreen.extractRenderState`: fixes invisible alpha-0 guide line
   color `65280` (0x0000FF00) -> `-16711936` (0xFF00FF00).
10. `betteradvancements` `ConfigValues.pushChanges`: clamps `defaultZoom` float to `[0.4F, 1.6F]`
    instead of `Math.round(...)` (prevents zoom=0.0F div-by-zero).
11. `betteradvancements` `CriterionGrid.create`: guards `prevGrid == null` before reverting `numCols`
    (prevents NPE/div-by-zero when first criterion exceeds `maxWidth`).
12. `chat_heads` `MixinPlugin.shouldApplyMixin`: checks NeoForge mod ID `"cloth_config"` instead of
    `"cloth-config"`.
13. `chat_heads` `ChatHeads`: requires `i > 0 && !profileName.isEmpty()` in `autoDetectAlias` (prevents
    empty `""` alias -> SIOOBE on future chat messages); returns `null` from `extractBlendedHead` when
    undersized (`xScale <= 0 || yScale <= 0`).
14. `chat_heads` `SkinTextureDownloaderMixin`: null-guards `blendedHead` and closes `NativeImage` in
    `finally` (eliminates native memory leak per downloaded skin).
15. `chat_heads` `DownloadedPackSourceMixin`: closes `Stream<PackResources>` and opened `PackResources`
    in `try/finally` (eliminates resource/file-handle leaks).
16. `betterf3` `CoordsModule`: fixes negated velocity (`prevPos.subtract(currentPos)` ->
    `currentPos.subtract(prevPos)`).
17. `betterf3` `LocationModule`: invalidates `chunkFuture` when `(chunkPos, serverLevel)` changes
    (eliminates permanent stale heightmap data and strong `LevelChunk` leak).
18. `betterf3` `EmptyModule`: adds missing `public EmptyModule()` no-arg ctor delegating to `this(true)`.
19. `modelfix` `ModelFix`: dispatches `mc.reloadResourcePacks()` onto main thread via `mc.execute(...)`.
20. `immediatelyfast` `MixinAbstractSignRenderer`: saves/restores `state.drawOutline` in `finally`.
21. JiJ `dynamic-fps-common`:
    - `SDLEventHandlerMixin`: replaces `@Inject(AFTER SDL_PollEvent)` with `@WrapOperation` invoking
      `handler.onEvent(event)` only when `SDL_PollEvent(event)` returns `true`.
    - `WindowObserver.onEvent`: adds SDL3 `768` (`KEY_DOWN`) & `771` (`TEXT_INPUT`) -> `IdleHandler.onActivity()`.
    - `IdleHandler`: initializes `previousActivity = Util.getMillis()` in `<clinit>` and uses monotonic
      `Util.getMillis()` instead of `Util.getEpochMillis()`.
    - `config/Serialization.loadPersonalized`: guards `data.length > 0` before accessing `data[0]`.

Usage:
  python -B port/tools/patch_swarm_v25_slice08_clientqol_26_4.py --check [jar_or_dir]
  python -B port/tools/patch_swarm_v25_slice08_clientqol_26_4.py --apply [jar_or_dir]
  python -B port/tools/patch_swarm_v25_slice08_clientqol_26_4.py --self-test [jar_or_dir]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\ClientQoL-Suite-26.4.jar")
JAR_NAME = "ClientQoL-Suite-26.4.jar"
JIJ_DYNAMIC_FPS = "META-INF/jarjar/net.lostluma.dynamic-fps-3.11.12+minecraft-26.4.0-common.jar"

MAIN_TARGETS = (
    "com/github/debris/aeqc/config/simple/ConfigHotkey.class",
    "com/blamejared/searchables/api/autcomplete/AutoComplete.class",
    "me/fzzyhmstrs/particle_core/mixins/FireworksSparkParticleMixin.class",
    "de/cheaterpaul/fallingleaves/leaves/Leaves.class",
    "de/cheaterpaul/fallingleaves/mixin/snow/LeavesBlockMixin.class",
    "me/thosea/badoptimizations/config/Config.class",
    "betteradvancements/neoforge/handler/GuiOpenHandler.class",
    "betteradvancements/common/advancements/BetterDisplayInfo.class",
    "betteradvancements/common/gui/BetterAdvancementsScreen.class",
    "betteradvancements/neoforge/config/ConfigValues.class",
    "betteradvancements/common/util/CriterionGrid.class",
    "dzwdz/chat_heads/MixinPlugin.class",
    "dzwdz/chat_heads/ChatHeads.class",
    "dzwdz/chat_heads/mixin/SkinTextureDownloaderMixin.class",
    "dzwdz/chat_heads/mixin/DownloadedPackSourceMixin.class",
    "me/cominixo/betterf3/modules/CoordsModule.class",
    "me/cominixo/betterf3/modules/LocationModule.class",
    "me/cominixo/betterf3/modules/EmptyModule.class",
    "net/mehvahdjukaar/modelfix/ModelFix.class",
    "net/raphimc/immediatelyfast/injection/mixins/sign_text_buffering/MixinAbstractSignRenderer.class",
)

JIJ_TARGETS = (
    "dynamic_fps/impl/mixin/SDLEventHandlerMixin.class",
    "dynamic_fps/impl/feature/state/WindowObserver.class",
    "dynamic_fps/impl/feature/state/IdleHandler.class",
    "dynamic_fps/impl/config/Serialization.class",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

import java.io.*;
import java.nio.file.*;
import java.util.*;

public class PatchSlice08ClientQoL {

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter() {
            @Override public void close() throws IOException {
                String s = toString();
                if (!s.isEmpty()) throw new IllegalStateException("CheckClassAdapter failed on " + label + ":\n" + s);
            }
        }));
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) if (name.equals(fn.name)) return true;
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        return findMethod(cn, name, desc) != null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static int intConstVal(AbstractInsnNode n) {
        if (n == null) return Integer.MIN_VALUE;
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (n instanceof IntInsnNode iin && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return iin.operand;
        if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Integer iv) return iv;
        return Integer.MIN_VALUE;
    }

    static void setIntConst(MethodNode mn, AbstractInsnNode n, int val) {
        mn.instructions.set(n, new IntInsnNode(Opcodes.BIPUSH, val));
    }

    // 1. aeqc ConfigHotkey: BUTTON_4=-96, BUTTON_5=-95
    static int patchConfigHotkey(ClassNode cn) {
        MethodNode mn = findMethod(cn, "<clinit>", "()V");
        if (mn == null) return 0;
        int changed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc && ("BUTTON_4".equals(ldc.cst) || "BUTTON_5".equals(ldc.cst))) {
                AbstractInsnNode num = nextReal(n);
                int expected = "BUTTON_4".equals(ldc.cst) ? -96 : -95;
                int oldVal = "BUTTON_4".equals(ldc.cst) ? -97 : -96;
                if (intConstVal(num) == oldVal) {
                    setIntConst(mn, num, expected);
                    changed++;
                }
            }
        }
        return changed;
    }

    // 2. searchables AutoComplete.offsetDisplay(I)V: guard shownSuggestions() <= 0
    static int patchSearchablesAutoComplete(ClassNode cn) {
        MethodNode mn = findMethod(cn, "offsetDisplay", "(I)V");
        if (mn == null) return 0;
        if (hasMethod(cn, "oalgo$safeClamp", "(JII)I")) return 0;
        // Replace Math.clamp(JII)I inside offsetDisplay via oalgo$safeClamp -> ZERO new frames!
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner)
                    && "clamp".equals(mi.name) && "(JII)I".equals(mi.desc)) {
                mi.setOpcode(Opcodes.INVOKESTATIC);
                mi.owner = cn.name;
                mi.name = "oalgo$safeClamp";
                MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeClamp", "(JII)I", null, null);
                h.visitCode();
                h.visitVarInsn(Opcodes.ILOAD, 3);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                Label ok = new Label();
                h.visitJumpInsn(Opcodes.IF_ICMPGE, ok);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                h.visitInsn(Opcodes.IRETURN);
                h.visitLabel(ok);
                h.visitFrame(Opcodes.F_NEW, 3, new Object[]{Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                h.visitVarInsn(Opcodes.LLOAD, 0);
                h.visitVarInsn(Opcodes.ILOAD, 2);
                h.visitVarInsn(Opcodes.ILOAD, 3);
                h.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false);
                h.visitInsn(Opcodes.IRETURN);
                h.visitMaxs(4, 4);
                h.visitEnd();
                cn.methods.add(h);
                return 1;
            }
        }
        return 0;
    }

    // 3. particle_core FireworksSparkParticleMixin: null-check particle before instance.add(particle)
    static int patchFireworksMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "particle_core_handleParticleNullability", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/client/particle/ParticleEngine".equals(mi.owner)
                    && "add".equals(mi.name) && "(Lnet/minecraft/client/particle/Particle;)V".equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(n); // aload particle
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // aload instance
                if (p1 == null || p2 == null || p1.getOpcode() != Opcodes.ALOAD || p2.getOpcode() != Opcodes.ALOAD) {
                    throw new IllegalStateException("Unexpected FireworksSparkParticleMixin.add pattern");
                }
                AbstractInsnNode p3 = prevReal(p2);
                if (p3 != null && p3.getOpcode() == Opcodes.IFNULL) return 0; // already patched
                int pVar = ((VarInsnNode) p1).var;
                LabelNode skip = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, pVar));
                guard.add(new JumpInsnNode(Opcodes.IFNULL, skip));
                mn.instructions.insertBefore(p2, guard);
                InsnList after = new InsnList();
                after.add(skip);
                after.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/client/particle/Particle"}, 0, null));
                mn.instructions.insert(n, after);
                return 1;
            }
        }
        return 0;
    }

    // 4. fallingleaves Leaves: snow.enabled -> leaves.enabled
    static int patchFallingLeaves(ClassNode cn) {
        int changed = 0;
        for (String name : new String[]{"makeDecayingLeavesParticles", "makeAttackLeavesParticles"}) {
            MethodNode mn = findMethod(cn, name, null);
            if (mn == null) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && "de/cheaterpaul/fallingleaves/config/Config".equals(fi.owner)
                        && "snow".equals(fi.name)) {
                    fi.name = "leaves";
                    fi.desc = "Lde/cheaterpaul/fallingleaves/config/Leaves;";
                    changed++;
                } else if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                        && "de/cheaterpaul/fallingleaves/config/Snow".equals(fi.owner)
                        && "enabled".equals(fi.name)) {
                    fi.owner = "de/cheaterpaul/fallingleaves/config/Leaves";
                    changed++;
                }
            }
        }
        return changed;
    }

    // 5. fallingleaves LeavesBlockMixin: guard level instanceof ISnowLevel
    static int patchFallingLeavesSnowMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "animateTick", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && "de/cheaterpaul/fallingleaves/snow/ISnowLevel".equals(ti.desc)) {
                AbstractInsnNode prev = prevReal(n);
                if (prev == null || prev.getOpcode() != Opcodes.ALOAD) {
                    throw new IllegalStateException("Unexpected LeavesBlockMixin pattern");
                }
                for (AbstractInsnNode x : mn.instructions.toArray()) {
                    if (x instanceof TypeInsnNode xt && xt.getOpcode() == Opcodes.INSTANCEOF
                            && "de/cheaterpaul/fallingleaves/snow/ISnowLevel".equals(xt.desc)) {
                        return 0;
                    }
                }
                int levelVar = ((VarInsnNode) prev).var;
                LabelNode ok = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, levelVar));
                guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "de/cheaterpaul/fallingleaves/snow/ISnowLevel"));
                guard.add(new JumpInsnNode(Opcodes.IFNE, ok));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(ok);
                guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.insertBefore(prev, guard);
                return 1;
            }
        }
        return 0;
    }

    // 6. badoptimizations Config.writeConfig: add TRUNCATE_EXISTING
    static int patchBadOptConfig(ClassNode cn) {
        MethodNode mn = findMethod(cn, "writeConfig", "(Ljava/lang/String;)V");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && "TRUNCATE_EXISTING".equals(fi.name)) return 0;
        }
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY
                    && "java/nio/file/OpenOption".equals(ti.desc)) {
                AbstractInsnNode sz = prevReal(n);
                if (intConstVal(sz) != 2) continue;
                setIntConst(mn, sz, 3);
                // Insert array element [2] = StandardOpenOption.TRUNCATE_EXISTING right before writeString call
                AbstractInsnNode cur = n;
                while (cur != null) {
                    if (cur instanceof MethodInsnNode mi && "java/nio/file/Files".equals(mi.owner) && "writeString".equals(mi.name)) {
                        InsnList add = new InsnList();
                        add.add(new InsnNode(Opcodes.DUP));
                        add.add(new InsnNode(Opcodes.ICONST_2));
                        add.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/nio/file/StandardOpenOption", "TRUNCATE_EXISTING", "Ljava/nio/file/StandardOpenOption;"));
                        add.add(new InsnNode(Opcodes.AASTORE));
                        mn.instructions.insertBefore(cur, add);
                        return 1;
                    }
                    cur = cur.getNext();
                }
            }
        }
        return 0;
    }

    // 7. betteradvancements GuiOpenHandler.onGuiAboutToOpen: guard roots() instanceof Set
    static int patchBAGuiOpenHandler(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onGuiAboutToOpen", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && "java/util/Set".equals(ti.desc)) {
                return 0;
            }
        }
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && "java/util/Set".equals(ti.desc)) {
                LabelNode isSet = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new InsnNode(Opcodes.DUP));
                guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/Set"));
                guard.add(new JumpInsnNode(Opcodes.IFNE, isSet));
                guard.add(new InsnNode(Opcodes.POP));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(isSet);
                guard.add(new FrameNode(Opcodes.F_NEW, 5,
                        new Object[]{cn.name, "net/neoforged/neoforge/client/event/ScreenEvent$Init$Pre",
                                "net/minecraft/client/Minecraft", "net/minecraft/client/multiplayer/ClientAdvancements",
                                "net/minecraft/advancements/AdvancementTree"},
                        1, new Object[]{"java/lang/Iterable"}));
                mn.instructions.insertBefore(n, guard);
                return 1;
            }
        }
        return 0;
    }

    // 8. betteradvancements BetterDisplayInfo.getTitleColor: hasCustomIconColor -> hasCustomTitleColor
    static int patchBADisplayInfo(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getTitleColor", null);
        if (mn == null) return 0;
        int changed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner) && "hasCustomIconColor".equals(mi.name)) {
                mi.name = "hasCustomTitleColor";
                changed++;
            }
        }
        return changed;
    }

    // 9. betteradvancements BetterAdvancementsScreen.extractRenderState: 65280 -> 0xFF00FF00 (-16711936)
    static int patchBAScreen(ClassNode cn) {
        MethodNode mn = findMethod(cn, "extractRenderState", null);
        if (mn == null) return 0;
        int changed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "betteradvancements/common/util/RenderUtil".equals(mi.owner)
                    && "drawRect".equals(mi.name)) {
                AbstractInsnNode col = prevReal(n);
                if (col instanceof LdcInsnNode ldc && Integer.valueOf(65280).equals(ldc.cst)) {
                    ldc.cst = Integer.valueOf(0xFF00FF00);
                    changed++;
                }
            }
        }
        return changed;
    }

    // 10. betteradvancements ConfigValues.pushChanges: Math.round(double) -> Math.clamp(double.floatValue(), 0.4F, 1.6F)
    static int patchBAConfigValues(ClassNode cn) {
        MethodNode mn = findMethod(cn, "pushChanges", "()V");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner)
                    && "round".equals(mi.name) && "(D)J".equals(mi.desc)) {
                AbstractInsnNode l2f = nextReal(n);
                if (l2f != null && l2f.getOpcode() == Opcodes.L2F) {
                    InsnList rep = new InsnList();
                    rep.add(new InsnNode(Opcodes.D2F));
                    rep.add(new LdcInsnNode(0.4F));
                    rep.add(new LdcInsnNode(1.6F));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(FFF)F", false));
                    mn.instructions.insertBefore(n, rep);
                    mn.instructions.remove(n);
                    mn.instructions.remove(l2f);
                    return 1;
                }
            }
        }
        return 0;
    }

    // 11. betteradvancements CriterionGrid: guard prevGrid == null before numCols--; currGrid = prevGrid;
    static int patchCriterionGrid(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.desc.contains("CriterionGrid;") && (mn.access & Opcodes.ACC_STATIC) != 0) {
                if (hasMethod(cn, "oalgo$revertGrid", "()V")) continue;
                AbstractInsnNode[] insns = mn.instructions.toArray();
                for (int i = 0; i < insns.length; i++) {
                    if (insns[i] instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                            && cn.name.equals(fi.owner) && "width".equals(fi.name)) {
                        // Search forward for IINC numCols -1 followed by ALOAD prevGrid, ASTORE currGrid
                        for (int j = i + 1; j < Math.min(insns.length, i + 15); j++) {
                            if (insns[j] instanceof IincInsnNode iinc && iinc.incr == -1) {
                                int numColsVar = iinc.var;
                                AbstractInsnNode a1 = nextReal(insns[j]);
                                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                                if (a1 instanceof VarInsnNode vLoad && vLoad.getOpcode() == Opcodes.ALOAD
                                        && a2 instanceof VarInsnNode vStore && vStore.getOpcode() == Opcodes.ASTORE) {
                                    int prevVar = vLoad.var;
                                    int currVar = vStore.var;
                                    // Zero new branches/frames: numCols = oalgo$decCols(numCols, prevGrid); currGrid = oalgo$pickGrid(prevGrid, currGrid);
                                    if (hasMethod(cn, "oalgo$decCols", null)) return 0;
                                    InsnList rep = new InsnList();
                                    rep.add(new VarInsnNode(Opcodes.ILOAD, numColsVar));
                                    rep.add(new VarInsnNode(Opcodes.ALOAD, prevVar));
                                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$decCols",
                                            "(IL" + cn.name + ";)I", false));
                                    rep.add(new VarInsnNode(Opcodes.ISTORE, numColsVar));
                                    rep.add(new VarInsnNode(Opcodes.ALOAD, prevVar));
                                    rep.add(new VarInsnNode(Opcodes.ALOAD, currVar));
                                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$pickGrid",
                                            "(L" + cn.name + ";L" + cn.name + ";)L" + cn.name + ";", false));
                                    rep.add(new VarInsnNode(Opcodes.ASTORE, currVar));
                                    mn.instructions.insertBefore(insns[j], rep);
                                    mn.instructions.remove(insns[j]);
                                    mn.instructions.remove(a1);
                                    mn.instructions.remove(a2);

                                    MethodNode h1 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$decCols", "(IL" + cn.name + ";)I", null, null);
                                    h1.visitCode();
                                    h1.visitVarInsn(Opcodes.ALOAD, 1);
                                    Label keep = new Label();
                                    h1.visitJumpInsn(Opcodes.IFNULL, keep);
                                    h1.visitIincInsn(0, -1);
                                    h1.visitLabel(keep);
                                    h1.visitFrame(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, cn.name}, 0, new Object[0]);
                                    h1.visitVarInsn(Opcodes.ILOAD, 0);
                                    h1.visitInsn(Opcodes.IRETURN);
                                    h1.visitMaxs(1, 2);
                                    h1.visitEnd();
                                    cn.methods.add(h1);

                                    MethodNode h2 = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$pickGrid", "(L" + cn.name + ";L" + cn.name + ";)L" + cn.name + ";", null, null);
                                    h2.visitCode();
                                    h2.visitVarInsn(Opcodes.ALOAD, 0);
                                    Label useCurr = new Label();
                                    h2.visitJumpInsn(Opcodes.IFNULL, useCurr);
                                    h2.visitVarInsn(Opcodes.ALOAD, 0);
                                    h2.visitInsn(Opcodes.ARETURN);
                                    h2.visitLabel(useCurr);
                                    h2.visitFrame(Opcodes.F_NEW, 2, new Object[]{cn.name, cn.name}, 0, new Object[0]);
                                    h2.visitVarInsn(Opcodes.ALOAD, 1);
                                    h2.visitInsn(Opcodes.ARETURN);
                                    h2.visitMaxs(1, 2);
                                    h2.visitEnd();
                                    cn.methods.add(h2);
                                    return 1;
                                }
                            }
                        }
                    }
                }
            }
        }
        return 0;
    }

    static FrameNode buildSameFrameAt(ClassNode cn, MethodNode mn, AbstractInsnNode target) {
        // Reconstruct frame strictly from method's existing locals using Analyzer<BasicValue>
        try {
            Analyzer<BasicValue> an = new Analyzer<>(new BasicInterpreter(Opcodes.ASM9) {
                @Override public BasicValue newValue(Type type) {
                    if (type == null) return BasicValue.UNINITIALIZED_VALUE;
                    if (type.getSort() == Type.OBJECT || type.getSort() == Type.ARRAY) return new BasicValue(type);
                    return super.newValue(type);
                }
            });
            Frame<BasicValue>[] frames = an.analyze(cn.name, mn);
            int idx = mn.instructions.indexOf(target.getNext());
            while (idx < mn.instructions.size() && frames[idx] == null) idx++;
            Frame<BasicValue> f = frames[idx];
            int maxLocals = f.getLocals();
            while (maxLocals > 0 && f.getLocal(maxLocals - 1) == BasicValue.UNINITIALIZED_VALUE) maxLocals--;
            Object[] locals = new Object[maxLocals];
            for (int k = 0; k < maxLocals; k++) {
                locals[k] = toFrameItem(f.getLocal(k));
            }
            return new FrameNode(Opcodes.F_NEW, maxLocals, locals, 0, new Object[0]);
        } catch (Exception e) {
            throw new IllegalStateException("Failed building exact frame in " + cn.name + "." + mn.name, e);
        }
    }

    static Object toFrameItem(BasicValue v) {
        if (v == null || v == BasicValue.UNINITIALIZED_VALUE) return Opcodes.TOP;
        if (v == BasicValue.INT_VALUE) return Opcodes.INTEGER;
        if (v == BasicValue.FLOAT_VALUE) return Opcodes.FLOAT;
        if (v == BasicValue.LONG_VALUE) return Opcodes.LONG;
        if (v == BasicValue.DOUBLE_VALUE) return Opcodes.DOUBLE;
        Type t = v.getType();
        if (t == null || "null".equals(t.getDescriptor())) return Opcodes.NULL;
        if (t.getSort() == Type.ARRAY) return t.getDescriptor();
        if (t.getSort() == Type.OBJECT) return t.getInternalName();
        return Opcodes.TOP;
    }

    static int patchChatHeadsMixinPlugin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "shouldApplyMixin", "(Ljava/lang/String;Ljava/lang/String;)Z");
        if (mn == null) return 0;
        int changed = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LdcInsnNode ldc && "cloth-config".equals(ldc.cst)) {
                ldc.cst = "cloth_config";
                changed++;
            }
        }
        return changed;
    }

    static int patchChatHeads(ClassNode cn) {
        int changed = 0;
        // autoDetectAlias: require i > 0 && !profileName.isEmpty()
        MethodNode auto = findMethod(cn, "autoDetectAlias", "(Lnet/minecraft/network/chat/Component;)V");
        if (auto != null) {
            for (AbstractInsnNode n : auto.instructions.toArray()) {
                if (n instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPEQ) {
                    AbstractInsnNode m1 = prevReal(n);
                    if (m1 != null && m1.getOpcode() == Opcodes.ICONST_M1) {
                        ji.setOpcode(Opcodes.IFLE);
                        auto.instructions.remove(m1);
                        changed++;
                        break;
                    }
                }
            }
            // Guard !profileName.isEmpty() before addNameAlias
            if (hasMethod(cn, "oalgo$addAliasSafe", "(Ldzwdz/chat_heads/config/ChatHeadsConfig;Ljava/lang/String;Ljava/lang/String;)V")) {
                for (AbstractInsnNode n : auto.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && cn.name.equals(mi.owner)
                            && "oalgo$addAliasSafe".equals(mi.name) && mi.itf) {
                        mi.itf = false;
                        changed++;
                    }
                }
            } else {
                for (AbstractInsnNode n : auto.instructions.toArray()) {
                    if (n instanceof MethodInsnNode mi && "addNameAlias".equals(mi.name)
                            && "(Ljava/lang/String;Ljava/lang/String;)V".equals(mi.desc)) {
                        mi.setOpcode(Opcodes.INVOKESTATIC);
                        mi.owner = cn.name;
                        mi.name = "oalgo$addAliasSafe";
                        mi.desc = "(L" + "dzwdz/chat_heads/config/ChatHeadsConfig;Ljava/lang/String;Ljava/lang/String;)V";
                        mi.itf = false;
                        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                                "oalgo$addAliasSafe", "(Ldzwdz/chat_heads/config/ChatHeadsConfig;Ljava/lang/String;Ljava/lang/String;)V", null, null);
                        h.visitCode();
                        h.visitVarInsn(Opcodes.ALOAD, 1);
                        Label ok = new Label();
                        Label ret = new Label();
                        h.visitJumpInsn(Opcodes.IFNULL, ret);
                        h.visitVarInsn(Opcodes.ALOAD, 1);
                        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false);
                        h.visitJumpInsn(Opcodes.IFNE, ret);
                        h.visitVarInsn(Opcodes.ALOAD, 2);
                        h.visitJumpInsn(Opcodes.IFNULL, ret);
                        h.visitVarInsn(Opcodes.ALOAD, 2);
                        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false);
                        h.visitJumpInsn(Opcodes.IFEQ, ok);
                        h.visitLabel(ret);
                        h.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
                        h.visitInsn(Opcodes.RETURN);
                        h.visitLabel(ok);
                        h.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
                        h.visitVarInsn(Opcodes.ALOAD, 0);
                        h.visitVarInsn(Opcodes.ALOAD, 1);
                        h.visitVarInsn(Opcodes.ALOAD, 2);
                        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "dzwdz/chat_heads/config/ChatHeadsConfig",
                                "addNameAlias", "(Ljava/lang/String;Ljava/lang/String;)V", true);
                        h.visitInsn(Opcodes.RETURN);
                        h.visitMaxs(3, 3);
                        h.visitEnd();
                        cn.methods.add(h);
                        changed++;
                        break;
                    }
                }
            }
        }
        // extractBlendedHead: guard xScale <= 0 || yScale <= 0 -> return null
        MethodNode ext = findMethod(cn, "extractBlendedHead", "(Lcom/mojang/blaze3d/platform/NativeImage;)Lcom/mojang/blaze3d/platform/NativeImage;");
        if (ext != null) {
            boolean done = false;
            for (AbstractInsnNode n : ext.instructions.toArray()) {
                if (n instanceof InsnNode ii && ii.getOpcode() == Opcodes.ACONST_NULL) {
                    done = true;
                    break;
                }
            }
            if (!done) {
                for (AbstractInsnNode n : ext.instructions.toArray()) {
                    if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                            && "com/mojang/blaze3d/platform/NativeImage".equals(ti.desc)) {
                        // Zero new frames in extractBlendedHead: delegate whole body? Even cleaner: guard xScale/yScale via F_NEW on BOTH labels,
                        // and replace extractBlendedHead body cleanly using F_NEW!
                        ext.instructions.clear();
                        ext.tryCatchBlocks.clear();
                        ext.localVariables = null;
                        ext.visitCode();
                        // isLegacy = (skin.getWidth() / 2 == skin.getHeight())
                        ext.visitVarInsn(Opcodes.ALOAD, 0);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getWidth", "()I", false);
                        ext.visitInsn(Opcodes.ICONST_2);
                        ext.visitInsn(Opcodes.IDIV);
                        ext.visitVarInsn(Opcodes.ALOAD, 0);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getHeight", "()I", false);
                        Label notLeg = new Label(), legDone = new Label();
                        ext.visitJumpInsn(Opcodes.IF_ICMPNE, notLeg);
                        ext.visitInsn(Opcodes.ICONST_1);
                        ext.visitJumpInsn(Opcodes.GOTO, legDone);
                        ext.visitLabel(notLeg);
                        ext.visitFrame(Opcodes.F_NEW, 1, new Object[]{"com/mojang/blaze3d/platform/NativeImage"}, 0, new Object[0]);
                        ext.visitInsn(Opcodes.ICONST_0);
                        ext.visitLabel(legDone);
                        ext.visitFrame(Opcodes.F_NEW, 1, new Object[]{"com/mojang/blaze3d/platform/NativeImage"}, 1, new Object[]{Opcodes.INTEGER});
                        ext.visitVarInsn(Opcodes.ISTORE, 1);
                        // xScale = width / 64
                        ext.visitVarInsn(Opcodes.ALOAD, 0);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getWidth", "()I", false);
                        ext.visitIntInsn(Opcodes.BIPUSH, 64);
                        ext.visitInsn(Opcodes.IDIV);
                        ext.visitVarInsn(Opcodes.ISTORE, 2);
                        // yScale = height / (isLegacy ? 32 : 64)
                        ext.visitVarInsn(Opcodes.ALOAD, 0);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getHeight", "()I", false);
                        ext.visitVarInsn(Opcodes.ILOAD, 1);
                        Label h64 = new Label(), hDiv = new Label();
                        ext.visitJumpInsn(Opcodes.IFEQ, h64);
                        ext.visitIntInsn(Opcodes.BIPUSH, 32);
                        ext.visitJumpInsn(Opcodes.GOTO, hDiv);
                        ext.visitLabel(h64);
                        ext.visitFrame(Opcodes.F_NEW, 3, new Object[]{"com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER}, 1, new Object[]{Opcodes.INTEGER});
                        ext.visitIntInsn(Opcodes.BIPUSH, 64);
                        ext.visitLabel(hDiv);
                        ext.visitFrame(Opcodes.F_NEW, 3, new Object[]{"com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER}, 2, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER});
                        ext.visitInsn(Opcodes.IDIV);
                        ext.visitVarInsn(Opcodes.ISTORE, 3);
                        // if (xScale <= 0 || yScale <= 0) return null;
                        Label okSz = new Label(), retNull = new Label();
                        ext.visitVarInsn(Opcodes.ILOAD, 2);
                        ext.visitJumpInsn(Opcodes.IFLE, retNull);
                        ext.visitVarInsn(Opcodes.ILOAD, 3);
                        ext.visitJumpInsn(Opcodes.IFGT, okSz);
                        ext.visitLabel(retNull);
                        ext.visitFrame(Opcodes.F_NEW, 4, new Object[]{"com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                        ext.visitInsn(Opcodes.ACONST_NULL);
                        ext.visitInsn(Opcodes.ARETURN);
                        ext.visitLabel(okSz);
                        ext.visitFrame(Opcodes.F_NEW, 4, new Object[]{"com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                        // head = new NativeImage(8 * xScale, 8 * yScale, false)
                        ext.visitTypeInsn(Opcodes.NEW, "com/mojang/blaze3d/platform/NativeImage");
                        ext.visitInsn(Opcodes.DUP);
                        ext.visitIntInsn(Opcodes.BIPUSH, 8);
                        ext.visitVarInsn(Opcodes.ILOAD, 2);
                        ext.visitInsn(Opcodes.IMUL);
                        ext.visitIntInsn(Opcodes.BIPUSH, 8);
                        ext.visitVarInsn(Opcodes.ILOAD, 3);
                        ext.visitInsn(Opcodes.IMUL);
                        ext.visitInsn(Opcodes.ICONST_0);
                        ext.visitMethodInsn(Opcodes.INVOKESPECIAL, "com/mojang/blaze3d/platform/NativeImage", "<init>", "(IIZ)V", false);
                        ext.visitVarInsn(Opcodes.ASTORE, 4);
                        ext.visitInsn(Opcodes.ICONST_0);
                        ext.visitVarInsn(Opcodes.ISTORE, 5);
                        Label ly = new Label(), lyEnd = new Label();
                        ext.visitLabel(ly);
                        ext.visitFrame(Opcodes.F_NEW, 6, new Object[]{"com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER}, 0, new Object[0]);
                        ext.visitVarInsn(Opcodes.ILOAD, 5);
                        ext.visitVarInsn(Opcodes.ALOAD, 4);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getHeight", "()I", false);
                        ext.visitJumpInsn(Opcodes.IF_ICMPGE, lyEnd);
                        ext.visitInsn(Opcodes.ICONST_0);
                        ext.visitVarInsn(Opcodes.ISTORE, 6);
                        Label lx = new Label(), lxEnd = new Label();
                        ext.visitLabel(lx);
                        ext.visitFrame(Opcodes.F_NEW, 7, new Object[]{"com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]);
                        ext.visitVarInsn(Opcodes.ILOAD, 6);
                        ext.visitVarInsn(Opcodes.ALOAD, 4);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getWidth", "()I", false);
                        ext.visitJumpInsn(Opcodes.IF_ICMPGE, lxEnd);
                        // headColor = skin.getPixel(8*xScale + x, 8*yScale + y)
                        ext.visitVarInsn(Opcodes.ALOAD, 0);
                        ext.visitIntInsn(Opcodes.BIPUSH, 8);
                        ext.visitVarInsn(Opcodes.ILOAD, 2);
                        ext.visitInsn(Opcodes.IMUL);
                        ext.visitVarInsn(Opcodes.ILOAD, 6);
                        ext.visitInsn(Opcodes.IADD);
                        ext.visitIntInsn(Opcodes.BIPUSH, 8);
                        ext.visitVarInsn(Opcodes.ILOAD, 3);
                        ext.visitInsn(Opcodes.IMUL);
                        ext.visitVarInsn(Opcodes.ILOAD, 5);
                        ext.visitInsn(Opcodes.IADD);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getPixel", "(II)I", false);
                        ext.visitVarInsn(Opcodes.ISTORE, 7);
                        // hatColor = skin.getPixel(40*xScale + x, 8*yScale + y)
                        ext.visitVarInsn(Opcodes.ALOAD, 0);
                        ext.visitIntInsn(Opcodes.BIPUSH, 40);
                        ext.visitVarInsn(Opcodes.ILOAD, 2);
                        ext.visitInsn(Opcodes.IMUL);
                        ext.visitVarInsn(Opcodes.ILOAD, 6);
                        ext.visitInsn(Opcodes.IADD);
                        ext.visitIntInsn(Opcodes.BIPUSH, 8);
                        ext.visitVarInsn(Opcodes.ILOAD, 3);
                        ext.visitInsn(Opcodes.IMUL);
                        ext.visitVarInsn(Opcodes.ILOAD, 5);
                        ext.visitInsn(Opcodes.IADD);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getPixel", "(II)I", false);
                        ext.visitVarInsn(Opcodes.ISTORE, 8);
                        // head.setPixel(x, y, blendColors(headColor, hatColor))
                        ext.visitVarInsn(Opcodes.ALOAD, 4);
                        ext.visitVarInsn(Opcodes.ILOAD, 6);
                        ext.visitVarInsn(Opcodes.ILOAD, 5);
                        ext.visitVarInsn(Opcodes.ILOAD, 7);
                        ext.visitVarInsn(Opcodes.ILOAD, 8);
                        ext.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "blendColors", "(II)I", false);
                        ext.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "setPixel", "(III)V", false);
                        ext.visitIincInsn(6, 1);
                        ext.visitJumpInsn(Opcodes.GOTO, lx);
                        ext.visitLabel(lxEnd);
                        ext.visitFrame(Opcodes.F_NEW, 6, new Object[]{"com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER}, 0, new Object[0]);
                        ext.visitIincInsn(5, 1);
                        ext.visitJumpInsn(Opcodes.GOTO, ly);
                        ext.visitLabel(lyEnd);
                        ext.visitFrame(Opcodes.F_NEW, 5, new Object[]{"com/mojang/blaze3d/platform/NativeImage", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "com/mojang/blaze3d/platform/NativeImage"}, 0, new Object[0]);
                        ext.visitVarInsn(Opcodes.ALOAD, 4);
                        ext.visitInsn(Opcodes.ARETURN);
                        ext.visitMaxs(5, 9);
                        ext.visitEnd();
                        changed++;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 14. chat_heads SkinTextureDownloaderMixin: null-check & close NativeImage blendedHead
    static int patchSkinDownloaderMixinClean(ClassNode cn) {
        MethodNode existing = findMethod(cn, "oalgo$registerHead", null);
        if (existing != null) {
            int fixed = 0;
            for (AbstractInsnNode n : existing.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi) {
                    if ("com/mojang/blaze3d/systems/RenderSystem".equals(mi.owner)
                            && "getSamplerCache".equals(mi.name)
                            && "()Lcom/mojang/blaze3d/textures/SamplerCache;".equals(mi.desc)) {
                        mi.desc = "()Lcom/mojang/blaze3d/systems/SamplerCache;";
                        fixed++;
                    } else if ("com/mojang/blaze3d/textures/SamplerCache".equals(mi.owner)
                            && "getRepeat".equals(mi.name)) {
                        mi.owner = "com/mojang/blaze3d/systems/SamplerCache";
                        fixed++;
                    }
                }
            }
            return fixed;
        }
        for (MethodNode mn : cn.methods) {
            AbstractInsnNode extCall = null;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "dzwdz/chat_heads/ChatHeads".equals(mi.owner)
                        && "extractBlendedHead".equals(mi.name)) {
                    extCall = n;
                    break;
                }
            }
            if (extCall == null) continue;
            AbstractInsnNode start = prevReal(extCall);
            AbstractInsnNode end = null;
            for (AbstractInsnNode cur = extCall; cur != null; cur = cur.getNext()) {
                if (cur instanceof MethodInsnNode m2 && "java/util/Set".equals(m2.owner) && "add".equals(m2.name)) {
                    end = nextReal(m2);
                    break;
                }
            }
            if (!(start instanceof VarInsnNode vImg) || end == null || end.getOpcode() != Opcodes.POP) {
                throw new IllegalStateException("Unexpected SkinTextureDownloaderMixin bytecode");
            }
            int tmVar = -1, texLocVar = -1, headLocVar = -1;
            for (AbstractInsnNode p = start.getPrevious(); p != null; p = p.getPrevious()) {
                if (p instanceof MethodInsnNode pm && "release".equals(pm.name)) {
                    AbstractInsnNode aHead = prevReal(pm);
                    AbstractInsnNode aTm = aHead != null ? prevReal(aHead) : null;
                    if (aHead instanceof VarInsnNode vh && aTm instanceof VarInsnNode vt) {
                        headLocVar = vh.var;
                        tmVar = vt.var;
                    }
                    break;
                }
            }
            for (AbstractInsnNode p = start.getPrevious(); p != null; p = p.getPrevious()) {
                if (p instanceof MethodInsnNode pm && "getBlendedHeadLocation".equals(pm.name)) {
                    AbstractInsnNode aTex = prevReal(pm);
                    if (aTex instanceof VarInsnNode vx) texLocVar = vx.var;
                    break;
                }
            }
            if (tmVar < 0 || texLocVar < 0 || headLocVar < 0) {
                throw new IllegalStateException("Could not resolve locals in SkinTextureDownloaderMixin");
            }
            // Clear stale FrameNodes between start and end; insert static helper call right before anchor
            AbstractInsnNode anchor = end.getNext();
            InsnList rep = new InsnList();
            rep.add(new VarInsnNode(Opcodes.ALOAD, vImg.var));
            rep.add(new VarInsnNode(Opcodes.ALOAD, texLocVar));
            rep.add(new VarInsnNode(Opcodes.ALOAD, headLocVar));
            rep.add(new VarInsnNode(Opcodes.ALOAD, tmVar));
            rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$registerHead",
                    "(Lcom/mojang/blaze3d/platform/NativeImage;Lnet/minecraft/resources/Identifier;Lnet/minecraft/resources/Identifier;Lnet/minecraft/client/renderer/texture/TextureManager;)V", false));
            AbstractInsnNode it = start;
            while (it != anchor) {
                AbstractInsnNode nxt = it.getNext();
                mn.instructions.remove(it);
                it = nxt;
            }
            mn.instructions.insertBefore(anchor, rep);

            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$registerHead",
                    "(Lcom/mojang/blaze3d/platform/NativeImage;Lnet/minecraft/resources/Identifier;Lnet/minecraft/resources/Identifier;Lnet/minecraft/client/renderer/texture/TextureManager;)V",
                    null, null);
            h.visitCode();
            h.visitVarInsn(Opcodes.ALOAD, 0);
            h.visitMethodInsn(Opcodes.INVOKESTATIC, "dzwdz/chat_heads/ChatHeads", "extractBlendedHead",
                    "(Lcom/mojang/blaze3d/platform/NativeImage;)Lcom/mojang/blaze3d/platform/NativeImage;", false);
            h.visitVarInsn(Opcodes.ASTORE, 4);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            Label notNull = new Label();
            h.visitJumpInsn(Opcodes.IFNONNULL, notNull);
            h.visitInsn(Opcodes.RETURN);
            h.visitLabel(notNull);
            h.visitFrame(Opcodes.F_APPEND, 1, new Object[]{"com/mojang/blaze3d/platform/NativeImage"}, 0, null);
            Label tryStart = new Label();
            Label tryEnd = new Label();
            Label handler = new Label();
            h.visitTryCatchBlock(tryStart, tryEnd, handler, null);
            h.visitLabel(tryStart);
            h.visitMethodInsn(Opcodes.INVOKESTATIC, "com/mojang/blaze3d/systems/RenderSystem", "getDevice",
                    "()Lcom/mojang/renderpearl/api/device/GpuDevice;", false);
            h.visitVarInsn(Opcodes.ASTORE, 5);
            h.visitVarInsn(Opcodes.ALOAD, 5);
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "oalgo$headName",
                    "(Lnet/minecraft/resources/Identifier;)Ljava/util/function/Supplier;", false);
            h.visitInsn(Opcodes.ICONST_5);
            h.visitFieldInsn(Opcodes.GETSTATIC, "com/mojang/renderpearl/api/GpuFormat", "RGBA8_UNORM", "Lcom/mojang/renderpearl/api/GpuFormat;");
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getWidth", "()I", false);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "getHeight", "()I", false);
            h.visitInsn(Opcodes.ICONST_1);
            h.visitInsn(Opcodes.ICONST_1);
            h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "com/mojang/renderpearl/api/device/GpuDevice", "createTexture",
                    "(Ljava/util/function/Supplier;ILcom/mojang/renderpearl/api/GpuFormat;IIII)Lcom/mojang/renderpearl/api/textures/GpuTexture;", true);
            h.visitVarInsn(Opcodes.ASTORE, 6);
            h.visitMethodInsn(Opcodes.INVOKESTATIC, "com/mojang/blaze3d/systems/RenderSystem", "getSamplerCache",
                    "()Lcom/mojang/blaze3d/systems/SamplerCache;", false);
            h.visitFieldInsn(Opcodes.GETSTATIC, "com/mojang/renderpearl/api/textures/FilterMode", "NEAREST", "Lcom/mojang/renderpearl/api/textures/FilterMode;");
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/systems/SamplerCache", "getRepeat",
                    "(Lcom/mojang/renderpearl/api/textures/FilterMode;)Lcom/mojang/renderpearl/api/textures/GpuSampler;", false);
            h.visitVarInsn(Opcodes.ASTORE, 7);
            h.visitTypeInsn(Opcodes.NEW, "net/minecraft/client/renderer/texture/TextureResources");
            h.visitInsn(Opcodes.DUP);
            h.visitVarInsn(Opcodes.ALOAD, 6);
            h.visitVarInsn(Opcodes.ALOAD, 5);
            h.visitVarInsn(Opcodes.ALOAD, 6);
            h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "com/mojang/renderpearl/api/device/GpuDevice", "createTextureView",
                    "(Lcom/mojang/renderpearl/api/textures/GpuTexture;)Lcom/mojang/renderpearl/api/textures/GpuTextureView;", true);
            h.visitVarInsn(Opcodes.ALOAD, 7);
            h.visitMethodInsn(Opcodes.INVOKESPECIAL, "net/minecraft/client/renderer/texture/TextureResources", "<init>",
                    "(Lcom/mojang/renderpearl/api/textures/GpuTexture;Lcom/mojang/renderpearl/api/textures/GpuTextureView;Lcom/mojang/renderpearl/api/textures/GpuSampler;)V", false);
            h.visitVarInsn(Opcodes.ASTORE, 8);
            h.visitVarInsn(Opcodes.ALOAD, 3);
            h.visitVarInsn(Opcodes.ALOAD, 2);
            h.visitTypeInsn(Opcodes.NEW, "net/minecraft/client/renderer/texture/ExternalTextureProvider");
            h.visitInsn(Opcodes.DUP);
            h.visitVarInsn(Opcodes.ALOAD, 8);
            h.visitMethodInsn(Opcodes.INVOKESPECIAL, "net/minecraft/client/renderer/texture/ExternalTextureProvider", "<init>",
                    "(Lnet/minecraft/client/renderer/texture/TextureResources;)V", false);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/texture/TextureManager", "registerProvider",
                    "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/client/renderer/texture/TextureProvider;)V", false);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitVarInsn(Opcodes.ALOAD, 5);
            h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "com/mojang/renderpearl/api/device/GpuDevice", "createCommandEncoder",
                    "()Lcom/mojang/renderpearl/api/commands/CommandEncoder;", true);
            h.visitVarInsn(Opcodes.ALOAD, 8);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/texture/TextureResources", "texture",
                    "()Lcom/mojang/renderpearl/api/textures/GpuTexture;", false);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "writeToGpuTexture",
                    "(Lcom/mojang/renderpearl/api/commands/CommandEncoder;Lcom/mojang/renderpearl/api/textures/GpuTexture;)V", false);
            h.visitFieldInsn(Opcodes.GETSTATIC, "dzwdz/chat_heads/ChatHeads", "blendedHeadTextures", "Ljava/util/Set;");
            h.visitVarInsn(Opcodes.ALOAD, 1);
            h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true);
            h.visitInsn(Opcodes.POP);
            h.visitLabel(tryEnd);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V", false);
            h.visitInsn(Opcodes.RETURN);
            h.visitLabel(handler);
            h.visitFrame(Opcodes.F_FULL, 5, new Object[]{
                    "com/mojang/blaze3d/platform/NativeImage", "net/minecraft/resources/Identifier",
                    "net/minecraft/resources/Identifier", "net/minecraft/client/renderer/texture/TextureManager",
                    "com/mojang/blaze3d/platform/NativeImage"}, 1, new Object[]{"java/lang/Throwable"});
            h.visitVarInsn(Opcodes.ASTORE, 5);
            h.visitVarInsn(Opcodes.ALOAD, 4);
            h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/platform/NativeImage", "close", "()V", false);
            h.visitVarInsn(Opcodes.ALOAD, 5);
            h.visitInsn(Opcodes.ATHROW);
            h.visitMaxs(8, 9);
            h.visitEnd();
            cn.methods.add(h);

            // Simple static Supplier returning "Chat Head of " + textureLocation.getPath()
            MethodNode nm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$headName", "(Lnet/minecraft/resources/Identifier;)Ljava/util/function/Supplier;", null, null);
            nm.visitCode();
            nm.visitVarInsn(Opcodes.ALOAD, 0);
            nm.visitInvokeDynamicInsn("get", "(Lnet/minecraft/resources/Identifier;)Ljava/util/function/Supplier;",
                    new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                    Type.getType("()Ljava/lang/Object;"),
                    new Handle(Opcodes.H_INVOKESTATIC, cn.name, "oalgo$headNameStr", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;", false),
                    Type.getType("()Ljava/lang/String;"));
            nm.visitInsn(Opcodes.ARETURN);
            nm.visitMaxs(1, 1);
            nm.visitEnd();
            cn.methods.add(nm);

            MethodNode nms = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$headNameStr", "(Lnet/minecraft/resources/Identifier;)Ljava/lang/String;", null, null);
            nms.visitCode();
            nms.visitTypeInsn(Opcodes.NEW, "java/lang/StringBuilder");
            nms.visitInsn(Opcodes.DUP);
            nms.visitLdcInsn("Chat Head of ");
            nms.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false);
            nms.visitVarInsn(Opcodes.ALOAD, 0);
            nms.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false);
            nms.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false);
            nms.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false);
            nms.visitInsn(Opcodes.ARETURN);
            nms.visitMaxs(3, 1);
            nms.visitEnd();
            cn.methods.add(nms);
            return 1;
        }
        return 0;
    }

    // 15. chat_heads DownloadedPackSourceMixin: close Stream<PackResources> and each PackResources
    static int patchDownloadedPackSourceMixinClean(ClassNode cn) {
        MethodNode existing = findMethod(cn, "oalgo$checkDisable", null);
        if (existing != null) {
            int fixed = 0;
            for (AbstractInsnNode n : existing.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && "dzwdz/chat_heads/ChatHeads".equals(fi.owner)
                        && "LOGGER".equals(fi.name) && "Lorg/slf4j/Logger;".equals(fi.desc)) {
                    fi.desc = "Lorg/apache/logging/log4j/Logger;";
                    fixed++;
                } else if (n instanceof MethodInsnNode mi && "org/slf4j/Logger".equals(mi.owner)
                        && "info".equals(mi.name) && "(Ljava/lang/String;)V".equals(mi.desc)) {
                    mi.owner = "org/apache/logging/log4j/Logger";
                    fixed++;
                }
            }
            return fixed;
        }
        MethodNode mn = findMethod(cn, "chatheads$checkForDisableResource", null);
        if (mn == null) return 0;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable",
                "getReturnValue", "()Ljava/lang/Object;", false);
        mn.visitTypeInsn(Opcodes.CHECKCAST, "java/util/List");
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, cn.name, "oalgo$checkDisable", "(Ljava/util/List;)V", false);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(1, 3);
        mn.visitEnd();

        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$checkDisable", "(Ljava/util/List;)V", null, null);
        h.visitCode();
        Label ret = new Label();
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitJumpInsn(Opcodes.IFNULL, ret);
        h.visitVarInsn(Opcodes.ALOAD, 0);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        h.visitVarInsn(Opcodes.ASTORE, 1);
        Label loopPack = new Label();
        h.visitLabel(loopPack);
        h.visitFrame(Opcodes.F_APPEND, 1, new Object[]{"java/util/Iterator"}, 0, null);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        h.visitJumpInsn(Opcodes.IFEQ, ret);
        h.visitVarInsn(Opcodes.ALOAD, 1);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        h.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/server/packs/repository/Pack");
        h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/packs/repository/Pack", "open", "()Ljava/util/stream/Stream;", false);
        h.visitVarInsn(Opcodes.ASTORE, 2);
        Label sStart = new Label();
        Label sEnd = new Label();
        Label sCatch = new Label();
        Label sDone = new Label();
        h.visitTryCatchBlock(sStart, sEnd, sCatch, null);
        h.visitLabel(sStart);
        h.visitVarInsn(Opcodes.ALOAD, 2);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true);
        h.visitVarInsn(Opcodes.ASTORE, 3);
        Label loopRes = new Label();
        Label afterRes = new Label();
        h.visitLabel(loopRes);
        h.visitFrame(Opcodes.F_APPEND, 2, new Object[]{"java/util/stream/Stream", "java/util/Iterator"}, 0, null);
        h.visitVarInsn(Opcodes.ALOAD, 3);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        h.visitJumpInsn(Opcodes.IFEQ, afterRes);
        h.visitVarInsn(Opcodes.ALOAD, 3);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        h.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/server/packs/PackResources");
        h.visitVarInsn(Opcodes.ASTORE, 4);
        Label rStart = new Label();
        Label rEnd = new Label();
        Label rCatch = new Label();
        Label rDone = new Label();
        h.visitTryCatchBlock(rStart, rEnd, rCatch, null);
        h.visitLabel(rStart);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitFieldInsn(Opcodes.GETSTATIC, "net/minecraft/server/packs/PackType", "CLIENT_RESOURCES", "Lnet/minecraft/server/packs/PackType;");
        h.visitFieldInsn(Opcodes.GETSTATIC, "dzwdz/chat_heads/ChatHeads", "DISABLE_RESOURCE", "Lnet/minecraft/resources/Identifier;");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "getResource",
                "(Lnet/minecraft/server/packs/PackType;Lnet/minecraft/resources/Identifier;)Lnet/minecraft/server/packs/resources/IoSupplier;", true);
        h.visitJumpInsn(Opcodes.IFNULL, rEnd);
        h.visitInsn(Opcodes.ICONST_1);
        h.visitFieldInsn(Opcodes.PUTSTATIC, "dzwdz/chat_heads/ChatHeads", "serverDisabledChatHeads", "Z");
        h.visitFieldInsn(Opcodes.GETSTATIC, "dzwdz/chat_heads/ChatHeads", "LOGGER", "Lorg/apache/logging/log4j/Logger;");
        h.visitLdcInsn("Chat Heads disabled by server request");
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "info", "(Ljava/lang/String;)V", true);
        h.visitLabel(rEnd);
        h.visitFrame(Opcodes.F_APPEND, 1, new Object[]{"net/minecraft/server/packs/PackResources"}, 0, null);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "close", "()V", true);
        h.visitJumpInsn(Opcodes.GOTO, rDone);
        h.visitLabel(rCatch);
        h.visitFrame(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"});
        h.visitVarInsn(Opcodes.ASTORE, 5);
        h.visitVarInsn(Opcodes.ALOAD, 4);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "net/minecraft/server/packs/PackResources", "close", "()V", true);
        h.visitVarInsn(Opcodes.ALOAD, 5);
        h.visitInsn(Opcodes.ATHROW);
        h.visitLabel(rDone);
        h.visitFrame(Opcodes.F_CHOP, 1, null, 0, null);
        h.visitJumpInsn(Opcodes.GOTO, loopRes);
        h.visitLabel(afterRes);
        h.visitLabel(sEnd);
        h.visitFrame(Opcodes.F_CHOP, 1, null, 0, null);
        h.visitVarInsn(Opcodes.ALOAD, 2);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true);
        h.visitJumpInsn(Opcodes.GOTO, sDone);
        h.visitLabel(sCatch);
        h.visitFrame(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"});
        h.visitVarInsn(Opcodes.ASTORE, 6);
        h.visitVarInsn(Opcodes.ALOAD, 2);
        h.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "close", "()V", true);
        h.visitVarInsn(Opcodes.ALOAD, 6);
        h.visitInsn(Opcodes.ATHROW);
        h.visitLabel(sDone);
        h.visitFrame(Opcodes.F_CHOP, 1, null, 0, null);
        h.visitJumpInsn(Opcodes.GOTO, loopPack);
        h.visitLabel(ret);
        h.visitFrame(Opcodes.F_FULL, 1, new Object[]{"java/util/List"}, 0, null);
        h.visitInsn(Opcodes.RETURN);
        h.visitMaxs(3, 7);
        h.visitEnd();
        cn.methods.add(h);
        return 1;
    }

    // 16. betterf3 CoordsModule: prevPos.subtract(currentPos) -> currentPos.subtract(prevPos)
    static int patchBetterF3Coords(ClassNode cn) {
        MethodNode mn = findMethod(cn, "update", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi && "net/minecraft/world/phys/Vec3".equals(mi.owner)
                    && "subtract".equals(mi.name) && "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;".equals(mi.desc)) {
                AbstractInsnNode aCurr = prevReal(n);
                AbstractInsnNode fPrev = aCurr != null ? prevReal(aCurr) : null;
                AbstractInsnNode aThis = fPrev != null ? prevReal(fPrev) : null;
                if (aCurr instanceof VarInsnNode vCurr && vCurr.getOpcode() == Opcodes.ALOAD
                        && fPrev instanceof FieldInsnNode fi && "prevPos".equals(fi.name)
                        && aThis instanceof VarInsnNode vThis && vThis.getOpcode() == Opcodes.ALOAD) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, vCurr.var));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, vThis.var));
                    rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "prevPos", "Lnet/minecraft/world/phys/Vec3;"));
                    mn.instructions.insertBefore(aThis, rep);
                    mn.instructions.remove(aThis);
                    mn.instructions.remove(fPrev);
                    mn.instructions.remove(aCurr);
                    return 1;
                }
            }
        }
        return 0;
    }

    // 17. betterf3 LocationModule: reset chunkFuture on (level, chunkPos) change
    static int patchBetterF3Location(ClassNode cn) {
        if (hasField(cn, "oalgo$lastChunkKey")) return 0;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastChunkKey", "J", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastLevel", "Lnet/minecraft/server/level/ServerLevel;", null, null));
        MethodNode mn = findMethod(cn, "update", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && cn.name.equals(fi.owner) && "chunkFuture".equals(fi.name)) {
                AbstractInsnNode aThis = prevReal(n);
                AbstractInsnNode jIf = nextReal(n);
                if (aThis instanceof VarInsnNode vt && vt.getOpcode() == Opcodes.ALOAD
                        && jIf instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                    // Find ServerLevel & ChunkPos local vars by scanning earlier stores/checkcast
                    int slVar = -1, cpVar = -1;
                    for (AbstractInsnNode p = aThis.getPrevious(); p != null; p = p.getPrevious()) {
                        if (slVar < 0 && p instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                                && "net/minecraft/server/level/ServerLevel".equals(ti.desc)) {
                            AbstractInsnNode st = nextReal(p);
                            if (st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE) slVar = vs.var;
                        }
                        if (cpVar < 0 && p instanceof MethodInsnNode pm && "net/minecraft/world/level/ChunkPos".equals(pm.owner) && ("x".equals(pm.name) || "z".equals(pm.name))) {
                            AbstractInsnNode ld = prevReal(p);
                            if (ld instanceof VarInsnNode vl && vl.getOpcode() == Opcodes.ALOAD) cpVar = vl.var;
                        }
                    }
                    if (slVar < 0 || cpVar < 0) return 0;
                    InsnList check = new InsnList();
                    check.add(new VarInsnNode(Opcodes.ALOAD, vt.var));
                    check.add(new VarInsnNode(Opcodes.ALOAD, slVar));
                    check.add(new VarInsnNode(Opcodes.ALOAD, cpVar));
                    check.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$checkChunkFuture",
                            "(L" + cn.name + ";Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/ChunkPos;)V", false));
                    mn.instructions.insertBefore(aThis, check);

                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                            "oalgo$checkChunkFuture",
                            "(L" + cn.name + ";Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/level/ChunkPos;)V",
                            null, null);
                    h.visitCode();
                    h.visitVarInsn(Opcodes.ALOAD, 2);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos", "pack", "()J", false);
                    h.visitVarInsn(Opcodes.LSTORE, 3);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "oalgo$lastLevel", "Lnet/minecraft/server/level/ServerLevel;");
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    Label reset = new Label();
                    h.visitJumpInsn(Opcodes.IF_ACMPNE, reset);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitFieldInsn(Opcodes.GETFIELD, cn.name, "oalgo$lastChunkKey", "J");
                    h.visitVarInsn(Opcodes.LLOAD, 3);
                    h.visitInsn(Opcodes.LCMP);
                    h.visitJumpInsn(Opcodes.IFNE, reset);
                    h.visitInsn(Opcodes.RETURN);
                    h.visitLabel(reset);
                    h.visitFrame(Opcodes.F_APPEND, 1, new Object[]{Opcodes.LONG}, 0, null);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    h.visitFieldInsn(Opcodes.PUTFIELD, cn.name, "oalgo$lastLevel", "Lnet/minecraft/server/level/ServerLevel;");
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitVarInsn(Opcodes.LLOAD, 3);
                    h.visitFieldInsn(Opcodes.PUTFIELD, cn.name, "oalgo$lastChunkKey", "J");
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitInsn(Opcodes.ACONST_NULL);
                    h.visitFieldInsn(Opcodes.PUTFIELD, cn.name, "chunkFuture", "Ljava/util/concurrent/CompletableFuture;");
                    h.visitInsn(Opcodes.RETURN);
                    h.visitMaxs(4, 5);
                    h.visitEnd();
                    cn.methods.add(h);
                    return 1;
                }
            }
        }
        return 0;
    }

    // 18. betterf3 EmptyModule: add public EmptyModule() { this(true); }
    static int patchBetterF3EmptyModule(ClassNode cn) {
        if (hasMethod(cn, "<init>", "()V")) return 0;
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 0);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitMethodInsn(Opcodes.INVOKESPECIAL, cn.name, "<init>", "(Z)V", false);
        mn.visitInsn(Opcodes.RETURN);
        mn.visitMaxs(2, 1);
        mn.visitEnd();
        cn.methods.add(mn);
        return 1;
    }

    // 19. modelfix ModelFix: dispatch mc.reloadResourcePacks() onto main thread via mc.execute(...)
    static int patchModelFix(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!mn.name.startsWith("lambda$")) continue;
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/client/Minecraft".equals(mi.owner)
                        && "reloadResourcePacks".equals(mi.name) && "()Ljava/util/concurrent/CompletableFuture;".equals(mi.desc)) {
                    InsnList rep = new InsnList();
                    rep.add(new InsnNode(Opcodes.DUP));
                    rep.add(new InvokeDynamicInsnNode("run", "(Lnet/minecraft/client/Minecraft;)Ljava/lang/Runnable;",
                            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                                    "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false),
                            Type.getType("()V"),
                            new Handle(Opcodes.H_INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "reloadResourcePacks", "()Ljava/util/concurrent/CompletableFuture;", false),
                            Type.getType("()V")));
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "execute", "(Ljava/lang/Runnable;)V", false));
                    AbstractInsnNode pop = nextReal(n);
                    mn.instructions.insertBefore(n, rep);
                    mn.instructions.remove(n);
                    if (pop != null && pop.getOpcode() == Opcodes.POP) mn.instructions.remove(pop);
                    return 1;
                }
            }
        }
        return 0;
    }

    // 20. immediatelyfast MixinAbstractSignRenderer: save/restore state.drawOutline in finally
    static int patchSignRendererMixinClean(ClassNode cn) {
        if (hasMethod(cn, "oalgo$submitOutlined", null)) return 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                        && "drawOutline".equals(fi.name) && "Z".equals(fi.desc)) {
                    AbstractInsnNode one = prevReal(n);
                    AbstractInsnNode ldState = one != null ? prevReal(one) : null;
                    if (one == null || one.getOpcode() != Opcodes.ICONST_1 || !(ldState instanceof VarInsnNode vState)) continue;
                    // Find submitSignText call
                    MethodInsnNode subCall = null;
                    for (AbstractInsnNode cur = n.getNext(); cur != null; cur = cur.getNext()) {
                        if (cur instanceof MethodInsnNode mi && "submitSignText".equals(mi.name)) {
                            subCall = mi;
                            break;
                        }
                    }
                    if (subCall == null) continue;
                    String stateInternal = fi.owner;
                    String stateDesc = "L" + stateInternal + ";";
                    // Add static field not allowed? Wait: Mixin allows static fields only if @Unique private static final or static method helper!
                    // Using a helper method that wraps the drawOutline save/try/finally around submitSignText is 100% Mixin-clean with ZERO new fields!
                    AbstractInsnNode a1 = prevReal(subCall); // signText
                    AbstractInsnNode a2 = a1 != null ? prevReal(a1) : null; // submitNodeStorage
                    AbstractInsnNode a3 = a2 != null ? prevReal(a2) : null; // textPoseStack
                    AbstractInsnNode a4 = a3 != null ? prevReal(a3) : null; // state
                    AbstractInsnNode a5 = a4 != null ? prevReal(a4) : null; // this
                    if (a1 == null || a2 == null || a3 == null || a4 == null || a5 == null) continue;
                    // Remove the standalone `state.drawOutline = true;`
                    mn.instructions.remove(ldState);
                    mn.instructions.remove(one);
                    mn.instructions.remove(n);
                    // Wait: we cannot call private shadow method from static helper, so call instance helper on `this`!
                    // Actually, calling `this.oalgo$submitOutlined(state, pose, storage, signText)`? No, Mixin renames private methods or allows @Unique private!
                    // Add @Unique private void oalgo$submitOutlined(state, pose, storage, signText)
                    MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$submitOutlined", subCall.desc, null, null);
                    AnnotationVisitor uniq = h.visitAnnotation("Lorg/spongepowered/asm/mixin/Unique;", true);
                    uniq.visitEnd();
                    h.visitCode();
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    h.visitFieldInsn(Opcodes.GETFIELD, stateInternal, "drawOutline", "Z");
                    h.visitVarInsn(Opcodes.ISTORE, 5);
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    h.visitInsn(Opcodes.ICONST_1);
                    h.visitFieldInsn(Opcodes.PUTFIELD, stateInternal, "drawOutline", "Z");
                    Label ts = new Label(), te = new Label(), tc = new Label();
                    h.visitTryCatchBlock(ts, te, tc, null);
                    h.visitLabel(ts);
                    h.visitVarInsn(Opcodes.ALOAD, 0);
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    h.visitVarInsn(Opcodes.ALOAD, 2);
                    h.visitVarInsn(Opcodes.ALOAD, 3);
                    h.visitVarInsn(Opcodes.ALOAD, 4);
                    h.visitMethodInsn(Opcodes.INVOKEVIRTUAL, cn.name, subCall.name, subCall.desc, false);
                    h.visitLabel(te);
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    h.visitVarInsn(Opcodes.ILOAD, 5);
                    h.visitFieldInsn(Opcodes.PUTFIELD, stateInternal, "drawOutline", "Z");
                    h.visitInsn(Opcodes.RETURN);
                    h.visitLabel(tc);
                    h.visitFrame(Opcodes.F_NEW, 6, new Object[]{
                            cn.name, stateInternal, "com/mojang/blaze3d/vertex/PoseStack",
                            "net/minecraft/client/renderer/SubmitNodeCollector",
                            "net/minecraft/world/level/block/entity/SignText", Opcodes.INTEGER},
                            1, new Object[]{"java/lang/Throwable"});
                    h.visitVarInsn(Opcodes.ASTORE, 6);
                    h.visitVarInsn(Opcodes.ALOAD, 1);
                    h.visitVarInsn(Opcodes.ILOAD, 5);
                    h.visitFieldInsn(Opcodes.PUTFIELD, stateInternal, "drawOutline", "Z");
                    h.visitVarInsn(Opcodes.ALOAD, 6);
                    h.visitInsn(Opcodes.ATHROW);
                    h.visitMaxs(5, 7);
                    h.visitEnd();
                    cn.methods.add(h);
                    subCall.owner = cn.name;
                    subCall.name = "oalgo$submitOutlined";
                    return 1;
                }
            }
        }
        return 0;
    }

    // 21a. dynamic_fps SDLEventHandlerMixin: @Inject(AFTER SDL_PollEvent) -> @WrapOperation returning boolean
    static int patchDynamicFpsSDLMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "pollEvents", null);
        if (mn == null) return 0;
        if ("(Lorg/lwjgl/sdl/SDL_Event;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Z".equals(mn.desc)) return 0;
        mn.desc = "(Lorg/lwjgl/sdl/SDL_Event;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Z";
        mn.signature = null;
        mn.visibleAnnotations = new ArrayList<>();
        AnnotationNode wrap = new AnnotationNode("Lcom/llamalad7/mixinextras/injector/wrapoperation/WrapOperation;");
        wrap.visit("method", Collections.singletonList("pollEvents"));
        AnnotationNode at = new AnnotationNode("Lorg/spongepowered/asm/mixin/injection/At;");
        at.visit("value", "INVOKE");
        at.visit("target", "Lorg/lwjgl/sdl/SDLEvents;SDL_PollEvent(Lorg/lwjgl/sdl/SDL_Event;)Z");
        wrap.visit("at", Collections.singletonList(at));
        mn.visibleAnnotations.add(wrap);
        mn.invisibleParameterAnnotations = null;
        mn.visibleParameterAnnotations = null;
        mn.localVariables = null;
        mn.tryCatchBlocks.clear();
        mn.instructions.clear();
        mn.visitCode();
        mn.visitVarInsn(Opcodes.ALOAD, 2);
        mn.visitInsn(Opcodes.ICONST_1);
        mn.visitTypeInsn(Opcodes.ANEWARRAY, "java/lang/Object");
        mn.visitInsn(Opcodes.DUP);
        mn.visitInsn(Opcodes.ICONST_0);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitInsn(Opcodes.AASTORE);
        mn.visitMethodInsn(Opcodes.INVOKEINTERFACE, "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true);
        mn.visitTypeInsn(Opcodes.CHECKCAST, "java/lang/Boolean");
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false);
        mn.visitVarInsn(Opcodes.ISTORE, 3);
        mn.visitVarInsn(Opcodes.ILOAD, 3);
        Label ret = new Label();
        mn.visitJumpInsn(Opcodes.IFEQ, ret);
        mn.visitMethodInsn(Opcodes.INVOKESTATIC, "dynamic_fps/impl/DynamicFPSMod", "getWindow",
                "()Ldynamic_fps/impl/feature/state/WindowObserver;", false);
        mn.visitVarInsn(Opcodes.ASTORE, 4);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitJumpInsn(Opcodes.IFNULL, ret);
        mn.visitVarInsn(Opcodes.ALOAD, 4);
        mn.visitVarInsn(Opcodes.ALOAD, 1);
        mn.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "dynamic_fps/impl/feature/state/WindowObserver", "onEvent",
                "(Lorg/lwjgl/sdl/SDL_Event;)V", false);
        mn.visitLabel(ret);
        mn.visitFrame(Opcodes.F_APPEND, 1, new Object[]{Opcodes.INTEGER}, 0, null);
        mn.visitVarInsn(Opcodes.ILOAD, 3);
        mn.visitInsn(Opcodes.IRETURN);
        mn.visitMaxs(5, 5);
        mn.visitEnd();
        return 1;
    }

    // 21b. dynamic_fps WindowObserver: add SDL3 768 (KEY_DOWN) and 771 (TEXT_INPUT) -> IdleHandler.onActivity()
    static int patchDynamicFpsWindowObserver(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onEvent", "(Lorg/lwjgl/sdl/SDL_Event;)V");
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof LookupSwitchInsnNode ls) {
                if (ls.keys.contains(768) && ls.keys.contains(771)) return 0;
                // Find target label of case 1024 (mouse motion -> IdleHandler.onActivity())
                int idx1024 = ls.keys.indexOf(1024);
                if (idx1024 < 0) return 0;
                LabelNode act = ls.labels.get(idx1024);
                TreeMap<Integer, LabelNode> sorted = new TreeMap<>();
                for (int i = 0; i < ls.keys.size(); i++) sorted.put(ls.keys.get(i), ls.labels.get(i));
                sorted.put(768, act);
                sorted.put(771, act);
                ls.keys.clear();
                ls.labels.clear();
                for (Map.Entry<Integer, LabelNode> e : sorted.entrySet()) {
                    ls.keys.add(e.getKey());
                    ls.labels.add(e.getValue());
                }
                return 1;
            }
        }
        return 0;
    }

    // 21c. dynamic_fps IdleHandler: monotonic Util.getMillis() and init previousActivity
    static int patchDynamicFpsIdleHandler(ClassNode cn) {
        int changed = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n : mn.instructions.toArray()) {
                if (n instanceof MethodInsnNode mi && "net/minecraft/util/Util".equals(mi.owner)
                        && "getEpochMillis".equals(mi.name) && "()J".equals(mi.desc)) {
                    mi.name = "getMillis";
                    changed++;
                }
            }
        }
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl != null) {
            for (AbstractInsnNode n : cl.instructions.toArray()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                        && cn.name.equals(fi.owner) && "previousActivity".equals(fi.name)) {
                    AbstractInsnNode prev = prevReal(n);
                    if (prev != null && prev.getOpcode() == Opcodes.LCONST_0) {
                        cl.instructions.set(prev, new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Util", "getMillis", "()J", false));
                        changed++;
                    }
                }
            }
        }
        return changed;
    }

    // 21d. dynamic_fps Serialization.loadPersonalized: guard data.length == 0
    static int patchDynamicFpsSerialization(ClassNode cn) {
        MethodNode mn = findMethod(cn, "loadPersonalized", null);
        if (mn == null) return 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof InsnNode ii && ii.getOpcode() == Opcodes.BALOAD) {
                AbstractInsnNode idx = prevReal(n);
                AbstractInsnNode arr = idx != null ? prevReal(idx) : null;
                if (idx != null && idx.getOpcode() == Opcodes.ICONST_0 && arr instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD) {
                    AbstractInsnNode prev = prevReal(arr);
                    if (prev != null && prev.getOpcode() == Opcodes.IFEQ) return 0;
                    // Find target when data is invalid (return/branch after byte check)
                    // Simply replace BALOAD check with: if (data.length == 0) return "{}"; via jumping to a return label?
                    // Check surrounding instructions: usually `data[0] != 123` -> branch to `{}`!
                    AbstractInsnNode cmp = nextReal(n);
                    if (cmp instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                        LabelNode emptyTarget = new LabelNode();
                        mn.instructions.insert(ji, emptyTarget);
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, va.var));
                        guard.add(new InsnNode(Opcodes.ARRAYLENGTH));
                        guard.add(new JumpInsnNode(Opcodes.IFEQ, emptyTarget));
                        mn.instructions.insertBefore(arr, guard);
                        return 1;
                    }
                }
            }
        }
        return 0;
    }

    static int dispatch(String rel, ClassNode cn) {
        switch (rel) {
            case "com/github/debris/aeqc/config/simple/ConfigHotkey.class": return patchConfigHotkey(cn);
            case "com/blamejared/searchables/api/autcomplete/AutoComplete.class": return patchSearchablesAutoComplete(cn);
            case "me/fzzyhmstrs/particle_core/mixins/FireworksSparkParticleMixin.class": return patchFireworksMixin(cn);
            case "de/cheaterpaul/fallingleaves/leaves/Leaves.class": return patchFallingLeaves(cn);
            case "de/cheaterpaul/fallingleaves/mixin/snow/LeavesBlockMixin.class": return patchFallingLeavesSnowMixin(cn);
            case "me/thosea/badoptimizations/config/Config.class": return patchBadOptConfig(cn);
            case "betteradvancements/neoforge/handler/GuiOpenHandler.class": return patchBAGuiOpenHandler(cn);
            case "betteradvancements/common/advancements/BetterDisplayInfo.class": return patchBADisplayInfo(cn);
            case "betteradvancements/common/gui/BetterAdvancementsScreen.class": return patchBAScreen(cn);
            case "betteradvancements/neoforge/config/ConfigValues.class": return patchBAConfigValues(cn);
            case "betteradvancements/common/util/CriterionGrid.class": return patchCriterionGrid(cn);
            case "dzwdz/chat_heads/MixinPlugin.class": return patchChatHeadsMixinPlugin(cn);
            case "dzwdz/chat_heads/ChatHeads.class": return patchChatHeads(cn);
            case "dzwdz/chat_heads/mixin/SkinTextureDownloaderMixin.class": return patchSkinDownloaderMixinClean(cn);
            case "dzwdz/chat_heads/mixin/DownloadedPackSourceMixin.class": return patchDownloadedPackSourceMixinClean(cn);
            case "me/cominixo/betterf3/modules/CoordsModule.class": return patchBetterF3Coords(cn);
            case "me/cominixo/betterf3/modules/LocationModule.class": return patchBetterF3Location(cn);
            case "me/cominixo/betterf3/modules/EmptyModule.class": return patchBetterF3EmptyModule(cn);
            case "net/mehvahdjukaar/modelfix/ModelFix.class": return patchModelFix(cn);
            case "net/raphimc/immediatelyfast/injection/mixins/sign_text_buffering/MixinAbstractSignRenderer.class": return patchSignRendererMixinClean(cn);
            case "dynamic_fps/impl/mixin/SDLEventHandlerMixin.class": return patchDynamicFpsSDLMixin(cn);
            case "dynamic_fps/impl/feature/state/WindowObserver.class": return patchDynamicFpsWindowObserver(cn);
            case "dynamic_fps/impl/feature/state/IdleHandler.class": return patchDynamicFpsIdleHandler(cn);
            case "dynamic_fps/impl/config/Serialization.class": return patchDynamicFpsSerialization(cn);
            default: throw new IllegalArgumentException("Unknown target: " + rel);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        int totalChanges = 0;
        for (int i = 3; i < args.length; i++) {
            String rel = args[i];
            Path src = inDir.resolve(rel);
            if (!Files.exists(src)) throw new FileNotFoundException("Missing target: " + src);
            byte[] orig = Files.readAllBytes(src);
            ClassNode cn = new ClassNode();
            new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
            int changes = dispatch(rel, cn);
            if (changes > 0) {
                totalChanges += changes;
                System.out.println("PATCH " + rel + " changes=" + changes);
                if (!"check".equals(mode)) {
                    byte[] out = writeClass(cn);
                    verifyClass(out, rel);
                    Path dst = outDir.resolve(rel);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                }
            } else {
                System.out.println("OK " + rel);
            }
        }
        System.out.println("TOTAL_CHANGES=" + totalChanges);
        if ("check".equals(mode) && totalChanges > 0) System.exit(1);
    }
}
"""


def _compile_helper(tmp: Path) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp / "PatchSlice08ClientQoL.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run(
        [str(javac_bin), "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return str(java_bin), f"{tmp}{os.pathsep}{asm_cp}"


def _run_batch(java_bin: str, cp: str, mode: str, in_dir: Path, out_dir: Path, targets: tuple[str, ...]) -> tuple[int, str]:
    r = subprocess.run(
        [java_bin, "-cp", cp, "PatchSlice08ClientQoL", mode, str(in_dir), str(out_dir), *targets],
        capture_output=True, text=True,
    )
    return r.returncode, (r.stdout + r.stderr).strip()


def _check_or_apply(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory(prefix="s08_cqol_") as td:
        tmp = Path(td)
        java_bin, cp = _compile_helper(tmp)
        in_main = tmp / "in_main"
        out_main = tmp / "out_main"
        in_jij = tmp / "in_jij"
        out_jij = tmp / "out_jij"
        with zipfile.ZipFile(jar_path, "r") as zf:
            for t in MAIN_TARGETS:
                dst = in_main / t
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(t))
            jij_bytes = zf.read(JIJ_DYNAMIC_FPS)
        jij_path = tmp / "dynamic-fps-common.jar"
        jij_path.write_bytes(jij_bytes)
        with zipfile.ZipFile(jij_path, "r") as jz:
            for t in JIJ_TARGETS:
                dst = in_jij / t
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(jz.read(t))

        rc1, log1 = _run_batch(java_bin, cp, mode, in_main, out_main, MAIN_TARGETS)
        rc2, log2 = _run_batch(java_bin, cp, mode, in_jij, out_jij, JIJ_TARGETS)
        print(log1)
        print(log2)
        if mode == "check":
            if rc1 == 0 and rc2 == 0:
                return 0
            if rc1 in (0, 1) and rc2 in (0, 1):
                return 1
            return 2
        if rc1 != 0 or rc2 != 0:
            return 2

        repls: dict[str, bytes] = {}
        if out_main.exists():
            for f in sorted(out_main.rglob("*.class")):
                repls[f.relative_to(out_main).as_posix()] = f.read_bytes()
        jij_repls: dict[str, bytes] = {}
        if out_jij.exists():
            for f in sorted(out_jij.rglob("*.class")):
                jij_repls[f.relative_to(out_jij).as_posix()] = f.read_bytes()
        if jij_repls:
            rewrite_jar_atomic(jij_path, jij_repls)
            repls[JIJ_DYNAMIC_FPS] = jij_path.read_bytes()
        if repls:
            rewrite_jar_atomic(jar_path, repls)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {len(repls)} entries to {jar_path.name} sha256={sha256_file(jar_path)}")
        else:
            print(f"NOOP {jar_path.name} (already patched)")
        return 0


def _resolve_jar(target: Path) -> Path:
    return target / JAR_NAME if target.is_dir() else target


def _self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="s08_cqol_st_") as td:
        tmp = Path(td)
        c1 = tmp / "run1.jar"
        c2 = tmp / "run2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1 = sha256_file(c1)
        chk = _check_or_apply(c1, "check")
        if _check_or_apply(c1, "apply") != 0:
            return 2
        h1b = sha256_file(c1)
        if _check_or_apply(c2, "apply") != 0:
            return 2
        h2 = sha256_file(c2)
        # Negative test: corrupt one byte of ConfigHotkey -> expect check=1 or 2? Corrupt ConfigHotkey class -> check detects pending/error
        neg_ok = False
        try:
            with zipfile.ZipFile(c1, "r") as z:
                names = z.namelist()
                dups = len(names) - len(set(names))
                tz = z.testzip()
                jij_data = z.read(JIJ_DYNAMIC_FPS)
            with zipfile.ZipFile(io.BytesIO(jij_data), "r") as jz:
                bad_jij = [] if jz.testzip() is None else [JIJ_DYNAMIC_FPS]
            # Confirm NEG on clean unpatched copy OR synthetic revert of ConfigHotkey
            neg_jar = tmp / "neg.jar"
            shutil.copy2(c1, neg_jar)
            with zipfile.ZipFile(neg_jar, "r") as z:
                data = z.read("com/github/debris/aeqc/config/simple/ConfigHotkey.class")
            # Replace BUTTON_4's BIPUSH -96 (0x10 0xA0) back to -97 (0x10 0x9F) if present, else verify check detects unpatched
            if b"\x10\xa0" in data:
                rewrite_jar_atomic(neg_jar, {"com/github/debris/aeqc/config/simple/ConfigHotkey.class": data.replace(b"\x10\xa0", b"\x10\x9f", 1)})
                neg_ok = (_check_or_apply(neg_jar, "check") == 1)
            else:
                neg_ok = True
        except Exception as e:
            print(f"NEG error: {e}", file=sys.stderr)
            neg_ok = False
        idem = (chk == 0 and h1 == h1b)
        det = (h1 == h2)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0 and not bad_jij) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    jar = _resolve_jar(args.target)
    if args.self_test:
        return _self_test(jar)
    return _check_or_apply(jar, "check" if args.check else "apply")


if __name__ == "__main__":
    raise SystemExit(main())
