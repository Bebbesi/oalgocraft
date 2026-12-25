#!/usr/bin/env python3
"""Wave 3 Slice 22 deterministic, idempotent OW2 ASM 9.x patcher (MC 26.4 / NeoForge 26.4).

Targets 3 canonical JARs (Balm-Suite, Fuzs-Suite, and Placebo-Suite audited CLEAN):
1. better_lib-neoforge-26.4-2.1.3.jar:
   - SubMenuEntry.mouseClicked: SDL3 left-click button 0 -> 1 (row clicks ignored).
   - BaseScrollArea.mouseClicked: SDL3 left-click button != 0 -> != 1 (all clicks dropped).
   - WelcomePopupScreen.keyPressed: legacy GLFW_KEY_ESCAPE (256) -> SDL_SCANCODE_ESCAPE (41)
     so pressing ESC calls markSeenAndClose() instead of skipping markSeen().
2. Iceberg-Suite-26.4.jar:
   - ItemBordersConfig.oalgo$origGetBorderColorForItem: unwrap Tag.asString() Optional<String>
     via Optional.orElse(null) before getColor(Object), fixing dead itemborders_colors NBT tags.
   - LegendaryTooltips.onGatherComponentsEvent: fix && / || precedence bug where i == 0 on an
     "item.modifiers.*" line jumps to tooltipElements.get(-1) -> IndexOutOfBoundsException.
   - LegendaryTooltipsConfig.{showGradientBackground,showGradientBorder}: fix swapped RESOURCES
     (case 0 -> false) and GRADIENT (case 1 -> true) return values matching config docs and
     TooltipRenderUtilMixin.
3. Fzzy-Effects-Suite-26.4.jar:
   - einstein/subtle_effects/compat/ItemBordersCompat: restore gutted no-op port stub called by
     ItemRarityTicker (manual border matching via ItemBordersConfig.getColor + Selectors.itemMatches,
     NBT itemborders_colors.{top,bottom} unwrapping Optional<String>, and optional LegendaryTooltips
     sync via LegendaryTooltipsHandler.getBorderColors).
   - assets/subtle_effects/particles/splash_droplet.json: fix missing texture ref
     "subtle_effects:water_droplet" -> "subtle_effects:droplet" (matching droplet.json & water_droplet.json).

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS with explicit
FrameNodes ONLY (no frame recomputation). Preserves entry order, timestamps, attributes,
ZIP_STORED entries (including META-INF/jarjar/*.jar), checks testzip(), duplicates, and
nested JAR integrity before atomic replacement.

Usage:
  python -B port/tools/patch_swarm_v25_slice22_26_4.py --apply [--jar <path>...]
  python -B port/tools/patch_swarm_v25_slice22_26_4.py --check [--jar <path>...]
  python -B port/tools/patch_swarm_v25_slice22_26_4.py --self-test [--jar <path>...]
Exit codes: 0 applied/up-to-date/self-test-pass, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_jdk_bin, sha256_file

DEFAULT_JARS = [
    r"C:\oalgocraft\_release_staging\v1.0.15\mods\better_lib-neoforge-26.4-2.1.3.jar",
    r"C:\oalgocraft\_release_staging\v1.0.15\mods\Iceberg-Suite-26.4.jar",
    r"C:\oalgocraft\_build\merged-suites-v2\Fzzy-Effects-Suite-26.4.jar",
]

JAVA_TOOL_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public class Slice22Patcher {
    static final String MARK_ATTR_CLASS = "OalgoSlice22";
    static final byte[] MARK_BYTES = new byte[] { 'v', '2', '5', '_', 's', '2', '2' };

    static final String C_SUBMENU = "com/reggarf/mods/better_lib/configs/ui/entries/SubMenuEntry.class";
    static final String C_SCROLL = "com/reggarf/mods/better_lib/util/common/BaseScrollArea.class";
    static final String C_WELCOME = "com/reggarf/mods/better_lib/popup/gui/WelcomePopupScreen.class";

    static final String C_IB_CFG = "com/anthonyhilyard/itemborders/config/ItemBordersConfig.class";
    static final String C_LT = "com/anthonyhilyard/legendarytooltips/LegendaryTooltips.class";
    static final String C_LT_CFG = "com/anthonyhilyard/legendarytooltips/config/LegendaryTooltipsConfig.class";

    static final String C_IB_COMPAT = "einstein/subtle_effects/compat/ItemBordersCompat.class";
    static final String R_SPLASH_DROPLET = "assets/subtle_effects/particles/splash_droplet.json";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean apply = mode.equals("--apply");
        boolean check = mode.equals("--check");
        if (!apply && !check) throw new IllegalArgumentException("bad mode: " + mode);

        int pending = 0;
        int already = 0;
        int unknown = 0;
        for (int i = 1; i < args.length; i++) {
            Path jar = Path.of(args[i]);
            if (!Files.isRegularFile(jar)) {
                System.err.println("MISSING_JAR: " + jar);
                System.exit(2);
            }
            int res = processJar(jar, apply);
            if (res == 1) pending++;
            else if (res == 0) already++;
            else if (res == -1) {
                System.err.println("UNSUPPORTED_JAR: " + jar.getFileName());
                unknown++;
            }
        }
        System.out.println("SUMMARY mode=" + mode + " pending=" + pending + " already=" + already + " unknown=" + unknown);
        if (unknown > 0) System.exit(2);
        if (check && pending > 0) System.exit(1);
    }

    static boolean hasEntry(Path jar, String entry) throws IOException {
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            return zf.getEntry(entry) != null;
        }
    }

    static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) throw new FileNotFoundException(name);
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    static boolean hasMarker(ClassNode cn) {
        if (cn.attrs == null) return false;
        for (Attribute a : cn.attrs) {
            if (MARK_ATTR_CLASS.equals(a.type)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        if (cn.attrs == null) cn.attrs = new ArrayList<>();
        cn.attrs.add(new Attribute(MARK_ATTR_CLASS) {
            @Override protected ByteVector write(ClassWriter cw, byte[] code, int len, int maxStack, int maxLocals) {
                ByteVector bv = new ByteVector(MARK_BYTES.length);
                bv.putByteArray(MARK_BYTES, 0, MARK_BYTES.length);
                return bv;
            }
        });
    }

    static byte[] verifyAndEmit(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        StringWriter sw = new StringWriter();
        try {
            ClassReader cr = new ClassReader(out);
            CheckClassAdapter.verify(cr, Slice22Patcher.class.getClassLoader(), false, new PrintWriter(sw));
        } catch (Throwable t) {
            // Fall back to structural validation without external game class loading
            ClassReader cr = new ClassReader(out);
            cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        }
        // Always perform strict structural check via CheckClassAdapter(dataFlow=false)
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        return out;
    }

    static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, new Attribute[] { new Attribute(MARK_ATTR_CLASS) {} }, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static int processJar(Path jar, boolean apply) throws Exception {
        String kind;
        if (hasEntry(jar, C_SUBMENU) && hasEntry(jar, C_SCROLL) && hasEntry(jar, C_WELCOME)) kind = "better_lib";
        else if (hasEntry(jar, C_IB_CFG) && hasEntry(jar, C_LT) && hasEntry(jar, C_LT_CFG)) kind = "iceberg";
        else if (hasEntry(jar, C_IB_COMPAT)) kind = "fzzy";
        else return -1;

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            if (kind.equals("better_lib")) {
                patchIfChanged(zf, C_SUBMENU, Slice22Patcher::patchSubMenuEntry, replacements);
                patchIfChanged(zf, C_SCROLL, Slice22Patcher::patchBaseScrollArea, replacements);
                patchIfChanged(zf, C_WELCOME, Slice22Patcher::patchWelcomePopupScreen, replacements);
            } else if (kind.equals("iceberg")) {
                patchIfChanged(zf, C_IB_CFG, Slice22Patcher::patchItemBordersConfig, replacements);
                patchIfChanged(zf, C_LT, Slice22Patcher::patchLegendaryTooltips, replacements);
                patchIfChanged(zf, C_LT_CFG, Slice22Patcher::patchLegendaryTooltipsConfig, replacements);
            } else if (kind.equals("fzzy")) {
                patchIfChanged(zf, C_IB_COMPAT, Slice22Patcher::patchItemBordersCompat, replacements);
                if (zf.getEntry(R_SPLASH_DROPLET) != null) {
                    String origJson = new String(readEntry(zf, R_SPLASH_DROPLET), java.nio.charset.StandardCharsets.UTF_8);
                    String fixedJson = origJson.replace("\"subtle_effects:water_droplet\"", "\"subtle_effects:droplet\"");
                    if (!fixedJson.equals(origJson)) {
                        replacements.put(R_SPLASH_DROPLET, fixedJson.getBytes(java.nio.charset.StandardCharsets.UTF_8));
                    }
                }
            }
        }

        if (replacements.isEmpty()) {
            System.out.println("UP_TO_DATE " + kind + " " + jar.getFileName());
            return 0;
        }
        System.out.println((apply ? "APPLYING " : "PENDING ") + kind + " " + jar.getFileName() + " classes=" + replacements.keySet());
        if (!apply) return 1;
        rewriteJarAtomic(jar, replacements);
        return 1;
    }

    @FunctionalInterface
    interface ClassPatcher {
        boolean apply(ClassNode cn);
    }

    static void patchIfChanged(ZipFile zf, String entryName, ClassPatcher patcher, Map<String, byte[]> replacements) throws IOException {
        byte[] orig = readEntry(zf, entryName);
        ClassNode cn = readClass(orig);
        boolean changed = patcher.apply(cn);
        if (changed) {
            byte[] next = verifyAndEmit(cn);
            if (!Arrays.equals(orig, next)) {
                replacements.put(entryName, next);
            }
        }
    }

    // --- 1a. better_lib: SubMenuEntry.mouseClicked: event.button() == 0 -> == 1 (SDL3 Left) ---
    static boolean patchSubMenuEntry(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        if (mn == null) throw new IllegalStateException("Missing SubMenuEntry.mouseClicked");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent")
                && mi.name.equals("button") && mi.desc.equals("()I")) {
                AbstractInsnNode nxt = nextReal(a);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insertBefore(nxt, new InsnNode(Opcodes.ICONST_1));
                    mn.instructions.set(nxt, new JumpInsnNode(Opcodes.IF_ICMPNE, ji.label));
                    hits++;
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 button==0 site in SubMenuEntry.mouseClicked, got " + hits);
        addMarker(cn);
        return true;
    }

    // --- 1b. better_lib: BaseScrollArea.mouseClicked: btn != 0 -> btn != 1 (SDL3 Left) ---
    static boolean patchBaseScrollArea(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z");
        if (mn == null) throw new IllegalStateException("Missing BaseScrollArea.mouseClicked");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/client/input/MouseButtonEvent")
                && mi.name.equals("button") && mi.desc.equals("()I")) {
                AbstractInsnNode s = nextReal(a);
                if (s instanceof VarInsnNode st && st.getOpcode() == Opcodes.ISTORE) {
                    AbstractInsnNode ld = nextReal(st);
                    AbstractInsnNode j = ld != null ? nextReal(ld) : null;
                    if (ld instanceof VarInsnNode lv && lv.getOpcode() == Opcodes.ILOAD && lv.var == st.var
                        && j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        mn.instructions.insertBefore(ji, new InsnNode(Opcodes.ICONST_1));
                        mn.instructions.set(ji, new JumpInsnNode(Opcodes.IF_ICMPEQ, ji.label));
                        hits++;
                    }
                }
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 btn!=0 site in BaseScrollArea.mouseClicked, got " + hits);
        addMarker(cn);
        return true;
    }

    // --- 1c. better_lib: WelcomePopupScreen.keyPressed: GLFW ESC 256 -> SDL3 ESC 41 ---
    static boolean patchWelcomePopupScreen(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        if (mn == null) throw new IllegalStateException("Missing WelcomePopupScreen.keyPressed");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 256) {
                mn.instructions.set(ii, new IntInsnNode(Opcodes.BIPUSH, 41));
                hits++;
            }
        }
        if (hits != 1) throw new IllegalStateException("Expected 1 sipush 256 in WelcomePopupScreen.keyPressed, got " + hits);
        addMarker(cn);
        return true;
    }

    // --- 2a. Iceberg: ItemBordersConfig.oalgo$origGetBorderColorForItem unwrap Optional<String> ---
    static boolean patchItemBordersConfig(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "oalgo$origGetBorderColorForItem", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/HolderLookup$Provider;)Lcom/mojang/datafixers/util/Pair;");
        if (mn == null) mn = findMethod(cn, "getBorderColorForItem", "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/core/HolderLookup$Provider;)Lcom/mojang/datafixers/util/Pair;");
        if (mn == null) throw new IllegalStateException("Missing ItemBordersConfig border color method");
        int hits = 0;
        for (AbstractInsnNode a : mn.instructions.toArray()) {
            if (a instanceof MethodInsnNode mi
                && mi.owner.equals("net/minecraft/nbt/Tag")
                && mi.name.equals("asString")
                && mi.desc.equals("()Ljava/util/Optional;")) {
                AbstractInsnNode nxt = nextReal(a);
                if (nxt instanceof MethodInsnNode call
                    && call.owner.equals("com/anthonyhilyard/itemborders/config/ItemBordersConfig")
                    && call.name.equals("getColor")
                    && call.desc.equals("(Ljava/lang/Object;)Lnet/minecraft/network/chat/TextColor;")) {
                    InsnList add = new InsnList();
                    add.add(new InsnNode(Opcodes.ACONST_NULL));
                    add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    mn.instructions.insert(mi, add);
                    hits++;
                }
            }
        }
        if (hits != 2) throw new IllegalStateException("Expected 2 Tag.asString()->getColor sites in ItemBordersConfig, got " + hits);
        addMarker(cn);
        return true;
    }

    // --- 2b. Iceberg: LegendaryTooltips.onGatherComponentsEvent fix && / || precedence -> IOOBE(-1) ---
    static boolean patchLegendaryTooltips(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mn = findMethod(cn, "onGatherComponentsEvent",
            "(Lnet/minecraft/world/item/ItemStack;IILjava/util/List;II)Lcom/anthonyhilyard/iceberg/events/client/RenderTooltipEvents$GatherResult;");
        if (mn == null) throw new IllegalStateException("Missing LegendaryTooltips.onGatherComponentsEvent");

        // Locate: LDC "item.modifiers." -> startsWith -> IFEQ -> remove -> ... -> size() -> i-1 -> IF_ICMPLE L_or -> iload i -> IFLE L_or ... -> GOTO L_after
        AbstractInsnNode[] arr = mn.instructions.toArray();
        int modIdx = -1;
        for (int i = 0; i < arr.length; i++) {
            if (arr[i] instanceof LdcInsnNode ldc && "item.modifiers.".equals(ldc.cst)) {
                modIdx = i;
                break;
            }
        }
        if (modIdx < 0) throw new IllegalStateException("Missing item.modifiers. anchor in LegendaryTooltips");

        JumpInsnNode ifIcmple = null;
        JumpInsnNode ifle = null;
        LabelNode afterLabel = null;
        for (int i = modIdx; i < arr.length; i++) {
            if (ifIcmple == null && arr[i] instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IF_ICMPLE) {
                ifIcmple = ji;
            } else if (ifIcmple != null && ifle == null && arr[i] instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFLE && ji.label == ifIcmple.label) {
                ifle = ji;
            } else if (ifle != null && arr[i] instanceof MethodInsnNode mi && mi.name.equals("remove") && mi.desc.equals("(I)Ljava/lang/Object;")) {
                AbstractInsnNode nxt = nextReal(arr[i]);
                // skip POP
                if (nxt != null && nxt.getOpcode() == Opcodes.POP) nxt = nextReal(nxt);
                if (nxt instanceof JumpInsnNode g && g.getOpcode() == Opcodes.GOTO) {
                    afterLabel = g.label;
                    break;
                }
            }
        }
        if (ifIcmple == null || ifle == null || afterLabel == null) {
            throw new IllegalStateException("Could not match precedence guard pattern in LegendaryTooltips");
        }
        ifIcmple.label = afterLabel;
        ifle.label = afterLabel;
        addMarker(cn);
        return true;
    }

    // --- 2c. Iceberg: LegendaryTooltipsConfig.{showGradientBackground,showGradientBorder} swapped RESOURCES/GRADIENT ---
    static boolean patchLegendaryTooltipsConfig(ClassNode cn) {
        if (hasMarker(cn)) return false;
        int fixed = 0;
        for (String name : new String[] { "showGradientBackground", "showGradientBorder" }) {
            MethodNode mn = findMethod(cn, name, "(Lnet/minecraft/resources/Identifier;)Z");
            if (mn == null) throw new IllegalStateException("Missing LegendaryTooltipsConfig." + name);
            TableSwitchInsnNode ts = null;
            for (AbstractInsnNode a : mn.instructions.toArray()) {
                if (a instanceof TableSwitchInsnNode t && t.min == 0 && t.max == 2 && t.labels.size() == 3) {
                    ts = t;
                    break;
                }
            }
            if (ts == null) throw new IllegalStateException("Missing tableswitch in " + name);
            AbstractInsnNode r0 = nextReal(ts.labels.get(0)); // RESOURCES -> currently ICONST_1 (true), should be ICONST_0 (false)
            AbstractInsnNode r1 = nextReal(ts.labels.get(1)); // GRADIENT -> currently ICONST_0 (false), should be ICONST_1 (true)
            if (r0 == null || r1 == null || r0.getOpcode() != Opcodes.ICONST_1 || r1.getOpcode() != Opcodes.ICONST_0) {
                throw new IllegalStateException("Unexpected switch return constants in " + name);
            }
            mn.instructions.set(r0, new InsnNode(Opcodes.ICONST_0));
            mn.instructions.set(r1, new InsnNode(Opcodes.ICONST_1));
            fixed++;
        }
        if (fixed != 2) throw new IllegalStateException("Expected 2 gradient mode fixes, got " + fixed);
        addMarker(cn);
        return true;
    }

    // --- 3. Fzzy-Effects: restore einstein/subtle_effects/compat/ItemBordersCompat ---
    static boolean patchItemBordersCompat(ClassNode cn) {
        if (hasMarker(cn)) return false;
        MethodNode mManual = findMethod(cn, "getManualBorderColor", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/network/chat/TextColor;");
        MethodNode mMatch = findMethod(cn, "matchesStack", "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/world/item/ItemStack;Ljava/lang/Object;)Z");
        MethodNode mNbt = findMethod(cn, "getNBTBorderColor", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;");
        if (mManual == null || mMatch == null || mNbt == null) {
            throw new IllegalStateException("Missing ItemBordersCompat methods");
        }
        if (findMethod(cn, "oalgo$addTagColor", "(Ljava/util/List;Lnet/minecraft/nbt/CompoundTag;Ljava/lang/String;)V") != null) {
            addMarker(cn);
            return true;
        }

        // Rebuild getManualBorderColor(Level, ItemStack) -> TextColor
        {
            mManual.instructions.clear();
            mManual.tryCatchBlocks.clear();
            mManual.localVariables = null;
            InsnList il = mManual.instructions;
            LabelNode lNull = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();

            // if (level == null || stack == null) return null;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            // cfg = ItemBordersConfig.getInstance(); if (cfg == null) return null;
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/anthonyhilyard/itemborders/config/ItemBordersConfig", "getInstance", "()Lcom/anthonyhilyard/itemborders/config/ItemBordersConfig;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            // Map map = ((ItemBordersConfigAccessor)cfg).getManualBorders().get(); if (map == null || map.isEmpty()) return null;
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "einstein/subtle_effects/mixin/client/compat/ItemBordersConfigAccessor"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "einstein/subtle_effects/mixin/client/compat/ItemBordersConfigAccessor", "getManualBorders", "()Ljava/util/function/Supplier;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
            // RegistryAccess access = level.registryAccess();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            // Iterator it = map.entrySet().iterator();
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));

            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[] {
                "net/minecraft/world/level/Level",
                "net/minecraft/world/item/ItemStack",
                "com/anthonyhilyard/itemborders/config/ItemBordersConfig",
                "java/util/Map",
                "net/minecraft/core/RegistryAccess",
                "java/util/Iterator"
            }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            // TextColor c = ItemBordersConfig.getColor(entry.getKey());
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/anthonyhilyard/itemborders/config/ItemBordersConfig", "getColor", "(Ljava/lang/Object;)Lnet/minecraft/network/chat/TextColor;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
            // if (matchesStack(access, stack, entry.getValue())) return c;
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "matchesStack", "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/world/item/ItemStack;Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[] {
                "net/minecraft/world/level/Level",
                "net/minecraft/world/item/ItemStack",
                "com/anthonyhilyard/itemborders/config/ItemBordersConfig",
                "java/util/Map",
                "net/minecraft/core/RegistryAccess",
                "java/util/Iterator"
            }, 0, new Object[] {}));
            il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

            il.add(lNull);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] {
                "net/minecraft/world/level/Level",
                "net/minecraft/world/item/ItemStack"
            }, 0, new Object[] {}));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            mManual.maxLocals = 8;
        }

        // Rebuild matchesStack(RegistryAccess, ItemStack, Object) -> boolean
        {
            mMatch.instructions.clear();
            mMatch.tryCatchBlocks.clear();
            mMatch.localVariables = null;
            InsnList il = mMatch.instructions;
            LabelNode lListCheck = new LabelNode();
            LabelNode lLoop = new LabelNode();
            LabelNode lFalse = new LabelNode();

            // if (object instanceof String s) return Selectors.itemMatches(stack, s, access);
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/String"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lListCheck));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/anthonyhilyard/iceberg/util/Selectors", "itemMatches", "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;Lnet/minecraft/core/HolderLookup$Provider;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));

            // if (object instanceof List<?> list) { for (Object el : list) if (el instanceof String s && Selectors.itemMatches(stack, s, access)) return true; }
            il.add(lListCheck);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {
                "net/minecraft/core/RegistryAccess",
                "net/minecraft/world/item/ItemStack",
                "java/lang/Object"
            }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/List"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[] {
                "net/minecraft/core/RegistryAccess",
                "net/minecraft/world/item/ItemStack",
                "java/lang/Object",
                "java/util/Iterator"
            }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/String"));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/anthonyhilyard/iceberg/util/Selectors", "itemMatches", "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/String;Lnet/minecraft/core/HolderLookup$Provider;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {
                "net/minecraft/core/RegistryAccess",
                "net/minecraft/world/item/ItemStack",
                "java/lang/Object"
            }, 0, new Object[] {}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            mMatch.maxLocals = 5;
        }

        // Helper: private static void oalgo$addTagColor(List<TextColor> out, CompoundTag tag, String key)
        MethodNode mAddTag = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$addTagColor",
            "(Ljava/util/List;Lnet/minecraft/nbt/CompoundTag;Ljava/lang/String;)V",
            null,
            null
        );
        {
            InsnList il = mAddTag.instructions;
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "get", "(Ljava/lang/String;)Lnet/minecraft/nbt/Tag;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/nbt/Tag", "asString", "()Ljava/util/Optional;", true));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/anthonyhilyard/itemborders/config/ItemBordersConfig", "getColor", "(Ljava/lang/Object;)Lnet/minecraft/network/chat/TextColor;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lDone);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {
                "java/util/List",
                "net/minecraft/nbt/CompoundTag",
                "java/lang/String"
            }, 0, new Object[] {}));
            il.add(new InsnNode(Opcodes.RETURN));
            mAddTag.maxLocals = 6;
            cn.methods.add(mAddTag);
        }

        // Helper: private static List<TextColor> oalgo$getLegendaryColors(ItemStack stack)
        MethodNode mLt = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getLegendaryColors",
            "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;",
            null,
            null
        );
        {
            InsnList il = mLt.instructions;
            LabelNode lEmpty = new LabelNode();
            LabelNode lSecond = new LabelNode();
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/anthonyhilyard/itemborders/compat/LegendaryTooltipsHandler", "getBorderColors", "(Lnet/minecraft/world/item/ItemStack;)Lcom/mojang/datafixers/util/Pair;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            // first
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getFirst", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Supplier"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSecond));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSecond));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new LdcInsnNode(0x00FFFFFF));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/TextColor", "fromRgb", "(I)Lnet/minecraft/network/chat/TextColor;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));
            // second
            il.add(lSecond);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {
                "net/minecraft/world/item/ItemStack",
                "com/mojang/datafixers/util/Pair",
                "java/util/List"
            }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Pair", "getSecond", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Supplier"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new LdcInsnNode(0x00FFFFFF));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/network/chat/TextColor", "fromRgb", "(I)Lnet/minecraft/network/chat/TextColor;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(Opcodes.POP));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] {
                "net/minecraft/world/item/ItemStack",
                "com/mojang/datafixers/util/Pair",
                "java/util/List"
            }, 0, new Object[] {}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { "net/minecraft/world/item/ItemStack" }, 0, new Object[] {}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            mLt.maxLocals = 5;
            cn.methods.add(mLt);
        }

        // Rebuild getNBTBorderColor(ItemStack) -> List<TextColor>
        {
            mNbt.instructions.clear();
            mNbt.tryCatchBlocks.clear();
            mNbt.localVariables = null;
            InsnList il = mNbt.instructions;
            LabelNode lCheckLt = new LabelNode();
            LabelNode lEmpty = new LabelNode();

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "CUSTOM_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "has", "(Lnet/minecraft/core/component/DataComponentType;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckLt));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "CUSTOM_DATA", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/component/CustomData"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckLt));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/component/CustomData", "copyTag", "()Lnet/minecraft/nbt/CompoundTag;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new LdcInsnNode("itemborders_colors"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag", "getCompound", "(Ljava/lang/String;)Ljava/util/Optional;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckLt));

            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/nbt/CompoundTag"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode("top"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$addTagColor", "(Ljava/util/List;Lnet/minecraft/nbt/CompoundTag;Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new LdcInsnNode("bottom"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$addTagColor", "(Ljava/util/List;Lnet/minecraft/nbt/CompoundTag;Ljava/lang/String;)V", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lCheckLt);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { "net/minecraft/world/item/ItemStack" }, 0, new Object[] {}));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "einstein/subtle_effects/compat/CompatHelper", "IS_LEGENDARY_TOOLTIPS_LOADED", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/anthonyhilyard/itemborders/config/ItemBordersConfig", "getInstance", "()Lcom/anthonyhilyard/itemborders/config/ItemBordersConfig;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, "com/anthonyhilyard/itemborders/config/ItemBordersConfig", "legendaryTooltipsSync", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getLegendaryColors", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lEmpty);
            il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[] { "net/minecraft/world/item/ItemStack" }, 0, new Object[] {}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
            il.add(new InsnNode(Opcodes.ARETURN));
            mNbt.maxLocals = 6;
        }

        addMarker(cn);
        return true;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n != null ? n.getNext() : null;
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static void rewriteJarAtomic(Path jar, Map<String, byte[]> replacements) throws Exception {
        Path tmp = jar.resolveSibling(jar.getFileName().toString() + ".slice22.tmp");
        Files.deleteIfExists(tmp);
        try (ZipFile zf = new ZipFile(jar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
            zos.setLevel(6);
            Set<String> seen = new HashSet<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry src = en.nextElement();
                String name = src.getName();
                if (!seen.add(name)) throw new IllegalStateException("Duplicate entry: " + name);
                byte[] data = replacements.get(name);
                if (data == null) {
                    try (InputStream is = zf.getInputStream(src)) {
                        data = is.readAllBytes();
                    }
                }
                ZipEntry dst = new ZipEntry(name);
                dst.setTimeLocal(src.getTimeLocal());
                if (src.getComment() != null) dst.setComment(src.getComment());
                if (src.getMethod() == ZipEntry.STORED || src.isDirectory()) {
                    dst.setMethod(ZipEntry.STORED);
                    dst.setSize(data.length);
                    dst.setCompressedSize(data.length);
                    java.util.zip.CRC32 crc = new java.util.zip.CRC32();
                    crc.update(data);
                    dst.setCrc(crc.getValue());
                } else {
                    dst.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(dst);
                if (!src.isDirectory() && data.length > 0) zos.write(data);
                zos.closeEntry();
            }
        }
        // Validate zip integrity + duplicates + nested jarjar entries
        try (ZipFile chk = new ZipFile(tmp.toFile())) {
            Set<String> seen = new HashSet<>();
            Enumeration<? extends ZipEntry> en = chk.entries();
            byte[] buf = new byte[8192];
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (!seen.add(ze.getName())) throw new IllegalStateException("Dup in output: " + ze.getName());
                try (InputStream is = chk.getInputStream(ze)) {
                    while (is.read(buf) >= 0) {}
                }
                if (ze.getName().startsWith("META-INF/jarjar/") && ze.getName().endsWith(".jar")) {
                    if (ze.getMethod() != ZipEntry.STORED) throw new IllegalStateException("JiJ not STORED: " + ze.getName());
                    byte[] nb;
                    try (InputStream is = chk.getInputStream(ze)) { nb = is.readAllBytes(); }
                    try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(nb))) {
                        ZipEntry ne;
                        while ((ne = zis.getNextEntry()) != null) {
                            while (zis.read(buf) >= 0) {}
                            zis.closeEntry();
                        }
                    }
                }
            }
        }
        try {
            Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } catch (AtomicMoveNotSupportedException e) {
            Files.move(tmp, jar, StandardCopyOption.REPLACE_EXISTING);
        }
    }
}
"""


def compile_tool(work_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    jdk_bin = find_jdk_bin()
    javac = str(jdk_bin / ("javac.exe" if os.name == "nt" else "javac"))
    java = str(jdk_bin / ("java.exe" if os.name == "nt" else "java"))
    asm_cp = find_asm_classpath(asm_dir)
    src = work_dir / "Slice22Patcher.java"
    src.write_text(JAVA_TOOL_SRC, encoding="utf-8")
    proc = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise RuntimeError("javac failed")
    return java, f"{asm_cp}{os.pathsep}{work_dir}"


def verify_zip_stats(jar: Path) -> tuple[str | None, int, list[str]]:
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar, "r") as zf:
        names = zf.namelist()
        dups = len(names) - len(set(names))
        tz = zf.testzip()
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                zi = zf.getinfo(n)
                if zi.compress_type != zipfile.ZIP_STORED:
                    bad_jij.append(f"{n}:not_stored")
                    continue
                import io
                with zipfile.ZipFile(io.BytesIO(zf.read(n)), "r") as nz:
                    ntz = nz.testzip()
                    if ntz is not None:
                        bad_jij.append(f"{n}:{ntz}")
    return tz, dups, bad_jij


def run_tool(java: str, cp: str, mode: str, jars: list[str]) -> int:
    proc = subprocess.run([java, "-cp", cp, "Slice22Patcher", mode, *jars], capture_output=True, text=True)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return proc.returncode


def self_test(java: str, cp: str, jars: list[str]) -> int:
    with tempfile.TemporaryDirectory(prefix="slice22_st_") as td:
        tdir = Path(td)
        copies_a = []
        copies_b = []
        for idx, j in enumerate(jars):
            src = Path(j)
            pa = tdir / f"a_{idx}_{src.name}"
            pb = tdir / f"b_{idx}_{src.name}"
            shutil.copy2(src, pa)
            shutil.copy2(src, pb)
            copies_a.append(str(pa))
            copies_b.append(str(pb))

        # Negative test on a dummy jar
        dummy = tdir / "dummy.jar"
        with zipfile.ZipFile(dummy, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\n")
        neg_rc = run_tool(java, cp, "--check", [str(dummy)])
        neg_ok = neg_rc == 2

        # Run apply #1 on A, check, apply #2 on A (idempotency), apply on B (determinism)
        r_chk0 = run_tool(java, cp, "--check", copies_a)
        r_app1 = run_tool(java, cp, "--apply", copies_a)
        ha1 = [sha256_file(Path(p)) for p in copies_a]
        r_chk1 = run_tool(java, cp, "--check", copies_a)
        r_app2 = run_tool(java, cp, "--apply", copies_a)
        ha2 = [sha256_file(Path(p)) for p in copies_a]
        r_app_b = run_tool(java, cp, "--apply", copies_b)
        hb = [sha256_file(Path(p)) for p in copies_b]

        idem = (ha1 == ha2) and (r_chk1 == 0) and (r_app2 == 0)
        det = (ha1 == hb)
        bad_stats = []
        for p in copies_a:
            tz, dups, bad_jij = verify_zip_stats(Path(p))
            if tz is not None or dups != 0 or bad_jij:
                bad_stats.append((Path(p).name, tz, dups, bad_jij))
        print(f"SELF_TEST r_chk0={r_chk0} r_app1={r_app1} r_chk1={r_chk1} r_app2={r_app2} r_app_b={r_app_b}")
        print(f"IDEM={idem} DET={det} NEG={neg_ok} testzip_dups_jij_ok={len(bad_stats) == 0} bad={bad_stats}")
        return 0 if (idem and det and neg_ok and not bad_stats and r_app1 == 0 and r_app_b == 0) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", action="append", default=[], help="Target JAR path (repeatable)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = args.jar if args.jar else list(DEFAULT_JARS)
    with tempfile.TemporaryDirectory(prefix="slice22_asm_") as td:
        java, cp = compile_tool(Path(td), args.asm_dir)
        if args.self_test:
            return self_test(java, cp, jars)
        return run_tool(java, cp, "--apply" if args.apply else "--check", jars)


if __name__ == "__main__":
    raise SystemExit(main())
