#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset patcher for v1.0.21 Vulkan & entity UV fixes.

Targets (pass one or more JAR paths, or use --all with default staging paths):
1. IronsSpellbooks-Suite-26.4.jar (P0 Vulkan mid-RenderPass crash):
   `io/redspace/ironsspellbooks/render/PocketDimensionEffects.renderSky(RenderPass, ...)`
   calls `TextureManager.getTexture(...)` 4 times directly inside an open RenderPass.
   Renames the original method to `oalgo$origRenderSky` and wraps `renderSky` behind a
   `volatile boolean oalgo$preloaded` gate + `Minecraft.schedule(Runnable)` off-pass preloader
   for `SKY_LOCATION`, `CLOUDS_LOCATION`, `WISP_LOCATION`, and `NOISE` (catching
   `RuntimeException` for automatic recovery after F3+T reloads).

2. lodestone-26.4-1.8.2.jar (P0/P1 Vulkan mid-RenderPass crash):
   `team/lodestar/lodestone/systems/rendering/rendeertype/ShaderUniformHandler.applySamplers(RenderPass)`
   calls `TextureManager.getTexture(Identifier)` directly inside an open RenderPass.
   Routes location-based sampler bindings through an off-pass `Minecraft.schedule(Runnable)`
   preloader tracked by `ConcurrentHashMap.newKeySet()` (`oalgo$preloadedIds` / `oalgo$queuedIds`).

3. Abnormals-Suite-26.4.jar (P1 legacy 64x32 entity UVs on MC 26.4 models):
   - `com/teamabnormals/atmospheric/core/mixin/client/CamelRendererMixin`: adds `camel.isBaby()`
     early-return guard so baby camels use MC 26.4's 64x64 baby texture instead of 128x128 adult skins.
   - `com/teamabnormals/blueprint/core/mixin/client/RabbitRendererMixin`: disables legacy 64x32
     custom rabbit texture overrides on MC 26.4's 64x64/32x32 RabbitModel.
   - `com/teamabnormals/environmental/client/renderer/entity/layers/MuddyPigMudLayer`: disables
     legacy 64x32 `muddy_pig`/`dried_muddy_pig` overlays on MC 26.4's 64x64/32x32 PigModel.

4. crimson_curse-26.4.jar (P2 ETF .properties WARN):
   Appends `skins.1=1` to `assets/minecraft/textures/entity/{wither_skeleton,zombie}/*.properties`
   while preserving `entityRenderLayerOverride=translucent`.

Uses ClassWriter.COMPUTE_MAXS + explicit FrameNodes only.
Strict precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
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

IRONS_CLASS = "io/redspace/ironsspellbooks/render/PocketDimensionEffects.class"
LODESTONE_CLASS = "team/lodestar/lodestone/systems/rendering/rendeertype/ShaderUniformHandler.class"
ABNORMALS_CLASSES = (
    "com/teamabnormals/atmospheric/core/mixin/client/CamelRendererMixin.class",
    "com/teamabnormals/blueprint/core/mixin/client/RabbitRendererMixin.class",
    "com/teamabnormals/environmental/client/renderer/entity/layers/MuddyPigMudLayer.class",
)
CRIMSON_PROPS = (
    "assets/minecraft/textures/entity/wither_skeleton/wither_skeleton.properties",
    "assets/minecraft/textures/entity/zombie/zombie.properties",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21VulkanAssetsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MC_OWNER = "net/minecraft/client/Minecraft";
    static final String TM_OWNER = "net/minecraft/client/renderer/texture/TextureManager";
    static final String TH_OWNER = "net/minecraft/client/renderer/texture/TextureHandle";
    static final String ID_OWNER = "net/minecraft/resources/Identifier";
    static final String RP_OWNER = "com/mojang/renderpearl/api/commands/RenderPass";
    static final String GTV_OWNER = "com/mojang/renderpearl/api/textures/GpuTextureView";
    static final String GS_OWNER = "com/mojang/renderpearl/api/textures/GpuSampler";
    static final String CHM_OWNER = "java/util/concurrent/ConcurrentHashMap";
    static final String SET_OWNER = "java/util/Set";

    static final String IRONS_REL = "io/redspace/ironsspellbooks/render/PocketDimensionEffects.class";
    static final String IRONS_OWNER = "io/redspace/ironsspellbooks/render/PocketDimensionEffects";
    static final String IRONS_RENDERSKY_DESC =
            "(L" + RP_OWNER + ";Lnet/minecraft/client/renderer/state/level/LevelRenderState;"
            + "Lnet/minecraft/client/renderer/state/level/SkyRenderState;Lorg/joml/Matrix4fc;)Z";

    static final String LODE_REL = "team/lodestar/lodestone/systems/rendering/rendeertype/ShaderUniformHandler.class";
    static final String LODE_OWNER = "team/lodestar/lodestone/systems/rendering/rendeertype/ShaderUniformHandler";
    static final String LODE_APPLY_DESC = "(L" + RP_OWNER + ";)V";
    static final String LODE_HELPER_DESC = "(L" + RP_OWNER + ";L" + TM_OWNER + ";Ljava/lang/String;L" + ID_OWNER + ";)V";

    static final String CAMEL_REL = "com/teamabnormals/atmospheric/core/mixin/client/CamelRendererMixin.class";
    static final String CAMEL_DESC =
            "(Lnet/minecraft/world/entity/animal/camel/Camel;"
            + "Lnet/minecraft/client/renderer/entity/state/CamelRenderState;F"
            + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";
    static final String RABBIT_REL = "com/teamabnormals/blueprint/core/mixin/client/RabbitRendererMixin.class";
    static final String RABBIT_DESC =
            "(Lnet/minecraft/client/renderer/entity/state/RabbitRenderState;"
            + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
    static final String MUDDY_REL = "com/teamabnormals/environmental/client/renderer/entity/layers/MuddyPigMudLayer.class";
    static final String MUDDY_DESC =
            "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;I"
            + "Lnet/minecraft/client/renderer/entity/state/PigRenderState;FF)V";

    static final Handle LMF = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;"
                    + "Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false);

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V21VulkanAssetsPatcher <irons|lodestone|abnormals> <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String kind = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending;
        switch (kind) {
            case "irons":
                pending = patchIrons(inDir, outDir, checkOnly);
                break;
            case "lodestone":
                pending = patchLodestone(inDir, outDir, checkOnly);
                break;
            case "abnormals":
                pending = patchAbnormals(inDir, outDir, checkOnly);
                break;
            default:
                System.err.println("PRECOND_FAIL: unknown kind " + kind);
                System.exit(RC_PRECOND_FAIL);
                return;
        }

        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path dir, String rel) throws Exception {
        Path p = dir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    private static void writeClass(Path outDir, String rel, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == opcode
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && mi.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static int patchIrons(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, IRONS_REL);
        if (!IRONS_OWNER.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected owner " + cn.name);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode renderSky = findMethod(cn, "renderSky", IRONS_RENDERSKY_DESC);
        if (renderSky == null
                || !hasField(cn, "SKY_LOCATION")
                || !hasField(cn, "CLOUDS_LOCATION")
                || !hasField(cn, "WISP_LOCATION")
                || !hasField(cn, "NOISE")) {
            System.err.println("PRECOND_FAIL: PocketDimensionEffects missing expected members");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasOrig = findMethod(cn, "oalgo$origRenderSky", IRONS_RENDERSKY_DESC) != null;
        boolean hasPreloaded = hasField(cn, "oalgo$preloaded");
        boolean hasQueued = hasField(cn, "oalgo$preloadQueued");
        boolean hasSched = findMethod(cn, "oalgo$schedulePreload", "()V") != null;
        boolean hasRun = findMethod(cn, "oalgo$preloadAllTextures", "()V") != null;

        if (hasOrig && hasPreloaded && hasQueued && hasSched && hasRun) {
            return 0;
        }
        if (hasOrig || hasPreloaded || hasQueued || hasSched || hasRun) {
            System.err.println("PRECOND_FAIL: PocketDimensionEffects partially patched");
            System.exit(RC_PRECOND_FAIL);
        }
        if (!hasMethodCall(renderSky, Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", "(L" + ID_OWNER + ";)L" + TH_OWNER + ";")) {
            System.err.println("PRECOND_FAIL: PocketDimensionEffects.renderSky does not call TextureManager.getTexture");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) return 1;

        // Rename original renderSky untouched (preserves all 686B bytecode & StackMapTable)
        renderSky.name = "oalgo$origRenderSky";
        renderSky.access = (renderSky.access & ~(Opcodes.ACC_PUBLIC | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PRIVATE;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "oalgo$preloadQueued", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "oalgo$preloaded", "Z", null, null));

        // private static void oalgo$preloadAllTextures()
        MethodNode runM = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$preloadAllTextures", "()V", null, null);
        InsnList pi = runM.instructions;
        LabelNode pTryStart = new LabelNode();
        LabelNode pTryEnd = new LabelNode();
        LabelNode pCatch = new LabelNode();
        LabelNode pDone = new LabelNode();
        runM.tryCatchBlocks.add(new TryCatchBlockNode(pTryStart, pTryEnd, pCatch, "java/lang/Throwable"));
        pi.add(new InsnNode(Opcodes.ICONST_0));
        pi.add(new FieldInsnNode(Opcodes.PUTSTATIC, IRONS_OWNER, "oalgo$preloadQueued", "Z"));
        pi.add(pTryStart);
        pi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "getTextureManager", "()L" + TM_OWNER + ";", false));
        pi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        String[] idFields = {"SKY_LOCATION", "CLOUDS_LOCATION", "WISP_LOCATION", "NOISE"};
        for (String f : idFields) {
            pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pi.add(new FieldInsnNode(Opcodes.GETSTATIC, IRONS_OWNER, f, "L" + ID_OWNER + ";"));
            pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", "(L" + ID_OWNER + ";)L" + TH_OWNER + ";", false));
            pi.add(new InsnNode(Opcodes.POP));
        }
        pi.add(new InsnNode(Opcodes.ICONST_1));
        pi.add(new FieldInsnNode(Opcodes.PUTSTATIC, IRONS_OWNER, "oalgo$preloaded", "Z"));
        pi.add(pTryEnd);
        pi.add(new JumpInsnNode(Opcodes.GOTO, pDone));
        pi.add(pCatch);
        pi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new InsnNode(Opcodes.ICONST_0));
        pi.add(new FieldInsnNode(Opcodes.PUTSTATIC, IRONS_OWNER, "oalgo$preloaded", "Z"));
        pi.add(pDone);
        pi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        pi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(runM);

        // private static void oalgo$schedulePreload()
        MethodNode schedM = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$schedulePreload", "()V", null, null);
        InsnList si = schedM.instructions;
        LabelNode schedEnd = new LabelNode();
        Handle targetRun = new Handle(Opcodes.H_INVOKESTATIC, IRONS_OWNER, "oalgo$preloadAllTextures", "()V", false);
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, IRONS_OWNER, "oalgo$preloadQueued", "Z"));
        si.add(new JumpInsnNode(Opcodes.IFNE, schedEnd));
        si.add(new InsnNode(Opcodes.ICONST_1));
        si.add(new FieldInsnNode(Opcodes.PUTSTATIC, IRONS_OWNER, "oalgo$preloadQueued", "Z"));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        si.add(new InvokeDynamicInsnNode("run", "()Ljava/lang/Runnable;", LMF,
                Type.getMethodType("()V"), targetRun, Type.getMethodType("()V")));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "schedule", "(Ljava/lang/Runnable;)V", false));
        si.add(schedEnd);
        si.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        si.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(schedM);

        // public boolean renderSky(RenderPass, LevelRenderState, SkyRenderState, Matrix4fc)
        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC, "renderSky", IRONS_RENDERSKY_DESC, null, null);
        InsnList wi = wrap.instructions;
        LabelNode loadedLbl = new LabelNode();
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchLbl = new LabelNode();
        wrap.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchLbl, "java/lang/RuntimeException"));
        wi.add(new FieldInsnNode(Opcodes.GETSTATIC, IRONS_OWNER, "oalgo$preloaded", "Z"));
        wi.add(new JumpInsnNode(Opcodes.IFNE, loadedLbl));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IRONS_OWNER, "oalgo$schedulePreload", "()V", false));
        wi.add(new InsnNode(Opcodes.ICONST_0));
        wi.add(new InsnNode(Opcodes.IRETURN));
        wi.add(loadedLbl);
        wi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        wi.add(tryStart);
        wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        wi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        wi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IRONS_OWNER, "oalgo$origRenderSky", IRONS_RENDERSKY_DESC, false));
        wi.add(tryEnd);
        wi.add(new InsnNode(Opcodes.IRETURN));
        wi.add(catchLbl);
        wi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/RuntimeException"}));
        wi.add(new InsnNode(Opcodes.POP));
        wi.add(new InsnNode(Opcodes.ICONST_0));
        wi.add(new FieldInsnNode(Opcodes.PUTSTATIC, IRONS_OWNER, "oalgo$preloaded", "Z"));
        wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IRONS_OWNER, "oalgo$schedulePreload", "()V", false));
        wi.add(new InsnNode(Opcodes.ICONST_0));
        wi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(wrap);

        writeClass(outDir, IRONS_REL, cn);
        return 1;
    }

    private static int patchLodestone(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, LODE_REL);
        if (!LODE_OWNER.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected owner " + cn.name);
            System.exit(RC_PRECOND_FAIL);
        }
        MethodNode applyM = findMethod(cn, "applySamplers", LODE_APPLY_DESC);
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (applyM == null || clinit == null) {
            System.err.println("PRECOND_FAIL: ShaderUniformHandler missing applySamplers or <clinit>");
            System.exit(RC_PRECOND_FAIL);
        }

        boolean hasPreSet = hasField(cn, "oalgo$preloadedIds");
        boolean hasQSet = hasField(cn, "oalgo$queuedIds");
        boolean hasHelper = findMethod(cn, "oalgo$applyLocationSampler", LODE_HELPER_DESC) != null;
        boolean callsHelper = hasMethodCall(applyM, Opcodes.INVOKESTATIC, LODE_OWNER, "oalgo$applyLocationSampler", LODE_HELPER_DESC);
        if (hasPreSet && hasQSet && hasHelper && callsHelper) {
            return 0;
        }
        if (hasPreSet || hasQSet || hasHelper || callsHelper) {
            System.err.println("PRECOND_FAIL: ShaderUniformHandler partially patched");
            System.exit(RC_PRECOND_FAIL);
        }

        // Locate exact sequence in applySamplers:
        // aload_3; aload 5; getValue(); checkcast Identifier; getTexture(Id); astore 6;
        // aload_1; aload 5; getKey(); checkcast String; aload 6; textureView(); aload 6; sampler(); setUniform(...)
        MethodInsnNode getTexNode = null;
        for (AbstractInsnNode insn = applyM.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && mi.owner.equals(TM_OWNER)
                    && mi.name.equals("getTexture")
                    && mi.desc.equals("(L" + ID_OWNER + ";)L" + TH_OWNER + ";")) {
                getTexNode = mi;
                break;
            }
        }
        if (getTexNode == null) {
            System.err.println("PRECOND_FAIL: applySamplers has no TextureManager.getTexture call");
            System.exit(RC_PRECOND_FAIL);
        }

        // Find start (aload_3) before getTexNode and end (setUniform) after getTexNode
        AbstractInsnNode seqStart = getTexNode;
        int back = 0;
        while (seqStart != null && back < 6) {
            if (seqStart instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
                break;
            }
            seqStart = seqStart.getPrevious();
            back++;
        }
        AbstractInsnNode seqEnd = getTexNode;
        int fwd = 0;
        while (seqEnd != null && fwd < 16) {
            if (seqEnd instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && mi.owner.equals(RP_OWNER)
                    && mi.name.equals("setUniform")
                    && mi.desc.equals("(Ljava/lang/String;L" + GTV_OWNER + ";L" + GS_OWNER + ";)V")) {
                break;
            }
            seqEnd = seqEnd.getNext();
            fwd++;
        }
        if (!(seqStart instanceof VarInsnNode) || !(seqEnd instanceof MethodInsnNode)) {
            System.err.println("PRECOND_FAIL: could not match applySamplers sampler-bind sequence");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) return 1;

        // Add static ConcurrentHashMap.newKeySet() fields initialized at <clinit> HEAD
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "oalgo$preloadedIds", "L" + SET_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "oalgo$queuedIds", "L" + SET_OWNER + ";", null, null));
        InsnList ci = new InsnList();
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHM_OWNER, "newKeySet", "()L" + CHM_OWNER + "$KeySetView;", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, LODE_OWNER, "oalgo$preloadedIds", "L" + SET_OWNER + ";"));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CHM_OWNER, "newKeySet", "()L" + CHM_OWNER + "$KeySetView;", false));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, LODE_OWNER, "oalgo$queuedIds", "L" + SET_OWNER + ";"));
        clinit.instructions.insert(ci);

        // private static void oalgo$preloadId(Identifier id)
        MethodNode preloadM = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$preloadId", "(L" + ID_OWNER + ";)V", null, null);
        InsnList pi = preloadM.instructions;
        LabelNode pTryStart = new LabelNode();
        LabelNode pTryEnd = new LabelNode();
        LabelNode pCatch = new LabelNode();
        LabelNode pDone = new LabelNode();
        preloadM.tryCatchBlocks.add(new TryCatchBlockNode(pTryStart, pTryEnd, pCatch, "java/lang/Throwable"));
        pi.add(pTryStart);
        pi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "getTextureManager", "()L" + TM_OWNER + ";", false));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", "(L" + ID_OWNER + ";)L" + TH_OWNER + ";", false));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, LODE_OWNER, "oalgo$preloadedIds", "L" + SET_OWNER + ";"));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET_OWNER, "add", "(Ljava/lang/Object;)Z", true));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(pTryEnd);
        pi.add(new JumpInsnNode(Opcodes.GOTO, pDone));
        pi.add(pCatch);
        pi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/Throwable"}));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, LODE_OWNER, "oalgo$preloadedIds", "L" + SET_OWNER + ";"));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET_OWNER, "remove", "(Ljava/lang/Object;)Z", true));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(pDone);
        pi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        pi.add(new FieldInsnNode(Opcodes.GETSTATIC, LODE_OWNER, "oalgo$queuedIds", "L" + SET_OWNER + ";"));
        pi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET_OWNER, "remove", "(Ljava/lang/Object;)Z", true));
        pi.add(new InsnNode(Opcodes.POP));
        pi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(preloadM);

        // private static void oalgo$scheduleId(Identifier id)
        MethodNode schedM = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$scheduleId", "(L" + ID_OWNER + ";)V", null, null);
        InsnList si = schedM.instructions;
        LabelNode sEnd = new LabelNode();
        Handle targetPreload = new Handle(Opcodes.H_INVOKESTATIC, LODE_OWNER, "oalgo$preloadId", "(L" + ID_OWNER + ";)V", false);
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new JumpInsnNode(Opcodes.IFNULL, sEnd));
        si.add(new FieldInsnNode(Opcodes.GETSTATIC, LODE_OWNER, "oalgo$queuedIds", "L" + SET_OWNER + ";"));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET_OWNER, "add", "(Ljava/lang/Object;)Z", true));
        si.add(new JumpInsnNode(Opcodes.IFEQ, sEnd));
        si.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        si.add(new VarInsnNode(Opcodes.ALOAD, 0));
        si.add(new InvokeDynamicInsnNode("run", "(L" + ID_OWNER + ";)Ljava/lang/Runnable;", LMF,
                Type.getMethodType("()V"), targetPreload, Type.getMethodType("()V")));
        si.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC_OWNER, "schedule", "(Ljava/lang/Runnable;)V", false));
        si.add(sEnd);
        si.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        si.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(schedM);

        // private static void oalgo$applyLocationSampler(RenderPass pass, TextureManager tm, String key, Identifier id)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$applyLocationSampler", LODE_HELPER_DESC, null, null);
        InsnList hi = helper.instructions;
        LabelNode hDone = new LabelNode();
        LabelNode hLoaded = new LabelNode();
        LabelNode hTryStart = new LabelNode();
        LabelNode hTryEnd = new LabelNode();
        LabelNode hCatch = new LabelNode();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(hTryStart, hTryEnd, hCatch, "java/lang/RuntimeException"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, hDone));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, LODE_OWNER, "oalgo$preloadedIds", "L" + SET_OWNER + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET_OWNER, "contains", "(Ljava/lang/Object;)Z", true));
        hi.add(new JumpInsnNode(Opcodes.IFNE, hLoaded));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LODE_OWNER, "oalgo$scheduleId", "(L" + ID_OWNER + ";)V", false));
        hi.add(new InsnNode(Opcodes.RETURN));
        hi.add(hLoaded);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(hTryStart);
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TM_OWNER, "getTexture", "(L" + ID_OWNER + ";)L" + TH_OWNER + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, hTryEnd));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, TH_OWNER, "textureView", "()L" + GTV_OWNER + ";", true));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, TH_OWNER, "sampler", "()L" + GS_OWNER + ";", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RP_OWNER, "setUniform",
                "(Ljava/lang/String;L" + GTV_OWNER + ";L" + GS_OWNER + ";)V", true));
        hi.add(hTryEnd);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new JumpInsnNode(Opcodes.GOTO, hDone));
        hi.add(hCatch);
        hi.add(new FrameNode(Opcodes.F_SAME1, 0, null, 1, new Object[]{"java/lang/RuntimeException"}));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, LODE_OWNER, "oalgo$preloadedIds", "L" + SET_OWNER + ";"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SET_OWNER, "remove", "(Ljava/lang/Object;)Z", true));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LODE_OWNER, "oalgo$scheduleId", "(L" + ID_OWNER + ";)V", false));
        hi.add(hDone);
        hi.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        hi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        // Replace seqStart..seqEnd in applySamplers with branch-free call to oalgo$applyLocationSampler
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 3));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        repl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 5));
        repl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        repl.add(new TypeInsnNode(Opcodes.CHECKCAST, ID_OWNER));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LODE_OWNER, "oalgo$applyLocationSampler", LODE_HELPER_DESC, false));
        applyM.instructions.insertBefore(seqStart, repl);

        AbstractInsnNode cur = seqStart;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            applyM.instructions.remove(cur);
            if (cur == seqEnd) break;
            cur = next;
        }

        writeClass(outDir, LODE_REL, cn);
        return 1;
    }

    private static int patchAbnormals(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;

        // 1. CamelRendererMixin: add camel.isBaby() early return in extractRenderState
        ClassNode camelCn = readClass(inDir, CAMEL_REL);
        MethodNode camelM = findMethod(camelCn, "extractRenderState", CAMEL_DESC);
        if (camelM == null) {
            System.err.println("PRECOND_FAIL: CamelRendererMixin.extractRenderState missing");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean camelDone = hasMethodCall(camelM, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/camel/Camel", "isBaby", "()Z");
        if (!camelDone) {
            pending++;
            if (!checkOnly) {
                InsnList pre = new InsnList();
                LabelNode cont = new LabelNode();
                pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
                pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/camel/Camel", "isBaby", "()Z", false));
                pre.add(new JumpInsnNode(Opcodes.IFEQ, cont));
                pre.add(new InsnNode(Opcodes.RETURN));
                pre.add(cont);
                pre.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                camelM.instructions.insert(pre);
                writeClass(outDir, CAMEL_REL, camelCn);
            }
        }

        // 2. RabbitRendererMixin: guard getTextureLocation against legacy 64x32 custom rabbit PNGs
        ClassNode rabbitCn = readClass(inDir, RABBIT_REL);
        MethodNode rabbitM = findMethod(rabbitCn, "getTextureLocation", RABBIT_DESC);
        if (rabbitM == null) {
            System.err.println("PRECOND_FAIL: RabbitRendererMixin.getTextureLocation missing");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean rabbitDone = hasField(rabbitCn, "oalgo$v21LegacyUvGuard");
        if (!rabbitDone) {
            if (!hasMethodCall(rabbitM, Opcodes.INVOKEVIRTUAL,
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable",
                    "setReturnValue", "(Ljava/lang/Object;)V")) {
                System.err.println("PRECOND_FAIL: RabbitRendererMixin.getTextureLocation unexpected body");
                System.exit(RC_PRECOND_FAIL);
            }
            pending++;
            if (!checkOnly) {
                rabbitCn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                        "oalgo$v21LegacyUvGuard", "Z", null, Integer.valueOf(1)));
                rabbitM.instructions.clear();
                if (rabbitM.tryCatchBlocks != null) rabbitM.tryCatchBlocks.clear();
                if (rabbitM.localVariables != null) rabbitM.localVariables.clear();
                rabbitM.instructions.add(new InsnNode(Opcodes.RETURN));
                writeClass(outDir, RABBIT_REL, rabbitCn);
            }
        }

        // 3. MuddyPigMudLayer: guard submit against legacy 64x32 muddy_pig/dried_muddy_pig PNGs
        ClassNode muddyCn = readClass(inDir, MUDDY_REL);
        MethodNode muddyM = findMethod(muddyCn, "submit", MUDDY_DESC);
        if (muddyM == null) {
            System.err.println("PRECOND_FAIL: MuddyPigMudLayer.submit missing");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean muddyDone = hasField(muddyCn, "oalgo$v21LegacyUvGuard");
        if (!muddyDone) {
            if (!hasMethodCall(muddyM, Opcodes.INVOKEINTERFACE,
                    "net/minecraft/client/renderer/SubmitNodeCollector",
                    "submitModel",
                    "(Lnet/minecraft/client/model/Model;Ljava/lang/Object;Lcom/mojang/blaze3d/vertex/PoseStack;"
                            + "Lnet/minecraft/client/renderer/rendertype/RenderType;IIILnet/minecraft/client/renderer/texture/UvMapping;I)V")) {
                System.err.println("PRECOND_FAIL: MuddyPigMudLayer.submit unexpected body");
                System.exit(RC_PRECOND_FAIL);
            }
            pending++;
            if (!checkOnly) {
                muddyCn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                        "oalgo$v21LegacyUvGuard", "Z", null, Integer.valueOf(1)));
                muddyM.instructions.clear();
                if (muddyM.tryCatchBlocks != null) muddyM.tryCatchBlocks.clear();
                if (muddyM.localVariables != null) muddyM.localVariables.clear();
                muddyM.instructions.add(new InsnNode(Opcodes.RETURN));
                writeClass(outDir, MUDDY_REL, muddyCn);
            }
        }

        return pending;
    }
}
'''


def find_java_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not find {name} via JAVA_HOME or PATH")


def find_asm_classpath(explicit_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if explicit_dir:
        candidates.append(pathlib.Path(explicit_dir))
    env_dir = os.environ.get("ASM_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    if os.name == "nt":
        candidates.append(pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm")
        candidates.append(pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    else:
        candidates.append(pathlib.Path("/usr/share/java"))

    for base in candidates:
        if not base.exists():
            continue
        asm_jar = None
        tree_jar = None
        for p in sorted(base.rglob("*.jar")):
            n = p.name.lower()
            if (
                n.startswith("asm-9")
                and "tree" not in n
                and "util" not in n
                and "commons" not in n
                and "analysis" not in n
                and "sources" not in n
                and "javadoc" not in n
            ):
                asm_jar = p
            elif n.startswith("asm-tree-9") and "sources" not in n and "javadoc" not in n:
                tree_jar = p
        if asm_jar and tree_jar:
            return os.pathsep.join([str(asm_jar), str(tree_jar)])
    raise FileNotFoundError("Could not locate OW2 ASM 9.x (asm-9*.jar and asm-tree-9*.jar); pass --asm-dir")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def detect_kind(jar_path: pathlib.Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
    if IRONS_CLASS in names:
        return "irons"
    if LODESTONE_CLASS in names:
        return "lodestone"
    if all(c in names for c in ABNORMALS_CLASSES):
        return "abnormals"
    if all(p in names for p in CRIMSON_PROPS):
        return "crimson"
    return "unknown"


def patch_crimson(src_jar: pathlib.Path, out_jar: pathlib.Path, check_only: bool) -> int:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(src_jar, "r") as zf:
        names = set(zf.namelist())
        for rel in CRIMSON_PROPS:
            if rel not in names:
                sys.stderr.write(f"PRECOND_FAIL: missing {rel}\n")
                return 2
            raw = zf.read(rel).decode("utf-8", "replace")
            if "entityRenderLayerOverride=translucent" not in raw:
                sys.stderr.write(f"PRECOND_FAIL: unexpected content in {rel}\n")
                return 2
            lines = [l.strip() for l in raw.splitlines() if l.strip()]
            if any(l.startswith("skins.1=") for l in lines):
                continue
            new_text = "\n".join(lines + ["skins.1=1"]) + "\n"
            replacements[rel] = new_text.encode("utf-8")

    print(f"PROPS_PENDING={len(replacements)}")
    if check_only:
        return 1 if replacements else 0
    if replacements:
        rewrite_jar_deterministic(src_jar, out_jar, replacements)
        print(f"PATCHED {len(replacements)} props -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
    else:
        if out_jar != src_jar:
            shutil.copy2(src_jar, out_jar)
        print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
    return 0


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21VulkanAssetsPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Patch IronsSpellbooks, lodestone, Abnormals-Suite, and crimson_curse for v1.0.21 Vulkan & entity UV fixes."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to target JAR")
    ap.add_argument(
        "--check",
        action="store_true",
        help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)",
    )
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    kind = detect_kind(src_jar)
    if kind == "unknown":
        sys.stderr.write(f"PRECOND_FAIL: unrecognized JAR {src_jar.name}\n")
        return 2
    if kind == "crimson":
        return patch_crimson(src_jar, out_jar, args.check)

    target_classes = {
        "irons": (IRONS_CLASS,),
        "lodestone": (LODESTONE_CLASS,),
        "abnormals": ABNORMALS_CLASSES,
    }[kind]

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_vulkan_assets_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            present = set(zf.namelist())
            for rel in target_classes:
                if rel in present:
                    dest = in_dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(zf.read(rel))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21VulkanAssetsPatcher", kind, mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode

        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(f"PATCHED {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
