#!/usr/bin/env python3
"""Swarm Phase 2 Create/Registrate MenuBuilder screen registration patcher (MC 26.4).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on directories/STORED entries (incl. nested .jar/.ogg),
uses explicit DEFLATE level 6 for compressed entries, validates modified bytecode via
CheckClassAdapter before writing, verifies testzip(), and replaces atomically with retry.

Target jar (top-level active Registrate GAMELIBRARY; matches patch_swarm_registrate_26_4.py):
  Registrate-MC26.4-1.6.0+nknown.jar (com.tterrag.registrate.builders.MenuBuilder)

Root cause:
  In Registrate-MC26.4-1.6.0+nknown.jar, MenuBuilder.<init> stores `this.screenFactory`
  (NonNullSupplier<ScreenFactory<T, S>>) and never reads it anywhere. createEntry() only
  creates the MenuType via IMenuTypeExtension.create(...) and register() only calls
  super.register(), leaving all Registrate-registered menus (17 total across create [14],
  createdieselgenerators [1], createoreexcavation [1], railways [1]) without a
  ClientRegistries.MENU_SCREEN entry.

Fix (mirrors EntityBuilder / BlockEntityBuilder, dedicated-server safe):
  1. In MenuBuilder.register()Lcom/tterrag/registrate/util/entry/MenuEntry;:
     After `super.register()`, when `this.screenFactory != null` and
     `FMLEnvironment.getDist().isClient()`, registers a listener via
     `OneTimeEventReceiver.addModListener(getOwner(), RegisterEvent.class, ...)`
     capturing `entry.getId()` and `this.screenFactory`.
     (Requires patch_swarm_registrate_26_4.py on the same jar so OneTimeEventReceiver
     does not drop RegisterEvent after the first registry.)
  2. Adds `private static synthetic void oalgo$onRegisterScreen(Identifier, NonNullSupplier, RegisterEvent)`:
     No client-only types appear in its descriptor. When `ClientRegistries.MENU_SCREEN`
     matches `event.getRegistryKey()` and `id` is not already present in `event.getRegistry()`,
     calls `event.register(ClientRegistries.MENU_SCREEN, id, () -> oalgo$buildScreenConstructor(sf))`.
  3. Adds `private static synthetic Object oalgo$buildScreenConstructor(NonNullSupplier)`:
     Returns erased `Object` (no client-only types in descriptor) while adapting
     `Objects.requireNonNull((ScreenFactory) sf.get(), ...)` via `LambdaMetafactory` to
     `MenuScreens$ScreenConstructor`.

Usage:
    python port/tools/patch_swarm_p2_create_menus_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p2_create_menus_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

REGISTRATE_JAR = "Registrate-MC26.4-1.6.0+nknown.jar"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "runtime"
        / "java-25"
        / "bin"
        / "java.exe"
    ),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(
        Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        / "OalgoCraft"
        / "_client"
        / "libraries"
        / "org"
        / "ow2"
        / "asm"
    ),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmP2CreateMenusAsmPatcher {
    private static final int ASM_API = Opcodes.ASM9;
    private static final int DEFLATE_LEVEL = 6;

    private static final String MENU_BUILDER = "com/tterrag/registrate/builders/MenuBuilder";
    private static final String MENU_BUILDER_ENTRY = MENU_BUILDER + ".class";
    private static final String ABSTRACT_BUILDER = "com/tterrag/registrate/builders/AbstractBuilder";
    private static final String ABSTRACT_REGISTRATE = "com/tterrag/registrate/AbstractRegistrate";
    private static final String SCREEN_FACTORY = MENU_BUILDER + "$ScreenFactory";
    private static final String MENU_ENTRY = "com/tterrag/registrate/util/entry/MenuEntry";
    private static final String REGISTRY_ENTRY = "com/tterrag/registrate/util/entry/RegistryEntry";
    private static final String NON_NULL_SUPPLIER = "com/tterrag/registrate/util/nullness/NonNullSupplier";
    private static final String OTR = "com/tterrag/registrate/util/OneTimeEventReceiver";

    private static final String FML_ENV = "net/neoforged/fml/loading/FMLEnvironment";
    private static final String DIST = "net/neoforged/api/distmarker/Dist";
    private static final String REGISTER_EVENT = "net/neoforged/neoforge/registries/RegisterEvent";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String RESOURCE_KEY = "net/minecraft/resources/ResourceKey";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String CLIENT_REGISTRIES = "net/minecraft/client/core/registries/ClientRegistries";
    private static final String SCREEN_CTOR = "net/minecraft/client/gui/screens/MenuScreens$ScreenConstructor";
    private static final String ABSTRACT_MENU = "net/minecraft/world/inventory/AbstractContainerMenu";
    private static final String INVENTORY = "net/minecraft/world/entity/player/Inventory";
    private static final String COMPONENT = "net/minecraft/network/chat/Component";
    private static final String SCREEN = "net/minecraft/client/gui/screens/Screen";

    private static final String REGISTER_DESC = "()L" + MENU_ENTRY + ";";
    private static final String ON_REG_NAME = "oalgo$onRegisterScreen";
    private static final String ON_REG_DESC =
        "(L" + IDENTIFIER + ";L" + NON_NULL_SUPPLIER + ";L" + REGISTER_EVENT + ";)V";
    private static final String BUILD_CTOR_NAME = "oalgo$buildScreenConstructor";
    private static final String BUILD_CTOR_DESC = "(L" + NON_NULL_SUPPLIER + ";)Ljava/lang/Object;";
    private static final String CREATE_SCREEN_DESC =
        "(L" + ABSTRACT_MENU + ";L" + INVENTORY + ";L" + COMPONENT + ";)L" + SCREEN + ";";

    private static final Handle LMF_BSM = new Handle(
        Opcodes.H_INVOKESTATIC,
        "java/lang/invoke/LambdaMetafactory",
        "metafactory",
        "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
            + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
            + "Ljava/lang/invoke/CallSite;",
        false
    );

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmP2CreateMenusAsmPatcher <apply|check> <registrate-jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path jarPath = Path.of(args[1]);
        int issues = processJar(jarPath, apply);
        if (!apply && issues > 0) {
            System.exit(1);
        }
    }

    private static int processJar(Path jarPath, boolean apply) throws Exception {
        String fname = jarPath.getFileName().toString();
        byte[] origBytes;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry e = zf.getEntry(MENU_BUILDER_ENTRY);
            if (e == null) {
                throw new FileNotFoundException("Missing " + MENU_BUILDER_ENTRY + " in " + jarPath);
            }
            origBytes = readAll(zf.getInputStream(e));
        }

        ClassNode cn = new ClassNode(ASM_API);
        new ClassReader(origBytes).accept(cn, 0);

        List<String> notes = new ArrayList<>();
        boolean changed = false;

        MethodNode regMethod = findMethod(cn, "register", REGISTER_DESC);
        if (regMethod == null) {
            throw new IllegalStateException("Method not found: " + MENU_BUILDER + ".register" + REGISTER_DESC);
        }
        MethodNode onReg = findMethod(cn, ON_REG_NAME, ON_REG_DESC);
        MethodNode buildCtor = findMethod(cn, BUILD_CTOR_NAME, BUILD_CTOR_DESC);

        if (!isRegisterPatched(regMethod)) {
            notes.add("MENU_BUILDER_REGISTER_HOOK");
            if (apply) {
                rebuildRegister(regMethod);
                changed = true;
            }
        }
        if (onReg == null || !isOnRegisterPatched(onReg)) {
            notes.add("MENU_BUILDER_ON_REGISTER_SCREEN");
            if (apply) {
                if (onReg != null) {
                    cn.methods.remove(onReg);
                }
                cn.methods.add(createOnRegisterScreen());
                changed = true;
            }
        }
        if (buildCtor == null || !isBuildCtorPatched(buildCtor)) {
            notes.add("MENU_BUILDER_BUILD_SCREEN_CTOR");
            if (apply) {
                if (buildCtor != null) {
                    cn.methods.remove(buildCtor);
                }
                cn.methods.add(createBuildScreenConstructor());
                changed = true;
            }
        }

        if (!apply) {
            for (String note : notes) {
                System.out.println("ASM_ISSUE: " + fname + " :: " + note);
            }
            return notes.size();
        }
        if (!changed) {
            System.out.println("ASM already patched " + fname + " (0 changes)");
            return 0;
        }

        ensureInnerClass(
            cn,
            "java/lang/invoke/MethodHandles$Lookup",
            "java/lang/invoke/MethodHandles",
            "Lookup",
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL
        );

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        ClassVisitor checker = new CheckClassAdapter(cw, true);
        cn.accept(checker);
        byte[] patchedBytes = cw.toByteArray();

        Path tmp = jarPath.resolveSibling(fname + ".swarmp2menus.tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                zos.setLevel(DEFLATE_LEVEL);
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    byte[] data = MENU_BUILDER_ENTRY.equals(name) ? patchedBytes : readAll(zf.getInputStream(in));
                    if ("META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(data);
                    }
                    writeEntry(zos, name, data, in.getMethod(), in.getTime());
                }
            }
            moveWithRetry(tmp, jarPath);
            System.out.println("ASM patched " + fname + " (" + String.join(", ", notes) + ")");
        } finally {
            Files.deleteIfExists(tmp);
        }
        return notes.size();
    }

    private static boolean isRegisterPatched(MethodNode m) {
        boolean hasDist = false;
        boolean hasOtr = false;
        boolean hasIndy = false;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi) {
                if (DIST.equals(mi.owner) && "isClient".equals(mi.name) && "()Z".equals(mi.desc)) {
                    hasDist = true;
                } else if (OTR.equals(mi.owner) && "addModListener".equals(mi.name)) {
                    hasOtr = true;
                }
            } else if (insn instanceof InvokeDynamicInsnNode indy) {
                for (Object bsmArg : indy.bsmArgs) {
                    if (bsmArg instanceof Handle h
                        && MENU_BUILDER.equals(h.getOwner())
                        && ON_REG_NAME.equals(h.getName())
                        && ON_REG_DESC.equals(h.getDesc())) {
                        hasIndy = true;
                    }
                }
            }
        }
        return hasDist && hasOtr && hasIndy;
    }

    private static boolean isOnRegisterPatched(MethodNode m) {
        boolean hasMenuScreenKey = false;
        boolean hasContainsKey = false;
        boolean hasRegister = false;
        boolean hasBuildIndy = false;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi
                && CLIENT_REGISTRIES.equals(fi.owner)
                && "MENU_SCREEN".equals(fi.name)) {
                hasMenuScreenKey = true;
            } else if (insn instanceof MethodInsnNode mi) {
                if (REGISTRY.equals(mi.owner) && "containsKey".equals(mi.name)) {
                    hasContainsKey = true;
                } else if (REGISTER_EVENT.equals(mi.owner) && "register".equals(mi.name)) {
                    hasRegister = true;
                }
            } else if (insn instanceof InvokeDynamicInsnNode indy) {
                for (Object bsmArg : indy.bsmArgs) {
                    if (bsmArg instanceof Handle h
                        && MENU_BUILDER.equals(h.getOwner())
                        && BUILD_CTOR_NAME.equals(h.getName())
                        && BUILD_CTOR_DESC.equals(h.getDesc())) {
                        hasBuildIndy = true;
                    }
                }
            }
        }
        return hasMenuScreenKey && hasContainsKey && hasRegister && hasBuildIndy;
    }

    private static boolean isBuildCtorPatched(MethodNode m) {
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof InvokeDynamicInsnNode indy
                && ("(L" + SCREEN_FACTORY + ";)L" + SCREEN_CTOR + ";").equals(indy.desc)) {
                for (Object bsmArg : indy.bsmArgs) {
                    if (bsmArg instanceof Handle h
                        && SCREEN_FACTORY.equals(h.getOwner())
                        && "create".equals(h.getName())
                        && CREATE_SCREEN_DESC.equals(h.getDesc())) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static void rebuildRegister(MethodNode m) {
        // Sanity check: confirm this is the stock MenuBuilder.register() wrapping super.register().
        boolean sawSuper = false;
        boolean sawCast = false;
        for (AbstractInsnNode insn : m.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESPECIAL
                && ABSTRACT_BUILDER.equals(mi.owner)
                && "register".equals(mi.name)) {
                sawSuper = true;
            } else if (insn instanceof TypeInsnNode ti
                && ti.getOpcode() == Opcodes.CHECKCAST
                && MENU_ENTRY.equals(ti.desc)) {
                sawCast = true;
            }
        }
        if (!sawSuper || !sawCast) {
            throw new IllegalStateException("Unexpected MenuBuilder.register() body; refusing to overwrite.");
        }

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        LabelNode done = new LabelNode();

        // MenuEntry<T> entry = (MenuEntry<T>) super.register();
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESPECIAL,
            ABSTRACT_BUILDER,
            "register",
            "()L" + REGISTRY_ENTRY + ";",
            false
        ));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, MENU_ENTRY));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // if (this.screenFactory != null && FMLEnvironment.getDist().isClient())
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(
            Opcodes.GETFIELD,
            MENU_BUILDER,
            "screenFactory",
            "L" + NON_NULL_SUPPLIER + ";"
        ));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, done));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            FML_ENV,
            "getDist",
            "()L" + DIST + ";",
            false
        ));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            DIST,
            "isClient",
            "()Z",
            false
        ));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, done));

        // OneTimeEventReceiver.addModListener(
        //     this.getOwner(),
        //     RegisterEvent.class,
        //     event -> oalgo$onRegisterScreen(entry.getId(), this.screenFactory, event)
        // );
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            MENU_BUILDER,
            "getOwner",
            "()L" + ABSTRACT_REGISTRATE + ";",
            false
        ));
        m.instructions.add(new LdcInsnNode(Type.getObjectType(REGISTER_EVENT)));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            REGISTRY_ENTRY,
            "getId",
            "()L" + IDENTIFIER + ";",
            false
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new FieldInsnNode(
            Opcodes.GETFIELD,
            MENU_BUILDER,
            "screenFactory",
            "L" + NON_NULL_SUPPLIER + ";"
        ));
        Handle onRegImpl = new Handle(Opcodes.H_INVOKESTATIC, MENU_BUILDER, ON_REG_NAME, ON_REG_DESC, false);
        m.instructions.add(new InvokeDynamicInsnNode(
            "accept",
            "(L" + IDENTIFIER + ";L" + NON_NULL_SUPPLIER + ";)Ljava/util/function/Consumer;",
            LMF_BSM,
            Type.getMethodType("(Ljava/lang/Object;)V"),
            onRegImpl,
            Type.getMethodType("(L" + REGISTER_EVENT + ";)V")
        ));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            OTR,
            "addModListener",
            "(L" + ABSTRACT_REGISTRATE + ";Ljava/lang/Class;Ljava/util/function/Consumer;)V",
            false
        ));

        m.instructions.add(done);
        m.instructions.add(new FrameNode(
            Opcodes.F_FULL,
            2,
            new Object[] {MENU_BUILDER, MENU_ENTRY},
            0,
            new Object[0]
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 0;
        m.maxLocals = 2;
    }

    private static MethodNode createOnRegisterScreen() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            ON_REG_NAME,
            ON_REG_DESC,
            null,
            null
        );
        LabelNode doRegister = new LabelNode();
        LabelNode ret = new LabelNode();

        // if (!ClientRegistries.MENU_SCREEN.equals(event.getRegistryKey())) return;
        m.instructions.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            CLIENT_REGISTRIES,
            "MENU_SCREEN",
            "L" + RESOURCE_KEY + ";"
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            REGISTER_EVENT,
            "getRegistryKey",
            "()L" + RESOURCE_KEY + ";",
            false
        ));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            "java/lang/Object",
            "equals",
            "(Ljava/lang/Object;)Z",
            false
        ));
        m.instructions.add(new JumpInsnNode(Opcodes.IFEQ, ret));

        // Registry<?> reg = event.getRegistry();
        // if (reg != null && reg.containsKey(id)) return;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            REGISTER_EVENT,
            "getRegistry",
            "()L" + REGISTRY + ";",
            false
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNULL, doRegister));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            REGISTRY,
            "containsKey",
            "(L" + IDENTIFIER + ";)Z",
            true
        ));
        m.instructions.add(new JumpInsnNode(Opcodes.IFNE, ret));

        m.instructions.add(doRegister);
        m.instructions.add(new FrameNode(
            Opcodes.F_FULL,
            4,
            new Object[] {IDENTIFIER, NON_NULL_SUPPLIER, REGISTER_EVENT, REGISTRY},
            0,
            new Object[0]
        ));
        // event.register(ClientRegistries.MENU_SCREEN, id, () -> oalgo$buildScreenConstructor(sf));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m.instructions.add(new FieldInsnNode(
            Opcodes.GETSTATIC,
            CLIENT_REGISTRIES,
            "MENU_SCREEN",
            "L" + RESOURCE_KEY + ";"
        ));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        Handle buildImpl = new Handle(Opcodes.H_INVOKESTATIC, MENU_BUILDER, BUILD_CTOR_NAME, BUILD_CTOR_DESC, false);
        m.instructions.add(new InvokeDynamicInsnNode(
            "get",
            "(L" + NON_NULL_SUPPLIER + ";)Ljava/util/function/Supplier;",
            LMF_BSM,
            Type.getMethodType("()Ljava/lang/Object;"),
            buildImpl,
            Type.getMethodType("()Ljava/lang/Object;")
        ));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL,
            REGISTER_EVENT,
            "register",
            "(L" + RESOURCE_KEY + ";L" + IDENTIFIER + ";Ljava/util/function/Supplier;)V",
            false
        ));

        m.instructions.add(ret);
        m.instructions.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] {IDENTIFIER, NON_NULL_SUPPLIER, REGISTER_EVENT},
            0,
            new Object[0]
        ));
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 0;
        m.maxLocals = 4;
        return m;
    }

    private static MethodNode createBuildScreenConstructor() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            BUILD_CTOR_NAME,
            BUILD_CTOR_DESC,
            null,
            null
        );
        // ScreenFactory factory = (ScreenFactory) sf.get();
        // Objects.requireNonNull(factory, "MenuBuilder screenFactory returned null");
        // return (MenuScreens.ScreenConstructor) factory::create;
        m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            NON_NULL_SUPPLIER,
            "get",
            "()Ljava/lang/Object;",
            true
        ));
        m.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, SCREEN_FACTORY));
        m.instructions.add(new InsnNode(Opcodes.DUP));
        m.instructions.add(new LdcInsnNode("MenuBuilder screenFactory returned null"));
        m.instructions.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC,
            "java/util/Objects",
            "requireNonNull",
            "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;",
            false
        ));
        m.instructions.add(new InsnNode(Opcodes.POP));
        Handle sfCreate = new Handle(Opcodes.H_INVOKEINTERFACE, SCREEN_FACTORY, "create", CREATE_SCREEN_DESC, true);
        m.instructions.add(new InvokeDynamicInsnNode(
            "create",
            "(L" + SCREEN_FACTORY + ";)L" + SCREEN_CTOR + ";",
            LMF_BSM,
            Type.getMethodType(CREATE_SCREEN_DESC),
            sfCreate,
            Type.getMethodType(CREATE_SCREEN_DESC)
        ));
        m.instructions.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 0;
        m.maxLocals = 1;
        return m;
    }

    private static void ensureInnerClass(ClassNode cn, String name, String outer, String inner, int access) {
        if (cn.innerClasses == null) {
            cn.innerClasses = new ArrayList<>();
        }
        for (InnerClassNode icn : cn.innerClasses) {
            if (name.equals(icn.name)) {
                return;
            }
        }
        cn.innerClasses.add(new InnerClassNode(name, outer, inner, access));
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static void writeEntry(ZipOutputStream zos, String name, byte[] data, int origMethod, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        if (time >= 0) {
            out.setTime(time);
        }
        String low = name.toLowerCase(Locale.ROOT);
        if (origMethod == ZipEntry.STORED || name.endsWith("/") || low.endsWith(".ogg")) {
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

    private static void moveWithRetry(Path src, Path dst) throws IOException, InterruptedException {
        IOException last = null;
        for (int attempt = 0; attempt < 5; attempt++) {
            try {
                try {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (AtomicMoveNotSupportedException ignored) {
                    Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                }
                return;
            } catch (IOException e) {
                last = e;
                Thread.sleep(500L);
            }
        }
        throw last;
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) {
            return false;
        }
        return up.endsWith(".SF") || up.endsWith(".DSA") || up.endsWith(".RSA") || up.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8).replace("\r\n", "\n");
        String[] blocks = text.split("\n\n", -1);
        StringBuilder sb = new StringBuilder();
        boolean first = true;
        for (String block : blocks) {
            if (block.trim().isEmpty()) {
                continue;
            }
            if (!first) {
                boolean hasDigest = false;
                for (String line : block.split("\n")) {
                    if (line.contains("-Digest:") || line.contains("-Digest-Manifest")) {
                        hasDigest = true;
                        break;
                    }
                }
                if (hasDigest) {
                    continue;
                }
                sb.append("\r\n");
            }
            for (String line : block.split("\n")) {
                if (first && line.contains("-Digest-Manifest")) {
                    continue;
                }
                sb.append(line).append("\r\n");
            }
            first = false;
        }
        sb.append("\r\n");
        return sb.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream baos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) >= 0) {
            baos.write(buf, 0, n);
        }
        return baos.toByteArray();
    }
}
"""


def find_executable(name: str, candidates: tuple[str, ...]) -> str:
    for cand in candidates:
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name} executable.")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir:
        roots.append(Path(asm_dir))
    for cand in DEFAULT_ASM_ROOTS:
        p = Path(cand)
        if p.exists():
            roots.append(p)
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(root.rglob("asm*.jar")):
            base = jar.name.lower()
            for prefix in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9."):
                if base.startswith(prefix) and not base.endswith(("-sources.jar", "-javadoc.jar")):
                    found[prefix] = jar
        if all(k in found for k in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
            return [str(p) for p in sorted(found.values())]
    raise FileNotFoundError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-util, asm-analysis 9.x). Pass --asm-dir."
    )


def verify_zip_integrity(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"CORRUPT_ZIP: {jar_path.name} -> {bad}")


def run_asm_tool(mode: str, jar_path: Path, asm_dir: str | None) -> int:
    javac = find_executable("javac", DEFAULT_JAVAC_CANDIDATES)
    java = find_executable("java", DEFAULT_JAVA_CANDIDATES)
    asm_jars = find_asm_jars(asm_dir)
    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="swarm_p2_create_menus_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP2CreateMenusAsmPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip(), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-proc:none", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            check=False,
        )
        if comp.returncode != 0:
            print("javac failed:\n" + comp.stdout + comp.stderr, file=sys.stderr)
            return comp.returncode
        run_cp = os.pathsep.join([str(td_path), cp])
        proc = subprocess.run(
            [java, "-cp", run_cp, "SwarmP2CreateMenusAsmPatcher", mode, str(jar_path)],
            check=False,
        )
        return proc.returncode


def resolve_target(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        return p / REGISTRATE_JAR
    return p


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2 Create/Registrate MenuBuilder screen registration patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", metavar="MODS_DIR", help="Mods directory (or Registrate jar) to patch.")
    group.add_argument("--check", metavar="MODS_DIR", help="Mods directory (or Registrate jar) to verify.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    mode = "apply" if args.apply else "check"
    raw_target = args.apply if args.apply else args.check
    jar_path = resolve_target(raw_target)
    if not jar_path.is_file():
        print(f"MISSING_JAR: {jar_path}", file=sys.stderr)
        return 1

    t0 = time.monotonic()
    rc = run_asm_tool(mode, jar_path, args.asm_dir)
    if rc != 0:
        return rc
    verify_zip_integrity(jar_path)
    dt = time.monotonic() - t0
    if mode == "check":
        print(f"Checked {jar_path.name}: 0 problem(s) ({dt:.2f}s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
