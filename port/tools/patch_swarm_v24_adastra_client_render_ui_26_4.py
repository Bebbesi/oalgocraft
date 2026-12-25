#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AdAstra-Suite-26.4.jar (v5) client/render/UI/SDL3.

Fixes verified by adastra-deep Slices 1, 2, 3, 6, 7 on MC 26.4:
1.  Pass37ClientCompat:
    - drawString (all 4 overloads): return x + font.width(...) (fixes RadioList overlap at x=2).
    - blitAtlasSprite: pack (a,r,g,b) -> ARGB int and call 7-arg GuiGraphicsExtractor.blitSprite.
    - hasShiftDown(): delegate to Minecraft.getInstance().hasShiftDown().
    - isHoveredOrFocused(AbstractWidget): check isHovered() || isFocused().
    - getScreen(Minecraft): return mc.gui.screen() (unblocks ConfigurationScreen & RadioScreen).
    - getTextureAtlas(Minecraft, Identifier): return mc.getAtlasManager().getAtlasOrThrow(id)::getSprite.
    - getDayTime(ClientLevel): return level.getGameTime() (unblocks Radio clock).
    - recordRenderCall(Object): execute Runnable via Minecraft.getInstance().execute(r).
2.  (Reconciled with Katseisu PRs #633/#640: Pass38ClientCompat, Pass38ClientCompat$2/$2$1,
    and SafeParticleProvider are intentionally left UNPATCHED so AdAstraEntityRenderersMixin,
    AdAstraBlockRenderersMixin, and AdAstraParticlesMixin apply cleanly.)
3.  Remove illegal final Model.renderToBuffer overrides (FATAL VerifyError in MC 26.4):
    RocketModel, LanderModel, RoverModel, SpaceSuitModel.
4.  SpaceSuitModel.<init>: fix swapped left_boot / right_boot child names.
5.  AdAstraClient:
    - <clinit>: fix SDL3 keycodes 86 -> 25 (KEY_V), 82 -> 21 (KEY_R).
    - init() & registerArmor(): remove early registerArmor() call and turn registerArmor()
      into a no-op (prevents unbound DeferredHolder NPE on ad_astra:space_helmet during mod
      construction; superseded by Katseisu PR #634 AdAstraSuits + SpaceSuitLayer).
    (onRegisterParticles left untouched for Katseisu #640 AdAstraParticlesMixin.)
6.  AdAstraClientNeoForge.init(IEventBus):
    - Call AdAstraClient.init() (triggers ModClientFluids.<clinit> so all 5 fluids render!).
    (RenderHudEvent$Post OverlayScreen listener omitted — Katseisu #640 AdAstraHud handles HUD.)
7.  ClientCompat$IClientFluidTypeExtensions.of(Fluid) + OalgoFluidExt:
    return exact upstream ModFluids ARGB tints & minecraft:block/water_still.
8.  PlanetsScreen.lambda$static$12 & lambda$static$13: null-guard buffer == null before drawCircles.
9.  FlagUrlScreen.lambda$init$1: 0x00FF00 -> 0xFF00FF00, 0xFF0000 -> 0xFFFF0000 (invisible text).
10. ConfigurationButton: bridge onPress(InputWithModifiers)V -> onPress()V.
11. ConfigurationWidget & FluidBarWidget:
    - bridge onClick(MouseButtonEvent, Z)V -> onClick(DD)V.
    - bridge isValidClickButton(MouseButtonInfo)Z using info.isRightMouse() (SDL3 3=Right).
12. MachineScreen: bridge hasClickedOutside(DD)Z respecting optionsBarWidget.
13. ImageSlot.getSlotTexture(): return this.icon instead of null.
14. SoundManagerMixin.lambda$adastra$play$0: preserve pitch 1.0f for MUSIC/RECORDS.
15. JEI EnergyBarDrawable & FluidBarDrawable.draw: guard perTick <= 0 against / by zero.
16. SpaceSuitItem: null-guard fluidContainer in getOxygenAmount/getBarWidth + bridge MC 26.4
    inventoryTick(ItemStack, ServerLevel, Entity, EquipmentSlot)V.
17. JetSuitItem: bridge MC 26.4 inventoryTick(ItemStack, ServerLevel, Entity, EquipmentSlot)V.
18. ClientCompat$ClosingScissorBox + ClientCompat$RenderUtils + 4 scissor callers
    (EnergyBarWidget, FluidBarWidget, GuiUtils, PlanetsScreen): replace no-op
    createScissorBox with real GuiGraphicsExtractor.enableScissor/disableScissor
    (fixes EnergyBar/FluidBar rendering 100% full at 0L and PlanetsScreen clipping).
19. ClientCompat$SelectionList: implement Renderable, GuiEventListener, and
    NarratableEntry with MC 26.4 method signatures (fixes RadioScreen.init()
    ClassCastException when Screen.addRenderableWidget receives RadioList).

Uses OW2 ASM 9.x with ClassReader.EXPAND_FRAMES, explicit F_NEW StackMapTable frames,
ClassWriter.COMPUTE_MAXS (no COMPUTE_FRAMES), CheckClassAdapter, and BasicVerifier.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\AdAstra-Suite-26.4.jar")
ASM_LIBS = [
    Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries\org\ow2\asm"),
    Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib"),
]


def _find_asm_cp() -> str:
    pat = re.compile(r"^(asm|asm-tree|asm-analysis|asm-util|asm-commons)-\d[\d.]*\.jar$")
    found = {}
    for root in list(ASM_LIBS) + [Path.home() / ".gradle" / "caches"]:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            m = pat.match(p.name)
            if m and m.group(1) not in found:
                found[m.group(1)] = str(p)
        if all(k in found for k in ("asm", "asm-tree", "asm-analysis", "asm-util")):
            break
    req = ("asm", "asm-tree", "asm-analysis", "asm-util")
    missing = [k for k in req if k not in found]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM jars: {missing}")
    return os.pathsep.join(found[k] for k in sorted(found))


JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAdAstraClient {
    static final Set<String> MODIFIED = new LinkedHashSet<>();

    static final String MC = "net/minecraft/client/Minecraft";
    static final String GUI = "net/minecraft/client/gui/Gui";
    static final String SCREEN = "net/minecraft/client/gui/screens/Screen";
    static final String FONT = "net/minecraft/client/gui/Font";
    static final String COMP = "net/minecraft/network/chat/Component";
    static final String FCS = "net/minecraft/util/FormattedCharSequence";
    static final String GGE = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String GUI_PIPE = "net/minecraft/client/gui/GuiPipeline";
    static final String SPRITE = "net/minecraft/client/renderer/texture/TextureAtlasSprite";
    static final String ATLAS = "net/minecraft/client/renderer/texture/TextureAtlas";
    static final String ATLAS_MGR = "net/minecraft/client/resources/model/sprite/AtlasManager";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String WIDGET = "net/minecraft/client/gui/components/AbstractWidget";
    static final String CLIENT_LEVEL = "net/minecraft/client/multiplayer/ClientLevel";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String EQ_SLOT = "net/minecraft/world/entity/EquipmentSlot";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String SPRITE_SET = "net/minecraft/client/particle/SpriteSet";
    static final String PARTICLE_TYPE = "net/minecraft/core/particles/ParticleType";
    static final String PARTICLE_PROV = "net/minecraft/client/particle/ParticleProvider";
    static final String PARTICLE_RES = "net/minecraft/client/particle/ParticleResources";
    static final String SPRITE_REG = "net/minecraft/client/particle/ParticleResources$SpriteParticleRegistration";
    static final String AD_SPRITE_REG = "earth/terrarium/adastra/client/ClientPlatformUtils$SpriteParticleRegistration";
    static final String ERP = "net/minecraft/client/renderer/entity/EntityRendererProvider";
    static final String ER_CTX = "net/minecraft/client/renderer/entity/EntityRendererProvider$Context";
    static final String ER = "net/minecraft/client/renderer/entity/EntityRenderer";
    static final String P38 = "earth/terrarium/adastra/client/compat264/Pass38ClientCompat";
    static final String P38_2 = P38 + "$2";
    static final String P38_2_1 = P38 + "$2$1";
    static final String FLUID_EXT_IF = "earth/terrarium/adastra/compat264/ClientCompat$IClientFluidTypeExtensions";
    static final String OALGO_FLUID_EXT = "earth/terrarium/adastra/compat264/OalgoFluidExt";
    static final String OALGO_CLIENT_HELP = "earth/terrarium/adastra/client/compat264/OalgoAdAstraClientHelper";
    static final String INPUT_MOD = "net/minecraft/client/input/InputWithModifiers";
    static final String MOUSE_EVENT = "net/minecraft/client/input/MouseButtonEvent";
    static final String MOUSE_INFO = "net/minecraft/client/input/MouseButtonInfo";
    static final String HUD_POST = "net/neoforged/neoforge/client/event/RenderHudEvent$Post";
    static final String EXPLODE_PROV = "net/minecraft/client/particle/ExplodeParticle$Provider";
    static final String DELTA_TRACKER = "net/minecraft/client/DeltaTracker";

    static final Handle BSM = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;", false);

    static void verify(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & Opcodes.ACC_ABSTRACT) != 0 || (mn.access & Opcodes.ACC_NATIVE) != 0) continue;
            try {
                a.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] writeClass(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        return out;
    }

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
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

    static void addMarker(ClassNode cn, String key) {
        int vis = (cn.access & Opcodes.ACC_INTERFACE) != 0 ? Opcodes.ACC_PUBLIC : Opcodes.ACC_PRIVATE;
        cn.fields.add(new FieldNode(vis | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "oalgo$p3_" + key, "Z", null, Integer.valueOf(1)));
    }

    static boolean hasMarker(ClassNode cn, String key) {
        return hasField(cn, "oalgo$p3_" + key);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) n = n.getNext();
        return n;
    }

    // ---------------------------------------------------------------
    // Helper class: OalgoFluidExt (exact ModFluids ARGB tints + water_still)
    // ---------------------------------------------------------------
    static byte[] buildOalgoFluidExt() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL;
        cn.name = OALGO_FLUID_EXT;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(FLUID_EXT_IF);
        cn.sourceFile = "OalgoFluidExt.java";

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "tint", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "WATER_STILL", "L" + ID + ";", null, null));

        MethodNode cl = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        cl.instructions.add(new LdcInsnNode("minecraft"));
        cl.instructions.add(new LdcInsnNode("block/water_still"));
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID, "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)L" + ID + ";", false));
        cl.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, OALGO_FLUID_EXT, "WATER_STILL", "L" + ID + ";"));
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cl);

        MethodNode init = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", "(I)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, OALGO_FLUID_EXT, "tint", "I"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        MethodNode gs = new MethodNode(Opcodes.ACC_PUBLIC, "getStillTexture", "()L" + ID + ";", null, null);
        gs.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OALGO_FLUID_EXT, "WATER_STILL", "L" + ID + ";"));
        gs.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gs);

        MethodNode gt = new MethodNode(Opcodes.ACC_PUBLIC, "getTintColor", "()I", null, null);
        gt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OALGO_FLUID_EXT, "tint", "I"));
        gt.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(gt);

        // public static ClientCompat$IClientFluidTypeExtensions forFluid(Fluid f)
        MethodNode ff = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "forFluid", "(L" + FLUID + ";)L" + FLUID_EXT_IF + ";", null, null);
        LabelNode lDefault = new LabelNode();
        LabelNode lMake = new LabelNode();
        LabelNode lHyd = new LabelNode();
        LabelNode lOil = new LabelNode();
        LabelNode lFuel = new LabelNode();
        LabelNode lCryo = new LabelNode();
        ff.instructions.add(new InsnNode(Opcodes.ICONST_M1));
        ff.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ff.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMake));
        ff.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "FLUID", "Lnet/minecraft/core/DefaultedRegistry;"));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)L" + ID + ";", true));
        ff.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ff.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lMake));
        ff.instructions.add(new LdcInsnNode("ad_astra"));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "getNamespace", "()Ljava/lang/String;", false));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        ff.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lMake));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID, "getPath", "()Ljava/lang/String;", false));
        ff.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // oxygen
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ff.instructions.add(new LdcInsnNode("oxygen"));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        ff.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lHyd));
        ff.instructions.add(new LdcInsnNode(Integer.valueOf(0xFFDAE6F0)));
        ff.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        ff.instructions.add(new JumpInsnNode(Opcodes.GOTO, lMake));
        // hydrogen
        ff.instructions.add(lHyd);
        ff.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{FLUID, Opcodes.INTEGER, ID, "java/lang/String"}, 0, new Object[]{}));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ff.instructions.add(new LdcInsnNode("hydrogen"));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        ff.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lOil));
        ff.instructions.add(new LdcInsnNode(Integer.valueOf(0xFF89CFF0)));
        ff.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        ff.instructions.add(new JumpInsnNode(Opcodes.GOTO, lMake));
        // oil
        ff.instructions.add(lOil);
        ff.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{FLUID, Opcodes.INTEGER, ID, "java/lang/String"}, 0, new Object[]{}));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ff.instructions.add(new LdcInsnNode("oil"));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        ff.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCryo));
        ff.instructions.add(new LdcInsnNode(Integer.valueOf(0xFF373A36)));
        ff.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        ff.instructions.add(new JumpInsnNode(Opcodes.GOTO, lMake));
        // cryo_fuel (check before fuel!)
        ff.instructions.add(lCryo);
        ff.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{FLUID, Opcodes.INTEGER, ID, "java/lang/String"}, 0, new Object[]{}));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ff.instructions.add(new LdcInsnNode("cryo_fuel"));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        ff.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFuel));
        ff.instructions.add(new LdcInsnNode(Integer.valueOf(0xFF6CFFFA)));
        ff.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        ff.instructions.add(new JumpInsnNode(Opcodes.GOTO, lMake));
        // fuel
        ff.instructions.add(lFuel);
        ff.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{FLUID, Opcodes.INTEGER, ID, "java/lang/String"}, 0, new Object[]{}));
        ff.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ff.instructions.add(new LdcInsnNode("fuel"));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
        ff.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lMake));
        ff.instructions.add(new LdcInsnNode(Integer.valueOf(0xFFE5292B)));
        ff.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));

        ff.instructions.add(lMake);
        ff.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{FLUID, Opcodes.INTEGER}, 0, new Object[]{}));
        ff.instructions.add(new TypeInsnNode(Opcodes.NEW, OALGO_FLUID_EXT));
        ff.instructions.add(new InsnNode(Opcodes.DUP));
        ff.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ff.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OALGO_FLUID_EXT, "<init>", "(I)V", false));
        ff.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(ff);
        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // Helper class: OalgoAdAstraClientHelper (atlas sprite, ARGB packing)
    // ---------------------------------------------------------------
    static byte[] buildClientHelper() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL;
        cn.name = OALGO_CLIENT_HELP;
        cn.superName = "java/lang/Object";
        cn.sourceFile = "OalgoAdAstraClientHelper.java";

        // public static TextureAtlasSprite atlasSprite(Minecraft mc, Identifier atlasId, Identifier spriteId)
        MethodNode as = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "atlasSprite",
            "(L" + MC + ";L" + ID + ";L" + ID + ";)L" + SPRITE + ";", null, null);
        LabelNode lRetNull = new LabelNode();
        as.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        as.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        as.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        as.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        as.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        as.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        as.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        as.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "getAtlasManager", "()L" + ATLAS_MGR + ";", false));
        as.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        as.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATLAS_MGR, "getAtlasOrThrow", "(L" + ID + ";)L" + ATLAS + ";", false));
        as.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        as.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ATLAS, "getSprite", "(L" + ID + ";)L" + SPRITE + ";", false));
        as.instructions.add(new InsnNode(Opcodes.ARETURN));
        as.instructions.add(lRetNull);
        as.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{MC, ID, ID}, 0, new Object[]{}));
        as.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        as.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(as);

        // public static int packArgb(float r, float g, float b, float a)
        MethodNode pa = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "packArgb", "(FFFF)I", null, null);
        // clamp(v) = max(0, min(255, round(v*255)))
        int[] shifts = {16, 8, 0, 24}; // r, g, b, a
        pa.instructions.add(new InsnNode(Opcodes.ICONST_0));
        pa.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        for (int i = 0; i < 4; i++) {
            pa.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            pa.instructions.add(new VarInsnNode(Opcodes.FLOAD, i));
            pa.instructions.add(new LdcInsnNode(Float.valueOf(255.0f)));
            pa.instructions.add(new InsnNode(Opcodes.FMUL));
            pa.instructions.add(new InsnNode(Opcodes.F2I));
            pa.instructions.add(new InsnNode(Opcodes.ICONST_0));
            pa.instructions.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            pa.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "earth/terrarium/adastra/compat264/Pass22Compat", "clampInt", "(III)I", false));
            pa.instructions.add(new IntInsnNode(Opcodes.BIPUSH, shifts[i]));
            pa.instructions.add(new InsnNode(Opcodes.ISHL));
            pa.instructions.add(new InsnNode(Opcodes.IOR));
            pa.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        }
        pa.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        pa.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(pa);

        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // Patch Pass37ClientCompat
    // ---------------------------------------------------------------
    static byte[] patchPass37(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "p37")) return raw;

        // 1. drawString (all 4 overloads): return x + font.width(arg2) instead of 0
        for (MethodNode mn : cn.methods) {
            if (!"drawString".equals(mn.name)) continue;
            Type[] args = Type.getArgumentTypes(mn.desc);
            if (args.length < 6) continue;
            String arg2Desc = args[2].getDescriptor();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IRETURN && n.getPrevious() != null && n.getPrevious().getOpcode() == Opcodes.ICONST_0) {
                    AbstractInsnNode z = n.getPrevious();
                    InsnList rep = new InsnList();
                    LabelNode lNull = new LabelNode();
                    LabelNode lDone = new LabelNode();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    rep.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 3));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    String wDesc = switch (arg2Desc) {
                        case "Ljava/lang/String;" -> "(Ljava/lang/String;)I";
                        case "L" + COMP + ";" -> "(Lnet/minecraft/network/chat/FormattedText;)I";
                        default -> "(L" + FCS + ";)I";
                    };
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "width", wDesc, false));
                    rep.add(new InsnNode(Opcodes.IADD));
                    rep.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                    rep.add(lNull);
                    rep.add(new FrameNode(Opcodes.F_NEW, args.length, frameTypes(args), 0, new Object[]{}));
                    rep.add(new InsnNode(Opcodes.ICONST_0));
                    rep.add(lDone);
                    rep.add(new FrameNode(Opcodes.F_NEW, args.length, frameTypes(args), 1, new Object[]{Opcodes.INTEGER}));
                    mn.instructions.insertBefore(z, rep);
                    mn.instructions.remove(z);
                    break;
                }
            }
        }

        // 2. blitAtlasSprite: call 7-arg blitSprite with packed ARGB
        MethodNode bas = findMethod(cn, "blitAtlasSprite", null);
        if (bas != null) {
            for (AbstractInsnNode n = bas.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "blitSprite".equals(mi.name) && mi.desc.endsWith("IIII)V")) {
                    InsnList pack = new InsnList();
                    pack.add(new VarInsnNode(Opcodes.FLOAD, 7));
                    pack.add(new VarInsnNode(Opcodes.FLOAD, 8));
                    pack.add(new VarInsnNode(Opcodes.FLOAD, 9));
                    pack.add(new VarInsnNode(Opcodes.FLOAD, 10));
                    pack.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OALGO_CLIENT_HELP, "packArgb", "(FFFF)I", false));
                    bas.instructions.insertBefore(n, pack);
                    mi.desc = "(L" + GUI_PIPE + ";L" + SPRITE + ";IIIII)V";
                    break;
                }
            }
        }

        // 3. hasShiftDown()Z -> Minecraft.getInstance().hasShiftDown()
        MethodNode hsd = findMethod(cn, "hasShiftDown", "()Z");
        if (hsd != null) {
            hsd.instructions.clear(); hsd.tryCatchBlocks.clear(); if (hsd.localVariables != null) hsd.localVariables.clear();
            hsd.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            hsd.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "hasShiftDown", "()Z", false));
            hsd.instructions.add(new InsnNode(Opcodes.IRETURN));
        }

        // 4. isHoveredOrFocused(AbstractWidget)Z -> w != null && (w.isHovered() || w.isFocused())
        MethodNode ihf = findMethod(cn, "isHoveredOrFocused", "(L" + WIDGET + ";)Z");
        if (ihf != null) {
            ihf.instructions.clear(); ihf.tryCatchBlocks.clear(); if (ihf.localVariables != null) ihf.localVariables.clear();
            LabelNode lNo = new LabelNode();
            LabelNode lYes = new LabelNode();
            ihf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ihf.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNo));
            ihf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ihf.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WIDGET, "isHovered", "()Z", false));
            ihf.instructions.add(new JumpInsnNode(Opcodes.IFNE, lYes));
            ihf.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ihf.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WIDGET, "isFocused", "()Z", false));
            ihf.instructions.add(new JumpInsnNode(Opcodes.IFNE, lYes));
            ihf.instructions.add(lNo);
            ihf.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{WIDGET}, 0, new Object[]{}));
            ihf.instructions.add(new InsnNode(Opcodes.ICONST_0));
            ihf.instructions.add(new InsnNode(Opcodes.IRETURN));
            ihf.instructions.add(lYes);
            ihf.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{WIDGET}, 0, new Object[]{}));
            ihf.instructions.add(new InsnNode(Opcodes.ICONST_1));
            ihf.instructions.add(new InsnNode(Opcodes.IRETURN));
        }

        // 5. getScreen(Minecraft)Screen -> mc != null && mc.gui != null ? mc.gui.screen() : null
        MethodNode gs = findMethod(cn, "getScreen", "(L" + MC + ";)L" + SCREEN + ";");
        if (gs != null) {
            gs.instructions.clear(); gs.tryCatchBlocks.clear(); if (gs.localVariables != null) gs.localVariables.clear();
            LabelNode lNull = new LabelNode();
            gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gs.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "L" + GUI + ";"));
            gs.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            gs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MC, "gui", "L" + GUI + ";"));
            gs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "screen", "()L" + SCREEN + ";", false));
            gs.instructions.add(new InsnNode(Opcodes.ARETURN));
            gs.instructions.add(lNull);
            gs.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{MC}, 0, new Object[]{}));
            gs.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            gs.instructions.add(new InsnNode(Opcodes.ARETURN));
        }

        // 6. getTextureAtlas(Minecraft, Identifier) -> spriteId -> atlasSprite(mc, atlasId, spriteId)
        MethodNode gta = findMethod(cn, "getTextureAtlas", "(L" + MC + ";L" + ID + ";)Ljava/util/function/Function;");
        if (gta != null) {
            gta.instructions.clear(); gta.tryCatchBlocks.clear(); if (gta.localVariables != null) gta.localVariables.clear();
            Handle h = new Handle(Opcodes.H_INVOKESTATIC, OALGO_CLIENT_HELP, "atlasSprite",
                "(L" + MC + ";L" + ID + ";L" + ID + ";)L" + SPRITE + ";", false);
            gta.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gta.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gta.instructions.add(new InvokeDynamicInsnNode("apply",
                "(L" + MC + ";L" + ID + ";)Ljava/util/function/Function;",
                BSM,
                Type.getType("(Ljava/lang/Object;)Ljava/lang/Object;"),
                h,
                Type.getType("(L" + ID + ";)L" + SPRITE + ";")));
            gta.instructions.add(new InsnNode(Opcodes.ARETURN));
        }

        // 7. getDayTime(ClientLevel)J -> level != null ? level.getGameTime() : 0L
        MethodNode gdt = findMethod(cn, "getDayTime", "(L" + CLIENT_LEVEL + ";)J");
        if (gdt != null) {
            gdt.instructions.clear(); gdt.tryCatchBlocks.clear(); if (gdt.localVariables != null) gdt.localVariables.clear();
            LabelNode lZ = new LabelNode();
            gdt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gdt.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lZ));
            gdt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gdt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLIENT_LEVEL, "getGameTime", "()J", false));
            gdt.instructions.add(new InsnNode(Opcodes.LRETURN));
            gdt.instructions.add(lZ);
            gdt.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{CLIENT_LEVEL}, 0, new Object[]{}));
            gdt.instructions.add(new InsnNode(Opcodes.LCONST_0));
            gdt.instructions.add(new InsnNode(Opcodes.LRETURN));
        }

        // 8. recordRenderCall(Object) -> if (o instanceof Runnable r) Minecraft.getInstance().execute(r)
        MethodNode rrc = findMethod(cn, "recordRenderCall", "(Ljava/lang/Object;)V");
        if (rrc != null) {
            rrc.instructions.clear(); rrc.tryCatchBlocks.clear(); if (rrc.localVariables != null) rrc.localVariables.clear();
            LabelNode lEnd = new LabelNode();
            rrc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rrc.instructions.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/Runnable"));
            rrc.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
            rrc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC, "getInstance", "()L" + MC + ";", false));
            rrc.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            rrc.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Runnable"));
            rrc.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MC, "execute", "(Ljava/lang/Runnable;)V", false));
            rrc.instructions.add(lEnd);
            rrc.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
            rrc.instructions.add(new InsnNode(Opcodes.RETURN));
        }

        addMarker(cn, "p37");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static Object[] frameTypes(Type[] args) {
        Object[] out = new Object[args.length];
        for (int i = 0; i < args.length; i++) {
            out[i] = switch (args[i].getSort()) {
                case Type.BOOLEAN, Type.BYTE, Type.CHAR, Type.SHORT, Type.INT -> Opcodes.INTEGER;
                case Type.FLOAT -> Opcodes.FLOAT;
                case Type.LONG -> Opcodes.LONG;
                case Type.DOUBLE -> Opcodes.DOUBLE;
                default -> args[i].getInternalName();
            };
        }
        return out;
    }

    // ---------------------------------------------------------------
    // Remove illegal final Model.renderToBuffer override
    // ---------------------------------------------------------------
    static byte[] patchRemoveRenderToBuffer(byte[] raw, boolean fixSpaceSuitBoots) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "no_rtb")) return raw;
        cn.methods.removeIf(mn -> "renderToBuffer".equals(mn.name) && mn.desc.endsWith("III)V"));
        if (fixSpaceSuitBoots) {
            MethodNode init = findMethod(cn, "<init>", null);
            for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode li && li.cst instanceof String s) {
                    if ("left_boot".equals(s)) li.cst = "right_boot";
                    else if ("right_boot".equals(s)) li.cst = "left_boot";
                }
            }
        }
        addMarker(cn, "no_rtb");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // AdAstraClient: SDL3 keycodes (86->25, 82->21) + disable early registerArmor()
    // (onRegisterParticles kept clean for Katseisu #640 AdAstraParticlesMixin;
    //  registerArmor superseded by Katseisu #634 AdAstraSuits + SpaceSuitLayer)
    // ---------------------------------------------------------------
    static byte[] patchAdAstraClient(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "client_p3_noarmor")) return raw;
        if (!hasMarker(cn, "client_p3")) {
            MethodNode cl = findMethod(cn, "<clinit>", "()V");
            int kfix = 0;
            for (AbstractInsnNode n = cl.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH) {
                    if (ii.operand == 86) { ii.operand = 25; kfix++; }
                    else if (ii.operand == 82) { ii.operand = 21; kfix++; }
                }
            }
            if (kfix != 2) throw new IllegalStateException("AdAstraClient keycodes fixed=" + kfix);
            addMarker(cn, "client_p3");
        }

        MethodNode init = findMethod(cn, "init", "()V");
        if (init == null) throw new IllegalStateException("AdAstraClient.init missing");
        int removed = 0;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && cn.name.equals(mi.owner) && "registerArmor".equals(mi.name) && "()V".equals(mi.desc)) {
                init.instructions.remove(n);
                removed++;
            }
            n = next;
        }
        if (removed != 1) throw new IllegalStateException("AdAstraClient.init registerArmor calls=" + removed);

        MethodNode ra = findMethod(cn, "registerArmor", "()V");
        if (ra == null) throw new IllegalStateException("AdAstraClient.registerArmor missing");
        ra.instructions.clear();
        ra.tryCatchBlocks.clear();
        if (ra.localVariables != null) ra.localVariables.clear();
        ra.instructions.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, "client_p3_noarmor");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // AdAstraClientNeoForge.init: call AdAstraClient.init() only
    // (OverlayScreen HUD listener omitted — Katseisu #640 AdAstraHud handles HUD)
    // ---------------------------------------------------------------
    static byte[] patchAdAstraClientNeoForge(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "cnf_init")) return raw;
        MethodNode init = findMethod(cn, "init", "(Lnet/neoforged/bus/api/IEventBus;)V");
        if (init == null) throw new IllegalStateException("AdAstraClientNeoForge.init missing");
        init.instructions.insert(new MethodInsnNode(Opcodes.INVOKESTATIC, "earth/terrarium/adastra/client/AdAstraClient", "init", "()V", false));
        addMarker(cn, "cnf_init");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // ClientCompat$IClientFluidTypeExtensions.of -> OalgoFluidExt.forFluid
    // ---------------------------------------------------------------
    static byte[] patchFluidExtIf(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "fext")) return raw;
        MethodNode of = findMethod(cn, "of", "(L" + FLUID + ";)L" + FLUID_EXT_IF + ";");
        of.instructions.clear(); of.tryCatchBlocks.clear(); if (of.localVariables != null) of.localVariables.clear();
        of.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        of.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OALGO_FLUID_EXT, "forFluid",
            "(L" + FLUID + ";)L" + FLUID_EXT_IF + ";", false));
        of.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn, "fext");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // PlanetsScreen: null-guard buffer == null in lambda$static$12 & lambda$static$13
    // ---------------------------------------------------------------
    static byte[] patchPlanetsScreen(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "ps_null")) return raw;
        int nfix = 0;
        for (String name : new String[]{"lambda$static$12", "lambda$static$13"}) {
            MethodNode m = findMethod(cn, name, null);
            if (m == null) throw new IllegalStateException("PlanetsScreen." + name + " missing");
            AbstractInsnNode drawCall = null;
            AbstractInsnNode afterDraw = null;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "begin".equals(mi.name)) {
                    // store is next real insn (ASTORE 5)
                    AbstractInsnNode st = nextReal(n.getNext());
                    if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                        drawCall = st;
                    }
                }
                if (n instanceof MethodInsnNode mi && "drawWithShader".equals(mi.name)) {
                    afterDraw = n;
                    break;
                }
            }
            if (drawCall != null && afterDraw != null) {
                LabelNode lSkip = new LabelNode();
                InsnList chk = new InsnList();
                chk.add(new VarInsnNode(Opcodes.ALOAD, ((VarInsnNode) drawCall).var));
                chk.add(new JumpInsnNode(Opcodes.IFNULL, lSkip));
                m.instructions.insert(drawCall, chk);
                m.instructions.insert(afterDraw, new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                    GGE, ID, Opcodes.INTEGER, Opcodes.INTEGER,
                    "earth/terrarium/adastra/compat264/ClientCompat$Tesselator",
                    "com/mojang/blaze3d/vertex/BufferBuilder"
                }, 0, new Object[]{}));
                m.instructions.insert(afterDraw, lSkip);
                nfix++;
            }
        }
        if (nfix != 2) throw new IllegalStateException("PlanetsScreen null-guards=" + nfix);
        addMarker(cn, "ps_null");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // FlagUrlScreen: ARGB alpha 0xFF for green/red text
    // ---------------------------------------------------------------
    static byte[] patchFlagUrlScreen(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "flagargb")) return raw;
        int nfix = 0;
        for (MethodNode m : cn.methods) {
            if (!m.name.startsWith("lambda$init$")) continue;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode li && li.cst instanceof Integer iv) {
                    if (iv.intValue() == 0x00FF00) { li.cst = Integer.valueOf(0xFF00FF00); nfix++; }
                    else if (iv.intValue() == 0xFF0000) { li.cst = Integer.valueOf(0xFFFF0000); nfix++; }
                }
            }
        }
        if (nfix != 2) throw new IllegalStateException("FlagUrlScreen ARGB fixed=" + nfix);
        addMarker(cn, "flagargb");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    // ---------------------------------------------------------------
    // ConfigurationButton / ConfigurationWidget / FluidBarWidget / MachineScreen
    // ---------------------------------------------------------------
    static byte[] patchConfigButton(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "cfgbtn")) return raw;
        String desc = "(L" + INPUT_MOD + ";)V";
        if (findMethod(cn, "onPress", desc) == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "onPress", desc, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "onPress", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        addMarker(cn, "cfgbtn");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchConfigOrFluidWidget(byte[] raw, boolean isFluid) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "wdg264")) return raw;
        String clickDesc = "(L" + MOUSE_EVENT + ";Z)V";
        if (findMethod(cn, "onClick", clickDesc) == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "onClick", clickDesc, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVENT, "x", "()D", false));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_EVENT, "y", "()D", false));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "onClick", "(DD)V", false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        String validDesc = "(L" + MOUSE_INFO + ";)Z";
        if (findMethod(cn, "isValidClickButton", validDesc) == null) {
            MethodNode v = new MethodNode(Opcodes.ACC_PROTECTED, "isValidClickButton", validDesc, null, null);
            if (!isFluid) {
                v.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "earth/terrarium/adastra/client/screens/base/ConfigurationScreen", "isConfigurable", "()Z", true));
                v.instructions.add(new InsnNode(Opcodes.IRETURN));
            } else {
                LabelNode lYes = new LabelNode();
                LabelNode lNo = new LabelNode();
                v.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "earth/terrarium/adastra/client/screens/base/ConfigurationScreen", "isConfigurable", "()Z", true));
                v.instructions.add(new JumpInsnNode(Opcodes.IFNE, lYes));
                v.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                v.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MOUSE_INFO, "isRightMouse", "()Z", false));
                v.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNo));
                v.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "earth/terrarium/adastra/client/compat264/Pass37ClientCompat", "hasShiftDown", "()Z", false));
                v.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lNo));
                v.instructions.add(lYes);
                v.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, MOUSE_INFO}, 0, new Object[]{}));
                v.instructions.add(new InsnNode(Opcodes.ICONST_1));
                v.instructions.add(new InsnNode(Opcodes.IRETURN));
                v.instructions.add(lNo);
                v.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, MOUSE_INFO}, 0, new Object[]{}));
                v.instructions.add(new InsnNode(Opcodes.ICONST_0));
                v.instructions.add(new InsnNode(Opcodes.IRETURN));
            }
            cn.methods.add(v);
        }
        addMarker(cn, "wdg264");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchMachineScreen(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "ms_out")) return raw;
        if (findMethod(cn, "hasClickedOutside", "(DD)Z") == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PROTECTED, "hasClickedOutside", "(DD)Z", null, null);
            LabelNode lSuper = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "optionsBarWidget",
                "Learth/terrarium/adastra/client/components/machines/OptionsBarWidget;"));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lSuper));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "optionsBarWidget",
                "Learth/terrarium/adastra/client/components/machines/OptionsBarWidget;"));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "earth/terrarium/adastra/client/components/machines/OptionsBarWidget", "isMouseOver", "(DD)Z", false));
            m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lSuper));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.add(lSuper);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE}, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/client/gui/screens/inventory/AbstractContainerScreen", "hasClickedOutside", "(DD)Z", false));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(m);
        }
        addMarker(cn, "ms_out");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchImageSlot(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "imgslot")) return raw;
        MethodNode m = findMethod(cn, "getSlotTexture", "()L" + ID + ";");
        if (m == null) throw new IllegalStateException("ImageSlot.getSlotTexture missing");
        m.instructions.clear(); m.tryCatchBlocks.clear(); if (m.localVariables != null) m.localVariables.clear();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "icon", "L" + ID + ";"));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn, "imgslot");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchSoundManagerMixin(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "sndpitch")) return raw;
        MethodNode m = findMethod(cn, "lambda$adastra$play$0", null);
        if (m == null) throw new IllegalStateException("SoundManagerMixin.lambda$adastra$play$0 missing");
        int nfix = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode li && li.cst instanceof Float f && Math.abs(f.floatValue() - 0.1f) < 1e-5f) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.FLOAD && vi.var == 5) {
                    m.instructions.set(n, new VarInsnNode(Opcodes.FLOAD, 5));
                    nfix++;
                    break;
                }
            }
        }
        if (nfix != 1) throw new IllegalStateException("SoundManagerMixin pitch 0.1f not found");
        addMarker(cn, "sndpitch");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchJeiBarDrawable(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "jeidiv0")) return raw;
        MethodNode m = findMethod(cn, "draw", "(L" + GGE + ";II)V");
        if (m == null) throw new IllegalStateException(cn.name + ".draw missing");
        InsnList g = new InsnList();
        LabelNode lOk = new LabelNode();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "perTick", "J"));
        g.add(new InsnNode(Opcodes.LCONST_0));
        g.add(new InsnNode(Opcodes.LCMP));
        g.add(new JumpInsnNode(Opcodes.IFGT, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{cn.name, GGE, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        m.instructions.insert(g);
        addMarker(cn, "jeidiv0");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchSuitItem(byte[] raw, boolean isSpaceSuit) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "suit264")) return raw;
        String oldDesc = "(L" + ITEM_STACK + ";L" + LEVEL + ";L" + ENTITY + ";IZ)V";
        String newDesc = "(L" + ITEM_STACK + ";L" + SERVER_LEVEL + ";L" + ENTITY + ";L" + EQ_SLOT + ";)V";
        if (findMethod(cn, "inventoryTick", newDesc) == null && findMethod(cn, "inventoryTick", oldDesc) != null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "inventoryTick", newDesc, null, null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "inventoryTick", oldDesc, false));
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        if (isSpaceSuit) {
            MethodNode bw = findMethod(cn, "getBarWidth", "(L" + ITEM_STACK + ";)I");
            if (bw != null) {
                for (AbstractInsnNode n = bw.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                        LabelNode lOk = new LabelNode();
                        InsnList g = new InsnList();
                        g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
                        g.add(new InsnNode(Opcodes.ICONST_0));
                        g.add(new InsnNode(Opcodes.IRETURN));
                        g.add(lOk);
                        g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, ITEM_STACK, "earth/terrarium/common_storage_lib/storage/base/CommonStorage"}, 0, new Object[]{}));
                        bw.instructions.insert(n, g);
                        break;
                    }
                }
            }
        }
        addMarker(cn, "suit264");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static final String SCISSOR_BOX = "earth/terrarium/adastra/compat264/ClientCompat$ClosingScissorBox";
    static final String RENDER_UTILS = "earth/terrarium/adastra/compat264/ClientCompat$RenderUtils";
    static final String P37 = "earth/terrarium/adastra/client/compat264/Pass37ClientCompat";

    static byte[] patchClosingScissorBox(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "scissor")) return raw;
        if (!hasField(cn, "oalgo$graphics")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                "oalgo$graphics", "L" + GGE + ";", null, null));
        }
        String ctorDesc = "(L" + GGE + ";)V";
        if (findMethod(cn, "<init>", ctorDesc) == null) {
            MethodNode ctor = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", ctorDesc, null, null);
            ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ctor.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$graphics", "L" + GGE + ";"));
            ctor.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(ctor);
        }
        MethodNode cl = findMethod(cn, "close", "()V");
        if (cl == null) throw new IllegalStateException("ClosingScissorBox.close missing");
        cl.instructions.clear();
        cl.tryCatchBlocks.clear();
        if (cl.localVariables != null) cl.localVariables.clear();
        LabelNode lEnd = new LabelNode();
        cl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$graphics", "L" + GGE + ";"));
        cl.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        cl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cl.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$graphics", "L" + GGE + ";"));
        cl.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "disableScissor", "()V", false));
        cl.instructions.add(lEnd);
        cl.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{cn.name}, 0, new Object[]{}));
        cl.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn, "scissor");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static byte[] patchRenderUtilsScissor(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "scissor")) return raw;
        String desc = "(L" + GGE + ";IIII)L" + SCISSOR_BOX + ";";
        if (findMethod(cn, "oalgo$createScissorBox", desc) == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "oalgo$createScissorBox", desc, null, null);
            LabelNode lNonNull = new LabelNode();
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, SCISSOR_BOX));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SCISSOR_BOX, "<init>", "()V", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.instructions.add(lNonNull);
            m.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                GGE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
            }, 0, new Object[]{}));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
            m.instructions.add(new InsnNode(Opcodes.ICONST_0));
            m.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            m.instructions.add(new InsnNode(Opcodes.IADD));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GGE, "enableScissor", "(IIII)V", false));
            m.instructions.add(new TypeInsnNode(Opcodes.NEW, SCISSOR_BOX));
            m.instructions.add(new InsnNode(Opcodes.DUP));
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SCISSOR_BOX, "<init>", "(L" + GGE + ";)V", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }
        addMarker(cn, "scissor");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) n = n.getPrevious();
        return n;
    }

    static byte[] patchScissorCaller(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "scissor")) return raw;
        int replaced = 0;
        String oldDesc = "(L" + MC + ";Lcom/mojang/blaze3d/vertex/PoseStack;IIII)L" + SCISSOR_BOX + ";";
        String newDesc = "(L" + GGE + ";IIII)L" + SCISSOR_BOX + ";";
        for (MethodNode mn : cn.methods) {
            List<MethodInsnNode> calls = new ArrayList<>();
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && RENDER_UTILS.equals(mi.owner) && "createScissorBox".equals(mi.name) && oldDesc.equals(mi.desc)) {
                    calls.add(mi);
                }
            }
            for (MethodInsnNode call : calls) {
                MethodInsnNode poseCall = null;
                AbstractInsnNode scan = call.getPrevious();
                while (scan != null) {
                    if (scan instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && P37.equals(mi.owner) && "poseCompat".equals(mi.name)
                        && ("(L" + GGE + ";)Lcom/mojang/blaze3d/vertex/PoseStack;").equals(mi.desc)) {
                        poseCall = mi;
                        break;
                    }
                    scan = scan.getPrevious();
                }
                if (poseCall == null) {
                    throw new IllegalStateException("poseCompat not found before createScissorBox in " + cn.name + "." + mn.name);
                }
                AbstractInsnNode loadG = prevReal(poseCall.getPrevious());
                AbstractInsnNode getMc = loadG != null ? prevReal(loadG.getPrevious()) : null;
                if (!(loadG instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD)
                    || !(getMc instanceof MethodInsnNode mci && mci.getOpcode() == Opcodes.INVOKESTATIC
                        && MC.equals(mci.owner) && "getInstance".equals(mci.name))) {
                    throw new IllegalStateException("Unexpected prefix before poseCompat in " + cn.name + "." + mn.name);
                }
                mn.instructions.remove(getMc);
                mn.instructions.remove(poseCall);
                call.name = "oalgo$createScissorBox";
                call.desc = newDesc;
                replaced++;
            }
        }
        if (replaced == 0) throw new IllegalStateException("No createScissorBox calls found in " + cn.name);
        addMarker(cn, "scissor");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    static final String RENDERABLE = "net/minecraft/client/gui/components/Renderable";
    static final String GUI_LISTENER = "net/minecraft/client/gui/components/events/GuiEventListener";
    static final String NARRATABLE = "net/minecraft/client/gui/narration/NarratableEntry";
    static final String NARR_PRIO = "net/minecraft/client/gui/narration/NarratableEntry$NarrationPriority";
    static final String NARR_TRIG = "net/minecraft/client/gui/narration/NarrationTrigger";
    static final String NARR_OUT = "net/minecraft/client/gui/narration/NarrationElementOutput";

    static byte[] patchSelectionList(byte[] raw) throws Exception {
        ClassNode cn = readClass(raw);
        if (hasMarker(cn, "sellist")) return raw;
        if (!cn.interfaces.contains(RENDERABLE)) cn.interfaces.add(RENDERABLE);
        if (!cn.interfaces.contains(GUI_LISTENER)) cn.interfaces.add(GUI_LISTENER);
        if (!cn.interfaces.contains(NARRATABLE)) cn.interfaces.add(NARRATABLE);

        String ersDesc = "(L" + GGE + ";)V";
        if (findMethod(cn, "extractRenderState", ersDesc) == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "extractRenderState", ersDesc, null, null);
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        String npDesc = "(L" + NARR_TRIG + ";)L" + NARR_PRIO + ";";
        if (findMethod(cn, "narrationPriority", npDesc) == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "narrationPriority", npDesc, null, null);
            m.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, NARR_PRIO, "NONE", "L" + NARR_PRIO + ";"));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }
        String unDesc = "(L" + NARR_OUT + ";)V";
        if (findMethod(cn, "updateNarration", unDesc) == null) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "updateNarration", unDesc, null, null);
            m.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(m);
        }
        addMarker(cn, "sellist");
        MODIFIED.add(cn.name);
        return writeClass(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jar = Path.of(args[1]);
        boolean apply = "apply".equals(mode);

        Map<String, byte[]> files = new LinkedHashMap<>();
        Map<String, ZipEntry> meta = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                meta.put(ze.getName(), ze);
                try (InputStream is = zf.getInputStream(ze)) {
                    files.put(ze.getName(), is.readAllBytes());
                }
            }
        }

        int pending = 0;
        String fextKey = OALGO_FLUID_EXT + ".class";
        if (!files.containsKey(fextKey)) {
            pending++;
            if (apply) { files.put(fextKey, buildOalgoFluidExt()); MODIFIED.add(OALGO_FLUID_EXT); }
        }
        String chKey = OALGO_CLIENT_HELP + ".class";
        if (!files.containsKey(chKey)) {
            pending++;
            if (apply) { files.put(chKey, buildClientHelper()); MODIFIED.add(OALGO_CLIENT_HELP); }
        }

        String[][] targets = {
            {"earth/terrarium/adastra/client/compat264/Pass37ClientCompat.class", "p37"},
            {"earth/terrarium/adastra/client/models/entities/vehicles/RocketModel.class", "no_rtb"},
            {"earth/terrarium/adastra/client/models/entities/vehicles/LanderModel.class", "no_rtb"},
            {"earth/terrarium/adastra/client/models/entities/vehicles/RoverModel.class", "no_rtb"},
            {"earth/terrarium/adastra/client/models/armor/SpaceSuitModel.class", "no_rtb"},
            {"earth/terrarium/adastra/client/AdAstraClient.class", "client_p3_noarmor"},
            {"earth/terrarium/adastra/client/neoforge/AdAstraClientNeoForge.class", "cnf_init"},
            {"earth/terrarium/adastra/compat264/ClientCompat$IClientFluidTypeExtensions.class", "fext"},
            {"earth/terrarium/adastra/client/screens/PlanetsScreen.class", "ps_null"},
            {"earth/terrarium/adastra/client/screens/blocks/FlagUrlScreen.class", "flagargb"},
            {"earth/terrarium/adastra/client/components/machines/ConfigurationButton.class", "cfgbtn"},
            {"earth/terrarium/adastra/client/components/machines/ConfigurationWidget.class", "wdg264"},
            {"earth/terrarium/adastra/client/components/machines/FluidBarWidget.class", "wdg264"},
            {"earth/terrarium/adastra/client/screens/base/MachineScreen.class", "ms_out"},
            {"earth/terrarium/adastra/common/menus/slots/ImageSlot.class", "imgslot"},
            {"earth/terrarium/adastra/mixins/client/SoundManagerMixin.class", "sndpitch"},
            {"earth/terrarium/adastra/common/compat/jei/drawables/EnergyBarDrawable.class", "jeidiv0"},
            {"earth/terrarium/adastra/common/compat/jei/drawables/FluidBarDrawable.class", "jeidiv0"},
            {"earth/terrarium/adastra/common/items/armor/SpaceSuitItem.class", "suit264"},
            {"earth/terrarium/adastra/common/items/armor/JetSuitItem.class", "suit264"},
        };

        for (String[] pair : targets) {
            String key = pair[0];
            String mk = pair[1];
            byte[] raw = files.get(key);
            if (raw == null) throw new IllegalStateException("Missing class: " + key);
            if (hasMarker(readClass(raw), mk)) continue;
            pending++;
            if (!apply) continue;
            byte[] out = switch (key) {
                case "earth/terrarium/adastra/client/compat264/Pass37ClientCompat.class" -> patchPass37(raw);
                case "earth/terrarium/adastra/client/models/entities/vehicles/RocketModel.class",
                     "earth/terrarium/adastra/client/models/entities/vehicles/LanderModel.class",
                     "earth/terrarium/adastra/client/models/entities/vehicles/RoverModel.class" -> patchRemoveRenderToBuffer(raw, false);
                case "earth/terrarium/adastra/client/models/armor/SpaceSuitModel.class" -> patchRemoveRenderToBuffer(raw, true);
                case "earth/terrarium/adastra/client/AdAstraClient.class" -> patchAdAstraClient(raw);
                case "earth/terrarium/adastra/client/neoforge/AdAstraClientNeoForge.class" -> patchAdAstraClientNeoForge(raw);
                case "earth/terrarium/adastra/compat264/ClientCompat$IClientFluidTypeExtensions.class" -> patchFluidExtIf(raw);
                case "earth/terrarium/adastra/client/screens/PlanetsScreen.class" -> patchPlanetsScreen(raw);
                case "earth/terrarium/adastra/client/screens/blocks/FlagUrlScreen.class" -> patchFlagUrlScreen(raw);
                case "earth/terrarium/adastra/client/components/machines/ConfigurationButton.class" -> patchConfigButton(raw);
                case "earth/terrarium/adastra/client/components/machines/ConfigurationWidget.class" -> patchConfigOrFluidWidget(raw, false);
                case "earth/terrarium/adastra/client/components/machines/FluidBarWidget.class" -> patchConfigOrFluidWidget(raw, true);
                case "earth/terrarium/adastra/client/screens/base/MachineScreen.class" -> patchMachineScreen(raw);
                case "earth/terrarium/adastra/common/menus/slots/ImageSlot.class" -> patchImageSlot(raw);
                case "earth/terrarium/adastra/mixins/client/SoundManagerMixin.class" -> patchSoundManagerMixin(raw);
                case "earth/terrarium/adastra/common/compat/jei/drawables/EnergyBarDrawable.class",
                     "earth/terrarium/adastra/common/compat/jei/drawables/FluidBarDrawable.class" -> patchJeiBarDrawable(raw);
                case "earth/terrarium/adastra/common/items/armor/SpaceSuitItem.class" -> patchSuitItem(raw, true);
                case "earth/terrarium/adastra/common/items/armor/JetSuitItem.class" -> patchSuitItem(raw, false);
                default -> throw new IllegalStateException("Unhandled key: " + key);
            };
            files.put(key, out);
        }

        String[][] scissorTargets = {
            {"earth/terrarium/adastra/compat264/ClientCompat$ClosingScissorBox.class", "scissor"},
            {"earth/terrarium/adastra/compat264/ClientCompat$RenderUtils.class", "scissor"},
            {"earth/terrarium/adastra/client/components/machines/EnergyBarWidget.class", "scissor"},
            {"earth/terrarium/adastra/client/components/machines/FluidBarWidget.class", "scissor"},
            {"earth/terrarium/adastra/client/utils/GuiUtils.class", "scissor"},
            {"earth/terrarium/adastra/client/screens/PlanetsScreen.class", "scissor"},
        };
        for (String[] pair : scissorTargets) {
            String key = pair[0];
            String mk = pair[1];
            byte[] raw = files.get(key);
            if (raw == null) throw new IllegalStateException("Missing class: " + key);
            if (hasMarker(readClass(raw), mk)) continue;
            pending++;
            if (!apply) continue;
            byte[] out = switch (key) {
                case "earth/terrarium/adastra/compat264/ClientCompat$ClosingScissorBox.class" -> patchClosingScissorBox(raw);
                case "earth/terrarium/adastra/compat264/ClientCompat$RenderUtils.class" -> patchRenderUtilsScissor(raw);
                default -> patchScissorCaller(raw);
            };
            files.put(key, out);
        }

        String selKey = "earth/terrarium/adastra/compat264/ClientCompat$SelectionList.class";
        byte[] selRaw = files.get(selKey);
        if (selRaw == null) throw new IllegalStateException("Missing class: " + selKey);
        if (!hasMarker(readClass(selRaw), "sellist")) {
            pending++;
            if (apply) {
                files.put(selKey, patchSelectionList(selRaw));
            }
        }

        if (!apply) {
            System.out.println((pending == 0 ? "PATCHED" : "UNPATCHED") + " pending=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        if (pending == 0) {
            System.out.println("ALREADY_PATCHED pending=0");
            return;
        }

        Path tmp = Files.createTempFile(jar.getParent(), "adastra_client_", ".jar");
        try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
            for (Map.Entry<String, byte[]> en : files.entrySet()) {
                String name = en.getKey();
                byte[] data = en.getValue();
                ZipEntry old = meta.get(name);
                ZipEntry ne = new ZipEntry(name);
                if (old != null) ne.setTime(old.getTime());
                else ne.setTimeLocal(java.time.LocalDateTime.of(2026, 1, 1, 0, 0, 0));
                boolean store = (old != null && old.getMethod() == ZipEntry.STORED)
                    || ((name.startsWith("META-INF/jars/") || name.startsWith("META-INF/jarjar/")) && name.endsWith(".jar"));
                if (store) {
                    ne.setMethod(ZipEntry.STORED);
                    ne.setSize(data.length);
                    ne.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    ne.setCrc(crc.getValue());
                }
                zos.putNextEntry(ne);
                zos.write(data);
                zos.closeEntry();
            }
        }
        Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
        System.out.println("PATCHED count=" + pending + " modified=" + MODIFIED.size() + " classes=" + MODIFIED);
    }
}
"""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_zip(path: Path) -> None:
    with zipfile.ZipFile(path, "r") as z:
        bad = z.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP corrupt entry: {bad}")
        for info in z.infolist():
            if (info.filename.startswith("META-INF/jars/") or info.filename.startswith("META-INF/jarjar/")) and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested JAR not ZIP_STORED: {info.filename}")


def _run_java(mode: str, jar: Path) -> subprocess.CompletedProcess:
    cp = _find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="adastra_p3_java_") as td:
        tdir = Path(td)
        src = tdir / "PatchAdAstraClient.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        c = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stderr}\n{c.stdout}")
        r = subprocess.run(["java", "-cp", cp + os.pathsep + str(tdir), "PatchAdAstraClient", mode, str(jar)], capture_output=True, text=True)
        if r.stdout:
            print(r.stdout.strip())
        if r.stderr:
            print(r.stderr.strip(), file=sys.stderr)
        return r


def run_self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="adastra_p3_test_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r0 = _run_java("check", a)
        r1 = _run_java("apply", a)
        if r1.returncode != 0:
            return 1
        chk = _run_java("check", a)
        sha1 = _sha256(a)
        r2 = _run_java("apply", a)
        sha2 = _sha256(a)
        _run_java("apply", b)
        shab = _sha256(b)

        neg = tdir / "neg.jar"
        with zipfile.ZipFile(a, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename.endswith("Pass37ClientCompat.class"):
                    continue
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.compress_type = info.compress_type
                zout.writestr(zi, zin.read(info.filename))
        rn = _run_java("check", neg)
        neg_ok = rn.returncode != 0
        _verify_zip(a)
        idem = (chk.returncode == 0 and r2.returncode == 0 and sha1 == sha2)
        det = (sha1 == shab)
        print(f"SELF_TEST r0={r0.returncode} r1={r1.returncode} chk={chk.returncode} r2={r2.returncode} IDEM={idem} DET={det} NEG={neg_ok} testzip=None bad_jij=0")
        print(f"SHA_TEST={sha1}")
        return 0 if (r1.returncode == 0 and idem and det and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    ap.add_argument("--jar", dest="jar_opt", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar = Path(args.jar_opt or args.jar)

    if args.self_test:
        return run_self_test(jar)
    if args.apply:
        r = _run_java("apply", jar)
        if r.returncode == 0:
            _verify_zip(jar)
            print(f"SHA256={_sha256(jar)}")
        return r.returncode
    return _run_java("check", jar).returncode


if __name__ == "__main__":
    raise SystemExit(main())
